"""Only temporary ledgers, synthetic observations, and pinned local prices."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from screener import factor_research as research, research_lab as lab, research_signals as signals
from screener import market_policy, research_validation
from screener.strategies import momentum_breakout
from screener.tracking import write_json
from scripts import site_decisions as decisions, study_reports


def inventory(root):
    return {path.relative_to(root).as_posix():path.read_bytes()
            for path in root.rglob("*") if path.is_file()}


def synthetic_cohorts(trial):
    rows = []
    for i in range(20):
        holding = dict(code="US.TEST", status="matured", entry_price=100., exit_price=106., return_pct=4.)
        basket = dict(count=1, holdings=[holding], complete=True, return_pct=4.)
        rows.append(dict(trial_id=trial["id"], definition_hash=trial["definition_hash"],
                         snapshot_id=f"{i:024x}", input_id=str(i), due=True, rank_ic=.1, pearson_ic=.1,
                         control_correlations=[.15], entry_date=20200101+i*10, exit_date=20200106+i*10,
                         branch=basket, parent={**basket, "return_pct":1.}, pool=basket, benchmark_pct=0.))
    return rows


class ManualReview(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = self.root = Path(temp.name)
        self.archive = root / "archive"
        self.public = root / "published"
        self.history = self.public / "history"
        self.rules = root / "policy.json"
        self.clock = datetime(2026, 10, 20, 13, 0, tzinfo=timezone.utc)
        self.start = self.clock - timedelta(days=2)
        # Keep the actual base strategy but use this test's own approval history.
        policy = json.loads(market_policy.RULES_PATH.read_bytes())
        policy.pop("promotions",None)
        write_json(self.rules,policy)
        write_json(self.public / "tracking.json", {"unchanged":True})
        write_json(self.archive / "oversold/forward.json", {"unchanged":True})
        write_json(self.archive / "evolution/state.json", {"unchanged":True})
        self.proposal = dict(
            name="Paper only", market="US", parent_id=None, op_type="new_factor_family",
            change="New measurable signal", hypothesis="Evaluate gap", expected="Check outcomes",
            expression=signals.feature("gap"), filters=[],
            research_card=dict(version=1, evidence="Review closed evidence",
                               failure_condition="Fails fixed gate", data_risks="Quotes may be late"))
        self.owner = dict(GITHUB_ACTIONS="true", GITHUB_EVENT_NAME="workflow_dispatch",
                          GITHUB_REF="refs/heads/main", GITHUB_ACTOR="repository-owner",
                          GITHUB_REPOSITORY_OWNER="Repository-Owner", GITHUB_TRIGGERING_ACTOR="repository-owner")
        self.factor_env = dict(self.owner, RESEARCH_ACTOR=self.owner["GITHUB_ACTOR"],
                               RESEARCH_DECISION="start", RESEARCH_PROPOSAL=json.dumps(self.proposal))
        self.lab_env = dict(self.owner, REVIEW_ACTOR=self.owner["GITHUB_ACTOR"])
        for function in ("screener.tracking.update_tracking", "screener.factor_research.discover",
                         "screener.factor_research.run", "screener.deepseek_research.run",
                         "requests.sessions.Session.request"):
            p = patch(function, side_effect=AssertionError("Unexpected external action or extra study"))
            p.start()
            self.addCleanup(p.stop)

    def registry(self, with_program=False):
        s = research.load_state(self.archive)
        members = [{"code": f"US.T{i:02}"} for i in range(20)]
        universe = dict(market="US", members=members, created_at=self.start.isoformat())
        s["universes"]["US"] = dict(universe, hash=lab.digest(universe))
        if with_program:
            research.register(s, signals.SEEDS[0], "US", self.start, {"kind":"predeclared"})
        research.save_state(self.archive, s)
        report = dict(generated_at=self.start.isoformat(), programs=s["programs"], events=s["events"],
                      searches=[], observations=[], universes=list(s["universes"].values()),
                      policy=research.policy(), policy_hash=s["policy_hash"], features=signals.FEATURES,
                      engine_version=research.engine_version(), generator="bounded_formula_research",
                      model_connected=False)
        write_json(self.public / "research.json", report)
        return s

    def trial(self, ready=False):
        state = lab.load_state(self.archive)
        params = market_policy.market_parameters(momentum_breakout.META)[1]["US"]
        mother = dict(id="root_test", root_id="momentum_breakout", generation=0, market="US",
                      source_version=lab.strategy_version(), base_params=params, params=params)
        lab.spawn(state, mother, self.start, lab.policy())
        trial = state["trials"][0]
        if ready:
            study_reports._checkpoint(self.archive, state, trial, synthetic_cohorts(trial), lab.policy(), self.start)
            self.assertEqual(trial["status"], "review")
        lab.save_state(self.archive, state)
        return trial

    def submit(self, kind, env, now=None):
        return decisions.apply(kind, archive=self.archive, history=self.history, rules_path=self.rules,
                               env=env, now=now or self.clock)

    def expect_rejection(self, kind, env):
        before = inventory(self.root)
        with self.assertRaises(ValueError):
            self.submit(kind,env)
        self.assertEqual(before,inventory(self.root))

    def test_new_card_is_sealed_without_discovery_and_next_study_reads_it(self):
        old = self.registry()
        before = inventory(self.root)
        receipt = self.submit("research", self.factor_env)
        state = research.load_state(self.archive)
        program, = state["programs"]
        rel = f"research/diagnostics/{program['id']}.json"
        diagnostic = research.read_sealed(self.archive / rel)
        self.assertEqual(diagnostic["status"], "insufficient_data")
        self.assertEqual(diagnostic["kind"], "retrospective_diagnostic")
        self.assertEqual(receipt["diagnostic"], diagnostic["status"])
        self.assertEqual(receipt["id"], program["id"])
        self.assertEqual(program["discovery"]["research_card"], self.proposal["research_card"])
        self.assertEqual(state["inputs"], old["inputs"])
        self.assertEqual(state["searches"], old["searches"])
        after = inventory(self.root)
        self.assertEqual({k for k,v in after.items() if before.get(k)!=v},
                         {"archive/research/state.json", "archive/"+rel})
        self.assertTrue(before.keys() <= after.keys())
        result = study_reports.factor(self.archive, self.history, self.public, self.root / "result",
                                      self.clock + timedelta(minutes=1), new_scan=False)
        self.assertEqual(result["programs"][0]["historical"], diagnostic)
        self.assertEqual(result["programs"][0]["latest_selection"], [])
        self.assertEqual(result["observations"], [])
        self.assertEqual(research.load_state(self.archive)["inputs"], {})
        self.expect_rejection("research",self.factor_env)

    def test_historical_prices_are_completed_only_and_original_cache_is_untouched(self):
        self.registry()
        a, b = [20261019,100,102,98,101,500], [20261020,103,105,102,103,500]
        cache = self.archive / "research/prices/US.T00.json"
        write_json(cache, {"code":"US.T00","bars":[a,b]})
        write_json(self.history / "us.json", {"stocks":[{"code":"US.T00","bars":[a,b]}]})
        before = cache.read_bytes()
        with patch.object(research_validation, "historical_diagnostic",
                          wraps=research_validation.historical_diagnostic) as diag:
            self.submit("research",self.factor_env)
            self.assertEqual(diag.call_args.args[2]["US.T00"], [a])
        self.assertEqual(cache.read_bytes(),before)

    def test_failed_diagnostic_discards_new_program_and_events(self):
        self.registry()
        with patch.object(research_validation,"historical_diagnostic",side_effect=ValueError("broken")):
            self.expect_rejection("research",self.factor_env)

    def test_rejects_changed_actor_non_dispatch_wrong_ref_and_bad_card(self):
        self.registry()
        for change in [dict(RESEARCH_ACTOR=""), dict(RESEARCH_ACTOR="other"),
                       dict(GITHUB_REPOSITORY_OWNER="someone-else"), dict(GITHUB_TRIGGERING_ACTOR="someone-else"),
                       dict(GITHUB_REF="refs/heads/topic"),dict(GITHUB_EVENT_NAME="schedule"),
                       dict(RESEARCH_PROPOSAL="x"*16001),dict(RESEARCH_PROPOSAL="{}"),
                       dict(RESEARCH_PROPOSAL=json.dumps({**self.proposal,"research_card":None})),
                       dict(RESEARCH_PROPOSAL=json.dumps({**self.proposal,"parent_id":"missing"})),
                       dict(RESEARCH_PROPOSAL=json.dumps({**self.proposal,"unexpected":"x"}))]:
            with self.subTest(change=list(change)):
                self.expect_rejection("research",{**self.factor_env,**change})

    def test_pause_and_reject_only_change_the_requested_factor(self):
        state = self.registry(True)
        self.submit("research",self.factor_env)
        programs = research.load_state(self.archive)["programs"]
        for p, decision in zip(programs, ("pause","reject")):
            env = dict(self.owner, RESEARCH_ACTOR=self.owner["GITHUB_ACTOR"],
                       RESEARCH_PROGRAM=p["id"], RESEARCH_EVIDENCE=p["definition_hash"],
                       RESEARCH_DECISION=decision)
            self.expect_rejection("research", dict(env, RESEARCH_EVIDENCE="stale"))
            self.submit("research",env)
            self.expect_rejection("research",env)
        after = research.load_state(self.archive)
        self.assertEqual([p["status"] for p in after["programs"]],["paused","rejected"])
        self.assertEqual(after["inputs"],state["inputs"])

    def test_factor_approval_revalidates_sealed_evidence_and_never_edits_policy(self):
        state = self.registry(True)
        p = state["programs"][0]
        env = dict(self.owner, RESEARCH_ACTOR=self.owner["GITHUB_ACTOR"], RESEARCH_DECISION="approve",
                   RESEARCH_PROGRAM=p["id"], RESEARCH_EVIDENCE=p["definition_hash"])
        self.expect_rejection("research", env)
        research.checkpoints(state, synthetic_cohorts(p), self.archive, self.start)
        self.assertEqual(p["status"], "review")
        research.save_state(self.archive,state)
        self.expect_rejection("research",env)
        env["RESEARCH_EVIDENCE"] = p["assessments"][0]["hash"]
        original = self.rules.read_bytes()
        self.assertFalse(self.submit("research",env)["policy_changed"])
        self.assertEqual(research.load_state(self.archive)["programs"][0]["status"],"approved")
        self.assertEqual(self.rules.read_bytes(),original)

    def test_stale_lab_decision_fails_and_pause_never_edits_policy(self):
        p = self.trial()
        env = dict(self.lab_env, TRIAL_ID=p["id"], EVIDENCE_HASH=p["definition_hash"], DECISION="pause")
        for change in [dict(DECISION="approve"),dict(DECISION="reject"),dict(TRIAL_ID="missing"),
                       dict(EVIDENCE_HASH="stale"),dict(REVIEW_ACTOR="other")]:
            self.expect_rejection("lab",{**env,**change})
        before = self.rules.read_bytes()
        self.submit("lab",env)
        self.assertEqual(self.rules.read_bytes(),before)
        self.assertEqual(lab.load_state(self.archive)["trials"][0]["status"],"paused")
        self.expect_rejection("lab",env)

    def test_lab_reject_requires_checkpoint_and_preserves_policy(self):
        p = self.trial(ready=True)
        env = dict(self.lab_env, TRIAL_ID=p["id"], DECISION="reject",
                   EVIDENCE_HASH=p["assessments"][0]["hash"])
        before = self.rules.read_bytes()
        self.assertFalse(self.submit("lab",env)["policy_changed"])
        self.assertEqual(self.rules.read_bytes(),before)
        self.assertEqual(lab.load_state(self.archive)["trials"][0]["status"],"rejected")

    def test_lab_approval_only_changes_reviewed_market_override_with_evidence(self):
        p = self.trial(ready=True)
        env = dict(self.lab_env, TRIAL_ID=p["id"], DECISION="approve",
                   EVIDENCE_HASH=p["assessments"][0]["hash"])
        old = json.loads(self.rules.read_bytes())
        self.assertTrue(self.submit("lab",env)["policy_changed"])
        new = json.loads(self.rules.read_bytes())
        changed = new["promotions"][p["root_id"]][p["market"]]
        self.assertEqual(changed["params"],p["params"])
        self.assertEqual(changed["evidence_hash"],env["EVIDENCE_HASH"])
        self.assertEqual(changed["actor"],env["GITHUB_ACTOR"])
        self.assertEqual(new["strategies"],old["strategies"])
        self.assertEqual(lab.load_state(self.archive)["trials"][0]["status"],"approved")
        from scripts.site_approval import reconcile
        self.assertEqual(reconcile(self.archive,self.rules),0)
        self.expect_rejection("lab",env)

    def test_clock_regression_and_unsupported_actions_are_rejected(self):
        self.registry()
        self.submit("research", self.factor_env)
        p = research.load_state(self.archive)["programs"][0]
        env = dict(self.factor_env, RESEARCH_DECISION="pause", RESEARCH_PROGRAM=p["id"],
                   RESEARCH_EVIDENCE=p["definition_hash"])
        prior = inventory(self.root)
        with self.assertRaisesRegex(ValueError, "clock"):
            self.submit("research", env, now=self.start)
        self.assertEqual(inventory(self.root), prior)
        self.expect_rejection("research", dict(env, RESEARCH_DECISION="promote"))

    def test_dual_write_failure_rolls_back_new_approval_and_policy(self):
        p = self.trial(ready=True)
        env = dict(self.lab_env, TRIAL_ID=p["id"], DECISION="approve",
                   EVIDENCE_HASH=p["assessments"][0]["hash"])
        original = Path.replace
        before = inventory(self.root)
        def fail_state(src, dst):
            if src.name == "state.json" and dst == self.archive / "lab/state.json":
                raise OSError("injected")
            return original(src, dst)
        with patch.object(Path, "replace", fail_state), self.assertRaises(OSError):
            self.submit("lab",env)
        self.assertEqual(before,inventory(self.root))

    def test_lab_approval_does_not_survive_corrupt_proof(self):
        p = self.trial(ready=True)
        pin = p["assessments"][0]["hash"]
        write_json(self.archive / "lab/evidence" / (pin+".json"),{"assessment":{}, "cohorts":[]})
        env = dict(self.lab_env, TRIAL_ID=p["id"], DECISION="approve",EVIDENCE_HASH=pin)
        self.expect_rejection("lab",env)


    def test_cloud_intent_waits_for_main_and_can_retry_after_an_interruption(self):
        from scripts.site_approval import reconcile
        p = self.trial(ready=True)
        env = dict(self.lab_env, TRIAL_ID=p["id"], DECISION="approve", EVIDENCE_HASH=p["assessments"][0]["hash"])
        original = self.rules.read_bytes()
        for i in range(2):
            draft = decisions.apply("lab",archive=self.archive,rules_path=self.rules,env=env,
                                    now=self.clock+timedelta(minutes=i),prepare_lab=True)
            self.assertTrue(draft["awaiting_commit"])
            self.assertFalse(draft["policy_changed"])
            staged = self.rules.read_bytes()
            self.assertNotEqual(staged,original)
            # Upload or push failed. A fresh checkout must not claim a changed policy.
            self.rules.write_bytes(original)
            self.assertEqual(reconcile(self.archive,self.rules),0)
            self.assertEqual(lab.load_state(self.archive)["trials"][0]["status"],"review")
        self.rules.write_bytes(staged)
        self.assertEqual(reconcile(self.archive,self.rules),1)
        self.assertEqual(reconcile(self.archive,self.rules),0)
        state=lab.load_state(self.archive)
        self.assertEqual(state["trials"][0]["status"],"approved")
        self.assertEqual(state["events"][-1]["at"],(self.clock+timedelta(minutes=1)).isoformat(timespec="seconds"))
        self.assertEqual(self.rules.read_bytes(),staged)
        self.expect_rejection("lab",env)
        changed = json.loads(staged)
        changed["promotions"][p["root_id"]][p["market"]]["base_params"] = {}
        write_json(self.rules,changed)
        with self.assertRaisesRegex(ValueError,"Missing proof"):
            reconcile(self.archive,self.rules)
        self.rules.write_bytes(staged)
        for file in (self.archive/"lab/approvals").glob("*.json"):
            file.unlink()
        with self.assertRaisesRegex(ValueError,"Missing proof"):
            reconcile(self.archive,self.rules)

    def test_live_config_must_have_matching_owner_receipt_and_terms(self):
        from scripts.site_approval import reconcile
        p = self.trial(ready=True)
        env = dict(self.lab_env, TRIAL_ID=p["id"], DECISION="approve", EVIDENCE_HASH=p["assessments"][0]["hash"])
        decisions.apply("lab",archive=self.archive,rules_path=self.rules,env=env,now=self.clock,prepare_lab=True)
        staged = self.rules.read_bytes()
        state=json.loads(staged)
        state["promotions"][p["root_id"]][p["market"]]["actor"]="someone-else"
        write_json(self.rules,state)
        with self.assertRaises(ValueError):
            reconcile(self.archive,self.rules)
        self.rules.write_bytes(staged)
        next((self.archive/"lab/approvals").glob("*.json")).unlink()
        with self.assertRaises(ValueError):
            reconcile(self.archive,self.rules)
        self.assertEqual(lab.load_state(self.archive)["trials"][0]["status"],"review")

    def test_workflow_requires_verified_archive_before_policy_push(self):
        text=(Path(__file__).resolve().parents[1]/".github/workflows/review-lab.yml").read_text(encoding="utf-8")
        self.assertLess(text.index("lab --prepare-lab"),text.index("actions/upload-artifact@"))
        self.assertLess(text.index("actions/upload-artifact@"),text.index("scripts.site_restore --verify-upload"))
        self.assertLess(text.index("scripts.site_restore --verify-upload"),text.index("git push origin HEAD:main"))
        self.assertEqual(text.count("git push"),1)
        self.assertIn("git commit --only", text)
