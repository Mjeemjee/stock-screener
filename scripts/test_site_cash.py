"""Offline corporate-action tests. All OHLCV tapes are synthetic."""
from copy import deepcopy
from datetime import datetime, timezone
import json
import struct
import unittest

from screener.risk import exchange_calendar
from scripts.site_cash import decode, resolve


def tape(code="US.TST", cash=None):
    # Five ordinary sessions, including the day before each window.
    market = code[:2]
    hk = market == "HK"
    cal = exchange_calendar(market)
    dates = cal.sessions_in_range("2026-12-07","2026-12-11")
    stamps = [int(cal.session_open(d).timestamp()) for d in dates]
    quote = dict(open=[100.]*5, high=[102.]*5, low=[98.]*5, close=[100.]*5, volume=[200]*5)
    adjusted, events = [100.]*5, {}
    for index, amount in (cash or {}).items():
        events[str(stamps[index])] = dict(date=stamps[index],amount=amount)
        for j in range(index):
            adjusted[j] *= 1-amount/100
    meta = dict(symbol="0001.HK" if hk else code[3:],instrumentType="EQUITY",
                dataGranularity="1d", exchangeName="HKG" if hk else "NYQ",
                exchangeTimezoneName="Asia/Hong_Kong" if hk else "America/New_York",
                currency="HKD" if hk else "USD", regularMarketTime=int(cal.session_close(dates[-1]).timestamp()))
    return dict(meta=meta,timestamp=stamps,events={"dividends":events},
                indicators=dict(quote=[quote],adjclose=[dict(adjclose=adjusted)]))


def run(raw,code="US.TST",a=20261208,b=20261210,entry=100.,cost=15):
    return resolve(code,decode(code,raw,20261211),a,b,entry,cost)


