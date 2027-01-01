"""Daily stage for the two prospective accounts. Retain the last verified publication on failure."""
import argparse
from datetime import datetime, timezone
import os
from pathlib import Path
import shutil

from screener.tracking import ARCHIVE_DIR, TRACKING_OUT, read_archives, instant
from scripts.site_atomic import write
from scripts import oversold_forward as study
from scripts.oversold_inputs import Quotes
from scripts.verify_oversold import verify

PREVIOUS = Path(".published/data")
DATA = TRACKING_OUT.parent


def note(message):
    print(message, flush=True)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a",encoding="utf-8") as stream:
            stream.write(message+"\n\n")


def carry(previous=PREVIOUS, data=DATA):
    old = previous / study.FILE
    if old.is_file():
        verify(study.read(old))
        data.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(old, data / study.FILE)
        note("沿用上次验过的超跌模拟表，未填入新成绩。")


def run(mode, archive=ARCHIVE_DIR, previous=PREVIOUS, data=DATA, *,
        factory=lambda through:Quotes(through,seconds=380,use_public_copy=True),
        clock=lambda:datetime.now(timezone.utc)):
    records = read_archives(archive)
    state = study.load_state(archive, previous, records)
    tracking = study.read(data / "tracking.json")
    previous_ids = {t["id"] for t in study.read(previous/"tracking.json")["archives"]}
    through = tracking["settled_through"]["US"]
    if through != study.closed_at(instant(tracking["generated_at"])) or through > study.closed_at(clock()):
        raise ValueError("Forward date mismatch")
    if state["attempts"] and state["attempts"][-1]["through"] > through:
        raise ValueError("Backward calendar")
    if mode == "scan":
        fresh = [r for r in records if r["provenance"] == "prospective" and r["id"] not in previous_ids]
        if not fresh or fresh[-1]["id"] != tracking["archives"][-1]["id"]:
            raise ValueError("No new validated source")
        from scripts.site_market import accepted
        if "US" not in accepted(fresh[-1]):
            mode = "failed"
            note("美股没有通过本次扫描，超跌账户仅跟踪旧名单。")
    quotes = factory(through)
    from scripts.oversold_marks import legacy_report
    prior_mark = legacy_report(previous,state,through)
    report = study.update(state,records,previous_ids,mode,quotes,clock,through,legacy=prior_mark)
    if prior_mark is not None:
        note('本次沿用可与当日首次观察逐项核对的原始估值。')
    if report.get('opening_checks'):
        note(f"超跌模拟有 {len(report['opening_checks'])} 个区间的入场价差异需要复核。")
    verify(report)
    if (previous / study.FILE).is_file():
        old = study.read(previous / study.FILE)
        for key,v in old["accounts"].items():
            for before,after in zip(v["periods"], report["accounts"][key]["periods"]):
                if before["state"]=="closed" and before!=after:
                    raise ValueError("Settled forward period would be revised")
    write(archive/study.STATE,study.seal(state),root=archive)
    write(data/study.FILE,report,root=data)
    verify(study.read(data/study.FILE))
    # This cache is one-way. No chart can add a quote or trade to either ledger.
    if getattr(quotes, "charts", None):
        try:
            from scripts.export_chart_history import cache_forward_charts
            count = cache_forward_charts(archive, report, tracking["securities"], quotes.charts)
            print("Reused closed chart series from paper quotes:", count)
        except (KeyError, OSError, ValueError, TypeError, IndexError) as exc:
            print("::warning::Optional paper chart cache unavailable:", type(exc).__name__)
    last = report["signals"][-1] if report["signals"] else None
    warning = report["attempts"][-1]["status"] in ("rejected","stale")
    if last and mode=="scan":
        counts = [len(last[k]) if last[k] is not None else "资料待核" for k in ("base","steady","combo")]
        note(f"美股超跌模拟 · 参考收盘 {last['signal']}，最早开盘 {last['entry']}。"
             f"完整候选 {last['candidate_count']} 只，原版、企稳、组合分别为 {counts[0]}、{counts[1]}、{counts[2]}。"
             f" 股票列表来源 {last['source']}。")
        warning |= any(last[k] is None for k in ("steady","combo"))
    note(f"本次模拟状态 {report['attempts'][-1]['status']}。累计 {len(state['signals'])} 份真实名单。"
         f" 已结算的独立价格区间 {len(state['prices'])} 个。正式选股和研究报告未改动。")
    if warning or any(z["unknown"] for z in report["accounts"].values()):
        print("::warning::Some forward decisions or price comparisons are unavailable. See the shadow page.")
    return report


def check_feed():
    # Exercise the exact production data path without placing test tickers in the ledger.
    now = datetime.now(timezone.utc)
    end = study.closed_at(now)
    q = Quotes(end, seconds=240, use_public_copy=True)
    try:
        days = [study.offset(end, -j) for j in range(20,-1,-1)]
        flat = {d:(1.,1.) for d in [study.offset(end,-21),*days]}
        for code,expected in (("US.AAPL","0000320193"),("US.GOOG","0001652044")):
            status = q.filing(code,days,flat,flat)
            evidence = q.filing_evidence.get(code,{})
            if status not in ("pass","warning_filing") or evidence.get("cik")!=expected:
                raise ValueError("Incomplete disclosure data")
            print("Disclosure check", code, status, evidence["source"], evidence.get("coverage","direct"))
        note("公告数据检查通过。已独立核对公司代码、定期财报和近期公告，未将测试股票加入选股。")
        return True
    except Exception as exc:
        print("::warning::Filing feed verification unavailable:", type(exc).__name__)
        note("本次公告数据检查未通过。需要风险公告且无法核实时，组合版停止判定。")
        return False


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode",choices=("scan","settle","failed","carry","probe"))
    args = parser.parse_args()
    if args.mode=="carry":
        carry()
    elif args.mode=="probe":
        raise SystemExit(0 if check_feed() else 1)
    else:
        run(args.mode)
