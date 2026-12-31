"""Offline tests for evidence retained between backup upload and successful publication."""
from copy import deepcopy
from datetime import timedelta
import json
from unittest import TestCase
from unittest.mock import patch

from screener.tests.test_tracking import history, fixture
from screener.tracking import freeze_snapshot, read_archives, write_json
from scripts import site_seal as seal, site_tracking as site, site_restore as restore
from scripts import test_site_tracking as formal, test_site_restore as recovery


class SealedSettlement(TestCase):
    def setUp(self):
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("No network")))
        self.f = formal.WebsiteSettlement()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.old = site.load(self.f.old/"tracking.json")
        self.path = self.f.archive/seal.FILE
        self.hist = self.f.data/"history/us.json"

    def run_first(self, *, partial=False):
        write_json(self.hist,{"stocks":[dict(code=c,bars=history(),single_source=True)
                                        for c in (["US.A"] if partial else ["US.A","US.B"])]})
        report = self.f.settle(lambda *a,**kw:None)
        self.assertTrue(self.path.exists())
        self.assertNotIn("securities",site.load(self.path)["body"])
        return report

    def recover(self, public=None):
        return seal.baseline(self.f.archive, public or self.old, read_archives(self.f.archive),self.f.now)

    def test_only_price_conflicts_with_the_frozen_entry_can_be_shown(self):
        fill = dict(status="missing_exit",code="US.X",entry_price=100.,return_pct=None,
                    entry_conflict=dict(recorded=100.,observed=[99.,101.]))
        seal._holding(fill,fill,20261222,20261230)
        for patch in (dict(recorded=88.),dict(observed=[]),dict(observed=[100.]),
                      dict(observed=[0.]),dict(observed=[99.,99.])):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                seal._holding(dict(fill,entry_conflict={**fill["entry_conflict"],**patch}),fill,20261222,20261230)

    def test_publish_interrupted_and_market_pool_lost_before_next_settlement(self):
        receipt = self.run_first()
        self.assertFalse(list((self.f.archive/"prices").glob("*.json")))
        self.assertTrue(receipt["evaluations"][0]["baskets"]["selected"]["complete"])
        self.hist.unlink()
        self.f.now+=timedelta(days=1)
        again = self.f.settle(lambda *a,**kw:self.fail("Sealed quotes should not be fetched"))
        self.assertEqual(receipt["evaluations"],again["evaluations"])
        self.assertEqual(receipt["summary"],again["summary"])
        self.assertEqual(self.old,site.load(self.f.old/"tracking.json"))
        self.assertEqual(set(p.name for p in self.path.parent.iterdir()),{self.path.name})
        self.assertFalse((self.f.data/seal.FILE).exists())
        self.assertFalse((self.f.data/"latest.json").exists())

    def test_same_number_of_snapshots_can_contain_newly_paid_legs(self):
        early=self.run_first(partial=True)
        self.hist.unlink()
        receipt=self.f.settle(lambda *a,**kw:history())
        self.assertEqual(early["archives"],receipt["archives"])
        self.assertNotEqual(early["evaluations"],receipt["evaluations"])
        self.assertEqual(self.recover(early)["evaluations"],receipt["evaluations"])
        self.assertEqual(early["evaluations"][0]["baskets"]["selected"]["known_count"],1)
        self.assertIsNone(early["evaluations"][0]["baskets"]["selected"]["return_pct"])

    def test_new_scan_after_interrupted_publication_adds_one_real_suffix(self):
        first=self.run_first()
        when=self.f.now+timedelta(days=1)
        record=freeze_snapshot(dict(fixture(),generated_at=when.isoformat()),
                               self.f.archive,frozen_at=when)
        self.f.now=when+timedelta(minutes=1)
        self.hist.unlink()
        second=self.f.settle(lambda *a,**kw:None,new_scan=True)
        self.assertEqual(second["evaluations"][:len(first["evaluations"])],first["evaluations"])
        self.assertEqual([a["id"] for a in second["archives"]],[first["archives"][0]["id"],record["id"]])
        self.assertEqual(self.recover()["evaluations"],second["evaluations"])

    def test_bad_digest_duplicate_keys_and_incomplete_receipt_rejected(self):
        self.run_first()
        raw=self.path.read_bytes()
        node=json.loads(raw)
        node["sha256"]="0"*64
        for malformed in (b"{",json.dumps(node).encode(),b'{"schema":1,'+raw[1:]):
            self.path.write_bytes(malformed)
            with self.assertRaises(ValueError):
                self.recover()
        self.path.unlink()
        with self.assertRaisesRegex(ValueError,"Missing private"):
            self.recover()

    def test_structural_replay_rejects_resigned_edits(self):
        self.run_first()
        original=site.load(self.path)
        for field in ("schedule","clock","future","candidate","disordered","omitted","portfolio",
                      "wrong_count","fake_zero","bad_price","bad_net","benchmark","protocol"):
            with self.subTest(field=field):
                node=deepcopy(original)
                body=node["body"]
                row=body["evaluations"][0]
                basket=row["baskets"]["selected"]
                h=basket["holdings"][0]
                if field=="schedule": row["scheduled_entry_date"]+=1
                if field=="clock": body["settled_through"]["US"]-=1
                if field=="future": body["generated_at"]=(self.f.now+timedelta(hours=1)).isoformat()
                if field=="candidate": body["archives"][0]["candidate_count"]+=1
                if field=="disordered": basket["holdings"].reverse()
                if field=="omitted": body["evaluations"].pop()
                if field=="portfolio": basket["return_pct"]+=1
                if field=="wrong_count": basket["count"]+=1
                if field=="fake_zero": h["return_pct"]=0.
                if field=="bad_price": h["entry_price"]=False
                if field=="bad_net": h["return_pct"]+=1
                if field=="benchmark": body["evaluations"][-1]["benchmark_pct"]=15.
                if field=="protocol": body["protocol"]["cost_bps_per_side"]=0
                node["sha256"]=seal.digest(body)
                write_json(self.path,node)
                with self.assertRaises(ValueError):
                    self.recover()

    def test_already_published_fill_and_benchmark_always_win(self):
        released=self.run_first()
        original=site.load(self.path)
        for which in ("fill","benchmark"):
            with self.subTest(which=which):
                node=deepcopy(original)
                row=node["body"]["evaluations"][0]
                if which=="fill":
                    h=row["baskets"]["selected"]["holdings"][0]
                    # Scaling both prices preserves the arithmetic but cannot
                    # replace a price that was already in the published report.
                    h["entry_price"]*=2
                    h["exit_price"]*=2
                else:
                    row["benchmark_pct"]=(row["benchmark_pct"] or 0)+1
                node["sha256"]=seal.digest(node["body"])
                write_json(self.path,node)
                with self.assertRaises(ValueError):
                    self.recover(released)
        self.assertEqual(released["evaluations"],site.load(self.f.data/"tracking.json")["evaluations"])

    def test_no_seal_created_when_delivery_fails(self):
        with patch.object(site,"verify_delivery",side_effect=ValueError("bad release")):
            with self.assertRaisesRegex(ValueError,"bad release"):
                self.f.settle(lambda *a,**kw:history())
        self.assertFalse(self.path.exists())

    def test_older_fallback_cannot_silently_erase_an_unresolved_price_warning(self):
        old = self.run_first(partial=True)
        def pending(data):
            return next(h for r in data["evaluations"] for b in r["baskets"].values()
                        for h in b["holdings"] if h["return_pct"] is None)
        h = pending(old)
        h.update(entry_price=100,entry_conflict=dict(recorded=100, observed=[99]))
        for dt in (0,-1):
            candidate = deepcopy(old)
            candidate["generated_at"] = (site.instant(old["generated_at"])+timedelta(seconds=dt)).isoformat()
            seal.preserve(old,candidate,fallback=True)
            pending(candidate).pop("entry_conflict")
            with self.assertRaisesRegex(ValueError,"erase"):
                seal.preserve(old,candidate,fallback=True)

    def test_legacy_baseline_and_fallback_guard_preserve_later_evidence(self):
        early=self.old
        self.assertIs(self.recover(),early)
        late=self.run_first()
        with self.assertRaises(ValueError):
            restore.guard_against_loss(self.f.archive,self.f.seed,early)
        restore.guard_against_loss(self.f.archive,self.f.seed,late)
        newer=deepcopy(late)
        newer["generated_at"]=(self.f.now+timedelta(seconds=1)).isoformat()
        self.f.now+=timedelta(seconds=2)
        self.assertIs(self.recover(newer),newer)

    def test_zip_restore_preserves_private_receipt_and_fails_closed_on_corruption(self):
        probe=recovery.RestoreTests()
        probe.setUp()
        self.addCleanup(probe.doCleanups)
        report=self.run_first()
        with_seal={**probe.files,seal.FILE.as_posix():self.path.read_bytes()}
        result=probe.recover([probe.bundle(3,with_seal)])
        self.assertEqual(result["snapshots"],1)
        self.assertEqual(result["published"],1)
        self.assertIs(result["settlement_pending"],True)
        self.assertEqual((probe.destination/seal.FILE).read_bytes(),self.path.read_bytes())
        self.assertFalse((probe.data/seal.FILE).exists())
        bad=probe.bundle(4,{**with_seal,seal.FILE.as_posix():b"{"})
        probe.fail_closed([bad,probe.bundle(2)])
        late=probe.bundle(5,{**with_seal,"prices/bad.json":b"{"})
        probe.fail_closed([late,probe.bundle(1)])
        self.assertEqual(report["evaluations"],site.load(probe.destination/seal.FILE)["body"]["evaluations"])
        write_json(probe.public/"tracking.json",report)
        self.assertIs(probe.recover([probe.bundle(6,with_seal)])["settlement_pending"],False)
