"""Offline factor/evolution replay against original and disputed quotes."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from screener.factor_research import sealed
from screener.research_lab import digest
from screener.tracking import write_json
from scripts import site_evolution as ev, site_studies, study_reports
from scripts import test_evolution as fixtures, test_study_reports as fixed
from scripts.study_pair_guard import ResearchQuotes, research_quotes
from scripts.test_site_studies import CODE, MON, TUE, WED, NOW, bar, period


class Origins(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("Unexpected network")))
        self.root = Path(self.enterContext(TemporaryDirectory()))

    def test_legacy_and_spliced_sources_cannot_prove_a_label(self):
        evidence = ResearchQuotes(NOW)
        a, b = bar(MON), bar(TUE)
        evidence.add(dict(code=CODE, bars=[a,b]))
        self.assertFalse(evidence.pair(CODE,MON,TUE))
        evidence.add(dict(code=CODE, bars=[a], single_source=True))
        evidence.add(dict(code=CODE, bars=[b], single_source=True))
        self.assertFalse(evidence.pair(CODE,MON,TUE))
        self.assertEqual(evidence.fill(CODE, MON, TUE, None, 15)["status"], "missing_exit")
        evidence.add(dict(code=CODE, bars=[a,b], single_source=True))
        self.assertEqual(evidence.pair(CODE,MON,TUE), [a,b])
        prior = dict(status="pending", entry_price=99, return_pct=None)
        self.assertEqual(evidence.fill(CODE,MON,TUE,prior,15), dict(prior,status="missing_exit"))
        old = dict(status="no_trade",return_pct=0.)
        self.assertEqual(evidence.fill(CODE,MON,TUE,old,15), old)

    def test_retry_cannot_forget_a_volume_dispute_or_promote_a_merged_chart(self):
        for day in (MON, TUE):
            with self.subTest(day=day), TemporaryDirectory(dir=self.root) as temp:
                base = Path(temp)
                cache = base / "research/prices"
                path = cache / (CODE + ".json")
                history = base / "history"
                previous = base / "prev"
                members = [dict(code=CODE)]
                pool = dict(market="US",members=members)
                chart = [bar(MON),bar(TUE),bar(WED)]
                chart[int(day==TUE)][5] = 0
                write_json(path,dict(code=CODE,bars=chart))
                write_json(previous/"research.json",dict(observations=[period(MON,TUE)],universes=[pool]))
                fetch = Mock(return_value=[bar(MON),bar(TUE),bar(WED)])
                for _ in range(2):
                    repaired = site_studies.fix_quotes(base,history,previous,"research",NOW,fetch=fetch)
                    study_reports.factor_prices(dict(universes={"US":pool}),base,history,NOW,repaired)
                    quotes = research_quotes(history,cache,NOW,{CODE})
                    self.assertFalse(quotes.pair(CODE,MON,TUE))
                    self.assertEqual(quotes.volumes[CODE][day],3)
                self.assertEqual(fetch.call_count,2)

    def test_permanent_older_gap_cannot_reject_newer_independent_session_pairs(self):
        p = fixtures.Synthetic("US")
        code = p.codes[0]
        now = p.t(250)
        history, previous, archive = (self.root/n for n in ("history","previous","archive"))
        pool = dict(market="US",members=[dict(code=code)])
        write_json(previous/"research.json",dict(universes=[pool],observations=[]))
        trials = [dict(entry=p.day[i],exit=p.day[i+5],id=str(i),input=f"US_{p.day[i-1]}") for i in (101,237)]
        book = dict(decisions=trials,results={},missing={t["id"]:[code] for t in trials})
        write_json(previous/"evolution.json",dict(markets={"US":book}))
        later = [row for row in p.prices[code][:251] if row[0]!=p.day[106]]
        halted = deepcopy(p.prices[code][:251])
        halted[106][5] = 0
        for unrestricted,later in ((True,later),(False,later),(True,halted),(False,halted)):
            def fetch(code,required,deadline,now):
                return later if unrestricted or not required else []
            fixed = site_studies.fix_quotes(archive,history,previous,"research",now,fetch=fetch)
            self.assertEqual(fixed,{code})
            q=research_quotes(history,archive/"research/prices",now,{code})
            self.assertTrue(q.panel(code))
            self.assertFalse(q.pair(code,p.day[101],p.day[106]))
            self.assertTrue(q.pair(code,p.day[237],p.day[242]))

    def test_factor_no_unverified_seal_then_retry_trusted_pair(self):
        fixture = fixed.StudyReports()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        fixture.seed_factor()
        fixture.run_factor(fixture.t1)
        unsigned = [dict(code=s["code"], bars=s["bars"]) for s in fixture.bars]
        fixture.write_prices(unsigned)
        run = lambda: fixture.run_factor(fixture.t2,fixture.out,new_scan=False)
        r = run()
        self.assertTrue(all(row["due"] and not row["pool"]["complete"] for row in r["observations"]))
        self.assertEqual(r["quality"][0]["valid"],0)
        self.assertFalse((fixture.arc/"research/settled").exists())
        replies = {s["code"]:s["bars"] for s in fixture.bars}
        fetch = Mock(side_effect=lambda code, **kw: replies[code])
        site_studies.fix_quotes(fixture.arc,fixture.history,fixture.out,"research",fixture.t2,fetch=fetch)
        self.assertEqual(fetch.call_count,len(replies))
        result = run()
        self.assertTrue(all(row["pool"]["complete"] and row["rank_ic"] is not None
                            for row in result["observations"]))
        self.assertEqual(len(list((fixture.arc/"research/settled").glob("*.json"))),3)
        self.assertEqual(result["observations"],run()["observations"])
        self.assertEqual(result["quality"][0]["valid"],20)

    def test_factor_unfinished_fills_and_benchmark_survive_sibling_retry(self):
        fixture = fixed.StudyReports()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        fixture.seed_factor()
        first = fixture.run_factor(fixture.t1)
        start = first["observations"][0]["entry_date"]
        end = first["observations"][0]["exit_date"]
        rows = deepcopy(fixture.bars)
        next(b for b in rows[1]["bars"] if b[0]==start)[5] = 0
        rows[2]["bars"] = [b for b in rows[2]["bars"] if b[0]!=end]
        fixture.write_prices(rows)
        run = lambda: fixture.run_factor(fixture.t2,fixture.out,new_scan=False)
        before = run()["observations"]
        self.assertFalse(before[0]["pool"]["complete"])
        self.assertEqual(before[0]["pool"]["holdings"][1]["status"],"no_trade")
        rows = deepcopy(fixture.bars)
        next(b for b in rows[0]["bars"] if b[0]==end)[1] += .1
        fixture.write_prices(rows)
        after = run()["observations"]
        for a,b in zip(before,after):
            self.assertEqual(a["benchmark_pct"],b["benchmark_pct"])
            self.assertEqual(a["pool"]["holdings"][:2],b["pool"]["holdings"][:2])
            self.assertTrue(b["pool"]["complete"])

    def test_evolution_pending_is_bound_to_frame_and_replays_old_fills(self):
        synthetic = fixtures.Synthetic("US")
        suite = fixtures.EvolutionTests()
        suite.pools = {"US":synthetic}
        p,book,d = suite.first()
        state = ev.initial()
        state["books"]["US"] = book
        partial = state.setdefault("pending",{}).setdefault("US",{})
        entry, end = d["entry"], d["exit"]
        first, second, missing = p.codes[:3]
        def current(omit=False, changed=False):
            quotes = ResearchQuotes(p.t(108))
            for code in p.codes:
                days = [v for v in p.prices[code] if v[0] in (entry,end)]
                a,b = deepcopy(days)
                if code==second and not changed:
                    a[5]=0
                if code==first and changed:
                    b[1:5]=[v*1.03 for v in b[1:5]]
                quotes.add(dict(code=code,bars=[a] if omit and code==missing else [a,b],single_source=True))
            return quotes
        ev.settle(book,p,{},p.index,entry,quotes=current(),partial=partial)
        self.assertFalse(book["results"])
        self.assertEqual(partial[d["id"]]["fills"][second]["status"],"no_trade")
        gap = ev.settle(book,p,{},p.index,end,quotes=current(True,True),partial=partial)
        self.assertEqual(gap[d["id"]],[missing])
        old = deepcopy(state)
        recorded = old["pending"]["US"][d["id"]]
        self.assertEqual(recorded["fills"][second]["status"],"no_trade")
        self.assertEqual(recorded["fills"][missing]["status"],"missing_exit")
        sealed(self.root/"research/inputs"/(d["input"]+".json"),p.frame(d["input"]))
        def save(s):
            write_json(self.root/ev.STATE,dict(state=s,hash=digest(s)))
        save(state)
        self.assertEqual(ev.from_archive(self.root),state)
        corrupt = deepcopy(old)
        corrupt["pending"]["US"][d["id"]]["fills"][first]["return_pct"] += 1
        save(corrupt)
        with self.assertRaises(ValueError):
            ev.from_archive(self.root)
        with self.assertRaises(ValueError):
            ev.ensure_prefix(old,corrupt)
        ev.settle(book,p,{}, {},end,quotes=current(),partial=partial)
        self.assertFalse(partial)
        result = book["results"][d["id"]]
        self.assertEqual(result["index_prices"],recorded["index_prices"])
        self.assertEqual(result["fills"][first],recorded["fills"][first])
        self.assertEqual(result["fills"][second],recorded["fills"][second])
        ev.ensure_prefix(old,state)
        save(state)
        self.assertEqual(ev.from_archive(self.root),state)

    def test_fallback_needs_the_original_purchase_and_persists_a_disputed_sale(self):
        from scripts import study_quotes
        base = self.root
        cache = base / "research/prices"
        history = base / "history"
        previous = base / "previous"
        pool = dict(market="US",members=[dict(code=CODE)])
        row = period(MON,TUE)
        h, = row["branch"]["holdings"]
        h["entry_price"] = 100
        write_json(previous/"research.json",dict(observations=[row],universes=[pool]))
        first = [bar(MON),bar(TUE)]
        first[0][1] = 101
        good = [bar(MON),bar(TUE)]
        with patch.object(study_quotes,"_study_fetch",return_value=first), \
                patch.object(study_quotes,"_primary",return_value=good) as backup:
            site_studies.fix_quotes(base,history,previous,"research",NOW)
        backup.assert_called_once()
        quotes = research_quotes(history,cache,NOW,{CODE})
        self.assertEqual(quotes.pair(CODE,MON,TUE,h),good)
        write_json(history/"us.json",dict(stocks=[dict(code=CODE,bars=[bar(MON),bar(TUE,0)])]))
        with patch.object(study_quotes,"_study_fetch",return_value=first), \
                patch.object(study_quotes,"_primary",return_value=good):
            site_studies.fix_quotes(base,history,previous,"research",NOW)
        write_json(history/"us.json",dict(stocks=[]))
        quotes = research_quotes(history,cache,NOW,{CODE})
        self.assertFalse(quotes.pair(CODE,MON,TUE,h))

    def test_adaptive_missing_symbols_retry_without_requerying_the_entire_panel(self):
        from scripts import study_quotes
        history = self.root / "history"
        previous = self.root / "previous"
        next_code = "US.OTHER"
        members = [dict(code=c) for c in (CODE,next_code)]
        pool = dict(market="US",members=members)
        pair = dict(id="due", input="US_20261224", entry=MON, exit=TUE)
        book = dict(decisions=[pair],results={},missing={"due":[CODE]})
        write_json(previous/"research.json",dict(observations=[],universes=[pool]))
        write_json(previous/"evolution.json",dict(markets={"US":book}))
        bars = [bar(MON),bar(TUE),bar(WED)]
        write_json(history/"us.json",dict(stocks=[dict(**m,bars=bars,single_source=True) for m in members]))
        with patch.object(study_quotes,"_primary",return_value=bars) as retry, \
                patch.object(study_quotes,"_study_fetch") as ordinary:
            site_studies.fix_quotes(self.root,history,previous,"research",NOW)
        retry.assert_called_once()
        self.assertEqual(retry.call_args.args[:2], (CODE,{MON:False,TUE:True}))
        ordinary.assert_not_called()
