"""Synthetic chart tested against the independent, dated BKH/HZN anchors."""
from copy import deepcopy
from datetime import datetime, timezone
import unittest

from screener.risk import exchange_calendar
from scripts import site_events as events, site_hzn as hzn

NOW = datetime(2026, 12, 31, 18, tzinfo=timezone.utc)


def tape():
    cal = exchange_calendar("US")
    sessions = cal.sessions_in_range("2026-10-28", "2026-12-08")
    stamps = [int(cal.session_open(s).timestamp()) for s in sessions]
    q = {k: [] for k in ("open", "high", "low", "close", "volume")}
    adj = []
    for s in sessions:
        day = int(s.strftime("%Y%m%d"))
        o, c = hzn.ANCHORS.get(day, (83., 84.))
        for k, x in zip(q, (o, max(o, c) + 1, min(o, c) - 1, c, 1000)):
            q[k].append(x)
        adj.append(c * (1 - .703 / 85.42 if day < 20261117 else 1))
    meta = dict(symbol="HZN", longName="Bright Horizon Energy Corporation", currency="USD",
                instrumentType="EQUITY", exchangeName="NYQ", dataGranularity="1d",
                exchangeTimezoneName="America/New_York")
    dividends = {"1794925800": dict(date=1794925800, amount=.703)}
    return dict(meta=meta, timestamp=stamps, events=dict(dividends=dividends),
                indicators=dict(quote=[q], adjclose=[dict(adjclose=adj)]))


def record(sid):
    side, a, b = hzn.CASES[sid]
    h = dict(code="US.BKH", status="missing_exit", return_pct=None, entry_price=hzn.ANCHORS[a][0])
    basket = dict(holdings=[h, dict(code="US.NWE", status="missing_exit", return_pct=None)],
                  complete=False, count=2, known_count=0, return_pct=None)
    return dict(snapshot_id=sid, strategy_id="momentum_breakout", market="US", horizon=20,
                strategy_version=hzn.VERSION, prospective=True, baskets={side: basket},
                entry_date=a, exit_date=b, scheduled_entry_date=a, scheduled_exit_date=b)


class OptionalContinuity(unittest.TestCase):
    def test_fixed_openings_are_protected_and_never_backdated(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from datetime import timedelta
        rows = [record(sid) for sid in hzn.CASES]
        old = {"evaluations":rows}
        after = NOW + timedelta(hours=3)
        self.assertIsNone(hzn.for_unresolved({"evaluations":[]}, after))
        self.assertIsNone(hzn.for_unresolved(old, NOW))
        actual = hzn.for_unresolved(old, after)
        check = hzn.verified_pair(tape(), after)
        for row in rows:
            side, = row["baskets"]
            prior = row["baskets"][side]["holdings"][0]
            self.assertEqual(actual(row,side,prior)["return_pct"],check(row,side,prior)["return_pct"])
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"invalid.json"
            source = Path(hzn.__file__).with_name("bkh_hzn_evidence.json").read_text("utf-8")
            path.write_text(source.replace("81.077","81.500"),encoding="utf-8")
            self.assertIsNone(hzn.for_unresolved(old,after,path=path))

    def test_match_exact_five_open_legs_and_never_emit_a_complete_group(self):
        resolver = hzn.verified_pair(tape(), NOW)
        self.assertTrue(callable(resolver))
        rows = [record(sid) for sid in hzn.CASES]
        baseline = deepcopy(rows)
        old = dict(evaluations=deepcopy(rows))
        rules = {(sid, "momentum_breakout", "US.BKH"): 20261116 for sid in hzn.CASES}
        self.assertEqual(events.protect(rows, old, rules), baseline)
        expected = {20261028: (81.077, 80.21, -1.365701), 20261102: (81.444, 81., -.843078),
                    20261109: (84.786, 78.8, -7.33853)}
        active = events.protect(rows, old, rules, hzn=resolver)
        self.assertEqual(old["evaluations"], baseline)
        self.assertEqual(len(active), 5)
        for row in active:
            b, = row["baskets"].values()
            self.assertEqual(b["known_count"], 1)
            self.assertFalse(b["complete"])
            self.assertIsNone(b["return_pct"])
            h = b["holdings"][0]
            self.assertEqual(h["code"], "US.BKH")
            self.assertEqual(h["price_evidence"]["symbol"], "US.HZN")
            self.assertEqual((h["entry_price"], h["exit_price"], h["return_pct"]), expected[row["entry_date"]])
        # A later outage cannot reopen any accepted leg.
        self.assertEqual(events.protect(deepcopy(baseline), dict(evaluations=active), rules), active)

    def test_wrong_identity_price_side_or_horizon_cannot_get_a_hzn_price(self):
        resolve = hzn.verified_pair(tape(), NOW)
        r = record(next(iter(hzn.CASES)))
        side, = r["baskets"]
        h = r["baskets"][side]["holdings"][0]
        for changed in (dict(h, code="US.NWE"), dict(h, entry_price=82), dict(h, status="matured")):
            self.assertIsNone(resolve(r, side, changed))
        for changed in (dict(r, strategy_version="new"), dict(r, prospective=False),
                        dict(r, snapshot_id="other"), dict(r, horizon=60), dict(r, scheduled_entry_date=1)):
            self.assertIsNone(resolve(changed, side, h))
        self.assertIsNone(resolve(r, "original", h))

    def test_reject_wrong_issuer_missing_session_stale_quote_or_unreconciled_dividend(self):
        for kind in ("issuer", "volume", "adjusted", "dividend", "split", "stamp", "holes", "opening", "clock"):
            chart = tape()
            when = NOW
            quotes = chart["indicators"]["quote"][0]
            if kind == "issuer":
                chart["meta"]["longName"] = "Unrelated HZN"
            elif kind == "volume":
                quotes["volume"][-1] = 0
            elif kind == "adjusted":
                chart["indicators"]["adjclose"][0]["adjclose"][0] = quotes["close"][0]
            elif kind == "dividend":
                chart["events"]["dividends"] = {}
            elif kind == "split":
                chart["events"]["splits"] = {"bad": {"date": 1794925800}}
            elif kind == "stamp":
                chart["timestamp"][1] += 60
            elif kind == "holes":
                chart["timestamp"].pop(2)
            elif kind == "opening":
                quotes["open"][0] += .05
            elif kind == "clock":
                when = datetime(2026, 12, 8, 16, tzinfo=timezone.utc)
            with self.subTest(kind=kind):
                self.assertIsNone(hzn.verified_pair(chart, when))


if __name__ == "__main__":
    unittest.main()