class CashTests(unittest.TestCase):
    def test_original_raw_opening_and_no_later_cash(self):
        raw = tape(cash={1:1.,4:2.})
        for event in raw["events"]["dividends"].values():
            event["amount"] = 5.  # Neither ex-date belongs to the held period.
        raw["indicators"]["quote"][0]["open"][3] = 101.
        chart = dict(chart=dict(result=[raw],error=None))
        before = deepcopy(chart)
        trade = run(chart)
        self.assertEqual((trade["entry_price"],trade["exit_price"]),(100.,101.))
        self.assertEqual(trade["price_evidence"]["dividends"],[])
        self.assertEqual(trade["return_pct"],round((1.01*.9985/1.0015-1)*100,6))
        self.assertEqual(chart,before)

    def test_us_hk_compounding_exit_and_ex_day_boundary(self):
        for code in ("US.TST","HK.00001"):
            raw = tape(code,{1:.25,2:.5,3:1.,4:.1})
            proof = decode(code,raw,20261211)
            self.assertEqual(json.loads(json.dumps(proof)),proof)
            trade = resolve(code,proof,20261208,20261210,100.,15)
            details = trade["price_evidence"]
            self.assertEqual([event["date"] for event in details["dividends"]],[20261209,20261210])
            self.assertEqual((trade["entry_price"],details["raw_exit_price"]),(100.,100.))
            self.assertAlmostEqual(trade["exit_price"],100/(.995*.99))
            self.assertAlmostEqual(details["adjusted_entry"],100*.995*.99)
            self.assertEqual(trade["return_pct"],round((.9985/1.0015/(.995*.99)-1)*100,6))

    def test_requires_exact_open_and_no_adjacent_price_substitution(self):
        raw = tape()
        q = raw["indicators"]["quote"][0]
        q["open"][1] = struct.unpack("f",struct.pack("f",100.27))[0]
        self.assertEqual(run(raw,entry=100.27)["entry_price"],100.27)
        self.assertIsNone(run(raw,entry=100.2701))
        q["open"][1] = 100.2701
        self.assertIsNone(run(raw,entry=100.27))
        for field in ("open","close","volume"):
            raw = tape()
            raw["indicators"]["quote"][0][field][2] = 0
            self.assertIsNone(run(raw))
        raw = tape()
        del raw["timestamp"][2]
        for col in raw["indicators"]["quote"][0].values():
            del col[2]
        del raw["indicators"]["adjclose"][0]["adjclose"][2]
        self.assertIsNone(run(raw))

    def test_missing_false_or_corrupt_dividend_cannot_authorize_an_adjustment(self):
        for bad in ("missing","unsupported","split","amount","currency","moved","bad_close","drift"):
            with self.subTest(bad=bad):
                raw = tape(cash={2:.4})
                item, = raw["events"]["dividends"].values()
                if bad=="missing": raw.pop("events")
                elif bad=="unsupported": raw["events"]["capitalGains"]={"bad":1}
                elif bad=="split": raw["events"]["splits"]={"bad":1}
                elif bad=="amount": item["amount"]=.41
                elif bad=="currency": item["currency"]="EUR"
                elif bad=="moved": item["date"]+=1
                elif bad=="bad_close": raw["indicators"]["quote"][0]["close"][1]=99.
                elif bad=="drift": raw["indicators"]["adjclose"][0]["adjclose"][2]=99.97
                self.assertIsNone(run(raw))

    def test_separate_jumps_bad_range_or_half_session_placeholder_never_price_an_exit(self):
        for issue in ("invalid_range","overnight","wick","missing_daily","invalid_volume","bool","inf"):
            with self.subTest(issue=issue):
                raw = tape()
                q = raw["indicators"]["quote"][0]
                if issue=="invalid_range": q["high"][3]=99.9
                elif issue=="wick": q["high"][1]=200.
                elif issue=="overnight":
                    for field in ("open","high","low","close"):
                        q[field][2]=250.
                    raw["indicators"]["adjclose"][0]["adjclose"][2]=250.
                elif issue=="missing_daily": raw["indicators"]["adjclose"][0]["adjclose"][2]=None
                elif issue=="invalid_volume": q["volume"][3]=0
                elif issue=="bool": q["volume"][1]=True
                elif issue=="inf": q["open"][3]=float("inf")
                self.assertIsNone(run(raw))

    def test_meta_clock_binding_fingerprint_and_cost_checks(self):
        for field in ("symbol","exchangeName","instrumentType","currency","exchangeTimezoneName","dataGranularity"):
            raw = tape()
            raw["meta"][field] = "different"
            self.assertIsNone(run(raw))
        raw = tape()
        self.assertIsNone(decode("US.TST",raw,20261210))
        self.assertIsNone(decode("US.TST",raw,datetime(2026,12,11,15,tzinfo=timezone.utc)))
        self.assertIsNone(decode("US.TST",raw,datetime(2026,12,11,23)))
        proof = decode("US.TST",raw,datetime(2026,12,11,23,tzinfo=timezone.utc))
        self.assertIsNone(resolve("US.A",proof,20261208,20261210,100.,15))
        proof["bars"][3][1]=99.95
        self.assertIsNone(resolve("US.TST",proof,20261208,20261210,100.,15))
        for invalid in (True,-1,10000,float("nan")):
            self.assertIsNone(run(raw,cost=invalid))
        raw["meta"]["regularMarketTime"]-=1800
        self.assertIsNone(run(raw))

    def test_bad_tape_or_dates_cannot_become_a_trade(self):
        for value in (None,False,{},[],dict(chart={"error":"Network"})):
            self.assertIsNone(decode("US.TST",value,20261211))
            self.assertIsNone(resolve("US.TST",value,20261208,20261210,100.,15))
        for a,b in ((20261206,20261208),(20261210,20261210),(20261209,20261208),(20261208,20261212)):
            self.assertIsNone(run(tape(),a=a,b=b))


if __name__ == "__main__":
    unittest.main()
