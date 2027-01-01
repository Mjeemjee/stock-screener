"""Exercise publication races with local repositories only."""
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts import site_publish as site


def git(repo, *args):
    return site._git(repo,*args).decode().strip()


class Publication(unittest.TestCase):
    def setUp(self):
        config = {
            "GIT_AUTHOR_EMAIL":"test@example.org","GIT_COMMITTER_EMAIL":"test@example.org",
            "GIT_AUTHOR_NAME":"Local test","GIT_COMMITTER_NAME":"Local test",
            "GIT_CONFIG_GLOBAL":os.devnull,"GIT_CONFIG_NOSYSTEM":"1",
            "GIT_ALLOW_PROTOCOL":"file","GIT_TERMINAL_PROMPT":"0","GIT_CONFIG_COUNT":"0",
        }
        # Explicit child environment. Patching os.environ can drop empty
        # injected Git config values when restored on Windows.
        run = subprocess.run
        def local(*args, **kwargs):
            kwargs["env"] = {**(kwargs.get("env") or os.environ),**config}
            return run(*args, **kwargs)
        self.enterContext(patch.object(site.subprocess,"run",side_effect=local))
        base = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.remote = base/"local"
        self.runner = base/"runner"
        self.pinned = self.runner/".published"
        self.dist = self.runner/"portfolio-board"/"dist"
        git(base,"init","--quiet","-b","main","local")
        (self.remote/"README.md").write_text("private")
        git(self.remote,"add",".")
        git(self.remote,"commit","-m","main")
        git(self.remote,"switch","--orphan","gh-pages")
        for key in ("assets/old.js","data/old.json","index.html","research-progress/progress.json",
                    "research-progress/assets/study.js",".nojekyll","CNAME"):
            f=self.remote/key
            f.parent.mkdir(parents=True,exist_ok=True)
            f.write_text("old")
        git(self.remote,"add",".")
        git(self.remote,"commit","-m","initial")
        git(self.remote,"switch","main")
        git(base,"clone","--depth=1","--branch","main",self.remote.as_uri(),"runner")
        git(self.runner,"clone","--depth=2","--branch","gh-pages",self.remote.as_uri(),".published")
        for key in ("assets/build.js","index.html","research-progress/progress.json",
                    "data/screener_results.json","data/tracking.json"):
            f=self.dist/key
            f.parent.mkdir(parents=True,exist_ok=True)
            f.write_bytes(b"{}" if key.startswith("data/") else b"site")
        (self.runner/"data").mkdir()
        (self.runner/"data"/"sensitive.txt").write_text("never")

    def publish(self, **kw):
        return site.publish(self.runner,self.pinned,self.dist,**kw)

    def race(self, name="research-progress/progress.json"):
        git(self.remote,"switch","gh-pages")
        (self.remote/name).write_text("independent")
        git(self.remote,"commit","-am","competing writer")
        self.head=git(self.remote,"rev-parse","HEAD")
        git(self.remote,"switch","main")

    def test_race_only_updates_the_screener_and_retains_new_research_bytes(self):
        original = git(self.runner,"rev-parse","HEAD")
        attempts = []
        def push(repo,commit):
            if not attempts:
                self.race()
            attempts.append(commit)
            site._push(repo,commit)
        head = self.publish(push=push)
        self.assertEqual(len(attempts),2)
        self.assertEqual(git(self.remote,"rev-parse","gh-pages"),head)
        self.assertEqual(git(self.remote,"rev-parse","gh-pages^"),self.head)
        self.assertEqual(git(self.remote,"show","gh-pages:research-progress/progress.json"),"independent")
        self.assertEqual(git(self.remote,"show","gh-pages:index.html"),"site")
        self.assertEqual(git(self.remote,"show","gh-pages:CNAME"),"old")
        self.assertEqual(git(self.remote,"ls-tree","-r","--name-only","gh-pages","data","assets").splitlines(),
                         ["assets/build.js","data/screener_results.json","data/tracking.json"])
        self.assertEqual(git(self.runner,"rev-parse","HEAD"),original)
        self.assertEqual(git(self.runner,"diff","--cached","--name-only"),"")

    def test_screener_race_aborts_and_recovery_cannot_erase_it(self):
        def push(repo,commit):
            self.race("index.html")
            site._push(repo,commit)
        with self.assertRaisesRegex(ValueError,"changed after restore"):
            self.publish(push=push)
        with self.assertRaisesRegex(ValueError,"changed after restore"):
            self.publish()
        self.assertEqual(git(self.remote,"rev-parse","gh-pages"),self.head)

    def test_already_accepted_push_can_be_confirmed_without_rewriting_history(self):
        def lost_ack(repo,commit):
            site._push(repo,commit)
            raise subprocess.TimeoutExpired("push",120)
        head = self.publish(push=lost_ack)
        self.assertEqual(git(self.remote,"rev-parse","gh-pages"),head)

    def test_forbidden_files_fail_before_push(self):
        initial = git(self.remote,"rev-parse","gh-pages")
        for key in ("data/positions.json","sensitive.txt","assets/.secret"):
            f=self.dist/key
            f.write_text("forbidden")
            with self.assertRaises(ValueError):
                self.publish()
            f.unlink()
        self.assertEqual(git(self.remote,"rev-parse","gh-pages"),initial)


class SizeNotice(unittest.TestCase):
    def test_large_bundles_warn_without_touching_history(self):
        with TemporaryDirectory() as name:
            path = Path(name)
            (path/"data").mkdir()
            item = path/"data"/"tracking.json"
            item.write_bytes(b"{}")
            with patch("builtins.print") as console:
                site.report_public_size(path)
                self.assertNotIn("::warning::",console.call_args.args[0])
                with item.open("r+b") as handle:
                    handle.truncate(50*1024*1024)
                site.report_public_size(path)
                self.assertTrue(console.call_args.args[0].startswith("::warning::"))
                self.assertEqual(item.stat().st_size,50*1024*1024)


if __name__ == "__main__":
    unittest.main()
