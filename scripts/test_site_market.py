"""Offline regional listing, completed history, evidence and delivery contracts."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

import pandas as pd
import requests

from screener import free_us_fundamentals, risk
from screener.common import finalize_results
from screener.tests.test_strategy_pipeline import stock
from screener.tests.test_tracking import fixture
from screener.tracking import freeze_snapshot, read_archives, write_json
from scripts import hk_directory as hk, site_history as hist, site_market as site
from scripts import site_oversold, study_reports, verify_tracking_delivery as audit
from scripts.site_tracking import load
from scripts.test_hk_directory import NOW, MODIFIED, reply, workbook

ROOT = Path(site.__file__).resolve().parents[1]


def directory(market):
    anchors = sorted(site.ANCHORS[market])
    extra = [f"HK.{1000+i:05d}" if market == "HK" else "US.X"+str(i) for i in range(16)]
    df = pd.DataFrame({"code": anchors+extra, "market": market, "name": anchors+extra})
    df.attrs["directory"] = "nasdaq" if market == "US" else "hkex_en"
    if market == "HK":
        df.attrs["directory_time"] = "2027-01-04"
    return df


def quotes(codes):
    df = pd.DataFrame([stock(c, turnover=3e8, quote_time="2026/12/31 12:08:11" if c.startswith("HK.")
                             else "2026-12-31 13:53:30") for c in codes])
    df.attrs["snapshot_quality"] = dict(failed_batches=0, requested_count=len(codes),
                                         received_count=len(df))
    return df


def unavailable():
    raise requests.Timeout("offline")


def collect(markets=("HK", "US"), getter=quotes):
    return site.collect(hk=(lambda: directory("HK")) if "HK" in markets else unavailable,
                        us=(lambda: directory("US")) if "US" in markets else unavailable,
                        quotes=getter, clock=lambda: NOW)


class TemporaryTest(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        # A leaked provider call must never reach the network, including in Actions.
        network = patch("requests.sessions.Session.send", side_effect=AssertionError("network forbidden"))
        self.network = network.start()
        self.addCleanup(network.stop)

    def tearDown(self):
        self.network.assert_not_called()


class HKMaster(TemporaryTest):
    @classmethod
    def setUpClass(cls):
        cls.raw = workbook(zh=True)

    def setUp(self):
        super().setUp()
        self.cache = self.root/"archive/hk_master.json"
        self.live = hk.resilient_directory(self.cache, now=NOW,
                                           get=Mock(side_effect=[reply(403), reply(body=self.raw)]))

    def test_exact_copy_on_two_denials_and_new_session_expiry(self):
        before = self.cache.read_bytes()
        row = load(self.cache)["master"]
        self.assertEqual(row["workbook"], hashlib.sha256(self.raw).hexdigest())
        self.assertEqual((row["modified"], row["source"]), (MODIFIED, "hkex_zh"))
        denied = Mock(return_value=reply(403))
        copy = hk.resilient_directory(self.cache, get=denied, now=NOW+timedelta(hours=24))
        self.assertEqual(denied.call_count, 2)
        self.assertEqual(copy.attrs["directory_time"], "2027-01-04")
        self.assertEqual(copy.attrs["directory"], "hkex_zh_verified_copy")
        pd.testing.assert_frame_equal(copy, self.live)
        self.assertEqual(self.cache.read_bytes(), before)
        for moment in (NOW-timedelta(minutes=1), datetime(2027,1,5,2,tzinfo=timezone.utc)):
            with self.subTest(moment=moment), self.assertRaises(ValueError):
                hk.resilient_directory(self.cache, get=denied, now=moment)

    def test_checksum_and_independent_semantic_guards(self):
        original = load(self.cache)
        for key, bad, reseal in (("codes", original["master"]["codes"][:-1], False),
                                 ("source", "mirror", True), ("workbook", "unknown", True),
                                 ("modified", None, True), ("date", "2027-01-05", True),
                                 ("at", (NOW+timedelta(hours=1)).isoformat(), True)):
            changed = deepcopy(original)
            changed["master"][key] = bad
            if reseal:
                raw = json.dumps(changed["master"], sort_keys=True, separators=(",",":")).encode()
                changed["checksum"] = hashlib.sha256(raw).hexdigest()
            write_json(self.cache, changed)
            with self.subTest(key=key), self.assertRaises(ValueError):
                hk.cached_directory(self.cache, NOW)
        self.cache.write_text("{", encoding="utf-8")
        bad = lambda: hk.resilient_directory(self.cache, get=Mock(return_value=reply(403)), now=NOW)
        _, frame = site.collect(hk=bad, us=lambda: directory("US"), quotes=quotes, clock=lambda: NOW)
        self.assertEqual(frame.attrs["snapshot_quality"]["verified_markets"], ["US"])

    def test_live_source_has_priority_and_absent_copy_is_not_invented(self):
        live = hk.resilient_directory(self.cache, get=Mock(return_value=reply(body=workbook())), now=NOW)
        self.assertEqual(live.attrs["directory"], "hkex_en")
        self.assertEqual(load(self.cache)["master"]["source"], "hkex_en")
        absent = self.root/"absent.json"
        with self.assertRaises(RuntimeError):
            hk.resilient_directory(absent, get=Mock(return_value=reply(403)), now=NOW)
        self.assertFalse(absent.exists())


class RegionalQuotes(TestCase):
    def test_one_missing_market_never_enters_coverage_denominator(self):
        for active in (["US"], ["HK"], ["HK","US"]):
            with self.subTest(active=active):
                dirs, data = collect(active)
                q = data.attrs["snapshot_quality"]
                self.assertEqual(q["verified_markets"], active)
                self.assertEqual((q["requested_count"],q["received_count"],q["coverage_pct"]),
                                 (20*len(active), 20*len(active), 100))
                for m in site.MARKETS:
                    if m in active:
                        self.assertEqual(q[m.lower()+"_quotes"], 20)
                        self.assertEqual(q[m.lower()+"_listing_source"], dirs[m].attrs["directory"])
                    else:
                        self.assertTrue(dirs[m].empty)
                        self.assertEqual(q[m.lower()+"_missing"], "directory")
                self.assertEqual(set(data.code.str[:2]), set(active))
        with self.assertRaises(ValueError):
            collect([])

    def test_last_completed_session_intraday_and_future_times(self):
        codes = directory("US").code.tolist()
        frame = quotes(codes)
        frame.loc[10:12, "quote_time"] = ["2026-12-29 16:00:00", "bad", "2026-12-31 14:00:00"]
        frame.loc[13, "quote_time"] = "2026-12-31T18:54:00+00:00"
        valid = site.checked_quotes("US", codes, frame, NOW)
        self.assertEqual(len(valid), 17)  # exactly 85%
        self.assertFalse(set(codes[10:13]) & set(valid.code))
        frame.loc[14, "quote_time"] = None
        with self.assertRaises(ValueError):
            site.checked_quotes("US", codes, frame, NOW)
        frame["quote_time"] = "2026-12-30 16:00:00"
        preopen = datetime(2026,12,31,13,22,tzinfo=timezone.utc)
        self.assertEqual(len(site.checked_quotes("US", codes, frame, preopen)), 20)
        with self.assertRaises(ValueError):
            site.checked_quotes("US", codes, frame, NOW+timedelta(hours=3))
        frame["quote_time"] = "2026-12-31 08:00:00"
        with self.assertRaises(ValueError):
            site.checked_quotes("US", codes, frame, preopen)
        hk_codes = directory("HK").code.tolist()
        hk_frame = quotes(hk_codes)
        self.assertEqual(len(site.checked_quotes("HK", hk_codes, hk_frame, NOW+timedelta(days=1))),20)
        hk_frame["quote_time"] = "2026/12/30 16:08:11"
        with self.assertRaises(ValueError):
            site.checked_quotes("HK", hk_codes, hk_frame, NOW)

    def test_anchor_duplicate_wrong_region_and_failed_batch_guards(self):
        codes = directory("US").code.tolist()
        for failure in ("anchors", "duplicate", "foreign", "batch", "count", "wrong-market"):
            frame = quotes(codes)
            requested = codes.copy()
            if failure == "anchors":
                frame.loc[:2,"quote_time"] = None
            elif failure == "duplicate":
                frame.loc[7, "code"] = codes[-1]
            elif failure == "foreign":
                frame.loc[7, "code"] = "US.UNLISTED"
            elif failure == "batch":
                frame.attrs["snapshot_quality"]["failed_batches"] = 1
            elif failure == "count":
                frame.attrs["snapshot_quality"]["received_count"] = 19
            else:
                requested[-1] = "HK.00005"
            with self.subTest(failure=failure), self.assertRaises(ValueError):
                site.checked_quotes("US", requested, frame, NOW)

    def test_regional_batch_timeout_stops_before_next_batch_and_other_market_survives(self):
        codes = directory("US").code.tolist()
        getter = Mock(side_effect=quotes)
        with patch.object(site.engine, "TX_BATCH", 8):
            all_rows = site.regional_quotes(codes, getter=getter)
            self.assertEqual(all_rows.code.tolist(),codes)
            self.assertEqual(getter.call_count, 3)
            getter.reset_mock()
            with patch.object(site.time, "monotonic", side_effect=[0,0,4,4]), self.assertRaises(TimeoutError):
                site.regional_quotes(codes, seconds=3, getter=getter)
            self.assertEqual(getter.call_count,1)
            bad = quotes(codes[:8])
            bad.attrs["snapshot_quality"]["failed_batches"] = 1
            get = Mock(return_value=bad)
            with self.assertRaises(ValueError):
                site.regional_quotes(codes, getter=get)
            get.assert_called_once()
        def unavailable_hk(items):
            if items[0].startswith("HK."):
                raise TimeoutError()
            return quotes(items)
        _, data = collect(getter=unavailable_hk)
        q = data.attrs["snapshot_quality"]
        self.assertEqual((q["verified_markets"],q["hk_missing"]), (["US"],"quotes"))

class RegionalDelivery(TemporaryTest):
    def test_legacy_and_current_health_never_conflate_skip_missing_and_failed(self):
        def record(at, active=None):
            payload = {} if active is None else {"data_quality": {"verified_markets":active}}
            return dict(provenance="prospective", frozen_at=at, payload=payload)
        first = record("2026-12-29T20:58:13+00:00")
        second = record("2026-12-31T19:59:03+00:00",["US"])
        self.assertEqual(site.accepted(first), ["HK","US"])
        self.assertEqual(site.accepted(second), ["US"])
        for wrong in ("US", [], ["US","US"], ["US","HK"], ["CN"]):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                site.accepted(record("t",wrong))
        records = [first, second, dict(first,provenance="imported")]
        current = site.health(records,True)
        self.assertEqual(current["HK"],dict(status="missing",last_success=first["frozen_at"],included=False))
        self.assertEqual(current["US"],dict(status="current",last_success=second["frozen_at"],included=True))
        self.assertEqual(site.health(records,False)["US"]["status"],"retained")
        self.assertEqual(site.health(records,False,attempted=True)["US"]["status"],"failed")
        self.assertIsNone(site.health([second],True)["HK"]["last_success"])

    def test_only_verified_markets_eligible_for_new_research(self):
        current = self.root/"screener_results.json"
        self.assertEqual(study_reports.verified_markets(self.root,False), ())
        with self.assertRaises(ValueError):
            study_reports.verified_markets(self.root,True)
        write_json(current, {"data_quality": {}})
        with self.assertRaises(ValueError):
            study_reports.verified_markets(self.root,True)
        payload = fixture()
        payload["strategies"][0]["meta"]["market_params"] = {"HK": {}, "US": {}}
        for active in (["US"],["HK"],["HK","US"]):
            payload["data_quality"] = {"verified_markets":active}
            write_json(current,payload)
            self.assertEqual(study_reports.verified_markets(self.root,True),active)
            source = {"payload":payload, "strategy_version":"v1"}
            with patch.object(study_reports.branches, "alternatives", return_value=[]):
                parents = list(study_reports._parents(source,{"evaluations":[]},{"horizon":5}))
            self.assertEqual([p["market"] for p in parents],active)
            self.assertEqual(study_reports.verified_markets(self.root,False),())

    def test_public_and_frozen_market_coverage_must_agree(self):
        payload = fixture()
        payload["data_quality"] = {"verified_markets":["US"]}
        record = freeze_snapshot(payload, self.root, frozen_at=NOW)
        public = dict(deepcopy(payload),archive_id=record["id"])
        finalize_results(public["strategies"])
        audit.verify_candidates(record,public)
        for change in ({}, {"verified_markets":["HK","US"]}, {"verified_markets":["HK"]}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                audit.verify_candidates(record,dict(public,data_quality=change))
        for invalid in (["HK"], ["US","HK"], []):
            altered = deepcopy(record)
            altered["payload"]["data_quality"]["verified_markets"] = invalid
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                audit.verify_candidates(altered,dict(public,data_quality={"verified_markets":invalid}))
        legacy = deepcopy(record)
        del legacy["payload"]["data_quality"]
        audit.verify_candidates(legacy,dict(public,data_quality={}))

    def test_original_screening_engine_can_freeze_either_market_alone(self):
        # Keep real strategy execution, formatting, end-to-end archive and input handoff.
        # Price enrichment, history reads, promotions and optional ranking are isolated.
        original = (site.engine.fetch_hk_universe, site.engine.fetch_us_universe,
                    site.engine.fetch_tx_snapshots, site.engine.clean)
        def us_values(snap, codes):
            return free_us_fundamentals_enrich(snap, codes, now=NOW, fetch=Mock(return_value=[]))
        free_us_fundamentals_enrich = free_us_fundamentals.enrich
        for m in site.MARKETS:
            archive, private = self.root/m/"archive", self.root/m/"site-inputs.json"
            output, summary = self.root/(m+".out"), self.root/(m+".summary")
            env = dict(GITHUB_OUTPUT=str(output),GITHUB_STEP_SUMMARY=str(summary))
            with self.subTest(m=m), patch.dict(os.environ,env), \
                    patch("screener.free_hk_fundamentals.fetch_rows", return_value=[]), \
                    patch.object(free_us_fundamentals, "enrich", side_effect=us_values), \
                    patch.object(risk, "load_histories", return_value=({},{})), \
                    patch("screener.factor_rank.rerank",return_value={"applied":False}), \
                    patch("screener.research_lab.apply_promotions"), \
                    patch("screener.tracking.update_tracking", side_effect=AssertionError("separate settlement")), \
                    patch.object(hist.history,"main", side_effect=AssertionError("separate history")):
                record = site.run(archive,inputs=private,collect_fn=lambda:collect([m]))
                self.assertEqual(read_archives(archive),[record])
                self.assertEqual(site.accepted(record),[m])
                self.assertTrue(record["complete_candidates"])
                self.assertEqual(output.read_text(encoding="utf-8").strip(), "markets="+m)
                self.assertEqual((site.engine.fetch_hk_universe,site.engine.fetch_us_universe,
                                  site.engine.fetch_tx_snapshots,site.engine.clean),original)
                actual = [h["code"] for s in record["payload"]["strategies"] for h in s["hits"]]
                self.assertTrue(actual)
                self.assertLessEqual(set(actual),set(directory(m).code))
                batch = load(private)
                self.assertEqual((batch["source"],batch["markets"]),(record["id"],[m]))
                self.assertEqual({row["market"] for row in batch["rows"]},{m})
                self.assertEqual({row["code"] for row in batch["rows"]},set(directory(m).code))
                self.assertFalse((archive/"site-inputs.json").exists())
                with patch.object(hist,"fetch_pool",return_value={}) as fetch, \
                        patch.object(hist,"publish_pool") as publish:
                    hist.run(private,archive,self.root/m/"public")
                    fetch.assert_called_once()
                    self.assertEqual(fetch.call_args.args[0],m)
                    self.assertEqual(publish.call_args.args[1].name, m.lower()+".json")

    def test_invalid_freeze_does_not_pollute_the_archive(self):
        live = self.root/"archive"
        seed = freeze_snapshot(fixture(),live,frozen_at=NOW)
        inputs = self.root/"inputs.json"
        with patch.object(site.engine,"main",side_effect=RuntimeError("bad scan")), \
                self.assertRaises(RuntimeError):
            site.run(live,inputs=inputs,collect_fn=lambda:collect(["US"]))
        self.assertFalse(inputs.exists())
        self.assertEqual(read_archives(live),[seed])
        self.assertEqual(list(self.root.glob(".screen-*")),[])

    def test_hk_only_scan_cannot_start_new_us_oversold_period(self):
        data, prior = self.root/"data", self.root/"previous"
        through = site_oversold.study.closed_at(NOW)
        write_json(data/"tracking.json",dict(archives=[{"id":"new"}], generated_at=NOW.isoformat(),
                                             settled_through={"US":through}))
        write_json(prior/"tracking.json",dict(archives=[{"id":"old"}]))
        for market in ("HK","US"):
            source = dict(id="new",provenance="prospective",
                          payload={"data_quality":{"verified_markets":[market]}})
            state = dict(attempts=[], signals=[], prices=[])
            report = dict(signals=[], attempts=[{"status":"settle"}],accounts={})
            with self.subTest(market=market), patch.dict(os.environ,{"GITHUB_STEP_SUMMARY":""}), \
                    patch.object(site_oversold,"read_archives",return_value=[source]), \
                    patch.object(site_oversold.study,"load_state",return_value=state), \
                    patch.object(site_oversold.study,"update",return_value=report) as update, \
                    patch.object(site_oversold,"verify"):
                site_oversold.run("scan",self.root/"archive",prior,data,factory=lambda _:None,clock=lambda:NOW)
                self.assertEqual(update.call_args.args[3],"scan" if market=="US" else "failed")

def pool(count, *, requested=10, latest=20261230, timely=None):
    timely = count if timely is None else timely
    stocks = [dict(code=f"US.T{i}", name=str(i),
                   bars=[[latest if i < timely else 20261228,10,12,9,11,5]]) for i in range(count)]
    return dict(stocks=stocks, market="US", pool_size_requested=requested, stock_count=count)


class RegionalHistory(TemporaryTest):
    def test_pool_requires_last_traded_session_and_preserves_provider_fallback(self):
        good = [[20261230,10,12,9,11,20]]
        stale = [[20261229,10,12,9,11,20]]
        flat = [[20261230,10,12,9,11,0]]
        names = [(name,name) for name in ("US.A","US.B","US.C")]
        with patch.object(hist.history,"SLEEP",0), patch.object(hist.history,"MIN_BARS",1), \
             patch.object(hist,"fetch_single",side_effect=[stale,flat,good]) as get:
            output = hist.fetch_pool("US",names,clock=lambda:NOW,workers=1)
        self.assertEqual(get.call_args.kwargs["latest"],20261230)
        self.assertEqual([s["code"] for s in output["stocks"]],["US.C"])

    def test_timeout_budget_and_incomplete_daily_bars(self):
        names = [("US.A","A"),("US.B","B"),("US.C","C")]
        idle = Mock()
        answer = hist.fetch_pool("US",names,seconds=0,getter=idle,clock=lambda:NOW)
        idle.assert_not_called()
        self.assertEqual((answer["stock_count"],len(answer["failures"])),(0,3))
        bars = [[d,10,12,9,11,5] for d in (20261229,20261230,20261231)]
        def get(code,*,deadline):
            if code=="US.B":
                raise requests.Timeout("mock timeout")
            return bars if code=="US.A" else bars[1:]
        with patch.object(hist.history,"SLEEP",0), patch.object(hist.history,"MIN_BARS",2):
            result = hist.fetch_pool("US",names,getter=get,clock=lambda:NOW,workers=1)
        self.assertEqual([s["code"] for s in result["stocks"]],["US.A"])
        self.assertEqual(result["stocks"][0]["bars"],bars[:2])  # not closed in New York yet
        self.assertEqual([s["code"] for s in result["failures"]],["US.B","US.C"])

    def test_pool_never_ratchets_below_independent_floors_or_regresses(self):
        path = self.root/"history/us.json"
        write_json(path,pool(10))
        self.assertFalse(hist.publish_pool(pool(10),path,expected=20261231))
        for incomplete in (pool(0),pool(7),pool(10,timely=7),pool(10,latest=20261229)):
            original = path.read_bytes()
            self.assertFalse(hist.publish_pool(incomplete,path))
            self.assertEqual(path.read_bytes(),original)
        self.assertTrue(hist.publish_pool(pool(8),path))
        self.assertTrue(hist.publish_pool(pool(7),path))
        self.assertFalse(hist.publish_pool(pool(6),path))  # 86% of prior but only 60% of request
        self.assertEqual(load(path)["stock_count"],7)
        self.assertTrue(hist.publish_pool(pool(10,timely=8),path))  # exactly 80% timely
        self.assertFalse(hist.publish_pool(pool(6),self.root/"empty.json"))
        self.assertTrue(hist.publish_pool(pool(231,requested=300),self.root/"new.json"))

    def test_invalid_new_pool_never_truncates_old_file(self):
        target = self.root/"history/us.json"
        write_json(target,pool(10))
        original = target.read_bytes()
        malformed = pool(10)
        malformed["stocks"][0]["bars"][0][1] = float("nan")
        with self.assertRaises(ValueError):
            hist.publish_pool(malformed,target)
        self.assertEqual(target.read_bytes(),original)

    def test_history_requires_latest_source_and_same_region_before_fetch(self):
        path, archive = self.root/"site-inputs.json", self.root/"archive"
        data = fixture()
        data.update(data_quality={"verified_markets":["US"]})
        record = freeze_snapshot(data,archive,frozen_at=NOW)
        batch = dict(source=record["id"],markets=["US"],rows=[dict(code="US.A",market="US",turnover=1)])
        for changed in (dict(source="old"),dict(markets=["HK","US"]),dict(rows=batch["rows"]*2),
                        dict(rows=[dict(code="HK.00005",market="US",turnover=1)])):
            write_json(path,dict(batch,**changed))
            with self.subTest(changed=changed), patch.object(hist,"fetch_pool") as fetch, \
                    self.assertRaises(ValueError):
                hist.run(path,archive,self.root/"data")
            fetch.assert_not_called()


class NasdaqReference(TestCase):
    def test_stale_and_future_common_dates_do_not_pass_as_current(self):
        from scripts import site_scan as scan
        names=["AAPL","MSFT","IBM","BRK.B"]+[f"T{n}"for n in range(4500)]
        rows=[dict(symbol=s,lastsale="$1",marketCap="10") for s in names]
        frame = pd.DataFrame({"code":["US."+s for s in names]})
        def table(stamp):
            return scan.from_table(dict(table=dict(rows=rows,asOf=stamp),totalrecords=len(rows)),now=NOW)
        for wrong in ("2000-01-01","2027-01-01","Last price as of Dec 01, 2026","2000-01-01T12:00:00Z"):
            with self.subTest(value=wrong):
                with self.assertRaises(ValueError):
                    scan.checked(frame.assign(asOf=wrong),scan.SOURCES[0],now=NOW)
                with self.assertRaises(ValueError):
                    table(wrong)
        current=table("Last price as of Dec 30, 2026")
        self.assertEqual(current.attrs["reference_date"],"2026-12-30")
        self.assertNotIn("directory_time",current.attrs)
        self.assertIsNone(table(None).attrs["reference_date"])
        self.assertIsNone(table("unknown").attrs["reference_date"])


class WorkflowBoundary(TestCase):
    def test_private_inputs_are_not_artifacts_and_research_cannot_block_delivery(self):
        workflow = (ROOT/".github/workflows/daily.yml").read_text(encoding="utf-8")
        steps = re.split(r"(?m)^      - ",workflow)
        def step(command):
            found = [s for s in steps if command in s]
            self.assertEqual(len(found),1,command)
            return found[0]
        scan = step("python -m scripts.site_scan --regional data/site-inputs.json")
        history = step("python -m scripts.site_history data/site-inputs.json")
        settle = step("python -m scripts.site_tracking")
        backup = step("actions/upload-artifact")
        publish = step("python -m scripts.site_publish")
        self.assertIn("!inputs.settlement_only",scan)
        self.assertIn("steps.scan.outcome == 'success'",history)
        self.assertIn("--failed-scan",settle)
        for optional in (scan,history,step("python -m scripts.site_studies")):
            self.assertIn("continue-on-error: true",optional)
            self.assertRegex(optional,r"timeout-minutes:\s*\d+")
        for required in (settle,backup,step("python scripts/verify_tracking_delivery.py"),
                         step("python scripts/verify_public_build.py"),publish):
            self.assertNotIn("continue-on-error: true",required)
        self.assertIn("path: data/screening_archive/",backup)
        self.assertNotIn("peaceiris/actions-gh-pages",workflow)
        self.assertNotIn("--force",publish)
        self.assertNotIn("site-inputs.json",backup+publish)
        readback = step("python -m scripts.site_restore --verify-upload")
        self.assertNotIn("continue-on-error: true",readback)
        self.assertIn("steps.screening_archive.outputs.artifact-digest",readback)
        self.assertIn("steps.screening_archive.outputs.artifact-id",readback)
        order = [step("id: restore"),scan,history,settle,
                 step("python scripts/verify_tracking_delivery.py"),
                 step("validate(ARCHIVE_DIR, site.DATA)"),backup,readback,
                 step("gh api --method DELETE"),step("scripts.compact_public_data --check"),
                 step("python scripts/verify_public_build.py"),publish]
        self.assertEqual([steps.index(s) for s in order],sorted(steps.index(s) for s in order))
        self.assertNotRegex(workflow,r"DEEPSEEK|screener[.](factor_research|research_lab|deepseek_research)")

class MissingStudyMarkets(TemporaryTest):
    def test_partial_scan_preserves_absent_trials_without_empty_freezes(self):
        from screener.market_policy import market_parameters
        from screener.strategies import momentum_breakout
        from screener.tracking import strategy_version

        archive, prior, out = self.root/"archive", self.root/"prior", self.root/"out"
        created = NOW - timedelta(days=2)
        lab = study_reports.branches
        state, rules = lab.load_state(archive), lab.policy()
        version = strategy_version()
        params = market_parameters(momentum_breakout.META)[1]
        for m in ("HK","US"):
            root = dict(id="root_"+m,root_id="momentum_breakout",generation=0,market=m,
                        source_version=version,base_params=params[m],params=params[m])
            lab.spawn(state,root,created,rules)
        lab.save_state(archive,state)
        initial = {r["id"]:r["market"] for r in state["trials"]}
        self.assertEqual(set(initial.values()),{"US","HK"})
        write_json(prior/"lab.json",dict(policy=rules,policy_hash=state["policy_hash"],
                                        events=state["events"],observations=[],trials=state["trials"],
                                        generated_at=created.isoformat(),review_workflow="review-lab.yml"))
        write_json(prior/"tracking.json",dict(archives=[],evaluations=[],generated_at=created.isoformat()))
        payload = fixture()
        payload["generated_at"] = (NOW-timedelta(minutes=5)).isoformat()
        payload["data_quality"] = {"verified_markets":["US"]}
        strategy = payload["strategies"][0]
        strategy["meta"] = dict(momentum_breakout.META, hit_count=2, market_params=params)
        for hit in strategy["hits"]:
            hit.update(off_52w_high_pct=-1,turnover=100e6,circular_market_val=3e10)
        source = freeze_snapshot(payload,archive,frozen_at=NOW-timedelta(minutes=4))
        write_json(out/"screener_results.json",dict(payload,archive_id=source["id"]))
        row = {k:source[k] for k in ("id","provenance","strategy_version","frozen_at","complete_candidates")}
        write_json(out/"tracking.json",dict(archives=[row],evaluations=[],generated_at=NOW.isoformat()))
        report = study_reports.lab(archive,out/"history",prior,out,NOW,new_scan=True)
        self.assertEqual({t["id"]:t["market"] for t in report["trials"]},initial)
        self.assertEqual({t["status"] for t in report["trials"]},{"testing"})
        frozen, = read_archives(archive/"lab")
        self.assertEqual({initial[t["trial_id"]] for t in frozen["payload"]["lab"]["trials"]},{"US"})
        self.assertEqual({initial[t["trial_id"]] for t in report["observations"]},{"US"})

class BackupBoundary(TemporaryTest):
    def test_published_legacy_prefix_private_regional_suffix_and_republication(self):
        from scripts import site_restore as restore
        from screener.tracking import instant

        archive, public = self.root/"archive",self.root/"public"
        before = freeze_snapshot(fixture(),archive,frozen_at=instant("2026-10-01T12:10:00Z"))
        payload = fixture()
        payload["generated_at"] = "2026-10-02T12:00:00Z"
        payload["data_quality"] = {"verified_markets":["US"],"hk_missing":"directory"}
        after = freeze_snapshot(payload,archive,frozen_at=instant("2026-10-02T12:10:00Z"))

        def publish(records):
            items = [dict(id=r["id"],generated_at=r["payload"]["generated_at"],candidate_count=2,
                          complete_candidates=True,provenance=r["provenance"],frozen_at=r["frozen_at"],
                          strategy_version=r["strategy_version"]) for r in records]
            write_json(public/"tracking.json",{"archives":items})
            latest = records[-1]
            now = dict(deepcopy(latest["payload"]),archive_id=latest["id"])
            finalize_results(now["strategies"])
            write_json(public/"screener_results.json",now)
            return now

        # Orthogonal ledger continuity has dedicated tests in test_site_restore.
        with patch.object(restore,"check_studies"), patch.object(restore,"check_evolution"), \
                patch.object(restore.oversold_forward,"load_state"):
            publish([before])
            self.assertEqual(restore.validate(archive,public),(2,1))
            now = publish([before,after])
            self.assertEqual(restore.validate(archive,public),(2,2))
            now["data_quality"]["verified_markets"] = ["HK","US"]
            write_json(public/"screener_results.json",now)
            with self.assertRaises(ValueError):
                restore.validate(archive,public)
            self.assertEqual(read_archives(archive),[before,after])

    def test_us_file_creation_time_is_required_and_bounded(self):
        from scripts.site_scan import from_directory

        codes = ["AAPL","IBM","MSFT","BRK.B",*(f"S{i}" for i in range(4500))]
        lines = ["Symbol|Security Name|ETF|Test Issue|NextShares",
                 *(f"{symbol}|Stock|N|N|N" for symbol in codes),
                 "FAKE|test|N|Y|N","FUND|etf|Y|N|N","PREF$|preferred|N|N|N"]
        def parse(footer):
            text = "\n".join(lines + ["File Creation Time: "+footer+"|||"])
            return from_directory(text.encode(),NOW)
        fresh = parse("1231202613:45")
        self.assertEqual(fresh.code.tolist(),["US."+c for c in codes])
        self.assertEqual(fresh.attrs["directory_time"],"2026-12-31T13:45:00-05:00")
        for invalid in ("", "1220202613:45", "0104202713:45"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                parse(invalid)
