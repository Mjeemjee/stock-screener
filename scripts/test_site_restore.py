"""Offline restore tests. No token, real API call, large fixture or app files."""
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import zipfile

from screener import factor_research as research
from screener.common import finalize_results
from screener.tests.test_tracking import fixture, history
from screener.tracking import freeze_snapshot, update_tracking, write_json
from scripts import oversold_forward as forward, site_restore as restore


def inventory(path):
    return {f.relative_to(path).as_posix():f.read_bytes() for f in path.rglob("*") if f.is_file()}


class RestoreTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source, self.public, self.destination, self.data = [
            self.root / name for name in ("backup", "published", "private", "data")]
        self.moment = datetime(2026, 10, 1, 12, 10, tzinfo=timezone.utc)
        # The synthetic ledger belongs to its own policy, even after a real approval.
        from scripts import site_approval
        self.policy = self.root/"fixture-rules.json"
        write_json(self.policy, {"promotions":{}})
        check = site_approval.confirmations
        self.enterContext(patch.object(site_approval,"confirmations",
                                     lambda archive,state:check(archive,state,self.policy)))
        self.seed = freeze_snapshot(fixture(), self.source, frozen_at=self.moment)
        write_json(self.public / "history/index.json", {"indexes":{"SPX":{"bars":history(6)}}})
        update_tracking(self.source, self.public / "history", self.public / "tracking.json", as_of=self.moment)
        current = deepcopy(self.seed["payload"])
        finalize_results(current["strategies"])
        write_json(self.public / "screener_results.json", dict(current, archive_id=self.seed["id"]))
        state = research.load_state(self.source)
        write_json(self.source / "research/state.json", state)
        write_json(self.public / "research.json", dict(state, universes=[], observations=[]))
        digest = research.sealed(self.source / "long_study/definition.json", {"test":1})
        write_json(self.public / "long_research.json", {"definition_hash":digest, "cohorts":[]})
        paper = forward.empty()
        paper["attempts"].append({"status":"settle", "through":20261218, "id":None})
        write_json(self.source / forward.STATE, forward.seal(paper))
        write_json(self.public / forward.FILE, {
            "definition":paper["definition"], "attempts":paper["attempts"],
            "signals":[], "observations":[], "closed_hashes":{}})
        write_json(self.source / "chart_prices/US.A.json", {"code":"US.A", "bars":history(3)})
        write_json(self.data / "existing.json", {"important":True})
        shutil.copytree(self.source / "snapshots", self.destination / "snapshots")
        self.files = inventory(self.source)
        self.calls, self.waits, self.bundles = [], [], {}

    def bundle(self, number, files=None):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            for name, blob in (self.files if files is None else files).items():
                z.writestr(name, blob)
        raw = self.bundles[number] = buf.getvalue()
        return dict(id=number, size_in_bytes=len(raw), digest="sha256:"+hashlib.sha256(raw).hexdigest())

    def retrieve(self, repo, item, path):
        self.calls.append(item["id"])
        path.write_bytes(self.bundles[item["id"]])

    def recover(self, items, get=None):
        return restore.recover("owner/repo", items, archive=self.destination, previous=self.public,
                               data=self.data, get=get or self.retrieve, wait=self.waits.append)

    def fail_closed(self, items):
        before = inventory(self.destination), inventory(self.data)
        with self.assertRaisesRegex(ValueError, "No safe"):
            self.recover(items)
        self.assertEqual(before, (inventory(self.destination),inventory(self.data)))

    def test_latest_same_repo_main_only_and_max_three(self):
        def row(id_, branch="main", repo=9, expired=False):
            return dict(id=id_, expired=expired, name=restore.NAME, created_at="2026-10-02T00:00:00Z",
                        workflow_run=dict(head_branch=branch, repository_id=9, head_repository_id=repo))
        values = [row(9,expired=True), row(3), row(0), row(8,"branch"), row(7,repo=8), row(4), row(2), row(1)]
        with patch.object(subprocess, "check_output", return_value=json.dumps({"artifacts":values}).encode()):
            self.assertEqual([x["id"] for x in restore.recent("a/b")], [4,3,2])

    def test_cleanup_keeps_three_good_plus_holds_and_ignores_foreign_or_stale_lists(self):
        items = [dict(id=i, name=restore.NAME, expired=False, created_at="2026-10-01T10:00:00Z",
                      workflow_run=dict(head_branch="main", repository_id=9, head_repository_id=9))
                 for i in range(1,9)]
        items[0]["workflow_run"]["head_repository_id"]=1
        self.assertEqual(restore.prunable(items,[7,3],8),[4,2])
        self.assertEqual(restore.prunable(items,[7,3],9),[])
        self.assertEqual(restore.prunable(items,[7,3],5),[])
        with self.assertRaises(ValueError):
            restore.prunable(items,["bad"],8)

    def test_fixture_still_checks_policy_against_approvals(self):
        write_json(self.policy,{"promotions":{"momentum_breakout":{"US":{"trial_id":"not-in-fixture"}}}})
        with self.assertRaisesRegex(ValueError,"Missing reviewed lab trial"):
            restore.validate(self.source,self.public)

    def test_restores_full_tree_and_is_idempotent(self):
        item = self.bundle(3)
        receipt = self.recover([item])
        self.assertFalse(receipt["fallback"])
        self.assertEqual(receipt["published"], 1)
        self.recover([item])
        self.assertEqual(inventory(self.destination), self.files)
        self.assertTrue((self.data / "existing.json").exists())
        self.assertEqual((self.data / "lab.json").read_bytes(), (self.public / "lab.json").read_bytes())

    def test_inspectable_cache_damage_and_missing_snapshot_recover_third(self):
        latest = self.bundle(3,{**self.files,"prices/bad.json":"{"})
        middle = self.bundle(2, {k:v for k,v in self.files.items() if not k.startswith("snapshots/")})
        result = self.recover([latest,middle,self.bundle(1)])
        self.assertEqual(self.calls, [3,2,1])
        self.assertFalse(self.waits)
        self.assertEqual(result["protected_ids"], [2,3])
        self.assertEqual(result["artifact_id"], 1)
        self.assertTrue(result["fallback"])
        self.assertEqual(restore.site.load(self.destination / restore.HOLD)["artifact_ids"], [2,3])
        self.assertEqual(self.recover([latest,middle,self.bundle(1)])["protected_ids"],[2,3])
        good = self.bundle(4,{**self.files,restore.HOLD:'{"artifact_ids":[5]}'})
        self.assertEqual(self.recover([good])["protected_ids"],[2,3,5])

    def test_damaged_ledger_is_not_treated_as_an_empty_ledger(self):
        bad = self.bundle(3,{**self.files,forward.STATE.as_posix():"{"})
        self.fail_closed([bad,self.bundle(2)])

    def test_unavailable_latest_cannot_fork_an_earlier_backup(self):
        payload = dict(fixture(), generated_at="2026-10-02T12:00:00Z")
        freeze_snapshot(payload, self.source, frozen_at=datetime(2026,10,2,12,1,tzinfo=timezone.utc))
        items=[self.bundle(3,inventory(self.source)),self.bundle(2)]
        before = inventory(self.destination), inventory(self.data)
        def unreachable(repo,item,path):
            if item["id"] == 3:
                self.calls.append(3)
                raise subprocess.TimeoutExpired("gh",90)
            self.retrieve(repo,item,path)
        with self.assertRaisesRegex(ValueError,"Cannot inspect backup 3"):
            self.recover(items,get=unreachable)
        self.assertEqual(self.calls,[3,3])
        self.assertEqual(self.waits,[2])
        self.assertEqual((inventory(self.destination),inventory(self.data)),before)
        self.fail_closed([dict(items[0],digest="sha256:"+"f"*64),items[1]])
        self.assertNotIn(2,self.calls)
        self.assertEqual(self.recover(items)["snapshots"],2)

    def test_retries_transient_timeout_once_then_uses_newest(self):
        def flaky(*args):
            self.retrieve(*args)
            if len(self.calls)==1:
                raise subprocess.TimeoutExpired("gh", 90)
        self.assertFalse(self.recover([self.bundle(3),self.bundle(2)],get=flaky)["fallback"])
        self.assertEqual(self.calls,[3,3])

    def test_corruption_or_rollback_rejected_and_leaves_clean_targets(self):
        snap = next(k for k in self.files if k.startswith("snapshots/"))
        edited = deepcopy(self.seed)
        edited["payload"]["strategies"][0]["hits"][0]["name"] = "altered"
        stale = forward.seal(forward.empty())
        for name, blob in [(snap,json.dumps(edited)),("lab/state.json","{}"),
                           ("long_study/definition.json","{}"), ("research/state.json","{}"),
                           ("oversold/forward.json",json.dumps(stale)),
                           ("prices/bad.json","{"), ("../escalate.json","{}")]:
            with self.subTest(file=name):
                self.fail_closed([self.bundle(1,{**self.files, name:blob})])
        self.assertFalse((self.root / "escalate.json").exists())

    def test_reject_one_bad_candidate_even_after_staged_write(self):
        original = restore.site.restore
        def broken_first(source, dest, previous, data):
            original(source, dest, previous, data)
            if len(self.calls) == 1:
                write_json(dest / "ghost.json",{"leak":True})
                write_json(data / "ghost.json",{"leak":True})
                raise ValueError("Injected failure")
        with patch.object(restore.site, "restore", side_effect=broken_first):
            self.recover([self.bundle(2),self.bundle(1)])
        for folder in (self.data,self.destination):
            self.assertFalse((folder / "ghost.json").exists())

    def test_unpublished_snapshot_retained_and_never_replaced_with_older(self):
        payload = dict(fixture(), generated_at="2026-10-02T12:00:00Z")
        extra = freeze_snapshot(payload, self.source, frozen_at=datetime(2026,10,2,12,1,tzinfo=timezone.utc))
        files = inventory(self.source)
        self.fail_closed([self.bundle(3,{**files, "prices/bad.json":"{"}), self.bundle(2)])
        result = self.recover([self.bundle(1,files)])
        self.assertEqual((result["snapshots"],result["published"]), (2,1))
        self.assertTrue((self.destination / "snapshots" / (extra["id"]+".json")).exists())

    def test_rejects_a_future_private_snapshot(self):
        freeze_snapshot(dict(fixture(),generated_at="2099-01-03T12:00:00Z"),
                        self.source, frozen_at=datetime(2099,1,3,12,2,tzinfo=timezone.utc))
        self.fail_closed([self.bundle(1,inventory(self.source))])

    def test_real_new_scans_must_precede_each_paper_decision_on_its_market(self):
        scan = dict(id="a",frozen_at="2026-10-01T20:30:00Z",complete_candidates=True,
                    provenance="prospective",payload={"data_quality":{"verified_markets":["US"]}})
        d = dict(source="a",input="US_20261001",at="2026-10-01T20:33:00Z")
        def proof(rows, records):
            restore.check_evolution_sources({"books":{"US":{"decisions":rows}}},records,self.source)
        with patch.object(restore.research,"read_sealed",return_value={"frozen_at":"2026-10-01T20:31:00Z"}):
            proof([d],{"a":scan})
            for rows,rec in (([d],{}),([d,d],{"a":scan}),([d],{"a":dict(scan,provenance="historical_import")}),
                              ([d],{"a":dict(scan,frozen_at=d["at"])}),
                              ([d],{"a":dict(scan,payload={"data_quality":{"verified_markets":["HK"]}})})):
                with self.assertRaises(ValueError):
                    proof(rows,rec)

    def test_evolution_check_and_nonrollback(self):
        def check(path, previous, records):
            self.assertTrue(records)
            if not (path / "evolution/ledger.json").is_file():
                raise ValueError("Missing evolution history")
        with patch.object(restore,"check_evolution",side_effect=check):
            self.fail_closed([self.bundle(1)])
            changed = {**self.files,"evolution/ledger.json":'{"trial":2}',"prices/bad.json":"{"}
            other = {**self.files,"evolution/ledger.json":'{"trial":1}'}
            self.fail_closed([self.bundle(3,changed),self.bundle(2,other)])
            self.recover([self.bundle(2,other)])
        self.assertTrue((self.destination / "evolution/ledger.json").is_file())

    def test_no_silent_loss_of_unpublished_decisions(self):
        for key in ("lab/state.json", "research/state.json", "oversold/forward.json"):
            newer = json.loads(self.files[key])
            if key.startswith("oversold"):
                newer["body"]["attempts"].append({"id":None, "status":"failed"})
                newer = forward.seal(newer["body"])
            else:
                newer["events"].append({"action":"pause"})
            files = {**self.files,key:json.dumps(newer),"prices/bad.json":"{"}
            self.fail_closed([self.bundle(2,files), self.bundle(1)])

    def test_real_evolution_ledger_cannot_disappear_or_lose_an_unpublished_review(self):
        evo = restore.site_evolution
        state = evo.initial()
        state["audit"].append({"tag":"retained"})
        def ledger(s):
            return json.dumps({"state":s, "hash":restore.lab.digest(s)})
        name = evo.STATE.as_posix()
        failed = self.bundle(3,{**self.files,name:ledger(state),"prices/bad.json":"{"})
        self.fail_closed([failed,self.bundle(2,{**self.files,name:ledger(evo.initial())})])
        write_json(self.public / evo.FILE, {"schema":1})
        self.fail_closed([self.bundle(2)])
        (self.public / evo.FILE).unlink()
        self.recover([self.bundle(1,{**self.files,name:ledger(state)})])
        self.assertEqual(evo.from_archive(self.destination),state)

    def test_forward_and_studies_public_floor_even_after_older_valid_digest(self):
        for file, section in [("lab.json","events"), ("research.json","searches"),
                              ("long_research.json","cohorts")]:
            with self.subTest(file=file):
                path = self.public / file
                old = restore.site.load(path)
                write_json(path,{**old,section:[{"id":"public-but-absent"}]})
                self.fail_closed([self.bundle(1)])
                write_json(path,old)
        self.fail_closed([self.bundle(1,{k:v for k,v in self.files.items()
                                        if k != forward.STATE.as_posix()})])

    def test_tampered_top50_and_private_price_cache_do_not_pass(self):
        broken = {**self.files,"prices/damaged.json":'{"code":"US.Z","bars":[[20261001]]}'}
        self.fail_closed([self.bundle(1,broken)])
        path = self.public / "screener_results.json"
        current = restore.site.load(path)
        current["strategies"][0]["hits"][0]["code"] = "US.INVALID"
        write_json(path, current)
        self.fail_closed([self.bundle(1)])

    def test_public_evolution_audit_requires_a_matching_private_prefix(self):
        evo = restore.site_evolution
        state = evo.initial()
        at = self.moment.isoformat()
        audit = [{"id":"d"*64, "market":"HK", "formulas":2, "periods":3, "changed":1}]
        report = dict(schema=1, definition=evo.DEFINITION, generated_at=at, mode="settle",
                      source=self.seed["id"], scan_at=at, tracking_at=at, audit=audit,
                      studies={k:dict(status="retained",at=at)
                               for k in ("lab","research","long_research")},
                      markets={m:dict(**evo.new_book(),stage="settle",through=20260930,
                                      session=20260930,valid=0,total=40,missing={})
                               for m in evo.MARKETS})
        write_json(self.public / evo.FILE, report)
        def files(state):
            return {**self.files, evo.STATE.as_posix():json.dumps(
                dict(state=state, hash=restore.lab.digest(state)))}
        self.fail_closed([self.bundle(2,files(state))])
        state["audit"]=audit
        self.recover([self.bundle(1,files(state))])
        self.assertEqual(evo.from_archive(self.destination),state)

    def test_install_failure_rolls_back_both_trees(self):
        original = Path.replace
        before = inventory(self.destination), inventory(self.data)
        def reject_new_public(src,dst):
            if Path(dst)==self.data and src.name=="data":
                raise OSError("injected publish error")
            return original(src,dst)
        with patch.object(Path,"replace",reject_new_public),self.assertRaises(OSError):
            self.recover([self.bundle(1)])
        self.assertEqual(before,(inventory(self.destination), inventory(self.data)))


    def test_capacity_observation_is_informational_only(self):
        before = inventory(self.source)
        with patch("builtins.print") as out:
            msg = restore.capacity(self.source,before,1024)
            self.assertIn(f"{len(before)}/50000",msg)
            self.assertFalse(out.call_args.args[0].startswith("::warning::"))
            restore.capacity(self.source,before,restore.MAX_ZIP-1)
            self.assertTrue(out.call_args.args[0].startswith("::warning::"))
            with patch.object(restore,"MAX_MEMBERS",len(before)):
                restore.capacity(self.source,before,10)
                self.assertTrue(out.call_args.args[0].startswith("::warning::"))
        self.assertEqual(inventory(self.source),before)

    def test_upload_must_roundtrip_to_the_identical_tree_and_current_run(self):
        def check(files=None, run=42, claimed=None):
            a=self.bundle(13, files)
            a.update(name=restore.NAME,expired=False,created_at="2026-10-01T10:00:00Z",
                     workflow_run=dict(id=run, head_branch="main",repository_id=8,head_repository_id=8))
            meta=json.dumps(a).encode()
            with patch.object(subprocess,"check_output",side_effect=[meta,meta]):
                return restore.verify_upload("o/r",13,claimed or a["digest"].split(":")[1],42,
                                             archive=self.source,get=self.retrieve,wait=self.waits.append)
        self.assertEqual(check(),len(self.files))
        for options in (dict(run=43),dict(claimed="4"*64),
                        dict(files={**self.files,"extra.json":"{}"}),
                        dict(files={**self.files,"research/state.json":"{}"}),
                        dict(files={k:v for k,v in self.files.items() if k!="research/state.json"})):
            with self.assertRaises(ValueError):
                check(**options)
        self.assertEqual(self.files,inventory(self.source))

    def test_readback_retries_incomplete_metadata_before_receipt(self):
        item=dict(self.bundle(15),name=restore.NAME,expired=False,created_at="2026-10-01T10:00:00Z",
                  workflow_run=dict(id=1,head_branch="main",repository_id=8,head_repository_id=8))
        with patch.object(subprocess,"check_output",side_effect=[b'{}',json.dumps(item).encode()]):
            self.assertEqual(restore.verify_upload("o/r",15,item["digest"],1,archive=self.source,
                                                   get=self.retrieve,wait=self.waits.append),len(self.files))
        self.assertEqual(self.waits,[2])
        self.assertEqual(self.calls,[15])

    def test_unrestorable_upload_stopped_before_network(self):
        for name in (".price.json","state.py","snapshots/other/readme"):
            bad=self.source/name
            bad.parent.mkdir(exist_ok=True,parents=True)
            bad.write_bytes(b"{}")
            with self.assertRaises(ValueError):
                restore.inventory(self.source)
            bad.unlink()
        with patch.object(restore,"MAX_ZIP",10), self.assertRaises(ValueError):
            restore.inventory(self.source)


