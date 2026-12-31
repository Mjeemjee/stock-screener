"""Offline, synthetic US market cross-checks. No quotes or network calls."""
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from unittest import TestCase
from unittest.mock import Mock, patch

from scripts import site_us_pair as us, site_price_audit as audit, site_seal
from scripts.test_site_cash import tape

NOW = datetime(2026,12,12,tzinfo=timezone.utc)
ENTRY, END = 20261208, 20261211
CODE, NAME = "US.TST","Test Corp."


class SecondaryUS(TestCase):
    def setUp(self):
        self.enterContext(patch("socket.socket.connect",side_effect=AssertionError("No network")))
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.raw = tape()
        self.raw["meta"]["longName"] = NAME
        # The first service reports an impossible high. Its bars must not be used.
        self.raw["indicators"]["quote"][0]["high"][-1] = 99.
        chart = self.raw
        self.reference = dict(chart=dict(error=None,result=[chart]))
        self.q = [None]*48
        self.q[2] = "TST.N"
        self.q[3],self.q[5],self.q[30] = "100.00","100.00","2026-12-11 16:01:02"
        self.q[33],self.q[34],self.q[35],self.q[46] = "102.00","98.00","USD",NAME
        self.days = [["2026-12-"+str(d).zfill(2),"100","100","102","98","200",{}] for d in range(7,12)]
        self.node = {"qt":{"usTST.N":self.q},"day":self.days}
        self.payload = dict(code=0,data={"usTST.N":self.node})
        self.ref = Mock(return_value=self.reference)
        self.get = Mock(return_value=self.payload)
        self.missing = dict(code=CODE,status="missing_exit",entry_price=100.,return_pct=None)
        self.source = [{"id":"x","payload":{"strategies":[dict(meta=dict(id="test"),hits=[dict(code=CODE,name=NAME)])]}}]
        self.row = dict(snapshot_id="x",market="US",strategy_id="test",horizon=5,
                        entry_date=ENTRY,exit_date=END,prospective=True,baskets={
                            "selected":dict(count=1,known_count=0,complete=False,return_pct=None,holdings=[self.missing])})
        self.old = {"generated_at":NOW.isoformat(),"evaluations":[deepcopy(self.row)]}

    def attempt(self,*,sources=None,attempted=None,rules=None,**kw):
        current = deepcopy(self.row)
        done = us.repair([current],self.old,self.source,sources or {},rules or {},self.root,NOW,
                         {CODE} if attempted is None else attempted,self.ref,get=self.get,**kw)
        if not done:
            self.assertEqual(current,self.row)
            return None
        self.assertEqual(done,{(CODE,ENTRY,END)})
        self.assertTrue(current["baskets"]["selected"]["complete"])
        return current["baskets"]["selected"]["holdings"][0]

    def test_records_one_intact_series_with_recheckable_proof(self):
        from scripts.site_cash import decode,resolve
        self.assertIsNone(resolve(CODE,decode(CODE,self.reference,NOW),ENTRY,END,100.,15))
        fill=self.attempt()
        self.assertEqual(self.get.call_args.args[0],"TST.N")
        self.assertEqual(fill["exit_price"],100)
        self.assertEqual(fill["return_pct"],round((.9985/1.0015-1)*100,6))
        self.assertEqual(fill["price_evidence"]["source"],us.SOURCE)
        directory=self.root/"settlement"
        us.verify(fill,ENTRY,END,NAME,directory,NOW)
        site_seal._holding(fill,self.missing,ENTRY,END)
        self.assertFalse((self.root/"prices").exists())
        self.assertTrue((self.root/"chart_prices/US.TST.json").is_file())
        with self.assertRaises(ValueError):
            us.verify(fill,ENTRY,END,"Test Corp B",directory,NOW)
        with self.assertRaises(ValueError):
            us.verify(dict(fill,return_pct=0),ENTRY,END,NAME,directory,NOW)
        bad=deepcopy(fill)
        bad["price_evidence"]["provider_symbol"]="TST.OQ"
        with self.assertRaises(ValueError):
            us.verify(bad,ENTRY,END,NAME,directory,NOW)
        public=deepcopy(self.old)
        public["evaluations"][0]["baskets"]["selected"]["holdings"]=[fill]
        stale=self.root/"older"
        with self.assertRaises(FileNotFoundError):
            site_seal.baseline(stale,public,self.source,NOW)
        audit.preserve_cash(directory,stale/"settlement")
        with patch.object(site_seal,"_read",return_value=None):
            self.assertEqual(site_seal.baseline(stale,public,self.source,NOW),public)
        file=next(directory.joinpath("cash").glob("*.json"))
        node=audit.read_sealed(file)
        node["bars"][-1][1]=99.
        file.unlink()
        audit.sealed(file,node)
        with self.assertRaises(ValueError):
            us.verify(fill,ENTRY,END,NAME,directory,NOW)

    def test_bound_to_primary_issuer_and_verified_exchange(self):
        for i,value in ((2,"TST.OQ"),(2,"OTHER.N"),(35,"EUR"),(30,"2026-12-11 15:59:59"),
                        (30,"2026-12-14 16:00:00"),(46,"A new issuer"),(5,"99.98"),(33,"99")):
            with self.subTest(index=i,value=value),patch.dict(self.raw["meta"]):
                saved=self.q[i]
                self.q[i]=value
                self.assertIsNone(self.attempt())
                self.q[i]=saved
        for attrs in ({"longName":"wrong"},{"symbol":"TST1"},{"exchangeName":"OTC"},
                      {"currency":"HKD"},{"exchangeName":"NMS"}):
            with self.subTest(meta=attrs),patch.dict(self.raw["meta"],attrs):
                self.assertIsNone(self.attempt())
        with patch.dict(self.source[0]["payload"]["strategies"][0]["hits"][0],name="Wrong"):
            self.assertIsNone(self.attempt())

    def test_unadjusted_bar_trade_volume_and_every_session_required(self):
        for i,value in ((0,"2026-12-09"),(1,"99.99"),(2,"99.95"),(3,"99.95"),
                        (4,"100.01"),(5,"0"),(5,"400"),(6,{"cash":.3}),(1,"NaN")):
            with self.subTest(i=i,value=value):
                saved=self.days[3][i]
                self.days[3][i]=value
                self.assertIsNone(self.attempt())
                self.days[3][i]=saved
        for rows in (self.days[-1:],self.days[:2]+self.days[3:],self.days[1:]+self.days[:1]):
            with patch.dict(self.node,day=rows):
                self.assertIsNone(self.attempt())
        with patch.dict(self.node,qfqday=self.days):
            self.assertIsNone(self.attempt())
        self.raw["indicators"]["adjclose"][0]["adjclose"][1]=99.
        self.assertIsNone(self.attempt())
        self.raw["indicators"]["adjclose"][0]["adjclose"][1]=100.
        self.raw["events"]=tape(cash={2:.4})["events"]
        self.assertIsNone(self.attempt())

    def test_not_used_for_changed_quotes_issuer_events_or_unqueued_stock(self):
        for flags in (dict(attempted=set()),dict(seconds=0),dict(limit=0),
                      dict(rules={("x","test",CODE):END})):
            with self.subTest(flags=flags), patch.dict("scripts.site_events.EVENTS",{CODE:(NAME,END,"test")}):
                self.assertIsNone(self.attempt(**flags))
        with patch.dict(self.row,prospective=False):
            self.assertIsNone(self.attempt())
        with patch.dict(self.missing,entry_conflict=dict(recorded=100.,observed=[99.])):
            self.assertIsNone(self.attempt())
        for day,price,volume in ((ENTRY,99,30),(ENTRY,100,0),(END,100,0)):
            sources={CODE:[{day:[day,price,102,98,100,volume]}]}
            self.assertIsNone(self.attempt(sources=sources))
        self.get.assert_not_called()
        self.assertIsNone(self.attempt(sources={CODE:[{END:[END,99,102,98,100,200]}]}))
        self.assertFalse((self.root/"settlement/cash").exists())

    def test_no_trade_or_partial_failure_never_creates_a_result(self):
        for data in (None,TimeoutError(),KeyError(),ValueError()):
            get=Mock(return_value=None) if data is None else Mock(side_effect=data)
            with patch.object(self,"get",get):
                self.assertIsNone(self.attempt())
        self.assertFalse((self.root/"settlement/cash").exists())

    def test_http_identity_and_shared_deadline(self):
        limit=time.monotonic()+5
        with patch.object(us.history_fetch,"_get",return_value=(None,False)) as http:
            self.assertIsNone(us.fetch_daily("TST.OQ",limit))
            self.assertIn("usTST.OQ,day",http.call_args.args[0])
            self.assertEqual(limit,http.call_args.kwargs["deadline"])
            for unsafe in ("TST?A","TST","TST.PK","TST.X","ABC.N#"):
                with self.assertRaises(ValueError):
                    us.fetch_daily(unsafe,limit)
            http.assert_called_once()
