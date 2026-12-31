"""A cash holding can legitimately protect NAV but cannot prove a new stock signal."""
from unittest import TestCase
from unittest.mock import patch

from scripts import site_mining, evolution_signals as signals


def scenario(changed_fills):
    decisions, trials, results = [], [], {}
    for i in range(20):
        code = str(i)
        d = dict(id=code, selected=["US.NEW","US.HELD"], control=["US.OLD","US.HELD"], changed=True)
        decisions.append(d)
        trials.append(dict(id="t"+code,decision=code,selected=d["selected"],changed=True))
        fill = dict(status="matured",entry_price=100.,exit_price=101.,return_pct=.69)
        cash = dict(status="no_trade",return_pct=0.)
        fills = {"US.NEW":fill if i<changed_fills else cash, "US.HELD":cash, "US.OLD":dict(fill,return_pct=-4.)}
        results[code] = dict(net=.345 if i<changed_fills else 0.,original=-3.,control=-2.,index=-1.,
                             stress=.19 if i<changed_fills else 0.,fills=fills,
                             returns={k:v["return_pct"] for k,v in fills.items()})
    return decisions, trials, results


class ExecutionTests(TestCase):
    def test_stock_idea_needs_trades_in_at_least_half_the_locked_windows(self):
        for actual in (0,1,2,9,10,20):
            d,t,r = scenario(actual)
            with self.subTest(executed=actual):
                verdict=site_mining.feedback(t[:4],r,d)
                self.assertGreater(verdict["vs_index"],0)
                self.assertEqual(verdict["executed"],min(actual,4))
                self.assertEqual(verdict["keep"],actual>=2)
                with patch.dict(signals.RULES,{"bootstrap":1000}):
                    result=signals.checkpoint([dict(x,outcome=r[x["id"]]) for x in d])
                self.assertEqual(result["executed"],actual)
                self.assertEqual(result["changed"],20)
                self.assertEqual(result["verdict"]=="review",actual>=10)

    def test_only_stocks_added_vs_the_control_can_prove_execution(self):
        d,t,r=scenario(0)
        for v in r.values():
            v["fills"]["US.HELD"]=dict(status="matured",entry_price=100.,exit_price=102.,return_pct=1.69)
            v["returns"]["US.HELD"]=1.69
        self.assertEqual(site_mining.feedback(t[:4],r,d)["executed"],0)
        self.assertFalse(signals.bought_change(d[0],r["0"]))