class RestorePreflight(TestCase):
    def test_fits_uncompressed_can_skip_recompression(self):
        with TemporaryDirectory() as name:
            folder = Path(name)
            (folder/"small.json").write_bytes(b"{}")
            with patch.object(restore.zlib, "compressobj", side_effect=AssertionError):
                restore.preflight_upload(folder)
            (folder/".not-uploaded.json").write_bytes(b"{}")
            with self.assertRaises(ValueError):
                restore.preflight_upload(folder)

    def test_uncompressed_can_fit_but_zip_exceeds_limit_and_vice_versa(self):
        with TemporaryDirectory() as name, patch.object(restore, "MAX_ZIP", 65536):
            folder = Path(name)
            files = [folder/f"{i}.json" for i in range(11)]
            for f in files:
                f.write_text(json.dumps({"text": "a"*12000}), encoding="utf-8")
            with patch("builtins.print") as log:
                restore.preflight_upload(folder)
            self.assertIn("ZIP preflight passed", log.call_args.args[0])
            for i, f in enumerate(files):
                payload = hashlib.shake_256(str(i).encode()).hexdigest(6000)
                f.write_text(json.dumps({"text":payload}), encoding="utf-8")
            before = inventory(folder)
            self.assertEqual(len(restore.inventory(folder)), len(files))
            with self.assertRaisesRegex(ValueError, "ZIP exceeds"):
                restore.preflight_upload(folder)
            self.assertEqual(inventory(folder), before)

    def test_all_evidence_uploads_preflight_and_read_back(self):
        flows = Path(restore.__file__).resolve().parents[1] / ".github/workflows"
        checked = set()
        for path in flows.glob("*.yml"):
            steps = path.read_text(encoding="utf8")
            if "uses: actions/upload-artifact@" in steps and "name: screening-archive" in steps:
                self.assertEqual(steps.count("uses: actions/upload-artifact@"), 1)
                self.assertLess(steps.index("site_restore --preflight-upload"),steps.index("actions/upload-artifact@"))
                self.assertLess(steps.index("actions/upload-artifact@"),steps.index("site_restore --verify-upload"))
                self.assertIn("compression-level: 9", steps)
                checked.add(path.stem)
        self.assertTrue({"daily","publish","review-lab","review-factor-research"} <= checked)
