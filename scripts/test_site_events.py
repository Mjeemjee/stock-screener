"""Offline checks for revoked listings, stale provider echoes and immutable prior fills."""
from copy import deepcopy
import unittest

from screener.tracking import evaluate_holding
from scripts import site_events as events, site_tracking as site

FIRST = dict(ACA=20261023, ATKR=20261019, ITGR=20261117, NWE=20261116,
             OGN=20261211, TECH=20261202, BKH=20261116)


def rules(code, name=None):
    hit = dict(code=code, name=name if name is not None else events.EVENTS[code][0])
    strategy = dict(meta=dict(id="momentum_breakout"), hits=[hit])
    return events.issuer_rules([dict(id="one", payload=dict(strategies=[strategy]))])


def basket(*holdings):
    gains = [h["return_pct"] for h in holdings if h["return_pct"] is not None]
    complete = len(gains) == len(holdings)
    return dict(count=len(holdings), known_count=len(gains), complete=complete, holdings=list(holdings),
                return_pct=round(sum(gains)/len(gains), 6) if complete else None)


def row(code, entry, exit_day, **override):
    subject = dict(code=code, status="matured", entry_price=100, exit_price=110, return_pct=9.67)
    subject.update(override)
    other = dict(code="US.UNCHANGED", status="matured", return_pct=2.5)
    return dict(snapshot_id="one", strategy_id="momentum_breakout", market="US", strategy_version="v",
                prospective=True, horizon=20, benchmark_pct=2, entry_date=entry, exit_date=exit_day,
                scheduled_entry_date=entry, scheduled_exit_date=exit_day,
                baskets=dict(selected=basket(subject, other), original=basket(deepcopy(subject))))


def check(code, fresh, prior=None, *, match=None, hzn=None):
    old = {"evaluations": [prior] if prior is not None else []}
    rows = site.fixed_results([fresh], old)
    return events.protect(rows, old, rules(code, match), hzn=hzn)[0]


