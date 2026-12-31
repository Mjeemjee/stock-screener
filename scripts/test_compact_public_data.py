"""Purely local, strict publication compaction checks."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from scripts import compact_public_data as code
from scripts.verify_public_build import verify


class BuildOnly(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.board = Path(temp.name) / "portfolio-board"
        self.dist = self.board / "dist"
        self.data = self.dist / "data"
        self.public = self.board / "public/data"
        self.name = "tracking.json"
        self.data.mkdir(parents=True)
        self.public.mkdir(parents=True)
        (self.dist / "index.html").write_text("<html></html>",encoding="utf-8")
        (self.dist / "research-progress").mkdir()
        self.research=self.dist / "research-progress/progress.json"
        self.research.write_bytes(b'{ "research" : 1 }')
        self.price=self.data/"history/index.json"
        self.price.parent.mkdir()
        self.price.write_bytes(b'{ "bars" : [] }')
        raw = json.dumps({"name":"香港　 突破  \n / \"名称\"  \\ ","id":"0"*24,"checks":[1,1.0,True,None,False]},
                         ensure_ascii=False,indent=2).encode("utf-8")
        self.both(self.name,raw)
        self.both("screener_results.json",b'{ "a" : [ 1, 2 ] }')

    def both(self,name,raw):
        for path in (self.public,self.data):
            (path/name).write_bytes(raw)

    def test_only_existing_allowlisted_data_and_lossless_idempotent(self):
        original = (self.public / self.name).read_bytes()
        before = self.research.read_bytes(),self.price.read_bytes()
        with self.assertRaises(ValueError):
            code.process(self.board,check=True)
        report=code.process(self.board)
        built = (self.data / self.name).read_bytes()
        self.assertEqual(set(report),{self.name,"screener_results.json"})
        self.assertEqual(json.loads(original),json.loads(built))
        self.assertLess(len(built),len(original))
        self.assertEqual((self.public / self.name).read_bytes(),original)
        self.assertEqual((self.research.read_bytes(),self.price.read_bytes()),before)
        code.process(self.board,check=True)
        code.process(self.board)
        self.assertEqual((self.data / self.name).read_bytes(),built)
        verify(self.dist)

    def test_whitespace_removal_preserves_number_lexemes_keys_escapes_and_hashes(self):
        raw = rb'{ "n" : [ -0, 0.00000, 1e+3, 0.99999999999999999, 1234567890123456789012345 ], "s":"a \" b\\ c \u0020\u4f60" }'
        exact = rb'{"n":[-0,0.00000,1e+3,0.99999999999999999,1234567890123456789012345],"s":"a \" b\\ c \u0020\u4f60"}'
        self.assertEqual(code.compact(raw),exact)
        self.assertEqual(code.compact(b'\xef\xbb\xbf'+raw),exact)

    def test_fail_closed_on_duplicate_keys_nonfinite_invalid_strings_and_non_object(self):
        for bad in (b'{"a":1,"a":2}', b'{"a":"unterminated}', b'[]',b'{"x":NaN}',b'{"x":-Infinity}', b'{"x":Infinity}',b'{"x":"\xff"}'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                code.compact(bad)

    def test_drift_is_not_erased_and_prevents_earlier_partial_writes(self):
        first = (self.data / "screener_results.json").read_bytes()
        for bad in (b'{"n":1.0}',b'{"n":true}',b'{"n":1e+0}'):
            self.both(self.name, b'{"n": 1}')
            (self.data / self.name).write_bytes(bad)
            with self.assertRaisesRegex(ValueError,"no longer matches"):
                code.process(self.board)
            self.assertEqual((self.data / self.name).read_bytes(),bad)
            self.assertEqual((self.data / "screener_results.json").read_bytes(),first)

    def test_samefile_cannot_mutate_source(self):
        path = self.data/self.name
        path.unlink()
        try:
            os.link(self.public/self.name,path)
        except OSError:
            self.skipTest("Hard links unavailable")
        before=(self.public/self.name).read_bytes()
        with self.assertRaises(ValueError):
            code.process(self.board)
        self.assertEqual((self.public/self.name).read_bytes(),before)

    def test_missing_files_and_private_data_do_not_get_manufactured(self):
        private=self.data/"positions.json"
        private.write_bytes(b'{ "secret": "test" }')
        (self.public / self.name).unlink()
        with self.assertRaises(ValueError):
            code.process(self.board)
        self.assertEqual(private.read_bytes(),b'{ "secret": "test" }')
        with self.assertRaises(ValueError):
            verify(self.dist)
