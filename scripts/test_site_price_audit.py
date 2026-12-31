"""Offline verification, including prices that reach more than one account."""
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from scripts import site_price_audit as audit, site_seal, site_evolution
from scripts.study_pair_guard import ResearchQuotes
from scripts.test_site_cash import tape

ENTRY, END = 20261208, 20261210
CODE = "US.TST"
PRIOR = dict(code=CODE, status="pending", return_pct=None, entry_price=100.)
OBSERVED = {ENTRY:2, END:2}
NOW = datetime(2026,12,12,tzinfo=timezone.utc)


class PriceAuditTests(TestCase):
    def setUp(self):
        self.enterContext(patch("socket.socket.connect",side_effect=AssertionError("No network")))
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.provider = Mock(return_value=tape(cash={2:1.0,3:.3,4:2.0}))
        self.audit = audit.Audit(self.root,NOW,provider=self.provider,limit=1)

    def fill(self):
        return self.audit.resolve(CODE,ENTRY,END,PRIOR,15,OBSERVED)

    def test_repeat_cross_receipt_no_price_drift_and_no_lost_proof(self):
        first = self.fill()
        def another(price):
            raw = tape(cash={2:1.0,3:.3,4:3.0})
            raw["indicators"]["quote"][0]["open"][3] = price
            other = audit.Audit(self.root,NOW,provider=Mock(return_value=raw),limit=1)
            return other.resolve(CODE,ENTRY,END,PRIOR,15,OBSERVED)
        def verify(second):
            row = dict(entry_date=ENTRY,exit_date=END,branch=dict(holdings=[first]),
                       pool=dict(holdings=[second]))
            audit.verify_study([row],self.root,15)
        same_trade = another(100.)
        self.assertNotEqual(first["price_evidence"]["series_hash"],
                            same_trade["price_evidence"]["series_hash"])
        verify(same_trade)
        with self.assertRaisesRegex(ValueError,"Different terms"):
            verify(another(101.))
        with self.assertRaisesRegex(ValueError,"Missing repeated"):
            verify({k:v for k,v in first.items() if k!="price_evidence"})

    def test_repeated_study_baskets_must_match_full_verified_trade(self):
        h = self.fill()
        self.assertEqual(h,self.fill())
        self.provider.assert_called_once()
        self.assertEqual(len(h["price_evidence"]["dividends"]),2)
        self.assertEqual(h["price_evidence"]["raw_exit_price"],100.)
        self.assertGreater(h["exit_price"],100.)
        duplicate = deepcopy(h)
        row = dict(entry_date=ENTRY,exit_date=END,branch=dict(holdings=[h]),pool=dict(holdings=[duplicate]))
        audit.verify_study([row],self.root,15)
        event = duplicate["price_evidence"]["dividends"][0]
        event["amount"] *= 2
        event["previous_close"] *= 2
        with self.assertRaises(ValueError):
            audit.verify_study([row],self.root,15)
        with self.assertRaises(ValueError):
            audit.verify_fill(CODE,duplicate,ENTRY,END,15,evidence_dir=self.root)

    def test_private_copy_replay_and_public_mutation(self):
        h = self.fill()
        dest = self.root/"copy"
        for _ in range(2):
            audit.preserve_cash(self.root,dest)
            audit.verify_fill(CODE,h,ENTRY,END,15,evidence_dir=dest)
        for field,value in (("basis","raw_open_pair"),("source","different"),
                            ("provider_symbol","QQQ"),("raw_exit_price",101.),
                            ("currency","HKD"),("entry_date",END),("series_hash","../secrets")):
            mutated = deepcopy(h)
            mutated["price_evidence"][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                audit.verify_fill(CODE,mutated,ENTRY,END,15)
        with self.assertRaises(ValueError):
            audit.verify_fill(CODE,h,ENTRY,END,30)
        path = next((dest/"cash").glob("*.json"))
        path.write_text("{}","utf8")
        with self.assertRaises((KeyError,ValueError)):
            audit.verify_fill(CODE,h,ENTRY,END,15,evidence_dir=dest)

    def test_skip_conflicts_non_trades_disputed_opens_and_timeouts(self):
        for flags in ({ENTRY:2},{ENTRY:3,END:2},{ENTRY:1,END:2},{ENTRY:2,END:3},{}):
            self.assertIsNone(self.audit.resolve(CODE,ENTRY,END,PRIOR,15,flags))
        for prior in (None,dict(PRIOR,return_pct=0),dict(PRIOR,entry_price=None)):
            self.assertIsNone(self.audit.resolve(CODE,ENTRY,END,prior,15,OBSERVED))
        self.assertIsNone(self.audit.resolve(CODE,ENTRY,None,PRIOR,15,OBSERVED))
        for kwargs in ({"limit":0},{"seconds":0}):
            obj = audit.Audit(self.root,NOW,provider=self.provider,**kwargs)
            self.assertIsNone(obj.resolve(CODE,ENTRY,END,PRIOR,15,OBSERVED))
        self.provider.assert_not_called()
        self.provider.side_effect=TimeoutError()
        self.assertIsNone(self.fill())
        self.assertIsNone(self.fill())
        self.assertIsNone(self.audit.resolve("US.NEXT",ENTRY,END,PRIOR,15,OBSERVED))
        self.provider.assert_called_once()
        self.assertFalse(list(self.root.rglob("*.json")))

    def test_mismatched_purchase_tape_does_not_replace_pending_entry(self):
        quotes = ResearchQuotes(NOW)
        quotes.volumes[CODE] = OBSERVED
        quotes.audit = self.audit
        pending = quotes.fill(CODE,ENTRY,END,dict(PRIOR,entry_price=99.),15)
        self.assertEqual(pending,dict(return_pct=None,status="missing_exit",entry_price=99.))
        self.assertFalse(list(self.root.rglob("*.json")))
        filled = quotes.fill(CODE,ENTRY,END,PRIOR,15)
        self.assertEqual(filled["status"],"matured")
        self.assertEqual(filled["entry_price"],100.)
        self.assertEqual(filled,quotes.fill(CODE,ENTRY,END,filled,15))
        self.assertNotIn("code",filled)
        self.provider.assert_called_once()
        site_evolution._verify_pending(dict(fills={CODE:filled}),[CODE])
        with self.assertRaises(ValueError):
            site_evolution._verify_pending(dict(fills={CODE:dict(pending,price_evidence={})}),[CODE])

    def test_formal_preserves_costs_basket_and_all_warnings_when_a_leg_is_missing(self):
        h = dict(PRIOR,status="missing_exit",entry_conflict=dict(recorded=100.,observed=[99.]))
        basket = dict(holdings=[h,dict(PRIOR,code="US.OTHER")],count=2,complete=False,known_count=0,return_pct=None)
        row = dict(entry_date=ENTRY,exit_date=END,market="US",prospective=True,
                   snapshot_id="s",strategy_id="p",baskets={"selected":basket})
        prices = {CODE:[{d:[d,99.,101.,98.,100.,200] for d in OBSERVED}]}
        audit.repair_tracking([dict(row,prospective=False)],prices,{},self.audit,15)
        with patch("scripts.site_events.blocked",return_value=True):
            audit.repair_tracking([row],prices,{},self.audit,15)
        self.provider.assert_not_called()
        audit.repair_tracking([row],prices,{},self.audit,15)
        self.assertEqual((basket["known_count"],basket["return_pct"],basket["complete"]),(1,None,False))
        sale = basket["holdings"][0]
        self.assertNotIn("entry_conflict",sale)
        site_seal._holding(sale,PRIOR,ENTRY,END)
        audit.verify_fill(CODE,sale,ENTRY,END,15,evidence_dir=self.root)
        self.assertEqual(basket["holdings"][1]["status"],"pending")

    def test_http_identity_and_approved_deadline(self):
        with patch.object(audit.history_fetch,"_get",return_value=(None,False)) as http:
            self.assertIsNone(audit.fetch("HK.00001",15))
            url = http.call_args.args[0]
            self.assertIn("/0001.HK?",url)
            self.assertEqual(http.call_args.kwargs["deadline"],15)
            with self.assertRaises(ValueError):
                audit.fetch("US.XXX?A",15)
            http.assert_called_once()


    def test_missing_private_evidence_blocks_even_an_older_backup(self):
        from scripts import test_site_restore
        from scripts.site_restore import validate
        from screener.factor_research import sealed
        h=self.fill()
        r = dict(entry_date=ENTRY,exit_date=END,branch=dict(holdings=[h]))
        publicly_closed = dict(evaluations=[dict(entry_date=ENTRY,exit_date=END,baskets={"selected":r["branch"]})])
        stale=self.root/"older"
        with self.assertRaises(FileNotFoundError):
            site_seal.baseline(stale,publicly_closed,[],NOW)
        audit.preserve_cash(self.root,stale/"settlement")
        with patch.object(site_seal,"_read",return_value=None):
            self.assertEqual(site_seal.baseline(stale,publicly_closed,[],NOW),publicly_closed)
        backup=test_site_restore.RestoreTests()
        backup.setUp()
        self.addCleanup(backup.doCleanups)
        # A new private label can have an older public counterpart after an outage.
        sealed(backup.source/"research/settled/t_20261208.json",r)
        with self.assertRaises(FileNotFoundError):
            validate(backup.source,backup.public)
        audit.preserve_cash(self.root,backup.source/"research")
        self.assertEqual(validate(backup.source,backup.public),(1,1))