class ListingEvents(unittest.TestCase):
    def test_no_positive_echo_at_or_after_first_forbidden_session_and_no_reweighting(self):
        for ticker, first in FIRST.items():
            code = "US." + ticker
            for entry, exit_day, status in ((first, 20261228, "missing_entry"),
                                            (20261001, first, "missing_exit"),
                                            (20261001, 20261228, "missing_exit")):
                with self.subTest(code=code, entry=entry, exit_day=exit_day):
                    fresh = row(code, entry, exit_day)
                    result = check(code, fresh)
                    self.assertEqual(result["benchmark_pct"], 2)
                    for side, b in result["baskets"].items():
                        h = b["holdings"][0]
                        self.assertEqual(h["status"], status)
                        self.assertIsNone(h["return_pct"])
                        self.assertNotIn("exit_price", h)
                        self.assertEqual("entry_price" in h, status == "missing_exit")
                        self.assertEqual(b["known_count"], int(side == "selected"))
                        self.assertFalse(b["complete"])
                        self.assertIsNone(b["return_pct"])
                    if entry == first:
                        self.assertTrue(events.blocked(rules(code), fresh, code, entry))
                    else:
                        self.assertFalse(events.blocked(rules(code), fresh, code, entry))
                    self.assertTrue(events.blocked(rules(code), fresh, code, exit_day))

    def test_pre_event_windows_other_issuers_and_other_strategies_are_unchanged(self):
        code = "US.NWE"
        for fresh, issuer in ((row(code, 20261026, 20261102), None),
                              (row(code, 20261109, 20261116), "New listing"),
                              (dict(row(code, 20261109, 20261116), snapshot_id="different"), None),
                              (dict(row(code, 20261109, 20261116), strategy_id="different"), None)):
            original = deepcopy(fresh)
            self.assertEqual(check(code, fresh, match=issuer), original)

    def test_restore_exact_old_nwe_returns_and_no_trade_even_before_exit(self):
        for code, entry, end in (("US.NWE", 20261109, 20261116), ("US.TECH", 20261202, 20261230)):
            prior = row(code, entry, end)
            if code == "US.TECH":
                prior["exit_date"] = None
            for name, b in list(prior["baskets"].items()):
                known = (dict(code=code, status="no_trade", return_pct=0.) if code == "US.TECH" else
                         dict(code=code, status="matured", entry_price=82.875, exit_price=85.65,
                              return_pct=3.038835))
                prior["baskets"][name] = basket(known, *b["holdings"][1:])
            original = deepcopy(prior)
            fresh = row(code, entry, end)
            actual = check(code, fresh, prior)
            self.assertEqual(prior, original)
            self.assertEqual(actual["baskets"], original["baskets"])

    def test_prior_pre_event_entry_survives_outage_and_stays_unknown_at_exit(self):
        code = "US.OGN"
        prior = row(code, 20261207, 20261214)
        prior["exit_date"] = None
        for b in prior["baskets"].values():
            b["holdings"][0] = dict(code=code, status="pending", return_pct=None, entry_price=13.92)
        for due in (False, True):
            fresh = row(code, 20261207, 20261214)
            if not due:
                fresh["exit_date"] = None
            for b in fresh["baskets"].values():
                b["holdings"][0] = dict(code=code, status="missing_entry", return_pct=None)
            result = check(code, fresh, prior)
            for b in result["baskets"].values():
                self.assertEqual(b["holdings"][0], dict(code=code, entry_price=13.92, return_pct=None,
                                                        status="missing_exit" if due else "pending"))
                self.assertFalse(b["complete"])

    def test_no_trade_from_a_vendor_zero_on_delisted_entry_is_not_a_new_observation(self):
        code = "US.TECH"
        fresh = row(code, 20261202, 20261209)
        echo = evaluate_holding([[20261202, 73, 73, 73, 73, 0]], 20261202, 20261209)
        self.assertEqual(echo["status"], "no_trade")
        for b in fresh["baskets"].values():
            b["holdings"][0] = dict(code=code, **echo)
        self.assertEqual(check(code, fresh)["baskets"]["selected"]["holdings"][0],
                         dict(code=code, status="missing_entry", return_pct=None))

    def test_frozen_identity_must_not_drift_when_only_entry_is_known(self):
        code = "US.ITGR"
        prior = row(code, 20261102, 20261201)
        prior["exit_date"] = None
        fresh = row(code, 20261102, 20261201)
        for variant in (dict(prior, entry_date=20261103), dict(prior, strategy_version="revised"),
                        dict(prior, scheduled_exit_date=20261202), dict(prior, baskets=row("US.NEW", 1, 2)["baskets"])):
            with self.assertRaises(ValueError):
                check(code, deepcopy(fresh), variant)


if __name__ == "__main__":
    unittest.main()


class EvidenceLinks(unittest.TestCase):
    def test_one_link_for_two_identical_positions_exact_listing_and_due_date(self):
        code = "US.OGN"
        missing = row(code,20261210,20261211,status="missing_exit",return_pct=None)
        original = deepcopy(missing)
        self.assertEqual(events.event_gaps([missing],rules(code)),[dict(snapshot_id="one",strategy_id="momentum_breakout",
            horizon=20,code=code,first=FIRST["OGN"],filing=events.EVENTS[code][2])])
        self.assertEqual(missing,original)
        self.assertFalse(events.event_gaps([missing],rules(code,"Unrelated issuer")))
        for bad in (dict(exit_date=20261210),dict(prospective=False),dict(strategy_id="other")):
            self.assertFalse(events.event_gaps([{**missing,**bad}],rules(code)))

    def test_only_nwe_historical_echo_has_a_link_among_known_fills(self):
        for code in events.EVENTS:
            item=row(code,20261001,20261228)
            self.assertEqual(len(events.event_gaps([item],rules(code))),int(code=="US.NWE"))
