"""Interrupt optional jobs without leaving half a file in the next stage."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from scripts import site_atomic, site_history


class AtomicWrites(TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.root = root
        self.data = root/"public"/"data"
        self.out = self.data/"history"/"etf.json"
        self.out.parent.mkdir(parents=True)
        self.out.write_bytes(b'{"prior":1}')

    def test_terminated_between_write_and_replace(self):
        for path,root in ((self.out,self.data),(self.root/"ledger"/"chart_rotation"/"fetch_attempts.json",self.root/"ledger")):
            before = path.read_bytes() if path.exists() else None
            def stop(file,destination):
                self.assertFalse(file.is_relative_to(self.data.parent))
                self.assertFalse(file.is_relative_to(root))
                self.assertEqual(path,destination)
                self.assertTrue(file.is_file())
                raise InterruptedError
            with patch.object(Path,"replace",stop), self.assertRaises(InterruptedError):
                site_atomic.write(path,{"out":3},root=root)
            self.assertEqual(path.read_bytes() if path.exists() else None,before)
            self.assertFalse(list(root.rglob("*.tmp")))
            site_atomic.write(path,{"out":42},root=root)
            self.assertEqual(site_history.load(path),{"out":42})

    def test_unwritable_new_data_does_not_replace_the_last_copy(self):
        with self.assertRaises(ValueError):
            site_atomic.write(self.out,{"nan":float("nan")},root=self.data)
        with self.assertRaises(ValueError):
            site_atomic.write(self.out,{},root=self.root/"different")
        self.assertEqual(site_history.load(self.out),dict(prior=1))

    def test_etf_timeout_cannot_ship_a_partial_file(self):
        def timeout(out_dir):
            folder=Path(out_dir)
            self.assertFalse(folder.is_relative_to(self.data.parent))
            self.assertEqual(site_history.load(folder/"etf.json"),dict(prior=1))
            (folder/"tmpabcdef.tmp").write_text("unfinished","utf8")
            raise TimeoutError
        with patch("screener.etf_fetch.main",side_effect=timeout), self.assertRaises(TimeoutError):
            site_history.update_etf(self.data)
        self.assertEqual(site_history.load(self.out),dict(prior=1))
        self.assertEqual(list(self.out.parent.iterdir()),[self.out])

    def test_etf_refresh_updates_only_the_intended_file(self):
        from screener import etf_fetch
        import json
        data = dict(bench_bars=[[20261231,12]],stocks=[dict(bars=[[20261231,12]]) for _ in etf_fetch.ETF_POOL])
        def refresh(out_dir):
            (Path(out_dir)/"etf.json").write_text(json.dumps(data),"utf8")
        with patch("screener.etf_fetch.main",side_effect=refresh):
            site_history.update_etf(self.data)
        self.assertEqual(site_history.load(self.out),data)
