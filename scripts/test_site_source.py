"""One provider, one price scale, completed dates only. No HTTP requests."""
from datetime import datetime, timezone
import time
from unittest import TestCase
from unittest.mock import patch

from scripts import site_pairs, site_source as source

A, B = 20261005, 20261012
NOW = datetime(2026, 10, 12, 23, tzinfo=timezone.utc)
MUST = {A:False,B:True}

def row(day, p=100, volume=20):
    return [day,p,p+2,p-2,p+1,volume]


class FullQuotes(TestCase):
    def test_partial_replies_cannot_synthesize_a_fill(self):
        with patch.object(source.history_fetch,"fetch_tx_kline",return_value=[row(A)]) as tx, \
             patch.object(source.history_fetch,"fetch_em_kline",return_value=[row(B)]) as em, \
             patch.object(source.history_fetch,"fetch_yahoo_kline",return_value=[]) as yahoo:
            self.assertFalse(source.fetch_single("HK.00700",MUST,time.monotonic()+30,now=NOW))
            self.assertEqual(tx.call_args.args,("hk00700",))
            self.assertEqual(em.call_args.args,("116.00700",))
            self.assertEqual(yahoo.call_args.args,("0700.HK",))
            self.assertEqual(yahoo.call_args.kwargs["required"],MUST)
            self.assertLess(em.call_args.kwargs["deadline"],yahoo.call_args.kwargs["deadline"])
            yahoo.return_value=[row(A,99),row(B,97)]
            self.assertEqual(source.fetch_single("HK.00700",MUST,time.monotonic()+30,now=NOW),yahoo.return_value)

    def test_zero_volume_conflict_on_exit_is_not_a_sale(self):
        for volume in (0,55):
            quotes={"US.A":[{A:row(A),B:row(B,103,volume)},{A:row(A),B:row(B,104,55-volume)}]}
            new=site_pairs._settlement("US.A",A,B,None,quotes)
            self.assertEqual(new["status"],"missing_exit")
            self.assertIsNone(new["return_pct"])
            prior=dict(code="US.A",entry_price=99)
            self.assertIsNone(site_pairs._settlement("US.A",A,B,prior,quotes))

    def test_unreliable_recent_rows_and_wrong_dates(self):
        for series in ([row(A),row(B,volume=0)],[row(A),row(B,200)],
                       [row(B),row(A)],[row(A),row(A),row(B)],
                       [row(A),row(B,volume=True)],[row(A),row(B,float("nan"))],
                       [row(A),row(B,float("inf"))],[row(A),row(B)[:5]]):
            with self.subTest(series=series):
                self.assertFalse(source.checked_series(series,"US",MUST,NOW))
        self.assertFalse(source.checked_series([row(A)],"US",{},NOW,min_bars=2))
        self.assertFalse(source.checked_series([row(A)],"US",{},NOW,latest=B))
        self.assertEqual(source.checked_series([row(A),row(B),row(20261013)],"US",MUST,NOW),[row(A),row(B)])

    def test_no_fetch_after_limit_or_for_uncompleted_price(self):
        with patch.object(source.history_fetch,"fetch_em_kline") as em, \
             patch.object(source.history_fetch,"fetch_yahoo_kline") as yahoo:
            for req,limit in ((MUST,0),({20261013:True},30),({20261010:True},30),({B:1},15)):
                self.assertFalse(source.fetch_single("US.AAPL",req,time.monotonic()+limit,now=NOW))
            self.assertFalse(source.fetch_single("US.AAPL",MUST,time.monotonic()+5,now=NOW,latest=20261013))
            with self.assertRaises(ValueError):
                source.fetch_single("US.X/../../x",{},time.monotonic()+5,now=NOW)
            em.assert_not_called()
            yahoo.assert_not_called()

    def test_class_share_and_yahoo_opt_out(self):
        with patch.object(source.history_fetch,"fetch_em_kline",side_effect=TimeoutError) as em, \
             patch.object(source.history_fetch,"fetch_yahoo_kline",return_value=[row(A),row(B)]) as yahoo:
            self.assertFalse(source.fetch_single("US.BRK.B",MUST,time.monotonic()+25,now=NOW,yahoo=False))
            yahoo.assert_not_called()
            self.assertEqual(source.fetch_single("US.BRK.B",MUST,time.monotonic()+25,now=NOW),yahoo.return_value)
            self.assertTrue(any(c.args[0].endswith(".BRK-B") for c in em.call_args_list))
            self.assertEqual(yahoo.call_args.args,("BRK-B",))


class LongAdjustedPrice(TestCase):
    def test_old_spy_start_grows_with_the_calendar_but_never_stitches(self):
        from scripts import oversold_inputs as feeds, oversold_forward as paper
        q=feeds.Quotes(20261231)
        start=paper.offset(20261231,-345)
        self.assertEqual(feeds.tx_lookback({B},20261231),320)
        self.assertEqual(feeds.tx_lookback({start,20261231},20261231),356)
        self.assertEqual(feeds.tx_lookback({20100104},20261231),1200)
        q.names[feeds.SPY]="usSPY.AM"
        need={(feeds.SPY,start,20261231):False}
        state={"opens":{},"prices":{}}
        with patch.object(q,"_request",return_value={}) as get, \
             patch.object(feeds,"yahoo_series",return_value={start:(80,80,90)}), \
             patch.object(feeds,"tx_series",return_value={20261231:(100,100,None)}) as tx:
            self.assertFalse(paper.book_prices(state,q,need))
            self.assertIn(",356,qfq",get.call_args.args[1])
            tx.return_value={start:(90,90,None),20261231:(100,100,None)}
            latest=paper.book_prices(state,q,need)
            value=latest[paper.ref_key(feeds.SPY,start,20261231)]
            self.assertEqual(value["source"],"tencent_qfq")
            self.assertAlmostEqual(value["ratio"],100/90)
        self.assertFalse(state["prices"])
