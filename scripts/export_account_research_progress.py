"""Project accepted account research into the public progress snapshot.

Run in the research workspace; no new price requests, signals or trades. Activity
is supplied by the owning conversation after an actual progress observation.
"""
from pathlib import Path
from datetime import datetime, timezone, timedelta
import argparse, hashlib, json, math, re, shutil, subprocess, sys

ROOT=Path(__file__).resolve().parents[1]
TEAM=ROOT/'reports/hk-strategy-team-20261112'
MINING=ROOT/'reports/factor-mining-resume-20261117'
SGOV_PACKET=ROOT/'reports/us-sgov-paper-owner-20261117-v140'
DIVERSIFIED_RECEIPT=MINING/'paper-continuation-20261118-v179/ROOT-CONTINUATION-v1.json'
FORM4_RECEIPT=MINING/'acceptance/FORM4-v219-v220-ROOT-v1.json'
FORM4_ANNUAL_RECEIPT=MINING/'acceptance/FORM4-v222-ROOT-v1.json'
FORM4_AUDIT_RECEIPT=MINING/'acceptance/FORM4-v224-ROOT-v1.json'
FORM4_FINAL_RECEIPT=MINING/'acceptance/FORM4-v226-v227-ROOT-v1.json'
MERGER_RECEIPT=MINING/'acceptance/US-CASH-MERGER-v230-v232-ROOT-v1.json'
CIVITAS_RECEIPT=MINING/'acceptance/US-CASH-MERGER-CIVITAS-NO-OPEN-v1.json'
MERGER_EXECUTION_CHECKS=MINING/'acceptance/US-MERGER-EXECUTION-CHECKS-v1.json'
MERGER_REVIEW_RECEIPT=MINING/'acceptance/US-MERGER-v234-v236-ROOT-v1.json'
MERGER_CLOSEOUT_RECEIPT=MINING/'acceptance/US-MERGER-v242-v244-ROOT-v1.json'
MERGER_STRESS_RECEIPT=MINING/'acceptance/US-MERGER-v247-v249-ROOT-v1.json'
PDBC_PREFLIGHT_RECEIPT=MINING/'acceptance/PDBC-2015-v245-ROOT-v1.json'
IEF_PREFLIGHT_RECEIPT=MINING/'acceptance/IEF-FOMC-v250-v252-ROOT-v1.json'
IEF_RESULT_RECEIPT=MINING/'acceptance/IEF-ACCOUNT-v257-v258-ROOT-v1.json'
SOUTHBOUND_RECEIPT=MINING/'acceptance/HK-SOUTHBOUND-v262-v265-ROOT-v1.json'
SOUTHBOUND_MARCH_RECEIPT=MINING/'acceptance/HK-CONNECT-MARCH-v266-v268-v271-ROOT-v1.json'
ISSUER_TENDER_RECEIPT=MINING/'acceptance/US-ISSUER-TENDER-v269-v270-ROOT-v1.json'
HK_CONTROL_CLOSEOUT=MINING/'acceptance/HK-CONNECT-CONTROL-CLOSEOUT-v272-v276-ROOT-v1.json'
TENDER_CLOSEOUT=MINING/'acceptance/US-ISSUER-TENDER-v274-v275-ROOT-v1.json'
HK_NOV19_RECEIPT=MINING/'paper-nov19-20261119/ROOT-HK-CONTINUATION-v1.json'
TENDER_COVERAGE=MINING/'acceptance/US-ISSUER-TENDER-COVERAGE-v277-v279-ROOT-v1.json'
TENDER_EXECUTION=MINING/'acceptance/US-ISSUER-TENDER-EXECUTION-v279-ROOT-v1.json'
TENDER_BROKER=MINING/'acceptance/US-ISSUER-TENDER-BROKER-FIRST-v283-ROOT-v1.json'
OUT=ROOT/'portfolio-board/public/research-progress'
def read(path):return json.loads(path.read_text(encoding='utf-8-sig'))
def digest(path):
    with path.open('rb') as source:
        block = source.read(256 * 1024)
        checksum = hashlib.sha256(block)
        if len(block) == 256 * 1024:
            for block in iter(lambda: source.read(256 * 1024), b''):
                checksum.update(block)
    return checksum.hexdigest()
def clean(text):return re.sub(r'\[([^\]]+)\]\([^)]+\)',r'\1',text).replace('`','').replace('**','').strip()


def merger_projection():
    if not MERGER_RECEIPT.exists():
        return None
    accepted=read(MERGER_RECEIPT)
    assert accepted['pins']
    for name,sha in accepted['pins'].items():
        path=(ROOT/name).resolve()
        assert path.is_relative_to(ROOT) and digest(path)==sha,name
    result=accepted['site_merger']
    assert result['state']=='SOURCE_SCREEN_INCOMPLETE' and result['return_tests']==0
    assert result['q4_proxy']+result['q1_proxy']==result['proxy_roster']
    assert result['proxy_classified']+result['proxy_open']==result['proxy_roster']
    assert result['proxy_roster']==result['proxy_available']
    assert result['vote_union_docs']>=result['vote_union_accessions']
    assert result['vote_union_docs']<=result['vote_merger_docs']+result['vote_acquisition_docs']
    assert all(re.fullmatch(r'https://www\.sec\.gov/[^\s]+',url) for url in result.get('links',{}).values())
    return result


def civitas_projection():
    if not CIVITAS_RECEIPT.exists():
        return None
    accepted=read(CIVITAS_RECEIPT)
    assert accepted['decision']=='CONFIRMED_NO_NEXT_REGULAR_OPEN_CIVITAS_SOLUTIONS'
    assert accepted['economic_tests']==0 and accepted['pins']
    for name,sha in accepted['pins'].items():
        path=(ROOT/name).resolve()
        assert path.is_relative_to(ROOT) and digest(path)==sha,name
    return {key:accepted[key] for key in ('symbol','public_shareholder_approval_date',
        'next_scheduled_open','proof_exchange_source')}


def merger_cost_projection():
    if not MERGER_EXECUTION_CHECKS.exists():
        return None
    record=read(MERGER_EXECUTION_CHECKS)
    assert record['decision']=='ACCEPT_MERGER_EXECUTION_CHECKS_ONLY' and record['pins']
    for name,expected in record['pins'].items():
        path=(ROOT/name).resolve()
        assert path.is_relative_to(ROOT) and digest(path)==expected,name
    result=record['site_merger_execution']
    assert result['substantive_exchange_exhibits']+result['placeholder_exhibits']==result['ordinary_terminal_filings']
    assert result['full_backtests']==0
    assert [r['hkd'] for r in result['tiers']]==[10000,20000,30000]
    return result


def merger_review_projection():
    if not MERGER_REVIEW_RECEIPT.exists():
        return None
    record=read(MERGER_REVIEW_RECEIPT)
    assert record['decision']=='ACCEPT_PROXY_CLASSIFICATION_AND_VOTE_RETRIEVAL_PROGRESS_ONLY' and record['pins']
    for name,expected in record['pins'].items():
        path=(ROOT/name).resolve()
        assert path.is_relative_to(ROOT) and digest(path)==expected,name
    keys=('proxy_document_classifications_total','proxy_residual_reviewed','remaining_vote_documents_retrieved',
        'remaining_vote_documents_classified','remaining_vote_only_routed','negative_fee_floor_scenarios',
        'near_zero_positive_fee_floor_scenarios','fee_floor_capital_scenarios')
    result={key:record[key] for key in keys}
    if MERGER_CLOSEOUT_RECEIPT.exists():
        closeout=read(MERGER_CLOSEOUT_RECEIPT)
        assert closeout['decision']=='ENUMERATED_VOTES_RECONCILED_EXECUTION_INCOMPLETE' and closeout['pins']
        for name,expected in closeout['pins'].items():
            path=(ROOT/name).resolve()
            assert path.is_relative_to(ROOT) and digest(path)==expected,name
        assert closeout['portfolio_economic_tests']==0 and closeout['new_qualified_after_v231']==0
        assert closeout['reviewed_inc_v236']+closeout['remaining_in_v236_queue']==result['remaining_vote_documents_retrieved']
        result['remaining_vote_documents_classified']=closeout['reviewed_inc_v236']
        result['remaining_vote_only_routed']=closeout['remaining_in_v236_queue']
        public_fields=('pacb_exit_quote_observations','pacb_ftc_case','idti_open_display_usd','idti_exchange_notice')
        result['closeout']={key:closeout[key] for key in public_fields}
    return result


def pdbc_preflight_projection():
    if not PDBC_PREFLIGHT_RECEIPT.exists():
        return None
    receipt=read(PDBC_PREFLIGHT_RECEIPT)
    assert receipt['decision']=='NO_ADVANCE_UNFILTERED_FULL_EXPOSURE' and receipt['pins']
    for name,expected in receipt['pins'].items():
        path=(ROOT/name).resolve()
        assert path.is_relative_to(ROOT) and digest(path)==expected,name
    assert receipt['account_backtests']==0
    assert [row['capital_hkd'] for row in receipt['tiers']]==[10000,20000,30000]
    return receipt


def merger_stress_projection():
    if not MERGER_STRESS_RECEIPT.exists():
        return None
    receipt=read(MERGER_STRESS_RECEIPT)
    assert receipt['decision']=='REJECT_FULL_EXPOSURE_IN_FAILURE_CONTROL_CONTINUE_OTHER_MECHANISMS' and receipt['pins']
    for path,expected in receipt['pins'].items():
        source=(ROOT/path).resolve()
        assert source.is_relative_to(ROOT) and digest(source)==expected,path
    assert receipt['verified_single_case_scenarios']==36 and receipt['verified_capacity_rows']==216
    assert receipt['portfolio_backtests']==receipt['actual_orders']==0
    stress=receipt['site_merger_stress']
    assert [row['capital'] for row in stress['tier_hkd']]==[10000,20000,30000]
    assert all(len(row['scenario_losses'])==3 for row in stress['tier_hkd'])
    return stress


def ief_result_projection():
    if not IEF_RESULT_RECEIPT.exists():
        return None
    receipt=read(IEF_RESULT_RECEIPT)
    assert receipt['decision']=='REJECT_FIXED_CUT_TIMING_FOR_PROMOTION' and receipt['pins']
    for path,expected in receipt['pins'].items():
        source=(ROOT/path).resolve()
        assert source.is_relative_to(ROOT) and digest(source)==expected,path
    result=receipt['site_ief_account']
    assert result['negative_matched_scenarios']==result['scenario_count']==24
    assert result['matched_pairs']==9 and result['forward_observations']==0
    assert [row['capital'] for row in result['base_and_pressure']]==[10000,20000,30000]
    return result


def southbound_projection():
    if not SOUTHBOUND_RECEIPT.exists():
        return None
    receipt=read(SOUTHBOUND_RECEIPT)
    assert receipt['decision']=='SOURCE_AND_COST_CHECKED_AWAITING_CONTROL' and receipt['pins']
    for name,expected in receipt['pins'].items():
        path=(ROOT/name).resolve()
        assert path.is_relative_to(ROOT) and digest(path)==expected,name
    result=receipt['site_southbound']
    assert result['qualified_pairs']==result['return_tests']==0
    assert [row['code'] for row in result['samples']]==['HK.06603','HK.02661']
    if SOUTHBOUND_MARCH_RECEIPT.exists():
        march=read(SOUTHBOUND_MARCH_RECEIPT)
        assert march['decision']=='FOUR_REMAINING_WITHOUT_POINT_IN_TIME_INDUSTRY_SIZE_FREE_FLOAT'
        assert march['qualified_pairs']==march['return_tests']==0 and march['pins']
        for name,expected in march['pins'].items():
            path=(ROOT/name).resolve()
            assert path.is_relative_to(ROOT) and digest(path)==expected,name
        result['march_controls']={key:march[key] for key in ('initial_candidates','both_routes_buy_unchanged',
            'both_routes_not_buy_unchanged','age_pass','turnover_pass','remaining','turnover')}
    if HK_CONTROL_CLOSEOUT.exists():
        end=read(HK_CONTROL_CLOSEOUT)
        assert end['decision']=='NO_MATCH_AT_FIXED_GATES' and end['qualified_pairs']==end['return_tests']==0
        assert all(digest(ROOT/path)==expected for path,expected in end['pins'].items())
        result['control_closeout']={k:end[k] for k in ('march_classification','september_classification','september_ratio','september_limit')}
    return result


def form4_projection():
    if not FORM4_RECEIPT.exists():
        return None
    accepted=read(FORM4_RECEIPT)
    assert accepted['decision']=='ACCEPT_SOURCE_PILOT_ONLY_NO_ELIGIBLE_PUBLIC_MARKET_BUY' and accepted['pins']
    for name,sha in accepted['pins'].items():
        path=(ROOT/name).resolve()
        assert path.is_relative_to(ROOT) and digest(path)==sha,name
    result=accepted['site_form4']
    assert result['forms_4']+result['amendments']==result['filings']
    assert result['explicit_public_market_purchase_rows']+result['unknown_buy_venue']==result['purchases_coded']
    assert result['explicit_public_market_purchase_rows']==result['actual_return_tests']==0
    if FORM4_ANNUAL_RECEIPT.exists():
        annual=read(FORM4_ANNUAL_RECEIPT)
        assert annual['decision']=='ACCEPT_2018_FORM4_STRUCTURE_ONLY' and annual['pins']
        for name,sha in annual['pins'].items():
            path=(ROOT/name).resolve()
            assert path.is_relative_to(ROOT) and digest(path)==sha,name
        assert annual['form_4']+annual['amendments']==annual['filings']
        assert annual['candidate_venue_unqualified']==annual['structure_rows']
        assert annual['explicit_public_market_footnotes']==annual['actual_return_tests']==0
        result['annual']={k:annual[k] for k in (
            'filings','issuers','structure_rows','structure_filings','structure_issuer_days',
            'dividend_reinvestment_hints','explicit_public_market_footnotes','actual_return_tests')}
        if FORM4_AUDIT_RECEIPT.exists():
            audit=read(FORM4_AUDIT_RECEIPT)
            assert audit['decision']=='ACCEPT_PURPOSIVE_ATTACHMENT_AUDIT_ONLY' and audit['pins']
            for name,sha in audit['pins'].items():
                path=(ROOT/name).resolve()
                assert path.is_relative_to(ROOT) and digest(path)==sha,name
            categories=('automatic_dividend_reinvestment_rows','prearranged_plan_purchase_rows',
                        'direction_conflict_rows','other_paid_acquisition_rows')
            assert sum(audit[key] for key in categories)==audit['rows_reviewed']
            assert audit['explicit_public_market_rows']==audit['actual_return_tests']==0
            result['annual']['attachment_audit']={k:audit[k] for k in (
                'original_filings_reviewed','rows_reviewed',*categories,'explicit_public_market_rows')}
            if FORM4_FINAL_RECEIPT.exists():
                final=read(FORM4_FINAL_RECEIPT)
                assert final['decision']=='SOURCE_INSUFFICIENT_FOR_STRICT_OPEN_MARKET_EVENT_TEST' and final['pins']
                assert final['goal_status']=='ACTIVE' and final['stable_profitability_proven'] is False
                for name,sha in final['pins'].items():
                    path=(ROOT/name).resolve()
                    assert path.is_relative_to(ROOT) and digest(path)==sha,name
                summary=final['site_form4_final']
                assert summary['candidate_filings']==annual['structure_filings']
                assert summary['candidate_rows']==annual['structure_rows']
                assert summary['original_filings_reviewed']+summary['missing_original_filings']==summary['candidate_filings']
                assert summary['rows_reviewed']+summary['missing_original_rows']==summary['candidate_rows']
                assert len(set(final['missing_accessions']))==summary['missing_original_filings']
                assert sum(summary[key] for key in categories)==summary['rows_reviewed']
                assert summary['explicit_public_market_rows']==summary['actual_return_tests']==0
                result['annual']['final_review']=summary
    return result


def filing_event_projection():
    source_path=MINING/'acceptance/FILING-SOURCE-v208-v210-ROOT-v1.json'
    event_path=MINING/'acceptance/FILING-EVENT-v211-ROOT-v1.json'
    if not source_path.exists():return None
    def checked(path,expected):
        record=read(path)
        assert record['decision']==expected and record['pins'] and not record.get('TEST_ONLY')
        for name,h in record['pins'].items():
            local=(ROOT/name).resolve()
            assert local.is_relative_to(ROOT) and digest(local)==h,name
        return record
    source=checked(source_path,'ACCEPT_EIGHT_FIXED_EDGAR_SOURCE_CELLS_ONLY')
    fact_path=ROOT/'reports/us-filing-coverage-20261119-v210/FACTS.json'
    assert fact_path.relative_to(ROOT).as_posix() in source['pins']
    facts=read(fact_path)['facts']
    cells=[{k:r[k] for k in ('issuer','year','accepted_et','official_index','eps_change')} for r in facts]
    assert len(cells)==8 and all(r['official_index'].startswith('https://www.sec.gov/Archives/') for r in cells)
    event=None
    comparison=None
    if event_path.exists():
        review=checked(event_path,'ACCEPT_EIGHT_CELL_EVENT_DIAGNOSTIC_ONLY')
        assert review['goal_status']=='ACTIVE' and review['stable_profitability_proven'] is False
        event=review['site_filing_event']
        assert event['net_account_hkd'] is None and event['real_orders']==0 and event['horizon_sessions']==20
        assert {(r['issuer'],str(r['year'])) for r in event['rows']}=={(r['issuer'],str(r['year'])) for r in cells}
        comparison_path=MINING/'acceptance/FILING-EVENT-v211-EQUAL-OPPORTUNITY.json'
        if comparison_path.exists():
            supplement=read(comparison_path)
            assert supplement['source_sha256']==digest(event_path) and supplement['denominator']==len(cells)
            assert supplement['skip_assumed_cash_return_pct']==0
            comparison=next(r for r in supplement['rows'] if r['round_trip_cost_pct']==.5)
    expansion=None
    expansion_source=MINING/'acceptance/FILING-SOURCE-v212-ROOT-v1.json'
    expansion_review=MINING/'acceptance/FILING-EVENT-v214-ROOT-v1.json'
    if event and expansion_review.exists():
        acceptance=read(expansion_review); source48=read(expansion_source)
        result_path=ROOT/'reports/us-filing-expanded-screen-20261119-v214/RESULT.json'
        assert acceptance['pins'][result_path.relative_to(ROOT).as_posix()]==digest(result_path)
        for pinset in (acceptance['pins'],source48['pins']):
            for name,sha in pinset.items():
                path=(ROOT/name).resolve(); assert path.is_relative_to(ROOT) and digest(path)==sha,name
        assert source48['qualified']==source48['planned']==48 and source48['independent_sample_matches']==source48['independent_sample_size']==8
        result=read(result_path); summary=result['primary']
        assert acceptance['decision']=='REJECT_EPS_GROWTH_ONLY_AS_A_BUY_FILTER_IN_THIS_FOUR_ISSUER_EXPANSION' and all(acceptance[name]==result[name] for name in ('primary','by_year','concentration_positive','overlap_all'))
        assert summary['planned']==summary['stock_priced']==summary['peer_comparable']==48
        assert result['new_account_runs']==result['IC_trials']==result['actual_orders']==0 and result['stable_profitability_proven'] is False
        years=[dict(year=int(y),priced=s['stock_priced'],positive=s['positive_priced'],**s['same_opportunity_costs']['50']) for y,s in sorted(result['by_year'].items())]
        expansion=dict(planned=summary['planned'],priced=summary['stock_priced'],positive=summary['positive_priced'],years=years,
                       cost50=summary['same_opportunity_costs']['50'],positive_peer_bp=summary['positive_mean_excess_bp'],
                       other_peer_bp=summary['nonpositive_mean_excess_bp'],leave_best_peer_bp=result['concentration_positive']['mean_omitting_best_bp'],
                       overlap=result['overlap_all']['max_simultaneous'])
    return dict(sources=cells,expansion=expansion,result=event,equal_opportunity=comparison,event_tests=int(event is not None),
                source_files=source['source_files_verified'],confirmed_first_public_minutes=source['confirmed_first_public_minutes'])


def november18_attribution():
    folder=MINING/'paper-nov18-20261119'
    note=folder/'FIRST-DAY-ATTRIBUTION.md'
    if not note.exists():return []
    arms=read(folder/'ROOT-CONTINUATION-v1.json')['site_diversified_paper']['arms']
    rows=[]
    for line in note.read_text('utf-8').splitlines():
        if not re.match(r'^\| (20000|30000) \|',line):continue
        capital,cost,fx,move,slip,fee,net=[c.strip().replace('**','') for c in line.strip('|').split('|')]
        match=next(a for a in arms if a['capital_hkd']==int(capital) and a['cost']=={'基础':'base','压力':'pressure'}[cost])
        assert match['net_hkd']==net and abs(sum(map(float,[fx,move,slip,fee]))-float(net))<.021
        rows.append(dict(capital=capital,cost=cost,fx=fx,move=move,slip=slip,fee=fee,net=net))
    assert len(rows)==4
    return rows

def accepted_us_factor_reports():
    """Read root-reviewed fixed rejections, including thin-runner outputs."""
    accepted=[]
    specs=[('us-intraday-persistence-owner-20261117-v141','US-INTRADAY-v141-ROOT-REVIEW-v1.json','PROTOCOL-v1.json',False),
           ('us-max-lottery-owner-20261117-v145','MAX-v145-ROOT-REVIEW-v1.json','PROTOCOL-v1.json',False),
           ('us-dividend-yield-owner-20261118-v147','DIVIDEND-YIELD-v147-ROOT-REVIEW-v1.json','PROTOCOL-v1.json',False),
           ('us-next-factor-preparation-owner-20261118-v151','RESIDUAL-v151-ROOT-REVIEW-v1.json','NEXT-PROTOCOL-v1.json',True)]
    for folder,review_name,protocol_name,thin in specs:
        review_path=MINING/'acceptance'/review_name
        if thin and not review_path.exists():continue
        base=ROOT/'reports'/folder;result=read(base/'RESULT-v1.json');protocol=read(base/protocol_name)
        review=read(review_path)
        assert review['decision']=='ACCEPT_FIXED_TRAINING_REJECTION_NOT_GLOBAL_MECHANISM_FAILURE'
        assert not result['validation_or_test_opened']
        if thin:
            manifest=read(base/'OUTPUT-MANIFEST-v1.json')
            assert result['status']=='COMPUTED_PENDING_INDEPENDENT_REVIEW' and result['net_account_profit'] is None
            assert manifest['candidate_signal_trials']==protocol['planned_unique_signals']==1
            assert manifest['fixed_horizon_trials']==len(protocol['horizons'])==2
            assert manifest['files_sha256']['RESULT-v1.json']==digest(base/'RESULT-v1.json')
            assert manifest['files_sha256'][protocol_name]==digest(base/protocol_name)
            assert not manifest['post2019_prices_used'] and not any(manifest['training_gate_pass'].values())
            assert review['sign_or_window_rescues']==0
        else:
            assert result['status']=='FIXED_HYPOTHESIS_NOT_SUPPORTED_BY_TRAINING_SCREEN' and result['account_net_profit'] is None
            assert result['trial_accounting']['unique_signals']==protocol['new_unique_signals']==1
            assert result['trial_accounting']['fixed_horizons']==len(protocol['horizons'])==2
            assert result['trial_accounting']['sign_or_window_rescues']==0
        assert sorted(map(int,result['training']))==sorted(protocol['horizons'])
        assert all(not r['decision']['pass_training_diagnostic'] for r in result['training'].values())
        verification=review['root_executed_verify'] if isinstance(review['root_executed_verify'],dict) else read(MINING/'acceptance'/review['root_executed_verify'])['stdout']
        assert verification['files_written']==0
        if thin:
            assert verification['status']=='REAL_TRAINING_REPRODUCED_WITH_SCOPED_EDGE_CONTRACT_FINDING'
            assert verification['real_training_numeric_review_passed'] and verification['ties']['gate_checks_unchanged']
            assert verification['actual_training_nonfinite_computed_returns']==0
            assert all(not x['fixed_training_rejection_affected'] for x in verification['contract_probes']['edge_contract_findings'])
        else:assert verification['status'].startswith('PASS_READ_ONLY')
        assert verification['result_sha256']==digest(base/'RESULT-v1.json')
        assert verification['protocol_sha256']==digest(base/protocol_name)
        if not thin:assert verification['protocol_sha256']==result['protocol_sha256']
        accepted.append((result,protocol))
    return accepted


def new_factor_research():
    """Project frozen reports; signal counts exclude stages, controls and templates."""
    original=read(MINING/'RESULT-v1.json')
    corrected=read(MINING/'calendar-correction-v2/RESULT.json')
    liquidity=read(ROOT/'reports/hk-liquidity-factor-owner-20261117-v130/RESULT-v1.json')
    anchor=read(ROOT/'reports/us-anchor-factor-owner-20261117-v132/RESULT-v1.json')
    assert corrected['correction_only'] and corrected['h20_rerun'] is False
    assert liquidity['unique_new_signals']==anchor['unique_new_signals']==1
    assert liquidity['maximum_horizon_trials']==anchor['maximum_horizon_trials']==2
    assert anchor['source_integrity']=='FAILED_EXISTING_US_HISTORY_NOT_SPLIT_CONSISTENT'
    assert all(not r['decision']['pass'] for r in liquidity['results']+anchor['results'])

    def fip_row(row,label):
        return dict(horizon=row['horizon'],split=label,period=f"{row['start']} — {row['end']}",
                    rank_ic=row['ic']['mean'],hac_t=row['ic']['t'],p_value=row['ic']['p_two_sided'],
                    p_label='双侧p',top_excess_bp=row['group_means']['top_excess']*10000)
    fip=[fip_row(r,{'train':'训练','validation':'验证'}[r['split']]) for r in original['metrics']
         if r['name']=='sign_persistence_126_skip21' and r['split'] in ['train','validation'] and
         (r['horizon']==5 or r['horizon']==20 and r['split']=='validation')]
    later=next(r for r in corrected['metrics'] if r['name']=='sign_persistence_126_skip21')
    fip.insert(2,fip_row(later,'已见后段 · 日历修正'))

    def trained_rows(result):
        rows=[]
        for r in result['results']:
            ic=r['metrics']['inference']['rank_ic']
            rows.append(dict(horizon=r['horizon'],split='训练',period=' — '.join(r['bounds']),
                             rank_ic=ic['mean'],hac_t=ic['t'],
                             p_value=r['decision']['p_bonferroni_this_batch_only'],p_label='两期限批内p',
                             top_excess_bp=r['metrics']['means']['top_excess']*10000))
        return rows

    report=dict(new_net_account_candidates=0,
        scope='港股和美股个股、普通非杠杆ETF；1万／2万／3万港币分别核验。',
        note='信号与预定期限按已验收来源去重计数；日历修正、来源核验和评价协议不增加因子试验。',
        limitations='各批次股票池、可评价集合和期间不同，不能直接横比IC来断言增量优势。已见历史不是新盲测；批内p校正不覆盖整个研究过程的选择偏差。',
        items=[
            dict(id='sign_persistence_126_skip21',name='港股 · 平滑动量',status='clue',status_label='统计线索，净账户未知',
                horizons=[5,20],formula=read(MINING/'PROTOCOL-v1.json')['formula'],
                diagnostics=fip,account_net_hkd=None,account_max_drawdown_pct=None,
                conclusion='5日已见后段RankIC 0.03354，但最高组相对该因子自身可评价池的毛差只有+0.047bp；2025年IC仅0.00357。20日已在验证段失败，未重新打开。',
                limitation='两停市日已修正；不是556股共同基准。组均值未计整手、费用或分派现金，不能解释为个人净利。',
                next='保留统计线索，暂不优先扩展账户；不调方向或期限救结果。'),
            dict(id=liquidity['candidate'],name='港股 · 异常放量价格压力反转',status='rejected',status_label='两期限训练淘汰',
                horizons=[5,20],formula='−mean(r × max(log(V / 前20日均量), 0), 最近5会话)',
                diagnostics=trained_rows(liquidity),account_net_hkd=None,account_max_drawdown_pct=None,
                conclusion='5日RankIC 0.01358，两期限批内p 0.05050，未过预定门槛；20日也失败。两个期限均在训练停止，未打开验证或后段。',
                limitation='最高组毛差不等于可执行账户利润；换手、整手和最低费用尚未完成账户验证。',
                next='关闭此固定公式，继续不同机制；不改阈值补救接近边界的p值。'),
            dict(id=anchor['candidate'],name='美股 · 252会话收盘高点锚定',status='source_blocked',status_label='源阻断，训练诊断未通过',
                horizons=[20,60],formula='close[T] / max(close[T−251:T]) − 1',
                diagnostics=trained_rows(anchor),account_net_hkd=None,account_max_drawdown_pct=None,
                conclusion='20／60日RankIC 0.01863／0.03772，但HAC t仅0.698／0.979。旧SinaUS缓存保留拆股阶跃，这些仅是存储价格诊断，不能当可靠经济收益。',
                limitation='700只现存池不是历史成分；账户净利润、回撤与本金适配未知。验证与后段未打开。',
                next='先核显式拆股及毛现金字段的小样本源资格，保留本版和旧结果。')])
    metadata={
        'us_intraday_log_strength_20':dict(name='美股 · 20会话日内强度延续',
            conclusion='20／60日RankIC 0.01149／0.02819，HAC t仅0.626／1.585。前组相对同池毛权益差为正，但两个固定期限均未过训练门槛。'),
        'us_negative_max_gross_close_return_20':dict(name='美股 · 低MAX极端收益回避',
            conclusion='20／60日RankIC −0.05701／−0.06330；低MAX前组相对同池毛权益差 −55.47／−105.64bp。h20双侧p过线是反方向关联，不支持冻结的低MAX优先方向。'),
        'us_trailing_gross_cash_yield_252':dict(name='美股 · 252会话毛现金股息率',
            conclusion='20／60日RankIC −0.075076／−0.123738；高股息率前组相对同池毛权益差 −33.38／−107.97bp。双侧显著为反方向，不支持冻结的高者优先方向；净账户未知。'),
        'us_single_proxy_predictive_residual_momentum_252_60':dict(name='美股 · 单代理残差趋势',
            conclusion='20／60日RankIC +0.02325／−0.00186，HAC t仅1.089／−0.067；前组相对同池毛权益差 +24.65／+54.16bp。两个期限均未通过冻结训练闸，毛差不是可执行净利润。')}
    for result,protocol in accepted_us_factor_reports():
        meta=metadata[result['candidate']]
        diagnostics=[]
        for h in protocol['horizons']:
            row=result['training'][str(h)];ic=row['inference']['rank_ic']
            diagnostics.append(dict(horizon=h,split='固定训练 · 毛权益诊断',period=' — '.join(protocol['training']),
                rank_ic=ic['mean'],hac_t=ic['t'],p_value=row['decision']['p_bonferroni_two_horizons_only'],
                p_label='两期限批内p',top_excess_bp=row['means']['top_excess']*10000,measure='gross_rights'))
        item=dict(id=result['candidate'],name=meta['name'],
            status='rejected',status_label='固定方向双期限筛退',horizons=protocol['horizons'],formula=protocol['formula'],
            diagnostics=diagnostics,account_net_hkd=None,account_max_drawdown_pct=None,
            conclusion=meta['conclusion'],
            limitation='只限40只当前大型股便利样本，日截面39—40只；毛除息权益不是可用现金或净账户。没有打开2020+，不代表全球机制失效。',
            next='固定失败保留；不翻方向、改窗口或挑年份补救，账户净利与本金适配仍未知。')
        if result['candidate']=='us_trailing_gross_cash_yield_252':
            audit=read(MINING/'acceptance/DIVIDEND-YIELD-v147-ROOT-REVIEW-v1.json')['precision_audit']
            assert audit['same_top_and_five_group_membership'] and audit['published_frozen_scores_not_rewritten']
            item.update(source_date=protocol['created_hkt'][:10],precision_audit=audit)
            item['limitation']+=f" 精确比率复核发现{audit['exact_ratio_tie_pairs']}对同值被浮点分数轻微拆开；平均IC最大差约{audit['largest_mean_IC_difference']:.2g}，前组及五组成员不变。保留冻结原分数与首个失败核验回执。毛现金指除息应收权利，不是已到账现金。"
        if result['candidate']=='us_single_proxy_predictive_residual_momentum_252_60':
            item['source_date']=protocol['created_hkt'][:10]
            item['limitation']='当前40只大型股便利池，先252会话估计、再60会话形成，需313个连续合格状态。代理为其余股票等权毛收益，不是标准三因子或广义市场中性；与60日价格动量平均秩相关约0.8311。未打开2020+，净账户与本金适配未知。'
            review=read(MINING/'acceptance/RESIDUAL-v151-ROOT-REVIEW-v1.json')
            item['independent_review']=dict(real_training_reproduced=True,edge_findings=review['edge_contract_findings'],fixed_training_rejection_affected=False)
            item['limitation']+=' 独立复算重现本次拒绝。F01为极端溢出输入下的非有限值处理缺陷；实际训练无此输入，不改变本次排名、分组与结论，通用复用前仍须修正。'
        report['items'].append(item)
    downside=accepted_downside_review()
    if downside:
        factor=downside['site_factor']
        assert factor['id']=='us_low_downside_semivariance_126' and factor['horizons']==[20,60]
        assert factor['status']=='rejected' and factor['account_net_hkd'] is None
        report['items'].append(factor)
    intermediate=accepted_intermediate_review()
    if intermediate:report['items'].append(intermediate['site_factor'])
    amihud=accepted_amihud_review()
    if amihud:report['items'].append(amihud['site_factor'])
    peer_delay=accepted_peer_delay_review()
    if peer_delay:report['items'].append(peer_delay['site_factor'])
    downside_beta=MINING/'us-downside-beta-20261127-v890/RESEARCH-GATE-v1.json'
    if downside_beta.exists():
        gate=read(downside_beta)
        result_path=downside_beta.parent/'RESULT-v1.json'
        assert digest(result_path)==gate['pins'][result_path.name]
        results=read(result_path)['horizons']
        diagnostics=[]
        for h in (20,60):
            row=results[str(h)]
            ic=row['inference']['rank_ic']
            assert not row['decision']['pass_training_diagnostic']
            diagnostics.append(dict(horizon=h,split='固定训练 · 毛权益诊断',period='2014-06-01 — 2019-12-31',
                rank_ic=ic['mean'],hac_t=ic['t'],p_value=row['decision']['p_bonferroni_two_horizons_only'],
                p_label='两期限批内p',top_excess_bp=row['means']['top_excess']*10000,measure='gross_rights'))
        report['items'].append(dict(id='us_downside_beta_compensation_252',name='美股 · 下行贝塔补偿',
            formula='过去252日，在同池剔除自身的等权收益为负的交易日上估计个股贝塔，高值优先。',
            status='rejected',status_label='固定方向双期限筛退',horizons=[20,60],diagnostics=diagnostics,
            account_net_hkd=None,account_max_drawdown_pct=None,conclusion=gate['site_summary'],
            limitation='当前40只幸存股的已见训练，平均普通贝塔秩相关0.891，毛权益标签含未到账分派。',
            next='保留初筛结果，本版本不进入成本后账户或纸面。'))
    ids=[r['id'] for r in report['items']]
    assert len(ids)==len(set(ids)), 'A signal cannot be counted twice'
    report['unique_new_signals']=len(ids)
    report['planned_horizon_trials']=sum(len(set(r['horizons'])) for r in report['items'])
    report['note']=f"已验收筛选记录：{report['unique_new_signals']}个信号、{report['planned_horizon_trials']}个预定期限。日历修正、对照和模板不增加信号数；IC是排序相关系数，不是收益率。"
    return report


def accepted_evidence_updates():
    """Project source classification and evaluation acceptance, not new trials."""
    qii_review_path=MINING/'acceptance/SGOV-QII-v148-ROOT-REVIEW-v1.json'
    qii=read(qii_review_path)
    qii_source=ROOT/'reports/us-cash-tax-fee-source-owner-20261118-v148/SGOV-QII-QUALIFICATION-v2.json'
    qualification=read(qii_source)
    assert qii['decision']=='ACCEPT_ISSUER_CLASSIFICATION_ONLY_NOT_PERSONAL_TAX_FEE_OR_CASH'
    assert qii['classification_is_personal_tax_rate'] is False
    assert qii['actual_broker_withholding_refunds_fees_known'] is False
    assert qii['existing_30pct_tax_and_1_2USD_reserve_scenarios_changed'] is False
    assert qii['paper_rules_or_T0_changed'] is False and qii['stable_profitability_proven'] is False
    assert qii['pins'][qii_source.relative_to(ROOT).as_posix()]==digest(qii_source)
    years=sorted(qualification['annual'],key=lambda r:r['year'])
    findings=(qii_source.parent/'SOURCE-FINDINGS-v1.md').read_text(encoding='utf-8-sig')
    source_urls={int(m[1]):m[2] for line in findings.splitlines()
                 if (m:=re.match(r'\|(\d{4})\|.*?\]\((https://[^)]+)\)',line))}
    assert all(re.match(r'^https://www\.(blackrock|ishares)\.com/.+\.pdf$',source_urls[r['year']]) for r in years)
    assert sum(r['events_in_old_input'] for r in years)==qii['source_events']
    assert all(r['weighted_QII_percent']==qii['constant_one_share_amount_weighted_QII_percent'][str(r['year'])] for r in years)
    forward_path=MINING/'acceptance/FORWARD-EVALUATION-v149-ROOT-ACCEPTANCE-v1.json'
    forward=read(forward_path)
    completion=read(MINING/'acceptance/FORWARD-EVALUATION-v149-ROOT-COMPLETION-v1.json')
    assert forward['status']=='ACCEPTED' and forward['claim_level']=='DESCRIPTIVE_ONLY'
    assert forward['formal_statistical_stability_method_frozen'] is False
    assert forward['original_rules_ledger_T0_capital_unchanged'] and forward['all_existing_arms_reported']==8
    assert forward['automatic_goal_completion'] is False and forward['stable_profitability_proven'] is False
    assert completion['acceptance_sha256']==digest(forward_path) and completion['new_paper_T0'] is False
    assert completion['actual_freeze_utc']==forward['actual_freeze_utc']
    for path,expected in forward['pins'].items():assert digest(ROOT/path)==expected
    accepted_hkt=datetime.fromisoformat(forward['actual_freeze_utc']).astimezone(timezone(timedelta(hours=8)))
    return dict(
        sgov_qii=dict(status='accepted_issuer_classification_only',source_events=qii['source_events'],
            ticker=qii['ticker'],cusip=qii['cusip'],
            annual=[dict(year=r['year'],weighted_qii_percent=r['weighted_QII_percent'],source_url=source_urls[r['year']]) for r in years],
            classification_is_personal_tax_rate=False,actual_broker_withholding_refunds_fees_known=False,
            existing_model_amounts_changed=False,
            note='按每股分派金额加权的发行人QII分类比例，不是用户个人税率、免税资格或实际到账比例。点击年份查看已核发行人原表PDF。',
            limitation='实际预扣、退税时点与服务费用仍未知；原30%税及1／2美元事件储备情景、历史金额与两套纸面规则均未改变。不能因未单列收费认定费用为0，也不将退款当可用现金。'),
        forward_evaluation=dict(status='accepted_descriptive_only',actual_freeze_utc=forward['actual_freeze_utc'],
            accepted_at_hkt=accepted_hkt.strftime('%Y-%m-%d %H:%M:%S'),
            durable_completion_utc=completion['completed_utc'],claim_level=forward['claim_level'],
            formal_statistical_stability_method_frozen=False,existing_arms_reported=forward['all_existing_arms_reported'],
            original_t0s={k:v['original_t0_utc'] for k,v in forward['then_current_heads'].items()},
            primary_reporting_arms=forward['primary_reporting_arms'],new_paper_t0=False,
            stable_profitability_proven=False,automatic_goal_completion=False,
            note='原T0八臂全路径与本金保留；按各市场当地月末固定报告，启动月不足整月。已知现金观察和FX前缀不冒充更早预登记，跨接受时点的会话或月份另标过渡。',
            limitation='这是描述性评价协议的接受时点，不是新纸面T0，也不新增观察或证券交易。正式稳定性统计方法尚未冻结；不得以等待月份、交易笔数、某次正结果或协议接受自动证明稳定盈利。'))


def current_portfolio_research():
    protocol=read(ROOT/'reports/us-diversified-carry-owner-20261117-v144/PROTOCOL-v1.json')
    assert protocol['weights']=={'US.SGOV':'0.60','US.VTI':'0.20','US.GLD':'0.20'}
    assert protocol['windows']['A']==['2021-01-01','2023-12-31']
    pending=dict(id='v144-diversified-carry',name='60% SGOV / 20% VTI / 20% GLD · 条件性账户研究',
        status='implementation_pending_review',period='A · 2021-01-01 — 2023-12-31',net_hkd=None,risk_pct=None,chart=None,
        summary='固定60／20／20权重、年初再平衡、整数股、同一美元钱包；本金1万／2万／3万分别核验。',
        progress='资料已有条件采用；A段模型实现及独立核验中，目前没有已验收账户收益。B/C尚未打开。',
        limitations='VTI 2021四笔支付日来自第三方；2022/2023发行人日历的CUSIP冲突保留。付款日、30%税、费用、固定7.8换汇及T+3卖款均为条件情景，不能称已通过、实际到账或稳定收入。',
        curve_note='A段历史曲线待计算及主会话独立验收，当前不展示收益或曲线。')
    review_path=MINING/'acceptance/DIVERSIFIED-v144-A-ROOT-REVIEW-v2.json'
    if not review_path.exists():return pending
    review=read(review_path)
    assert review['decision']=='ACCEPT_CONDITIONAL_A_ACCOUNT_GATE_NOT_STABLE_PROFIT_PROOF'
    assert not review['stable_profit_proven'] and not review['annual_rebalance_advantage_demonstrated']
    assert not review['B_C_completed'] and review['actual_withdrawn_hkd']==0
    for relative,sha in review['pins'].items():assert digest(ROOT/relative)==sha, 'Accepted A-v2 input changed: '+relative
    folder=ROOT/'reports/us-diversified-carry-owner-20261117-v144/A-v2'
    summaries=read(folder/'ALL-A-SUMMARIES-v2.json')['summaries']
    primary=read(folder/'accounts/A_main_HKD30000_pressure/result.json')
    rows=[]
    for case in review['main_capital_results']:
        source=next(r for r in summaries if r['group']=='main' and r['capital_hkd']==case['capital_hkd'] and r['cost']==case['cost'])
        assert source['net_hkd']==case['net_hkd'] and source['max_observed_drawdown_pct']==case['max_observed_drawdown_pct']
        assert source['monthly_negative_count']==case['monthly_negative_count']
        rows.append(dict(capital_hkd=case['capital_hkd'],cost=case['cost'],net_hkd=float(case['net_hkd']),
            risk_pct=float(case['max_observed_drawdown_pct']),negative_months=case['monthly_negative_count'],months=source['months']))
    assert len(rows)==6 and len(primary['daily'])==756 and len(primary['trades'])==8
    net=float(primary['summary']['net_hkd']);risk=float(primary['summary']['max_observed_drawdown_pct'])
    assert net==float(review['primary_fraction_audit_executed_by_root']['net_hkd'])
    nav=[dict(date=r['date'],nav_hkd=float(r['hkd_nav']),tail=r['tail']) for r in primary['daily']]
    assert all(math.isfinite(p['nav_hkd']) and p['nav_hkd']>0 for p in nav)
    assert all(float(r['identity_residual'])==0 for r in primary['daily'])
    assert nav[-1]['nav_hkd']==float(primary['summary']['final_hkd'])
    pending.update(status='accepted_conditional_A_only',status_label='A段条件门槛通过，B待冻结',net_hkd=net,risk_pct=risk,
        chart='assets/portfolio-A-v2.png',cases=rows,capital_hkd=30000,cost='pressure',nav_series=nav,
        actual_income_certified=False,stable_profitability_proven=False,new_paper_t0=None,B_C_computed=False,
        progress='A段条件账户已验收，主3万压力累计+885.28港币，报价保守回撤约7.8337%，36个月中16个负月。1万在既定压力假设下亏损、未过A段门槛；实际适配仍待真实费用及前向证据。下一步冻结B（2024—2025）继续研究；B/C尚未计算，没有新增组合纸面T0。',
        comparison='同配置不调仓的3万压力对照累计+940.46港币，比年再平衡高55.18；没有建立再平衡优势，不能称独立alpha或稳定收入。',
        payment_sensitivity='2021年VTI四笔第三方付款日延后5个实际会话，六组配对的交易时刻、股数及终值不变，现金余额有20个会话短时不同；这不认证原支付日或实际到账。',
        curve_note='3万港币初始本金，压力费用情景；756个已复核HKD收盘/结算记账点含2024-01-04尾款。保守回撤另含报价高低代理。固定7.8、每方向50bp换汇及单边10bp价格摩擦、双倍佣金平台、30%预扣与每次正分派2美元储备。曲线不是提款或实际收入，报价回撤不是未来亏损上限。')
    pending['limitations']=pending['limitations'].replace('不能称已通过、实际到账或稳定收入。','仅A段条件门槛通过，未认证实际到账或稳定收入。')
    pending['fee_boundary']='每次非零分红基础预留1美元、压力预留2美元，是研究假设，非已确认富途收费；官方未单列也不据此认定0费用。模型保持原假设，没有重算费用救结果。'
    concentration=read(MINING/'acceptance/DIVERSIFIED-v144-A-CONCENTRATION-v1.json')
    assert concentration['source_result']==(folder/'accounts/A_main_HKD30000_pressure/result.json').relative_to(ROOT).as_posix()
    pending['annual_changes_hkd']={year:float(value) for year,value in concentration['annual_changes_hkd'].items()}
    pending['comparison']+=' 净正依赖2023回升，仍有亏损年份：主3万压力2021 +128.59、2022 −1,237.26、2023 +1,993.95港币；剔除最好年后为−1,108.67港币，仅作归因诊断。'
    pending['primary_chart_stage']='A'
    pending['B_accepted']=False;pending['C_accepted']=False
    b_review_path=MINING/'acceptance/DIVERSIFIED-v144-B-ROOT-REVIEW-v1.json'
    if b_review_path.exists():
        b_review=read(b_review_path)
        assert b_review['decision']=='ACCEPT_CONDITIONAL_B_NOT_BLIND_OR_STABLE_PROFIT_PROOF'
        assert b_review['A_pins_unchanged'] and b_review['all12_agent_independent_paths_pass']
        assert not b_review['C_completed'] and not b_review['stable_profit_proven'] and b_review['actual_orders']==0
        for relative,sha in b_review['pins'].items():assert digest(ROOT/relative)==sha, 'Accepted B input changed: '+relative
        b_summaries=read(ROOT/'reports/us-diversified-carry-owner-20261117-v144/B-v1/ALL-B-SUMMARIES-v1.json')['summaries']
        b_cases=[]
        for case in b_review['main_results']:
            source=next(r for r in b_summaries if r['group']=='main' and r['capital_hkd']==case['capital_hkd'] and r['cost']==case['cost'])
            assert source['net_hkd']==case['net_hkd'] and source['max_observed_drawdown_pct']==case['max_observed_drawdown_pct']
            assert source['monthly_negative_count']==case['monthly_negative_count']
            b_cases.append(dict(capital_hkd=case['capital_hkd'],cost=case['cost'],net_hkd=float(case['net_hkd']),risk_pct=float(case['max_observed_drawdown_pct']),
                negative_months=case['monthly_negative_count'],months=source['months']))
        assert len(b_cases)==6
        b_primary=next(r for r in b_cases if r['capital_hkd']==30000 and r['cost']=='pressure')
        assert b_primary['net_hkd']==float(b_review['primary_fraction_audit_executed_by_root']['net_hkd'])
        a_primary=next(r for r in rows if r['capital_hkd']==30000 and r['cost']=='pressure')
        def segment(stage,period,cases,primary):
            base=next(r for r in cases if r['capital_hkd']==30000 and r['cost']=='base')
            return dict(stage=stage,period=period,status='accepted_conditional',capital_hkd=30000,base_net_hkd=base['net_hkd'],net_hkd=primary['net_hkd'],
                risk_pct=primary['risk_pct'],negative_months=primary['negative_months'],months=primary['months'])
        pending.update(status='accepted_conditional_AB_C_pending',status_label='A/B条件历史已验收，C待核',B_accepted=True,B_cases=b_cases,
            period='A 2021—2023 / B 2024—2025；各自新本金',
            segment_rows=[segment('A','2021—2023',rows,a_primary),segment('B','2024—2025',b_cases,b_primary),
                dict(stage='C',period='2021—2025连续账户',status='awaiting_root_review',capital_hkd=30000,base_net_hkd=None,net_hkd=None,risk_pct=None,negative_months=None,months=None)],
            progress='A与B的主3万压力条件历史结果分别+885.28／+6,896.33港币；B报价保守DD约3.1083%，24个月中3个负月。两段各自新本金，不能相加构造连续收益。1万A段在既定压力假设下亏损，B段正额不救回该失败。C连续账户正研究及根审查，结果待核，不预填。',
            separation_note='A、B独立起账，不能相加或当作连续实绩；C必须沿同一钱包、同一起点单独连续核算。均为已见历史，非盲测、实际收入或稳定alpha；没有新增组合纸面T0。',
            B_annual_changes_hkd={year:float(value) for year,value in b_review['annual_changes_hkd'].items()},
            B_contribution_before_FX_usd={key:float(value) for key,value in b_review['net_asset_contributions_before_portfolio_FX_usd'].items()})
        pending['comparison']='同配置不调仓的主3万压力对照：A +940.46港币（高55.18），B +7,277.86港币，均高于各段年再平衡；未建立再平衡收益优势。A净正依赖2023回升，2022仍亏损，剔除最好年余−1,108.67；B的组合换汇前净资产贡献中，GLD为604.68／927.06美元，约65.2%，不能称稳定alpha。'
        pending['limitations']=pending['limitations'].replace('仅A段条件门槛通过，未认证实际到账或稳定收入。','A/B为已见条件历史，未认证实际到账或稳定收入。')
        pending['curve_note']='以下只保留A段3万港币压力曲线。'+pending['curve_note']
        c_review_path=MINING/'acceptance/DIVERSIFIED-v144-C-ROOT-REVIEW-v1.json'
        if c_review_path.exists():
            c_review=read(c_review_path)
            assert c_review['decision']=='ACCEPT_CONDITIONAL_CONTINUOUS_C_NOT_STABLE_PROFIT_PROOF'
            assert c_review['C_completed'] and c_review['all12_agent_independent_paths_pass'] and c_review['A_B_pins_unchanged']
            assert not c_review['stable_profit_proven'] and c_review['actual_orders']==0
            assert len(c_review['exact_A_prefix_rechecked_by_root'])==12
            assert all(r['equal_prefix_counts']['daily']==752 for r in c_review['exact_A_prefix_rechecked_by_root'])
            for relative,sha in c_review['pins'].items():assert digest(ROOT/relative)==sha, 'Accepted C input changed: '+relative
            total=read(ROOT/'reports/us-diversified-carry-owner-20261117-v144/C-v1/ABC-TOTAL-v1.json')
            assert len(total['all_cost_rows'])==18 and len(total['bands'])==9
            assert total['fixed_weights']==protocol['weights'] and not total['engine_changed']
            assert not total['new_paper_started'] and not total['stable_profit_proven'] and total['actual_orders']==0
            assert all(total['A_B_seals'][s]['all_unchanged'] for s in ['A','B'])
            c_cases=[]
            for case in c_review['main_results']:
                source=next(r for r in total['all_cost_rows'] if r['stage']=='C' and r['capital_hkd']==case['capital_hkd'] and r['cost']==case['cost'])
                assert source['main_net_hkd']==case['net_hkd'] and source['main_quote_drawdown_pct']==case['max_observed_drawdown_pct']
                assert source['main_negative_months']==case['monthly_negative_count']
                c_cases.append(dict(capital_hkd=case['capital_hkd'],cost=case['cost'],net_hkd=float(case['net_hkd']),risk_pct=float(case['max_observed_drawdown_pct']),
                    negative_months=case['monthly_negative_count'],months=source['months']))
            assert len(c_cases)==6
            for stage,cases in [('A',rows),('B',b_cases),('C',c_cases)]:
                for case in cases:
                    source=next(r for r in total['all_cost_rows'] if r['stage']==stage and r['capital_hkd']==case['capital_hkd'] and r['cost']==case['cost'])
                    assert float(source['main_net_hkd'])==case['net_hkd'] and float(source['main_quote_drawdown_pct'])==case['risk_pct']
                    assert source['main_negative_months']==case['negative_months'] and source['months']==case['months']
            c_primary=next(r for r in c_cases if r['capital_hkd']==30000 and r['cost']=='pressure')
            assert c_primary['net_hkd']==float(c_review['primary_fraction_audit_executed_by_root']['net_hkd'])
            pending.update(status='accepted_conditional_ABC',status_label='A/B/C条件历史已验收，稳定未证',C_accepted=True,C_cases=c_cases,B_C_computed=True,
                period='A 2021—2023 / B 2024—2025 / C 2021—2025连续账户',C_A_prefix_verified=True,
                progress='C以2021同一初始钱包连续运行，主3万压力五年累计+9,111.40港币，报价保守DD约7.8337%，18/60个月亏损。C的1万／2万压力净额为+1,611.46／+4,798.33；A的1万在既定压力假设下仍亏331.27，不因后段或五年正额救回。没有新增组合纸面T0，稳定盈利尚未证实。',
                separation_note='A/B各自新本金，C沿同一2021钱包连续核算并与A/B重叠，三行不能相加，不是三次独立盲测。A尾款至2024-01-04，B/C尾款至2026-01-06；均为条件历史，不是实际收入。',
                C_annual_changes_hkd={year:float(value) for year,value in c_review['annual_changes_hkd'].items()},
                C_contribution_before_FX_usd={key:float(value) for key,value in c_review['net_asset_contributions_before_portfolio_FX_usd'].items()},
                capital_cost_rows=[dict(stage=r['stage'],capital_hkd=r['capital_hkd'],cost=r['cost'],net_hkd=float(r['main_net_hkd']),
                    risk_pct=float(r['main_quote_drawdown_pct']),negative_months=r['main_negative_months'],months=r['months']) for r in total['all_cost_rows']])
            pending['segment_rows'][2]=segment('C','2021—2025连续账户',c_cases,c_primary)
            pending['comparison']='同配置不调仓的主3万压力对照：A +940.46、B +7,277.86港币，均高于各段年再平衡；C +10,328.63港币、报价保守DD约7.7428%，收益更高且报价回撤略低，年度再平衡未显示增益。A净正依赖2023回升，仍有亏损年份。组合换汇前净资产贡献中，B黄金约65.2%，C黄金约56.98%并受股票贡献，不能称稳定alpha。'
            pending['payment_sensitivity']='既有A段敏感性：'+pending['payment_sensitivity']
            pending['limitations']=pending['limitations'].replace('A/B为已见条件历史','A/B/C为重叠的已见条件历史')
    return pending


def sgov_history():
    path=MINING/'sgov-review/FINAL-REVIEW-v1.json'
    if not path.exists():return None
    result=read(path)
    assert result['decision']=='ACCEPT_CONDITIONAL_CASH_CARRY_FOR_PAPER_20K_30K'
    assert result['independent_cash_review_passed'] and not result['actual_personal_income_certified']
    assert result['independent_alpha_certified'] is False
    assert result['approved_capital_scenarios_hkd']==[20000,30000]
    assert result['excluded_capital_scenarios_hkd']==[10000]
    for relative,sha in result['source_pins'].items():
        assert digest(ROOT/relative)==sha, 'SGOV accepted input changed: '+relative
    cases=result['cases']
    assert len(cases)==18 and all(c['strategy']=='monthly_paid_yield' for c in cases)
    supplied=result['site_card']
    assert supplied['id']=='us-sgov-carry' and supplied['capital_hkd']==30000
    return dict(card=supplied,approved_capital_hkd=[20000,30000],excluded_capital_hkd=[10000],
        actual_personal_income_certified=False,independent_alpha_certified=False,
        cases=[dict(stage=c['stage'],capital_hkd=c['capital_hkd'],cost=c['cost'],start=c['start'],end=c['end'],
                    final_cash_date=c['final_cash_date'],net_hkd=float(c['net_hkd']),
                    risk_pct=float(c['max_quoted_nav_drawdown_pct'])) for c in cases],
        missed_entry_scenarios=result['missed_entry_sensitivity']['cases'],
        rule='每月末以前12个完整上市月内、当时已支付的发行人毛分派×0.70／月末原价判断，严格高于1%才于下个实际会话开盘持有；新仓连同买费不超过前交易净值90%及已结算现金，整股取整，持续持有不重调仓。',
        note='A 2021—2023、B 2024—2025各自起账；C 2021—2025与两段重叠，不可相加。A尾款2024-01-04、B/C尾款2026-01-06。18主策略情景不是18次独立试验。',
        limitations='固定7.8及双向汇兑成本、30%预扣税、每次分派1／2美元服务费储备均是条件情景；发行人付款日不等于券商到账日。单源报价及实际成交未认证。',
        comparison='B段与90%预算简单持有相同；收益来自短债现金carry，未建立独立择时alpha或稳定月收入。漏单敏感性18案中，2万／3万的A/B仍正，不能视为18次独立验证。')


def sgov_paper_status():
    """Call the zero-network status command only after root acceptance exists."""
    packet=SGOV_PACKET
    pending=dict(activated=False,status='awaiting_acceptance',activation_utc=None,first_session=None,
                 accounts=[],orders_sent=0,packet_version='v140',note='SGOV新增固定纸面正在修复时钟边界并独立验收；原包封存不激活。当前没有真实起点，不展示前向收益。')
    if not (packet/'ROOT-ACCEPTANCE-v1.json').exists():return pending
    run=subprocess.run([sys.executable,'-B','-X','utf8',str(packet/'paper.py'),'status'],cwd=ROOT,
                       capture_output=True,text=True,encoding='utf-8',timeout=20)
    result=json.loads(run.stdout)
    assert result['actual_orders']==0 and result['network_calls']==0 and result['files_written']==0
    blocked=None
    if result['status'].startswith('UNKNOWN'):
        # A failed new attempt cannot erase a real T0 or turn an old valuation into a current one.
        accepted=diversified_paper_status();receipt=read(ROOT/accepted['root_receipt'])
        before_refs=[p for p in receipt['pins'] if p.endswith('/BEFORE-v1.json') and 'us-paper-nov18-owner-20261119-v205/' in p]
        run_refs=[p for p in receipt['pins'] if p.endswith('/SGOV-RUN-v1.json') and 'us-paper-nov18-owner-20261119-v205/' in p]
        assert len(before_refs)==len(run_refs)==1,'SGOV source failure needs root-bound last-success and actual attempt evidence'
        before=read(ROOT/before_refs[0])['status_before']['SGOV'];attempt_wrapper=read(ROOT/run_refs[0])
        attempt=json.loads(attempt_wrapper['stdout'])
        assert before['status']=='ACTIVE_PAPER' and attempt['status'].startswith('UNKNOWN')
        blocked=dict(status=result['status'],reason=result['reason'],attempt_date=attempt['date'],attempt_status=attempt['status'],
            recorded_utc=attempt_wrapper['finished_utc'],root_receipt=accepted['root_receipt'],root_receipt_sha256=accepted['root_receipt_sha256'])
        result=before
    if result['status']!='ACTIVE_PAPER':
        pending['status']='review_required' if result['status'].startswith('UNKNOWN') else 'not_activated'
        pending['note']='SGOV固定纸面状态待复核；不展示前向收益。' if pending['status']=='review_required' else 'SGOV纸面程序已验收，尚未创建真实起点；不展示前向收益。'
        return pending
    assert blocked or run.returncode==0
    policy=read(packet/'POLICY-v1.json');arms={a['id']:a for a in policy['arms']}
    assert {a['capital_hkd'] for a in arms.values()}=={20000,30000} and len(arms)==4
    accounts=[]
    for key,s in result['summaries'].items():
        arm=arms[key]
        assert s['actual_orders']==0 and not s['actual_broker_fill'] and not s['stable_income_proven']
        accounts.append(dict(id=key,capital_hkd=arm['capital_hkd'],cost=arm['cost'],status=s['status'],
            nav_hkd=float(s['scenario_nav_hkd']) if s['scenario_nav_hkd'] is not None else None,
            change_hkd=float(s['scenario_net_hkd']) if s['scenario_net_hkd'] is not None else None,
            quantity=s['shares'],observations=s['observations'],last_observation=s['last_observation']))
    assert len(accounts)==4 and set(arms)==set(result['summaries'])
    assumptions=(f"固定USD/HKD {policy['fixed_usdhkd']}；基础／压力的每个方向换汇成本"
                 f"{policy['base']['fx_bps_each_way']}／{policy['pressure']['fx_bps_each_way']}bp，"
                 f"预扣税{float(policy['withholding_scenario'])*100:g}%及每次分派"
                 f"{policy['base']['distribution_service_reserve_usd']}／{policy['pressure']['distribution_service_reserve_usd']}美元服务费储备均为情景；发行人付款日不等于券商到账日。")
    projected=dict(activated=True,status='active_paper',packet_version='v140',activation_utc=result['activation_utc'],
                first_session=result['first_session'],source_quote_through=result['source_quote_through'],
                checked_at=datetime.now(timezone(timedelta(hours=8))).isoformat(),accounts=accounts,orders_sent=0,
                note='SGOV四个独立条件纸面：2万／3万各基础及压力。保持独立T0，不倒填历史。'+
                     ('尚未观察新会话，没有证券成交。' if not any(a['observations'] for a in accounts) else '')+
                     '起点建模美元钱包即计双向换汇估值成本，0证券成交也可呈负增减；这不是实际亏损。'+assumptions)
    if blocked:
        for account in projected['accounts']:
            account['last_successful']=dict(nav_hkd=account['nav_hkd'],change_hkd=account['change_hkd'],quantity=account['quantity'],observation=account['last_observation'])
            account.update(status='UNKNOWN',nav_hkd=None,change_hkd=None,quantity=None)
        projected.update(status='review_required',valuation_current=False,latest_attempt=blocked,
            note=f"SGOV本次{blocked['attempt_date']}接续因旧报价修订而冻结，当前完整估值未知。原T0保留；最近成功旧估值单列，不能当作本次行情或新增收益。"+assumptions)
    return projected


def accepted_downside_review():
    path=MINING/'acceptance/DOWNSIDE-v164-ROOT-REVIEW-v1.json'
    if not path.exists():return None
    review=read(path)
    assert review['decision']=='ACCEPT_FIXED_TRAINING_REJECTION_NOT_GLOBAL_MECHANISM_FAILURE'
    assert review['independent_reproduction_passed'] and review['actual_signal_trials']==1 and review['actual_horizon_trials']==2
    base=ROOT/'reports/us-downside-risk-validation-owner-20261118-v164'
    assert review['result_sha256']==digest(base/'RESULT-v1.json') and review['protocol_sha256']==digest(base/'PROTOCOL-v1.json')
    result=read(base/'RESULT-v1.json')
    assert result['validation_or_test_opened'] is False and result['net_account_profit'] is None
    assert all(not r['decision']['pass_training_diagnostic'] for r in result['training'].values())
    return review


def accepted_diversified_forward():
    path=MINING/'acceptance/DIVERSIFIED-FORWARD-v157-v160-ROOT-REVIEW-v1.json'
    if not path.exists():return None
    result=read(path)
    assert result['decision']=='ACCEPT_CONDITIONAL_FORWARD_IMPLEMENTATION_NOT_PROFITABILITY'
    assert result['stable_profitability_proven'] is False and result['new_paper_t0_created'] is False
    assert result['independent_source_integration_passed'] is True
    return result


def accepted_continuation_review(filename, decision):
    path=MINING/'acceptance'/filename
    if not path.exists():return None
    review=read(path)
    assert review['decision']==decision and review['goal_status']=='ACTIVE'
    assert review['stable_profitability_proven'] is False
    assert not review.get('TEST_ONLY') and isinstance(review.get('pins'),dict) and review['pins']
    for relative,expected in review['pins'].items():
        source=(ROOT/relative).resolve()
        assert source.is_relative_to(ROOT.resolve()) and source.is_file(),relative
        assert isinstance(expected,str) and re.fullmatch('[0-9a-f]{64}',expected),relative
        assert digest(source)==expected,relative
    return review


def accepted_intermediate_review():
    """No author RESULT fallback: a new signal exists here only after root acceptance."""
    review=accepted_continuation_review('INTERMEDIATE-v177-ROOT-REVIEW-v1.json',
        'ACCEPT_FIXED_TRAINING_REJECTION_NOT_GLOBAL_MECHANISM_FAILURE')
    if not review:return None
    assert review['actual_unique_signal_trials']==1 and review['actual_horizon_trials']==2
    factor=review['site_factor']
    assert factor['status']=='rejected' and factor['horizons']==[20,60]
    assert factor['account_net_hkd'] is None and factor['account_max_drawdown_pct'] is None
    assert len(factor['diagnostics'])==2 and {d['horizon'] for d in factor['diagnostics']}=={20,60}
    return review


def accepted_amihud_review():
    """Only the root-reviewed projection can add this signal; never parse author RESULT."""
    review=accepted_continuation_review('AMIHUD-v186-ROOT-REVIEW-v1.json',
        'ACCEPT_FIXED_TRAINING_REJECTION_NOT_GLOBAL_MECHANISM_FAILURE')
    if not review:return None
    assert not review.get('TEST_ONLY') and review['independent_reproduction_passed'] is True
    assert review['actual_unique_signal_trials']==1 and review['actual_horizon_trials']==2
    factor=review['site_factor']
    assert not factor.get('TEST_ONLY') and factor['id']=='us_amihud_gross_illiquidity_252'
    assert factor['status']=='rejected' and factor['horizons']==[20,60]
    assert factor['account_net_hkd'] is None and factor['account_max_drawdown_pct'] is None
    assert len(factor['diagnostics'])==2 and {d['horizon'] for d in factor['diagnostics']}=={20,60}
    return review


def accepted_peer_delay_review():
    review=accepted_continuation_review('PEER-DELAY-v204-v207-ROOT-REVIEW-v1.json',
        'ACCEPT_FIXED_TRAINING_REJECTION_NOT_GLOBAL_MECHANISM_FAILURE')
    if not review:return None
    assert review['independent_reproduction_passed'] is True and review['root_executed_verify'] is True
    assert review['actual_unique_signal_trials']==1 and review['actual_horizon_trials']==2
    factor=review['site_factor']
    assert not factor.get('TEST_ONLY') and factor['status']=='rejected' and factor['horizons']==[20,60]
    assert factor['account_net_hkd'] is None and factor['account_max_drawdown_pct'] is None
    assert len(factor['diagnostics'])==2 and {d['horizon'] for d in factor['diagnostics']}=={20,60}
    return review


def latest_paper_receipt_path():
    """Select only root-owned dated continuation receipts, never an author journal result."""
    candidates=set(MINING.glob('paper-*/ROOT-CONTINUATION-v*.json'))
    if DIVERSIFIED_RECEIPT.exists():candidates.add(DIVERSIFIED_RECEIPT)
    dated=[]
    for path in candidates:
        review=read(path)
        assert review.get('decision')=='ACCEPT_ACTUAL_PAPER_CONTINUATION_NOT_PROFITABILITY' and not review.get('TEST_ONLY'),path
        accepted=datetime.fromisoformat(review['actual_acceptance_utc'].replace('Z','+00:00'))
        assert accepted.utcoffset() is not None,path
        dated.append((accepted,path))
    return max(dated,key=lambda row:(row[0],row[1].as_posix()))[1] if dated else DIVERSIFIED_RECEIPT


def diversified_paper_status():
    """Project only the root-accepted actual journal; never initialize an account."""
    arms=[dict(id=f'HKD{capital}_{cost}_{policy}',capital_hkd=capital,cost=cost,policy=policy,
               nav_hkd=None,net_hkd=None,settled_cash_usd=None,
               shares={ticker:None for ticker in ['US.SGOV','US.VTI','US.GLD']},status='NOT_ACTIVATED')
          for capital in [20000,30000] for cost in ['base','pressure'] for policy in ['annual','once']]
    receipt=latest_paper_receipt_path()
    if not receipt.exists():
        return dict(activated=False,status='NOT_ACTIVATED',status_label='尚未激活 · 无新T0',
            activation_utc=None,first_session=None,last_observation=None,observations=None,
            security_trades=None,actual_orders=0,source_through=None,
            intent=dict(date=None,timely=None,completed_utc=None),arms=arms,
            note='仅预留8个相关情景。尚无root接受的实际接续回执，未创建新钱包、起点、观察或净值；年度再平衡与一次持有并列。')
    review=read(receipt)
    if review.get('TEST_ONLY') or review.get('decision')!='ACCEPT_ACTUAL_PAPER_CONTINUATION_NOT_PROFITABILITY' or \
       review.get('goal_status')!='ACTIVE' or review.get('stable_profitability_proven') is not False:
        raise ValueError('Actual diversified continuation receipt is not accepted; no empty-account fallback.')
    accepted=datetime.fromisoformat(review['actual_acceptance_utc'].replace('Z','+00:00'))
    if accepted.utcoffset() is None:raise ValueError('Continuation acceptance must have an explicit timezone.')
    pins=review.get('pins')
    if not isinstance(pins,dict) or not pins:raise ValueError('Actual continuation has no pinned journal inputs.')
    for relative,expected in pins.items():
        path=ROOT/relative
        if Path(relative).is_absolute() or not path.resolve().is_relative_to(ROOT.resolve()) or \
           not isinstance(expected,str) or not re.fullmatch('[0-9a-f]{64}',expected) or digest(path)!=expected:
            raise ValueError(f'Actual continuation pin mismatch: {relative}')
    paper=review['site_diversified_paper']
    validate_diversified_projection(paper)
    if paper.get('TEST_ONLY') or paper['activated'] is not True:
        raise ValueError('An actual continuation receipt must project an activated, non-test account.')
    original=read(DIVERSIFIED_RECEIPT)['site_diversified_paper']
    for key in ['activation_utc','first_session']:assert paper[key]==original[key],key
    assert paper['observations']>=original['observations']
    identity=lambda p:sorted((a['id'],a['capital_hkd'],a['cost'],a['policy']) for a in p['arms'])
    assert identity(paper)==identity(original),'Continuation cannot reset original capital or arm identities'
    return {**paper,'root_acceptance_utc':review['actual_acceptance_utc'],
            'root_receipt':receipt.relative_to(ROOT).as_posix(),
            'root_receipt_sha256':digest(receipt)}


def validate_diversified_projection(paper):
    """Validate published facts and exact strings; do not calculate financial amounts."""
    def date(value,required=False):
        if value is None and not required:return
        if not isinstance(value,str):raise ValueError('Invalid diversified paper date.')
        datetime.fromisoformat(value.replace('Z','+00:00'))
    def amount(value):
        return value is None or isinstance(value,str) and re.fullmatch(r'-?(?:0|[1-9]\d*)\.\d{2}',value) is not None
    if not isinstance(paper,dict) or type(paper.get('activated')) is not bool or paper.get('actual_orders')!=0:
        raise ValueError('Invalid diversified activation/order status.')
    if not all(isinstance(paper.get(k),str) and paper[k] for k in ['status','status_label','note']):
        raise ValueError('Diversified status and explanation are required.')
    expected={(f'HKD{capital}_{cost}_{policy}',capital,cost,policy)
              for capital in [20000,30000] for cost in ['base','pressure'] for policy in ['annual','once']}
    arms=paper.get('arms')
    if not isinstance(arms,list) or len(arms)!=8 or \
       {(a.get('id'),a.get('capital_hkd'),a.get('cost'),a.get('policy')) for a in arms}!=expected:
        raise ValueError('Diversified paper must keep the eight registered related scenarios.')
    intent=paper.get('intent')
    if not isinstance(intent,dict) or not all(k in intent for k in ['date','timely','completed_utc']):
        raise ValueError('Missing diversified intent facts.')
    for arm in arms:
        if not all(amount(arm.get(k)) for k in ['nav_hkd','net_hkd','settled_cash_usd']):
            raise ValueError('Diversified amounts must be exact two-decimal strings or null.')
        shares=arm.get('shares')
        if not isinstance(shares,dict) or set(shares)!= {'US.SGOV','US.VTI','US.GLD'} or \
           not all(q is None or type(q) is int and 0<=q<=9007199254740991 for q in shares.values()):
            raise ValueError('Diversified share quantities must be explicit integers or null.')
        if paper['activated']:
            if arm.get('status') not in ['ACTIVE','MISSED','UNKNOWN']:
                raise ValueError('Invalid actual diversified arm state.')
            if arm['status']=='UNKNOWN' and any(arm.get(k) is not None for k in ['nav_hkd','net_hkd']):
                raise ValueError('Unknown arms cannot project complete profit.')
        elif arm.get('status')!='NOT_ACTIVATED' or any(arm.get(k) is not None for k in ['nav_hkd','net_hkd','settled_cash_usd']) or any(q is not None for q in shares.values()):
            raise ValueError('Unactivated slots cannot contain financial observations.')
    for key in ['activation_utc','first_session','last_observation','source_through']:
        date(paper.get(key),paper['activated'] and key in ['activation_utc','first_session','source_through'])
    for key in ['observations','security_trades']:
        value=paper.get(key)
        if paper['activated'] and not (type(value) is int and 0<=value<=9007199254740991):
            raise ValueError('Invalid actual diversified observation/trade count.')
    date(intent['date']);date(intent['completed_utc'])
    if intent['timely'] is not None and type(intent['timely']) is not bool:raise ValueError('Invalid timely-intent fact.')
    if not paper['activated'] and (any(paper.get(k) is not None for k in ['activation_utc','first_session','last_observation','source_through','observations','security_trades']) or any(v is not None for v in intent.values())):
        raise ValueError('Unactivated paper must not invent an origin or observation.')
    if paper['activated'] and paper['observations']>0 and paper.get('last_observation') is None:
        raise ValueError('Observed diversified paper requires its actual observation date.')
    return paper


def project_hk_cash_addendum(evidence,current_work,registry):
    review=accepted_continuation_review('HK-CASH-v176-ROOT-REVIEW-v1.json',
        'ACCEPT_2024_NIL_ORDINARY_DISTRIBUTION_ADDENDUM_ONLY')
    if not review:return
    assert review['full_window_upgraded'] is False and review['old_nulls_modified'] is False
    assert review['old_2024_2025_model_and_results_modified'] is False
    summary='03152发行人年报明确支持所覆盖2024年港币ETF无普通股东分派，仅局部补强原2024现金基准的零普通分派条件。'
    limits='2025普通分派完整性、全期整手与价位连续性、非普通行动和个人费用／成交／到账仍未获补齐；旧收益及旧空值不改。'
    evidence['hk_cash_2024']=dict(status='accepted_2024_nil_ordinary_addendum_only',
        accepted_at_utc=review['actual_acceptance_utc'],summary=summary,limitation=limits,
        full_window_upgraded=False,existing_model_amounts_changed=False,new_strategy_trials=0)
    for owner in current_work['owners']:
        if owner['name']=='港币现金资料核查':owner.update(task=summary+' '+limits,status='snapshot')
    registry.append(dict(id='hk-cash-source-v176',version='V176 · 2024局部来源补强',name='03152 · 2024零普通分派年报依据',
        category='recent',record_type='source_qualification_addendum',conclusion=summary+' '+limits,
        source_date='2026-11-18',source='root接受与逐页目视核对；不新增回测、纸面T0或盈利策略'))


def project_hk_usd_cash_source(evidence,current_work,registry):
    review=accepted_continuation_review('HK-USD-CASH-v183-v184-ROOT-REVIEW-v1.json',
        'ACCEPT_DATED_KFS_AND_CURRENT_METADATA_ONLY_NOT_PROFITABILITY')
    if not review:return None
    assert review['candidate']=='HK.03196' and not review.get('TEST_ONLY')
    assert review['new_factor_trials']==review['new_horizon_trials']==review['new_account_return_trials']==0
    assert review['new_T0'] is False and review['actual_orders']==0 and review['old_results_modified'] is False
    assert review['resolved']['distribution_currency']=='USD only'
    receipt=read(ROOT/'reports/hk-usd-cash-wrapper-terms-owner-20261118-v183/G01-RECEIPT.json')
    assert receipt['url'].startswith('https://www.bosera.com.hk/api/infobase/downloadattfile.do?attachmentId=')
    limits='2025全年分派仍未知，当前KFS不是全年现金证明或个人税费认证；后续招募书未完整核阅。休市快照最新价时间为11月17日09:01，成交量0、卖一仅1份且无独立盘口时间，不能证明此刻可成交或3份深度。当前0.05报价档距不是5.55买卖差，也不认证全史价位。大中华银行／企业信用与USD风险保留。'
    fee_note='KFS的0.27%持续收费比率依据2025全年费用；网页0.55%估算分开保留。基金费用已反映NAV，不相加或重扣；没有新增净收益核算。'
    evidence['hk_usd_cash_wrapper']=dict(status='accepted_dated_kfs_current_metadata_only',ticker='HK.03196',
        accepted_at_utc=review['actual_acceptance_utc'],summary=review['site_summary'],
        source_document_date='April 2026',source_url=receipt['url'],note=fee_note,limitation=limits,
        distribution_currency='USD',regular_distribution_guaranteed=False,distribution_2025_certified=False,
        executable_depth_certified=False,existing_model_amounts_changed=False,
        new_factor_trials=0,new_horizon_trials=0,new_account_return_trials=0,new_paper_t0=False)
    current_work['owners'].append(dict(name='03196来源补证',status='snapshot',task=review['site_summary']+' '+limits))
    registry.append(dict(id='hk-usd-cash-source-v183-v184',version='V183–V184 · 当前条款与元数据',
        name='03196 · 上市类KFS与当前报价来源',category='recent',record_type='source_qualification_addendum',
        conclusion=review['site_summary']+' '+fee_note+' '+limits,source_date='2026-11-18',
        source='root接受的发行人KFS与单次公开快照；不是新因子、经济试验、成交或盈利'))
    return review


def project_hk_usd_activity(evidence,current_work,registry):
    review=accepted_continuation_review('HK-USD-ACTIVITY-v190-v191-ROOT-REVIEW-v1.json',
        'ACCEPT_SOURCE_FACTS_FIXED_DATE_EXECUTION_PRESCREEN_NOT_PASSED')
    if not review:return None
    assert review['candidate']=='HK.03196' and review['new_account_return_trials']==0
    assert review['new_factor_trials']==review['new_horizon_trials']==0 and review['new_T0'] is False
    facts=review['activity']
    assert facts['year_sessions']==246 and facts['positive_volume_sessions']==21 and facts['zero_volume_sessions']==225
    assert facts['fixed_entry_volume']==facts['fixed_exit_volume']==0
    evidence['hk_usd_activity']=dict(status='accepted_fixed_date_execution_prescreen_not_passed',
        ticker='HK.03196',year=2024,accepted_at_utc=review['actual_acceptance_utc'],
        **facts,summary=review['site_summary'],limitation=review['site_limitation'],
        net_profit_hkd=None,new_account_return_trials=0,new_factor_trials=0,new_horizon_trials=0,
        new_paper_t0=False,opening_depth_certified=False,whole_fund_invalid=False,
        distribution_2025_certified=False,existing_model_amounts_changed=False)
    current_work['owners'].append(dict(name='03196执行预筛',status='snapshot',task=review['site_summary']))
    registry.append(dict(id='hk-usd-activity-v190-v191',version='V190–V191 · 固定日期执行预筛',
        name='03196 · 2024成交记录与零量买卖日',category='recent',record_type='source_qualification_addendum',
        conclusion=review['site_summary']+' '+review['site_limitation'],source_date='2026-11-18',
        source='公开原始日K、独立复核及root验收；0收益试验，不顺延买卖日'))
    return review


def project_tip_source_work(current_work):
    review=accepted_continuation_review('TIP-PREP-v192-ROOT-REVIEW-v1.json',
        'ACCEPT_STRUCTURE_PREPARATION_SELECT_TIP_SOURCE_ONLY')
    if not review:return None
    team=read(MINING/'TEAM.json')
    active=any(o['status']=='ACTIVE' and any('us-tip-' in p for p in o['write_paths']) for o in team['owners'])
    current_work['owners'].append(dict(name='下一机制：TIP',status='active' if active else 'snapshot',
        task=('正在分别核对发行人分派与公开历史行情。' if active else '来源核查已交回，等待主会话接受并冻结账户协议。')+
             '固定2015—2019窗口，研究通胀挂钩国债及实际利率风险；尚未计算收益或新增纸面起点，不增加因子试验数。'))
    return review


def tip_accepted_file(review,key):
    ref=review[key];path=(ROOT/ref['path']).resolve()
    assert path.is_relative_to(ROOT.resolve()) and path.is_file(),key
    assert re.fullmatch('[0-9a-f]{64}',ref['sha256']) and digest(path)==ref['sha256'],key
    if ref['path'] in review['pins']:assert review['pins'][ref['path']]==ref['sha256'],key
    return path


def project_tip_history(current_work,cards,registry,evidence):
    """Only root-accepted originals supply money; missing acceptance never reads author results."""
    source=accepted_continuation_review('TIP-SOURCE-v193-v195-ROOT-REVIEW-v1.json',
        'ACCEPT_ISSUER_PRIMARY_CONDITIONAL_HISTORY_INPUTS_NOT_STRICT_BUNDLE_UPGRADE')
    account=accepted_continuation_review('TIP-ACCOUNT-v196-v197-ROOT-REVIEW-v1.json',
        'ACCEPT_FIXED_TIP_A_CONDITIONAL_HISTORY_NOT_STABILITY')
    if source:
        registry.append(dict(id='tip-source-v193-v195',version='V193–V195 · TIP源资格',name='TIP · 原价与发行人现金独立核对',
            category='recent',record_type='conditional_source_qualification',source_date=source['actual_acceptance_utc'][:10],
            conclusion='2014年12月至2019年原价／行动与发行人分派已独立核对；2015—2019有37正额／23明确零额日期。主窗正额严格比较均过原0.00001USD独占阈值，但只有6个字面完全相等，差异保留。当前归档、日历代理与真实到账限制仍在；源接受不证明盈利。',
            source='root源接受及原件pins；不是新增因子、收益账户、实际成交或到账'))
    if not account:
        for owner in current_work['owners']:
            if owner['name']=='下一机制：TIP':owner.update(status='snapshot',task='TIP固定A段源已接受；账户独立审计及root接受未完成，不展示作者收益或曲线。B仅来源准备，不是已检验后段。')
        return dict(status='awaiting_root_account_acceptance',chart=None,cases=[],primary_net_W_hkd=None,
            new_factor_trials=0,new_horizon_trials=0,new_paper_T0=False,B_computed=False),source,None
    assert source is not None,'TIP money needs accepted source too'
    result=read(tip_accepted_file(account,'result'));tip_accepted_file(account,'primary_daily')
    assert result['symbol']=='US.TIP' and result['strategy_count']==1 and result['related_scenarios']==12
    assert result['stable_profitability_proven'] is False and result['new_T0'] is False and result['goal_status']=='ACTIVE'
    assert result['new_factor_trials']==0 and len(result['cases'])==12
    from decimal import Decimal as D
    expected={(s,c,k) for s in ['issuer','quote_diagnostic'] for c in [10000,20000,30000] for k in ['base','pressure']}
    assert {(c['amount_source'],c['capital_hkd'],c['cost']) for c in result['cases']}==expected
    cases=[]
    def literal(value):
        assert isinstance(value,str) and re.fullmatch(r'-?(?:0|[1-9]\d*)\.\d{2}',value)
        return value
    for c in result['cases']:
        t=c['terminal'];capital=c['capital_hkd']
        assert D(t['B_hkd'])-D(t['W_hkd'])==D(t['K_hkd'])
        assert D(t['W_hkd'])-capital==D(c['net_W_hkd']) and D(t['B_hkd'])-capital==D(c['net_B_hkd'])
        assert t['is_actual_exit'] is t['is_withdrawable_income'] is False
        assert c['months']==60 and c['years']==5 and c['positive_entitled_gross_events']==c['positive_service_reserve_events']==37
        assert D(c['risk']['conservative_quote_high_low_DD_pct']).is_finite()
        if c['amount_source']=='issuer':
            cases.append(dict(capital_hkd=capital,cost=c['cost'],net_W_hkd=literal(c['net_W_hkd']),net_B_hkd=literal(c['net_B_hkd']),
                B_hkd=literal(t['B_hkd']),W_hkd=literal(t['W_hkd']),K_hkd=literal(t['K_hkd']),
                risk_pct=float(c['risk']['conservative_quote_high_low_DD_pct']),negative_months=c['negative_months'],months=60,
                negative_years=c['negative_years'],years=5,quantity=c['entry']['quantity'],
                net_distributions_usd=literal(c['attribution']['cumulative_rights']['net_usd'])))
    main=next(c for c in result['cases'] if c['amount_source']=='issuer' and c['capital_hkd']==30000 and c['cost']=='pressure')
    yearly=main['periods']['yearly'];assert [y['period'] for y in yearly]==['2015','2016','2017','2018','2019']
    for y in yearly:literal(y['B_change_hkd'])
    cases.sort(key=lambda c:(c['capital_hkd'],c['cost']))
    small=next(c for c in cases if c['capital_hkd']==10000 and c['cost']=='pressure')
    concentration_formula='全期净W − 最佳年度B账面增量'
    assert D(main['net_W_hkd'])-max(D(y['B_change_hkd']) for y in yearly)==D(main['concentration']['arithmetic_W_without_best_year_hkd'])
    history=dict(status='accepted_conditional_A',claim_level='CONDITIONAL_HISTORICAL_MODEL',period='2015—2019 · 累计五年',
        accepted_at_utc=account['actual_acceptance_utc'],receipt_sha256=digest(MINING/'acceptance/TIP-ACCOUNT-v196-v197-ROOT-REVIEW-v1.json'),
        primary_capital_hkd=30000,primary_cost='pressure',primary_net_W_hkd=literal(main['net_W_hkd']),
        primary_B_hkd=literal(main['terminal']['B_hkd']),primary_W_hkd=literal(main['terminal']['W_hkd']),
        primary_K_hkd=literal(main['terminal']['K_hkd']),cases=cases,yearly_B_changes=yearly,
        chart='assets/tip-history-A-v1.png',nav_points=1258,source_amount_scenarios=2,related_scenarios=12,
        actual_income_certified=False,stable_profitability_proven=False,new_paper_T0=False,new_factor_trials=0,new_horizon_trials=0,
        B_computed=False,B_status='来源准备／源资格接续，尚未经济检验',
        concentration_without_best_year_W_hkd=literal(main['concentration']['arithmetic_W_without_best_year_hkd']),
        concentration_formula=concentration_formula,
        note='固定一次买入持有、90%事前预算；表内是原本金上累计五年的模型净W，非年收益、已实现卖出或实际提现。保留初始FX、税费及增量退出储备。',
        limitations=f"2015与2018为亏损年，主3万压力{main['negative_months']}／60负月。1万压力累计分派净现金{small['net_distributions_usd']}USD；整体净W为正不等于稳定派息。2019贡献集中，{concentration_formula}仅为算术诊断，不是删除该年后的替代回测。单源报价／日历代理、当前发行人归档、真实成交及个人税费／到账未知，报价DD不是未来损失上限。",
        source_note='两路金额情景在本批模型分币结果相同，不等于原字面金额全相等；零额Quote0为发行人明确零额的诊断惯例。TIP不是新增IC因子，B段尚未检验，三套纸面原T0不变。')
    selected=lambda k:next(c for c in cases if c['capital_hkd']==30000 and c['cost']==k)
    cards.insert(0,dict(id='us-tip-history-A',name='TIP · 通胀挂钩国债一次持有',status='review',status_label='A段条件历史已接受；后段未检验',
        capital_hkd=30000,period='2015-01-02 — 2019-12-31 · 累计五年',basis='原90%预算、整股、30%税情景／USD1或2正额储备及原费用FX；W另扣增量假设退出成本。',
        results=[dict(cost=k,net_hkd=float(selected(k)['net_W_hkd']),risk_pct=selected(k)['risk_pct'],cagr_pct=None) for k in ['base','pressure']],
        conclusion=f"主3万压力累计模型净W{D(main['net_W_hkd']):+,.2f}港币、报价DD约{selected('pressure')['risk_pct']:.2f}%；{main['negative_years']}亏损年、{main['negative_months']}负月。1万压力仅{D(small['net_W_hkd']):+,.2f}港币，累计分派净现金{small['net_distributions_usd']}USD。不是稳定收入或已提现利润。",
        next='保留A段原式与限制；B段仅准备，未经经济检验。不调费率、窗口或暴露救结果，不新增纸面T0或IC因子。'))
    registry.append(dict(id='tip-history-v196-v197',version='V196–V197 · TIP A段条件历史',name='TIP · 固定2015—2019一次持有净账户',
        category='recent',record_type='conditional_economic_account',source_date=account['actual_acceptance_utc'][:10],
        conclusion=cards[0]['conclusion']+f" 2019年度B变化{D(yearly[-1]['B_change_hkd']):+,.2f}；{concentration_formula}={history['concentration_without_best_year_W_hkd']}港币，仅为算术诊断，不是另一次回测。"+cards[0]['next'],
        source='root接受绑定的作者结果、1258日主账与独立审计；12相关情景不作独立策略样本'))
    for owner in current_work['owners']:
        if owner['name']=='下一机制：TIP':owner.update(status='snapshot',task=f"TIP A段条件历史已独立核对并由root接受，主3万压力五年累计净W{D(main['net_W_hkd']):+,.2f}港币。B段仅来源接续准备，尚未经济检验；稳定盈利未证，0新T0。")
    return history,source,account


def render_tip_history_chart(review):
    """Plot accepted stored B/annual contributions only; never recompute a financial path."""
    import csv
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    import matplotlib.dates as mdates
    result=read(tip_accepted_file(review,'result'))
    main=next(c for c in result['cases'] if c['amount_source']=='issuer' and c['capital_hkd']==30000 and c['cost']=='pressure')
    daily_path=tip_accepted_file(review,'primary_daily')
    with daily_path.open(encoding='utf-8',newline='') as f:rows=list(csv.DictReader(f))
    assert len(rows)==1258 and rows[0]['session']=='2015-01-02' and rows[-1]['session']=='2019-12-31'
    dates=[datetime.strptime(r['session'],'%Y-%m-%d') for r in rows];values=[float(r['B_close_hkd']) for r in rows]
    assert all(math.isfinite(v) for v in values)
    yearly=main['periods']['yearly'];changes=[float(y['B_change_hkd']) for y in yearly]
    with plt.rc_context({'font.family':'DejaVu Sans','font.size':10,'axes.spines.top':False,'axes.spines.right':False}):
        fig,(ax,annual)=plt.subplots(2,1,figsize=(12.5,7.6),gridspec_kw={'height_ratios':[2,1]},layout='constrained')
        fig.suptitle('TIP | 2015-2019 conditional history | HKD 30,000 pressure',fontsize=14)
        ax.plot(dates,values,color='#176d75',linewidth=1.8,label='Stored close marked wealth B')
        ax.axhline(30000,color='#9e6d28',linestyle='--',linewidth=1,label='Original HKD principal')
        ax.set_ylabel('B wealth (HKD)');ax.legend(loc='upper left',frameon=False)
        ax.xaxis.set_major_locator(mdates.YearLocator());ax.xaxis.set_major_formatter(mdates.DateFormatter('%Y'));ax.grid(alpha=.2)
        annual.bar([y['period'] for y in yearly],changes,color=['#aa4e4b' if x<0 else '#176d75' for x in changes],width=.58)
        annual.axhline(0,color='#647480',linewidth=.8);annual.set_ylabel('Annual change in B (HKD)')
        for i,value in enumerate(changes):annual.annotate(f'{value:+,.2f}',(i,value),xytext=(0,-14 if value<0 else 5),textcoords='offset points',ha='center',fontsize=9)
        annual.margins(y=.25);annual.grid(axis='y',alpha=.15)
        fig.supxlabel('Five-year cumulative model evidence. B is marked wealth; W reserves exit cost. Neither is actual withdrawal.',fontsize=10)
        path=OUT/'assets/tip-history-A-v1.png';path.parent.mkdir(parents=True,exist_ok=True)
        fig.savefig(path,dpi=150,metadata={'Software':'Accepted stored TIP B and annual B view; no account recalculation'});plt.close(fig)
    assert digest(daily_path)==review['primary_daily']['sha256']
    return path


def project_tip_continuation(current_work,cards,registry):
    """Project the separate B account only through root-bound source/account receipts."""
    source=accepted_continuation_review('TIP-B-SOURCE-v198-v200-ROOT-REVIEW-v1.json',
        'ACCEPT_ISSUER_PRIMARY_CONDITIONAL_HISTORY_INPUTS_NOT_STRICT_BUNDLE_UPGRADE')
    account=accepted_continuation_review('TIP-B-ACCOUNT-v201-v202-ROOT-REVIEW-v1.json',
        'ACCEPT_FIXED_TIP_B_REJECTION_NOT_STABILITY')
    if source:
        registry.append(dict(id='tip-B-source-v198-v200',version='V198–V200 · TIP B源资格',name='TIP · 2020—2024原价与发行人现金独立核对',
            category='recent',record_type='conditional_source_qualification',source_date=source['actual_acceptance_utc'][:10],
            conclusion='B后段1258个实际日期及46正额／14明确零额发行人日期已独立核对并接受。仍是条件历史来源，保留当前归档、单源价格、日历代理和个人到账限制；源资格不证明收益。',
            source='root B源接受及原件pins；相关账户情景，不是新增IC因子或期限'))
    if not account:
        return dict(status='awaiting_root_account_acceptance',chart=None,cases=[],primary_net_W_hkd=None,
            new_factor_trials=0,new_horizon_trials=0,new_paper_T0=False),source,None
    assert source is not None and account['primary_original_screen_met'] is False
    for key in ['result','primary_daily']:
        ref=account[key];assert account['pins'].get(ref['path'])==ref['sha256'],key
    result=read(tip_accepted_file(account,'result'));tip_accepted_file(account,'primary_daily')
    assert result['symbol']=='US.TIP' and result['strategy_count']==1 and result['related_scenarios']==12
    assert result['stable_profitability_proven'] is False and result['new_T0'] is False and result['goal_status']=='ACTIVE'
    assert result['new_factor_trials']==0 and result['primary']['original_screen_met'] is False
    expected={(s,c,k) for s in ['issuer','quote_diagnostic'] for c in [10000,20000,30000] for k in ['base','pressure']}
    assert len(result['cases'])==12 and {(c['amount_source'],c['capital_hkd'],c['cost']) for c in result['cases']}==expected
    from decimal import Decimal as D
    def literal(value):
        assert isinstance(value,str) and re.fullmatch(r'-?(?:0|[1-9]\d*)\.\d{2}',value)
        return value
    cases=[]
    for c in result['cases']:
        t=c['terminal'];capital=c['capital_hkd']
        assert D(t['B_hkd'])-D(t['W_hkd'])==D(t['K_hkd'])
        assert D(t['W_hkd'])-capital==D(c['net_W_hkd']) and D(t['B_hkd'])-capital==D(c['net_B_hkd'])
        assert t['is_actual_exit'] is t['is_withdrawable_income'] is False
        assert c['months']==60 and c['years']==5 and c['positive_entitled_gross_events']==c['positive_service_reserve_events']==46
        if c['amount_source']=='issuer':
            cases.append(dict(capital_hkd=capital,cost=c['cost'],net_W_hkd=literal(c['net_W_hkd']),net_B_hkd=literal(c['net_B_hkd']),
                B_hkd=literal(t['B_hkd']),W_hkd=literal(t['W_hkd']),K_hkd=literal(t['K_hkd']),
                risk_pct=float(c['risk']['conservative_quote_high_low_DD_pct']),negative_months=c['negative_months'],months=60,
                negative_years=c['negative_years'],years=5,quantity=c['entry']['quantity'],
                net_distributions_usd=literal(c['attribution']['cumulative_rights']['net_usd'])))
    cases.sort(key=lambda c:(c['capital_hkd'],c['cost']))
    main=next(c for c in result['cases'] if c['amount_source']=='issuer' and c['capital_hkd']==30000 and c['cost']=='pressure')
    yearly=main['periods']['yearly'];assert [y['period'] for y in yearly]==['2020','2021','2022','2023','2024']
    for y in yearly:literal(y['B_change_hkd'])
    selected=lambda k:next(c for c in cases if c['capital_hkd']==30000 and c['cost']==k)
    primary=selected('pressure')
    conclusion=(f"B固定后段未通过原筛选：主3万压力累计五年模型净W{D(primary['net_W_hkd']):+,.2f}港币，"
        f"报价回撤约{primary['risk_pct']:.2f}%，{primary['negative_years']}／5亏损年、{primary['negative_months']}／60负月。"
        '本结论只针对2020—2024固定日期、一次持有规则及原成本版本，不代表TIP基金在所有情景下无效。')
    history=dict(status='accepted_rejected_B',claim_level='CONDITIONAL_HISTORICAL_MODEL',period='2020—2024 · 累计五年',
        accepted_at_utc=account['actual_acceptance_utc'],receipt_sha256=digest(MINING/'acceptance/TIP-B-ACCOUNT-v201-v202-ROOT-REVIEW-v1.json'),
        primary_capital_hkd=30000,primary_cost='pressure',primary_net_W_hkd=primary['net_W_hkd'],
        primary_B_hkd=primary['B_hkd'],primary_W_hkd=primary['W_hkd'],primary_K_hkd=primary['K_hkd'],
        primary_original_screen_met=False,cases=cases,yearly_B_changes=yearly,chart='assets/tip-history-B-v1.png',nav_points=1258,
        source_amount_scenarios=2,related_scenarios=12,actual_income_certified=False,stable_profitability_proven=False,
        new_paper_T0=False,new_factor_trials=0,new_horizon_trials=0,independent_initial_capital=True,combined_with_A=False,
        conclusion=conclusion,
        note='B为独立原本金的2020—2024累计五年相关账户情景；与A各自起账，不能相加或拼成连续账户。净W含假设退出储备，非已实现卖出、实际提现或年度收入。',
        limitations='税、费用、FX及90%事前预算均沿用原研究情景，不是个人实际已认证条件。日历与报价回撤仍是代理，发行人当前归档不证明当时可得；真实成交、个人税费及到账未知。B为按时间后续检验，不声称全新盲样本；稳定盈利仍未证实。',
        source_note='仅投影root接受绑定的原RESULT与1258行主账；曲线为原逐日B账面财富，年度柱为原B增量。12相关情景不当作12个独立策略，不增加IC因子、期限或纸面T0。')
    cards.insert(0,dict(id='us-tip-history-B',name='TIP · 2020—2024固定后段',status='closed',status_label='B段原筛选未通过',
        capital_hkd=30000,period='2020-01-02 — 2024-12-31 · 累计五年',basis='独立原本金；原90%预算、整股、税费与FX情景；净W含假设退出储备。',
        results=[dict(cost=k,net_hkd=float(selected(k)['net_W_hkd']),risk_pct=selected(k)['risk_pct'],cagr_pct=None) for k in ['base','pressure']],
        conclusion=conclusion,next='保留固定后段失败与A原结果；不拼接A/B、不调日期或成本救结果。总目标继续，三套纸面原T0与本金不变；最新观察与账面金额见纸面区。'))
    registry.append(dict(id='tip-B-history-v201-v202',version='V201–V202 · TIP B段固定检验',name='TIP · 固定2020—2024一次持有净账户',
        category='recent',record_type='conditional_economic_account',source_date=account['actual_acceptance_utc'][:10],
        conclusion=conclusion+history['note'],source='root接受绑定原结果、1258行主账和独立审计；12相关情景不作独立策略样本'))
    for owner in current_work['owners']:
        if owner['name']=='下一机制：TIP':owner.update(status='snapshot',task=conclusion+' A原结果保留；稳定盈利未证，0新T0。')
    return history,source,account


def render_tip_continuation_chart(review):
    """Use only accepted original B_close_hkd and yearly B_change_hkd, never splice A."""
    import csv
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    import matplotlib.dates as mdates
    result=read(tip_accepted_file(review,'result'))
    main=next(c for c in result['cases'] if c['amount_source']=='issuer' and c['capital_hkd']==30000 and c['cost']=='pressure')
    daily_path=tip_accepted_file(review,'primary_daily')
    with daily_path.open(encoding='utf-8',newline='') as f:rows=list(csv.DictReader(f))
    assert len(rows)==1258 and rows[0]['session']=='2020-01-02' and rows[-1]['session']=='2024-12-31'
    dates=[datetime.strptime(r['session'],'%Y-%m-%d') for r in rows];values=[float(r['B_close_hkd']) for r in rows]
    assert all(math.isfinite(v) for v in values)
    yearly=main['periods']['yearly'];changes=[float(y['B_change_hkd']) for y in yearly]
    with plt.rc_context({'font.family':'DejaVu Sans','font.size':10,'axes.spines.top':False,'axes.spines.right':False}):
        fig,(ax,annual)=plt.subplots(2,1,figsize=(12.5,7.6),gridspec_kw={'height_ratios':[2,1]},layout='constrained')
        fig.suptitle('TIP | 2020-2024 fixed B period: original screen failed | HKD 30,000 pressure',fontsize=13)
        ax.plot(dates,values,color='#176d75',linewidth=1.8,label='Stored close marked wealth B')
        ax.axhline(30000,color='#9e6d28',linestyle='--',linewidth=1,label='Independent original HKD principal')
        ax.set_ylabel('B wealth (HKD)');ax.legend(loc='upper right',frameon=False)
        ax.xaxis.set_major_locator(mdates.YearLocator());ax.xaxis.set_major_formatter(mdates.DateFormatter('%Y'));ax.grid(alpha=.2)
        annual.bar([y['period'] for y in yearly],changes,color=['#aa4e4b' if x<0 else '#176d75' for x in changes],width=.58)
        annual.axhline(0,color='#647480',linewidth=.8);annual.set_ylabel('Annual change in B (HKD)')
        for i,value in enumerate(changes):annual.annotate(f'{value:+,.2f}',(i,value),xytext=(0,-14 if value<0 else 5),textcoords='offset points',ha='center',fontsize=9)
        annual.margins(y=.25);annual.grid(axis='y',alpha=.15)
        fig.supxlabel('Separate B-period capital; never joined to A. W reserves exit cost. Model evidence, not actual withdrawal.',fontsize=10)
        path=OUT/'assets/tip-history-B-v1.png';path.parent.mkdir(parents=True,exist_ok=True)
        fig.savefig(path,dpi=150,metadata={'Software':'Accepted original TIP B-period wealth and annual change; no account recalculation'});plt.close(fig)
    assert digest(daily_path)==review['primary_daily']['sha256']
    return path


def project_actual_diversified_continuation(paper,evidence,current_work,registry):
    if not paper['activated']:return None
    latest='60／20／20组合已按root接受的实际接续建立原起点；年度再平衡／一次持有与2万／3万、基础／压力共8个相关情景，系统实际订单0。'
    latest+=' 当前原T0、意向与观察以组合纸面区及该次回执为准；账面增减不是已提现收益，稳定盈利尚未证实。'
    for owner in current_work['owners']:
        if owner['name'] in ['组合前向程序','组合账户研究','两套固定纸面']:
            owner.update(task=('03086与原SGOV保留各自原T0；'+latest if owner['name']=='两套固定纸面' else latest),status='snapshot')
        elif owner['name']=='分层评价验收':
            owner['task']=owner['task'].replace('尚未激活的组合8臂','已激活的组合8臂')
        elif owner['name']=='退出成本核算':
            owner['task']='只读退出成本适配已接受，原账面主列保留。组合实际接续单列原T0与账面值；尚无已验收的组合持仓退出估值／新月报，不据此宣称可兑现净利。'
    f=evidence['forward_evaluation']
    f['note']=f['note'].replace('尚未激活的组合8臂','已激活的组合8臂')
    f['note']=f['note'].replace('当前验收的真实边界仍为原8臂零仓、组合8槽未启动',
        '退出估值模块在其验收时的边界为原8臂零仓、组合8槽当时未启动')
    f['note']+=' 退出适配实施验收所述“当时未激活”属于历史时点；最新组合状态见实际接续记录。'
    f['layered_measurement'].update(planned_unactivated_arms=0,active_diversified_related_arms=8)
    registry.append(dict(id='diversified-actual-paper-v179',version='V179 · 实际日期接续',
        name='60／20／20组合 · 实际纸面已激活',category='recent',record_type='actual_paper_continuation',
        conclusion=latest,source_date=read(DIVERSIFIED_RECEIPT)['actual_acceptance_utc'][:10],
        source='root独占接受的实际journal与意向原件pins；历史程序验收的当时0T0记录保留'))
    return '总目标运行中，稳定盈利尚未证实。'+latest+' 03152的2024零普通分派仅局部补强来源，正式统计推断未启用；不增加因子或独立策略计数。'


def next_factor_progress(activity):
    """Describe actual preparation/run artifacts; an author RESULT is not root acceptance."""
    folder=ROOT/'reports/next-factor-candidate-owner-20261118-v204'
    accepted=accepted_peer_delay_review()
    if accepted:
        return dict(id='v204',state='root_accepted',active_at_snapshot=False,author_result_complete=True,
            independent_review_accepted=True,root_accepted=True,accepted_signal_increment=1,accepted_horizon_increment=2,
            task='价格延迟因子固定训练已完成独立复算并由root接受；两期限固定筛选未通过，详见因子区。只新增1个已验收信号与2个预定期限，不代表所有价格延迟机制无效。',new_account_runs=0,new_paper_T0=False)
    owners=[o for o in read(MINING/'TEAM.json')['owners'] if any('next-factor-candidate-owner-20261118-v204/' in p for p in o['write_paths'])]
    active=activity in ['preparing','checking'] and any(o['status']=='ACTIVE' for o in owners)
    started=(folder/'RUN-START-v1.json').exists()
    complete=(folder/'RESULT-v1.json').exists() and (folder/'OUTPUT-MANIFEST-v1.json').exists()
    if complete:
        state='author_complete_pending_review'
        text='下一因子固定训练已产生作者结果；独立复核与root接受状态待确认，不展示未接受指标，不增加已验收信号或期限。'
    elif started:
        state='running_unaccepted' if active else 'incomplete_unaccepted'
        text=('下一因子已固定假设，正在完成训练与检查；尚无已验收结果。' if active else '下一因子固定训练尚未交付完整结果；不预填表现或增加已验收计数。')
    else:
        state='preparing' if active else 'preparation_snapshot'
        text='下一因子'+('正在去重与固定假设' if active else '保留去重与假设准备记录')+'，尚无已验收结果。'
    return dict(id='v204',state=state,active_at_snapshot=active,author_result_complete=complete,
        independent_review_accepted=False,root_accepted=False,accepted_signal_increment=0,accepted_horizon_increment=0,
        task=text,new_account_runs=0,new_paper_T0=False)


def paper_progress_text(hk,sgov,diversified):
    """Summarize only actual observations, not source availability or future intent as a fill."""
    hk_dates=sorted({v.get('last_session') for v in hk['summaries'].values() if v.get('last_session')})
    hk_date=hk_dates[-1] if hk_dates else None
    sg_dates=sorted({v['last_observation'] for v in sgov.get('accounts',[]) if v.get('last_observation')})
    sg_date=sg_dates[-1] if sg_dates else None
    text=f"03086最近实际观察{hk_date or '尚无'}；SGOV最近实际观察{sg_date or '尚无'}；组合已观察{diversified['observations'] if diversified['activated'] else 0}会话，最近{diversified['last_observation'] or '尚无'}。"
    if sgov.get('valuation_current') is False:text+=f"SGOV本次{sgov['latest_attempt']['attempt_date']}因来源修订冻结，当前估值未知，旧值仅作最近成功记录。"
    return text+'三套纸面各自原T0与原本金保持，观察和账面金额随已接受记录接续；系统实际订单0，账面增减不是实际提现，正式统计推断未启用。'


def project_layered_evaluation_and_flot(evidence,current_work,cards,registry,activity):
    """Add qualified research milestones without changing old results or trial counts."""
    method=accepted_continuation_review('FORWARD-METHOD-v167-v170-ROOT-ACCEPTANCE-v1.json',
        'ACCEPT_LAYERED_MEASUREMENT_CONTRACT_ONLY_NOT_FORMAL_INFERENCE')
    flot=accepted_continuation_review('FLOT-v169-ROOT-REVIEW-v1.json',
        'ACCEPT_ECONOMIC_PREFLIGHT_GO_BOUNDED_SOURCE_QUALIFICATION_ONLY')
    flot_source=accepted_continuation_review('FLOT-SOURCE-v172-ROOT-REVIEW-v1.json',
        'ACCEPT_ISSUER_PRIMARY_CONDITIONAL_HISTORY_INPUTS_NOT_STRICT_BUNDLE_UPGRADE')
    exit_review=accepted_continuation_review('FORWARD-EXIT-v171-v173-ROOT-REVIEW-v1.json',
        'ACCEPT_PURE_EXIT_MEASUREMENT_ADAPTER_NOT_AUTOMATIC_REPORTING')
    flot_history=accepted_continuation_review('FLOT-ACCOUNT-v174-v175-ROOT-REVIEW-v1.json',
        'ACCEPT_CONDITIONAL_HISTORICAL_ACCOUNT_NOT_STABILITY')
    if not method or not flot:return None
    assert method['root_qualifications']['formal_inference_enabled'] is False
    assert not method['new_paper_T0_created'] and method['new_financial_observations']==0
    assert flot['new_factor_trials']==flot['historical_account_runs']==0
    cost=read(ROOT/'reports/us-floating-credit-preflight-owner-20261118-v169/COST-ARITHMETIC-v1.json')
    pressure={str(c['capital_hkd']):c['main_12_events_flat']['flat_arithmetic_surplus_hkd'] for c in cost['cases'] if c['cost']=='pressure'}
    assert pressure==flot['current_cost_interpretation']['pressure_flat_one_year_example_hkd']
    team=read(MINING/'TEAM.json')
    def running(fragment):
        return activity in ['preparing','checking'] and any(o['status']=='ACTIVE' and any(fragment in p for p in o['write_paths']) for o in team['owners'])
    economic='分层经济评价合同已接受：保留原本金、原T0及换汇费用，原账面收益与扣必要退出成本后的估值分别列示；原8臂与尚未激活的组合8臂不当作16份独立样本。'
    inference='正式统计推断仍未启用，所需假设尚无充分依据。没有规定等满几个月、凑够交易笔数或某次盈利即可成功；单个统计方案也不是永久验收门槛。'
    exit_text='只读退出成本适配与独立核账正在进行；原账户和订单不改，尚未形成已验收的新月报或收益。'
    flot_text='FLOT公开价格、公司行动与发行人分派正在做有限范围核对；目前尚无历史账户结果，不计为新因子试验或有效策略。'
    if flot_source:
        assert flot_source['original_v172_status']=='UNKNOWN' and not flot_source['old_bundle_code_tolerance_and_sources_modified']
        flot_text=flot_source['site_summary']
    if exit_review:exit_text=exit_review['site_summary']
    if flot_history:flot_text=flot_history['site_summary']
    f=evidence['forward_evaluation']
    f['layered_measurement']=dict(status='accepted_readonly_adapter_monthly_integration_pending' if exit_review else 'accepted_contract_adapter_pending',accepted_at_utc=method['actual_acceptance_utc'],
        active_original_arms=8,planned_unactivated_arms=8,formal_inference_enabled=False,
        original_marked_primary_preserved=True,automatic_goal_completion=False,
        exit_adapter_accepted_at_utc=exit_review['actual_acceptance_utc'] if exit_review else None,
        real_held_exit_end_to_end_verified=False)
    f['note']+=' '+economic+' '+exit_text
    f['limitation']+=' '+inference
    cards.insert(0,dict(id='us-flot-preflight',name='FLOT · 浮息信用与小资金成本预检',status='review',
        status_label='仅继续来源核对',capital_hkd=30000,period='当前指标的费用示例；不是历史账户',
        basis='90%整股预算、原30%税情景和每次USD1/2储备；保留交易、滑点与双向换汇成本。',
        results=[dict(cost=c,net_hkd=None,cagr_pct=None,risk_pct=None) for c in ['base','pressure']],
        conclusion='假设一年原价不变的压力费用示例：1万／2万／3万港币分别−110.40／+28.57／+178.49；价格下跌1%的同一示例三档均负。静态算术，不是回测、预测或实际到账。',
        next='浮息信用增加信用和流动性风险，固定费用并未降低。仅批准2015—2019拟议开发窗的价格／行动来源核对，尚不授权收益试跑。'))
    if flot_source:
        cards[0]['status_label']='固定条件账户核算中'
        cards[0]['next']=flot_text+' 原先30%税及USD1/2储备不变；源金额差异不以扩大容差消除。'
    if flot_history:
        assert flot_history['new_factor_trials']==flot_history['new_horizon_trials']==0
        assert flot_history['old_strict_source_status']=='UNKNOWN' and not flot_history['strict_bundle_promoted']
        assert not flot_history['new_paper_T0_created'] and not flot_history['later_period_authorized_here']
        cards[0]=flot_history['site_card']
        evidence['flot_history']=dict(status='conditional_history_only',accepted_at_utc=flot_history['actual_acceptance_utc'],
            economic_cases=flot_history['economic_cases'],source_sensitivity=flot_history['source_sensitivity'],
            single_strategy_related_scenarios=12,new_factor_trials=0,strict_source_status='UNKNOWN',
            stable_profitability_proven=False,new_paper_T0_created=False)
    cash_source_active=running('hk-money-market-source-gap-owner-20261118-v176/')
    cash_source_text='正在核查已有03152港币现金基准的逐类分派与历史单位资料；先判断能否补齐来源条件，不重复回测或把现金利息叫新因子。' if cash_source_active else '03152港币现金基准的来源缺口专项已交回，结果待主会话审查；原条件历史结论不自动升级。'
    added=[dict(name='分层评价验收',task=economic+' '+inference,status='snapshot'),
           dict(name='退出成本核算',task=exit_text,status='active' if not exit_review and running('forward-liquidation-measurement-') else 'snapshot'),
           dict(name='FLOT五年复核' if flot_history else 'FLOT条件账户' if flot_source else 'FLOT来源核对',task=flot_text,status='active' if not flot_history and (running('us-floating-credit-account-owner-20261118-v174/') or running('us-floating-credit-source-owner-20261118-v172/')) else 'snapshot'),
           dict(name='港币现金资料核查',task=cash_source_text,status='active' if cash_source_active else 'snapshot')]
    current_work['owners']=added+[o for o in current_work['owners'] if o['name']!='主会话核验与发布']
    registry.extend([
        dict(id='forward-method-v167-v170',version='V167–V173 · 评价与退出估值',name='持续经济证据分层 · 统计推断未启用',category='recent',record_type='evaluation_protocol',
             conclusion=economic+' '+inference+' '+exit_text,source_date='2026-11-18',source='root实际接受与独立方法审查；不是新增盈利或新T0'),
        dict(id='flot-history-v174-v175' if flot_history else 'flot-preflight-v169',version='V169–V175 · FLOT条件历史' if flot_history else 'V169 · 机制预检',name='FLOT浮息信用 · 固定费用空间有限',category='recent',record_type='conditional_economic_account' if flot_history else 'economic_preflight',
             conclusion=cards[0]['conclusion']+' '+cards[0]['next'],source_date='2026-11-18',source='独立Fraction账户先于作者结果；15096日行金额一致，12情景属于1条规则，不是12个独立策略' if flot_history else '发行人原文及312项独立精确货币核对；不是历史账户或收益预测')])
    return '总目标运行中，稳定盈利尚未证实。FLOT五年条件核算与退出估值独立审查已交付，FLOT暂不升级纸面；港币现金基准资料核查继续。正式统计推断未启用，原纸面起点不变，本轮不增加因子或盈利策略计数。' if flot_history and exit_review else '总目标运行中，稳定盈利尚未证实。分层评价与FLOT条件研究继续；原纸面起点不变，本轮不增加因子或盈利策略计数。'


def current_mining_work(new_paper,activity,milestone_delivered,accepted_a=False,accepted_b=False,accepted_c=False):
    team=read(MINING/'TEAM.json')
    source_folder=ROOT/'reports/us-action-panel-owner-20261117-v137'
    # The v1 compatibility failure stays archived; prefer a later bounded receipt.
    receipts=sorted(source_folder.glob('CAPTURE-RECEIPT-v*.json'),key=lambda p:int(re.search(r'-v(\d+)',p.name).group(1)))
    source='预定40股的显式拆股／毛现金诊断源正在核验，尚未认证为合格因子面板。'
    raw_status=None
    if receipts:
        capture=read(receipts[-1]);raw_status=capture.get('status')
        if str(raw_status).startswith('STOP'):
            source='请求兼容性修复／源资格待核；最近采集未扩展40股，未计算新因子表现。'
    qualification=source_folder/'QUALIFICATION-v1.json'
    if qualification.exists():
        qualified=read(qualification);raw_status=qualified['status']
        if raw_status=='LIMITED_GROSS_RIGHTS_DIAGNOSTIC_DATA_ONLY':
            assert qualified['historical_alpha_IC_or_return_labels_calculated'] is False
            assert qualified['old_700_files_qualified'] is False and qualified['old_v132_gate_unlocked'] is False
            source=f"固定{qualified['nominal_names']}股、{qualified['calendar_sessions']:,}会话的显式拆股／毛现金权利诊断源已构造，日截面{qualified['source_qualified_count_min']}—{qualified['source_qualified_count_max']}只。该源本身不认证因子有效性或净账户；旧700股未因此获认证。"
    def owner_active(path_fragment):
        return any(o['owner']!='/root' and o['status']=='ACTIVE' and any(path_fragment in p for p in o['write_paths']) for o in team['owners'])
    account_active=owner_active('us-diversified-carry-owner-20261117-v144/')
    registration_active=(owner_active('us-diversified-forward-source-owner-20261118-v157/') or
                         owner_active('us-diversified-forward-engine-owner-20261118-v158/') or
                         owner_active('us-diversified-forward-integration-audit-owner-20261118-v162/'))
    root_active=any(o['owner']=='/root' and o['status']=='ACTIVE' for o in team['owners'])
    observed_activity=activity in ['preparing','checking']
    forward=accepted_diversified_forward()
    factor_active=owner_active('us-downside-risk-validation-owner-20261118-v164/')
    downside=accepted_downside_review()
    return dict(goal_status='ACTIVE',research_batch_status='active',stable_profitability_proven=False,
        candidate_milestone_status='delivered' if milestone_delivered else 'pending',
        goal_label='总目标运行中',milestone_label='历史候选交付完成（里程碑）' if milestone_delivered else '历史候选交付待验收',
        evidence_label='稳定盈利与持续性尚未证实',
        task='T-012',team_updated_at=team['updated_hkt'],
        active_work=dict(account=account_active and observed_activity and not accepted_c,
                         registration=registration_active and observed_activity,review=root_active and observed_activity),
        source_status=raw_status,scope='港美个股及普通非杠杆ETF；持续研究与原03086／SGOV纸面并行。',
        owners=[dict(name='主会话核验与发布',task='组合公开源、八情景资金核算与日志程序已完成联合验收，正在同步证据；程序通过不等于盈利成立。' if forward else '组合真实公开源与资金核算程序正在独立联合验收；已有条件历史候选保留，稳定盈利未证。' if accepted_c else '组合历史账户及资料限制核验；候选交付不关闭总目标。',status='active' if root_active and observed_activity else 'snapshot'),
                dict(name='组合前向程序',task=forward['site_summary'] if forward else '60／20／20组合源适配、增量资金核算和协调器已实现，正在独立联合核验；未激活新钱包、意向或T0。',status='active' if registration_active and observed_activity else 'snapshot'),
                dict(name='下行波动筛选' if downside else '下一机制研究',task=downside['site_factor']['conclusion'] if downside else '低下行波动：旧库已有输入但未单独验证；正对原定126会话版本做首次固定训练评价，不声称新机制。尚无已验收新结果，不增加信号或盈利计数。',status='active' if factor_active and observed_activity and not downside else 'snapshot'),
                dict(name='组合账户研究',task='A/B/C条件历史核算已交付。没有新增组合纸面T0；后续机制研究与原纸面继续，不能把C当独立盲测或稳定证明。' if accepted_c else 'A/B条件结果已验收；同规则C 2021—2025连续账户研究中，结果待根验收，不预填。' if accepted_b else 'v144的A 2021—2023条件结果已验收；下一步准备冻结B 2024—2025，B/C尚未计算。' if accepted_a else 'v144固定60% SGOV／20% VTI／20% GLD，条件源核对后实现A 2021—2023模型。',status='active' if account_active and observed_activity and not accepted_c else 'snapshot'),
                dict(name='已验收因子',task='v141日内强度、v145低MAX、v147毛现金股息率及v151单代理残差趋势均未通过固定训练筛选；不是全球机制失败。',status='snapshot'),
                dict(name='两套固定纸面',task='03086与SGOV保留原T0。当前没有新增到期观察，按真实新时点接续。',status='snapshot')],
        note='历史候选交付是一项已完成里程碑，不代表总目标完成。工作分工只反映同步时观察，超过15分钟停动画；没有后台持续计算承诺。')


def conditional_diagnostic_card(review_path,identifier,name,basis):
    card=dict(id=identifier,name=name,status='pending',status_label='固定诊断待独立验收',capital_hkd=30000,
              period='固定历史窗口',basis=basis,
              results=[dict(cost=k,net_hkd=None,cagr_pct=None,risk_pct=None) for k in ['base','pressure']],
              conclusion='规则及来源已固定；验收前不展示模型收益。',next='核完整现金账和源限制，保持既有参数。')
    if not review_path.exists():return card
    result=read(review_path)
    assert result['decision'] in ['ACCEPT_CONDITIONAL_CASH_BENCHMARK_ONLY','ACCEPT_PRICE_ONLY_DIAGNOSTIC_ONLY','ACCEPT_HYBRID_2025_CASH_DIAGNOSTIC_ONLY']
    assert result['independent_cash_review_passed'] is True
    assert result['actual_personal_income_certified'] is False
    supplied=result['site_card']
    assert supplied['id']==identifier and supplied['name']==name and supplied['status'] in ['review','closed','unknown']
    assert len(supplied['results'])==2 and {r['cost'] for r in supplied['results']}=={'base','pressure'}
    assert all(r['net_hkd'] is None or type(r['net_hkd']) in (int,float) and math.isfinite(r['net_hkd']) for r in supplied['results'])
    return supplied

def accepted_card(card,accepted,later=None,study_only=False):
    if not accepted.exists():return card
    result=read(accepted);cases=result['cases']
    assert len(cases)==2 and {v['cost'] for v in cases}=={'base','pressure'}
    complete=all(type(v.get('net_hkd')) in (int,float) and math.isfinite(v['net_hkd']) and type(v.get('quote_drawdown_pct')) in (int,float) and math.isfinite(v['quote_drawdown_pct']) and not v.get('unknowns') for v in cases)
    card['period']=' — '.join(result['period'])
    if not complete:
        assert result.get('complete_economics_evaluable') is False or any(v.get('unknowns') for v in cases),'Invalid result must not be silently hidden'
        card.update(status='unknown',status_label='必要执行资料不足',basis='完整收益和风险无法评估，已知前缀不代替终点',
            results=[dict(cost=k,net_hkd=None,cagr_pct=None,risk_pct=None) for k in ['base','pressure']],
            conclusion=(f"{result['source_failure_date']} 必要退出 {result['required_exit_quantity']} 份缺可靠成交资料。" if result.get('source_failure_date') and result.get('required_exit_quantity') else '必要输入未知，完整经济结果保持未知。'),
            next='本轮已归档，后续条件案未运行；其他候选继续独立研究。')
        return card
    positive=all(v['net_hkd']>0 and v['quote_drawdown_pct']<=20 for v in cases)
    status='review' if positive and study_only else 'candidate' if positive else 'closed'
    card.update(status=status,status_label='旧史诊断有条件正额' if status=='review' else ('后续段通过，保留候选' if later and later.exists() else '开发通过，待后段') if positive else '固定版本已关闭',
        basis=result.get('site_basis','已见历史单独起账，净应收不当作可用现金' if study_only else '已独立复算，含开放持仓估值'),
        results=[dict(cost=v['cost'],net_hkd=v['net_hkd'],cagr_pct=None,risk_pct=v['quote_drawdown_pct'],closed_net_hkd=v.get('closed_net_hkd'),open_contribution_hkd=v.get('open_contribution_hkd'),open_quantity=v.get('open_quantity')) for v in cases],
        conclusion=result.get('site_conclusion','旧历史诊断正额不等于通过采用标准或取得独立验证。' if study_only and positive else '固定两成本净正，样本及执行限制保留。' if positive else '固定检验未通过，保留原结果。'),
        next='下一步由原协议和证据决定，不调整参数救结果。' if positive else '原失败保留，不打开后段补救。')
    return card

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--activity',choices=['preparing','checking','waiting','done'],required=True)
    parser.add_argument('--phase',choices=['source','implementation','development','later'],default='development')
    parser.add_argument('--focus',choices=['sp500','small-nasdaq','hsi-hold','gold','ipo','validation','cash','us-vti','paper','mining'],default='sp500')
    args=parser.parse_args();now=datetime.now(timezone(timedelta(hours=8))).isoformat()
    nasdaq=read(TEAM/'v103-review/DESCRIPTIVE-ACCOUNTS-v1.json')
    negative=read(TEAM/'v102-review/FINAL-REVIEW-v1.json')
    quality=read(TEAM/'v106-sp500-development-source/SOURCE-QUALIFICATION-v1.json')
    baseline=read(TEAM/'v103-review/FINAL-REVIEW-v1.json')
    # This existing entry point is read-only and makes no new source request.
    paper_run=subprocess.run([sys.executable,'-B','-X','utf8',str(TEAM/'candidate-packet/forward_current.py'),'status'],
                             cwd=ROOT,capture_output=True,text=True,encoding='utf-8',check=True,timeout=20)
    paper= json.loads(paper_run.stdout)
    assert paper['actual_orders']==0
    factor_research=new_factor_research();sgov=sgov_history();new_paper=sgov_paper_status();portfolio=current_portfolio_research()
    diversified=validate_diversified_projection(diversified_paper_status())
    evidence_updates=accepted_evidence_updates()
    accepted_a=portfolio['status'].startswith('accepted_conditional_')
    accepted_b=portfolio.get('B_accepted',False);accepted_c=portfolio.get('C_accepted',False)
    current_work=current_mining_work(new_paper,args.activity,bool(sgov and new_paper['activated']),accepted_a,accepted_b,accepted_c)
    monthly=[v for v in nasdaq['metrics'] if v['role']=='monthly']
    cards=[dict(id='nasdaq-monthly',name='03086 · 每月趋势复核',status='paper',status_label='保留纸面验证',capital_hkd=30000,
                period='2020-01-02 — 2026-11-13',basis='历史收盘标记，含开放持仓',
                results=[dict(cost=v['cost'],net_hkd=v['marked_change_hkd'],cagr_pct=v['calendar_cagr_pct'],risk_pct=v['quote_drawdown_pct']) for v in monthly],
                conclusion='历史正收益；降低回撤的取舍有依据，稳定超额收益尚未建立。只有5笔已闭合、1笔开放。',
                next='按冻结规则接续真实日期的纸面记录。'),
           dict(id='dividend-03110',name='03110 · 高股息月度趋势',status='closed',status_label='固定版本已关闭',capital_hkd=30000,
                period='2021-01-01 — 2023-12-29',basis='各4笔已闭合，期末全现金',
                results=[dict(cost=v['cost'],net_hkd=v['net_hkd'],cagr_pct=None,risk_pct=v['quote_drawdown_pct']) for v in negative['cases']],
                conclusion='两档成本均亏损。价格变化加毛分派也为负，关闭这版并保留结果。',next='未打开2024年后数据补救。')]
    income_review=TEAM/'v115-review/FINAL-REVIEW-v1.json'
    dependence_review=TEAM/'v114-review/FINAL-REVIEW-v1.json'
    if income_review.exists():
        income=read(income_review)
        assert income['decision']=='ACCEPT_EXISTING_ACCOUNT_DISTRIBUTION_NO_STABLE_CASH_INCOME_ESTABLISHED'
        cards[0]['conclusion']='历史正额保留纸面；82完整月中两档均24负月，月净值变化中位122.65／90.67港币。最长水下515／531实际会话；2025及2026YTD均负，未建立稳定月收入或独立alpha。原5闭合+1开放。'
    development_review=TEAM/'v106-review/FINAL-REVIEW-v1.json'
    later_review=TEAM/'v106c-review/FINAL-REVIEW-v1.json'
    accepted=later_review if later_review.exists() else development_review
    latest=dict(id='sp500-03195',name='03195 · 小资金月度趋势',status='pending',status_label='开发结果待验收',capital_hkd=10000,
                period='2025-02-01 — 2025-12-31',basis='预先固定两档成本，当前不显示未验收收益',
                results=[dict(cost=k,net_hkd=None,cagr_pct=None,risk_pct=None) for k in ['base','pressure']],
                conclusion=f"已核{quality['actual_sessions']}个实际交易日；开收盘价和成交量两源一致。实际零分派窗口另有官方公告支持。",
                next='完成两案和独立现金复算；任一净额非正便关闭此版。')
    if accepted.exists():
        result=read(accepted);cases=result['cases']
        assert len(cases)==2 and {v['cost'] for v in cases}=={'base','pressure'}
        assert all(math.isfinite(v['net_hkd']) and math.isfinite(v['quote_drawdown_pct']) for v in cases)
        positive=all(v['net_hkd']>0 and v['quote_drawdown_pct']<=20 for v in cases)
        latest.update(status='candidate' if positive else 'closed',status_label='开发通过，待后段' if positive else '固定版本已关闭',
            period=' — '.join(result['period']),
            basis='已独立复算的后续段，各案重新起账' if later_review.exists() else '已独立复算的开发期结果，含开放持仓估值',
            results=[dict(cost=v['cost'],net_hkd=v['net_hkd'],cagr_pct=None,risk_pct=v['quote_drawdown_pct'],closed_net_hkd=v['closed_net_hkd'],open_contribution_hkd=v['open_contribution_hkd'],open_quantity=v['open_quantity']) for v in cases],
             conclusion=('固定后续段两成本净正，样本仍有限。' if later_review.exists() else '两成本开发净正，统计样本仍有限。') if positive else '固定检验门槛未通过，原结果保留。',
            next='继续核连续账户、资金差异与被动参考。' if positive and later_review.exists() else '按预先协议核后续历史段。' if positive else '不以修改参数或打开后段补救此版。')
        if not later_review.exists() and positive and args.phase=='later':latest['status_label']='开发通过，后段待验收'
        if later_review.exists() and positive:latest['status_label']='后续段通过，保留候选'
    cards.insert(0,latest)
    small_review=TEAM/'v108-review/FINAL-REVIEW-v1.json'
    small_later=TEAM/'v108c-review/FINAL-REVIEW-v1.json'
    small_accepted=small_later if small_later.exists() else small_review
    small=dict(id='nasdaq-03034',name='03034 · 小资金纳指月度趋势',status='pending',status_label='来源与代码准备',capital_hkd=10000,
        period='2024-11-01 — 2025-12-31',basis='固定开发期；当前没有已验收账户结果',
        results=[dict(cost=k,net_hkd=None,cagr_pct=None,risk_pct=None) for k in ['base','pressure']],
        conclusion='已找到年度财务报告与目标切换首日整手原件；现金口径正在独立复核。',
        next='来源通过后，一次执行固定两成本开发检验。')
    small=accepted_card(small,small_accepted,small_later)
    if not small_accepted.exists() and (TEAM/'v108-small-nasdaq-development-source/ROOT-SOURCE-ACCEPTANCE-v1.json').exists():
        small.update(status_label='开发检验，待独立验收',conclusion='现金与起点整手条件已核；492日原价已取齐，零成交量和报价异常保留。',next='完成固定两成本账户及独立复算，必要执行资料未知时不展示完整收益。')
    if (TEAM/'V108-SMALL-NASDAQ-PROTOCOL-20261117.md').exists():
        cards=[small,*[v for v in cards if v['id']=='nasdaq-monthly'],*[v for v in cards if v['id']!='nasdaq-monthly']]
    elif args.focus=='small-nasdaq':raise ValueError('03034事前协议不存在')
    hsi_review=TEAM/'v109-review/FINAL-REVIEW-v1.json'
    hsi=dict(id='hsi-02800-longhold',name='02800 · 每月复核取消到期',status='pending',status_label='既有历史单变体诊断',capital_hkd=30000,
        period='2011—2018开发／2019—2023已见后段',basis='各段独立起账；原50%预算，未知支付日股息留净应收',
        results=[dict(cost=k,net_hkd=None,cagr_pct=None,risk_pct=None) for k in ['base','pressure']],
        conclusion='只取消三月到期退出；保留原1tick/15及2tick/30成本、量额资格与现金约束。',next='固定四案和原三月基线比较，不作为全盲验证或真实到账收入。')
    hsi=accepted_card(hsi,hsi_review,study_only=True)
    if (TEAM/'V109-HOLD-DIAGNOSTIC-EXECUTION-20261117.md').exists():cards.insert(0,hsi)
    elif args.focus=='hsi-hold':raise ValueError('02800正式诊断协议不存在')
    gold=dict(id='gold-feasibility',name='黄金 ETF · 小资金可行性预检',status='pending',status_label='来源与整手预检',capital_hkd=30000,
        period='预检阶段，尚无本轮账户结果',basis='同时核对1／2／3万门槛；这里不展示策略收益',
        results=[dict(cost=k,net_hkd=None,cagr_pct=None,risk_pct=None) for k in ['base','pressure']],
        conclusion='核对02840每手1份与03081每手100份的官方来源、现金事件和费用门槛；既有V86黄金规则失败保留。',
        next='源审与可执行性通过后，先固定规则及期间，再决定是否回测。')
    gold_rule=TEAM/'V111-SPDR-LOT1-PREPARATION-20261117.md'
    gold_source=TEAM/'v111-spdr-source/SOURCE-QUALIFICATION-v1.json'
    gold_review=TEAM/'v111-review/FINAL-REVIEW-v1.json'
    if gold_rule.exists():
        gold.update(name='02840 · 单份整手月度趋势',capital_hkd=10000,period='2025-07-01 — 2026-11-16',
            status_label='执行代码准备，待验收',basis='固定新制度诊断；每月复核，40%预算，不设到期',
            conclusion='只在2025-06-30整手5→1后交易；2026零分派为条件推断，不能视为完整现金认证。',
            next='高价ETF价位和独立核算准备通过后，一次运行固定账户；目前没有已验收收益。')
        if gold_source.exists():
            quality_gold=read(gold_source)
            assert quality_gold['status']=='CONDITIONAL_FIXED_REGIME_SOURCE_READY'
            gold['conclusion']=f"{quality_gold['actual_sessions']}实际日开收盘与成交量两源一致，无零量。保留最低价异常、风险代理及2026零分派条件；暂无本轮账户结论。"
        gold=accepted_card(gold,gold_review,study_only=True)
    if (TEAM/'V110-GOLD-PREFLIGHT-20261117.md').exists():cards.insert(0,gold)
    elif args.focus=='gold':raise ValueError('黄金事前预检派单不存在')
    ipo_review=TEAM/'ipo-review-20261117/FINAL-REVIEW-v1.json'
    ipo_observation_path=TEAM/'ipo-current-observation-20261117/CURRENT-PROXY-OBSERVATION-v1.json'
    ipo_observation=None
    if ipo_observation_path.exists():
        observed=read(ipo_observation_path)
        assert observed['observation_type']=='BOUNDED_CURRENT_PROXY_DESCRIPTION_NOT_FORWARD_DECISION' and not observed['future_decision_registered']
        ipo_observation=dict(observed_at_hkt=observed['observed_at_hkt'],count=observed['count'],median_pct=observed['median_pct'],
            up_count=observed['up_count'],broken_count=observed['broken_count'],flat_count=observed['flat_count'],
            one_member_max_up_count=observed['one_member_sensitivity']['maximum_up_count'],
            observed_proxy_only=True,not_an_account_win_rate=True,paper_decision_registered=False)
    ipo=dict(status='pending')
    cash_review=TEAM/'v120-review/FINAL-REVIEW-v1.json'
    us_vti_review=TEAM/'v123-review/FINAL-REVIEW-v1.json'
    cash=conditional_diagnostic_card(cash_review,'cash-03152','03152 · 低换手现金基准','场内原价、固定成本及零分派条件；不是新增alpha')
    us_vti=conditional_diagnostic_card(us_vti_review,'us-vti','VTI · 美股月度趋势诊断','不计入分派现金、固定汇兑情景；不是完整总回报')
    if (TEAM/'V120-CASH-HISTORICAL-BENCHMARK-20261117.md').exists():cards=[cash,*cards]
    if (TEAM/'V123-US-VTI-PRICE-DIAGNOSTIC-20261117.md').exists():cards=[us_vti,*cards]
    cash_bridge_review=TEAM/'v126-review/FINAL-REVIEW-v1.json'
    if cash_bridge_review.exists():
        cards=[conditional_diagnostic_card(cash_bridge_review,'us-vti-cash-2025','VTI · 2025现金路径桥接','混合来源与假设税费'),*cards]
    gld_path=ROOT/'reports/us-gold-candidate-owner-20261117-v131/RESULTS-v1.json'
    if gld_path.exists():
        gld=read(gld_path)
        assert gld['status']=='REJECT_FIXED_V131_A_COST_PRESSURE_PRICE_DIAGNOSTIC'
        assert gld['B_status']==gld['C_status']=='NOT_OPENED_A_FAILED'
        pairs=[r for r in gld['pairs'] if r['capital_hkd']==30000]
        cards=[dict(id='us-gld-monthly',name='GLD · 固定月末趋势',status='closed',status_label='A段压力淘汰',capital_hkd=30000,
                    period='2015-01-01 — 2019-12-31',basis='条件价格诊断；固定7.8、整股、双向换汇及逐项费用；分派源未完整认证',
                    results=[dict(cost=r['cost'],net_hkd=float(r['trend_net_hkd']),cagr_pct=None,risk_pct=float(r['trend_high_low_DD_pct'])) for r in pairs],
                    conclusion='主3万压力净亏224.15港币；1万／2万压力也亏。B/C未打开。简单持有对照盈利不代表本策略通过。',
                    next='保留固定负结果，不调窗口、不以被动持有替换主策略或新增纸面候选。'),*cards]
    if sgov:
        sgov_card=dict(sgov['card'])
        if new_paper['activated']:
            sgov_card.update(status_label='条件历史通过，纸面已启',next='独立真实日期纸面已建立；新结果见纸面视图，历史净额不导入前向账本。')
        cards=[sgov_card,*cards]
    if args.focus=='paper':cards=sorted(cards,key=lambda c:c['id']!='nasdaq-monthly')
    if args.focus=='ipo':
        assert ipo_review.exists() and read(ipo_review)['decision']=='ACCEPT_NEW_OFFER_CONFIRMED_ADMISSION_PENDING'
    if args.focus=='validation':
        assert income_review.exists() and dependence_review.exists()
        assert read(dependence_review)['independent_controls_exact']==4
    current,current_later={'sp500':(latest,later_review),'small-nasdaq':(small,small_later),'hsi-hold':(hsi,None),'gold':(gold,None),'ipo':(ipo,None),'validation':(dict(status='pending'),None),'cash':(cash,None),'us-vti':(us_vti,None),'paper':(dict(status='paper'),None),'mining':(dict(status='pending'),None)}[args.focus]
    registry=[]
    for i,line in enumerate((TEAM/'README.md').read_text(encoding='utf-8').splitlines()):
        if not line.startswith('| `/root'):continue
        cells=[clean(v) for v in line.split('|')[1:-1]]
        if len(cells)!=4:continue
        version=re.search(r'V\d+[A-Z]?',cells[1])
        registry.append(dict(id=f'team-{i}',version=version.group() if version else '研究汇总',name=cells[1],
              category='recent',conclusion=cells[2],source_date=now[:10],source='工作台记录同步'))
    factor_notes=next((TEAM/f'factor-validity/FACTOR-AND-RULE-CONCLUSIONS-v{version}.json' for version in [5,4,3] if (TEAM/f'factor-validity/FACTOR-AND-RULE-CONCLUSIONS-v{version}.json').exists()),TEAM/'factor-validity/FACTOR-AND-RULE-CONCLUSIONS-v3.json')
    if factor_notes.exists():
        notes=read(factor_notes)
        assert notes['new_factor_IC_computations']==0
        for note in notes['items']:
            registry.append(dict(id='signal-note-'+note['id'],version='信号与规则综述',name=note['name'],category='recent',
                conclusion=note['conclusion'],source_date=now[:10],source='此前已验账户证据综述；与本批新因子分列'))
    for factor in factor_research['items']:
        registry.append(dict(id='new-factor-'+factor['id'],version='本批新因子',name=factor['name'],category='recent',
            conclusion=factor['conclusion']+' '+factor['limitation']+' '+factor['next'],source_date=factor.get('source_date','2026-11-17'),source='固定信号诊断；不是可执行净账户'))
    qii=evidence_updates['sgov_qii'];evaluation=evidence_updates['forward_evaluation']
    registry.append(dict(id='sgov-qii-source-v148',version='V148 · 来源核验',name='SGOV官方QII分类 · 非个人税率',category='recent',record_type='source_review',
        conclusion=f"{qii['source_events']}笔官方分类；"+'；'.join(f"{r['year']} {float(r['weighted_qii_percent']):.4f}%" for r in qii['annual'])+'。'+qii['note']+' '+qii['limitation'],
        source_date=evaluation['accepted_at_hkt'][:10],source='发行人分类及root独立来源核验；不是新因子或经济试验'))
    registry.append(dict(id='forward-evaluation-v149',version='V149 · 评价协议',name='原T0八臂 · 描述性月报协议已接受',category='recent',record_type='evaluation_protocol',
        conclusion=f"{evaluation['accepted_at_hkt']} HKT接受。"+evaluation['note']+' '+evaluation['limitation'],source_date=evaluation['accepted_at_hkt'][:10],
        source='root真实UTC接受回执；不是新纸面T0或新策略试验'))
    vti_source_review=MINING/'acceptance/VTI-SOURCE-v153-ROOT-REVIEW-v1.json'
    if vti_source_review.exists():
        vti_source=read(vti_source_review)
        assert vti_source['decision']=='ACCEPT_SOURCE_AUDIT_ONLY_NO_QUALIFICATION_UPGRADE'
        assert vti_source['newly_jointly_qualified_events']==0 and not vti_source['old_source_ledger_cost_tax_FX_weights_T0_changed']
        registry.append(dict(id='vti-source-v153',version='V153 · 来源核验',name='VTI历史付款日核验 · 来源条件保留',category='recent',record_type='source_review',
            conclusion='12笔目标未获新增的完整官方身份／日期／金额证明：2021年4笔付款日来源待核，2022—2023年8笔日历打印CUSIP与VTI身份冲突。计划付款日不是实际付款或券商到账，旧账户金额及条件结论不变；新日期官方事件可独立留证。',
            source_date='2026-11-18',source='官方原页与root源审计；不是新增因子、交易或收益'))
    forward_review=accepted_diversified_forward()
    if forward_review:
        registry.append(dict(id='diversified-forward-v160',version='V157–V162 · 程序验收',name='60／20／20组合前向程序 · 尚未激活',category='recent',record_type='implementation_milestone',
            conclusion=forward_review['site_summary']+'旧VTI历史来源条件、个人税费未知与正式统计方法待冻结均保留。',source_date=forward_review['accepted_at_hkt'][:10],
            source='公开源、资金接口和日志联合审查；不是新因子、交易或净收益'))
    if gld_path.exists():registry.append(dict(id='v131-gld-fixed',version='V131',name='GLD固定月末趋势 · A段淘汰',category='recent',
        conclusion='3万主压力−224.15港币，条件价格诊断。1万／2万压力也负，B/C未打开；passive40盈利不能替代主策略门槛。',source_date='2026-11-17',source='固定原规则及12账户封存结果'))
    if sgov:registry.append(dict(id='sgov-carry-acceptance',version='V133 / V135',name='SGOV条件历史与独立核账',category='recent',
        conclusion=sgov['card']['conclusion']+' '+sgov['limitations']+' '+sgov['comparison'],source_date='2026-11-17',source='主会话正式条件历史验收；纸面另立起点'))
    archived=ROOT/'sites/hk-quant-research-hub/dist/data/catalog.json'
    archive=read(archived) if archived.exists() else None
    if archive:
        for r in archive['strategies']:
            registry.append(dict(id='archive-'+r['id'],version='早期归档',name=r['name'],category='archive',
                 conclusion=clean(str(r.get('short_conclusion') or r.get('conclusion') or r['summary']))[:800],
                 source_date='2026-11-03',source='旧快照，结论日期保留'))
        for r in archive['factors']:
            registry.append(dict(id='old-factor-'+r['id'],version='旧因子 · '+r['status_label'],name=r['name'],category='factor-archive',
                conclusion=clean(str(r.get('conclusion') or r.get('short_conclusion') or r['summary'])),
                definition=r.get('definition'),diagnostic=' · '.join(filter(None,[r.get('stat_display'),r.get('stat_note')])),
                period=r.get('period'),source_date='2026-11-03',source='旧因子目录快照；没有用本轮结果改写原结论',
                qualification='旧US缓存已发现拆股阶跃；本条未获本轮源资格认证。旧指标仅保留为存储价格诊断。' if r.get('market')=='US' else '旧快照，本轮未重新核验本条的源、统计或可执行账户。'))
    stage_status=['done','done','done','active','pending','pending']
    if current['status']!='pending':stage_status=['done','done','done','done','pending' if current['status']=='candidate' else 'not_opened','pending' if current['status']=='candidate' else 'not_opened']
    if args.phase=='source':stage_status=['done','active','pending','pending','pending','pending']
    if args.phase=='implementation' and current['status']=='pending':stage_status=['done','done','active','pending','pending','pending']
    if args.phase=='later' and current['status']=='candidate':stage_status=['done','done','done','done','active','pending']
    if current_later is not None and current_later.exists():stage_status=['done','done','done','done','done','pending' if current['status']=='candidate' else 'not_opened']
    if current['status']=='unknown':stage_status=['done','done','done','unknown','not_opened','not_opened']
    if args.focus=='ipo':stage_status=['done','active','active','pending','not_opened','not_opened']
    if args.focus=='ipo' and ipo_observation:stage_status=['done','unknown','done','pending','not_opened','not_opened']
    if args.focus=='validation':stage_status=['done','done','done','done','done','pending']
    if args.focus=='cash' and cash_review.exists():stage_status=['done','done','done','done','done','pending']
    if args.focus=='us-vti' and us_vti_review.exists():stage_status=['done','done','done','done','done','unknown']
    if args.focus=='paper':
        observed=paper['verified_data_through']>=paper['first_forward_session']
        next_intent=observed and any(v['eligible'] and v['date']>paper['verified_data_through'] for v in paper['recorded_intents'])
        monthly_review_observed=paper['verified_data_through'][:7]>paper['first_forward_session'][:7]
        stage_status=['done','done','done','done' if observed else 'pending','done' if next_intent else 'pending','done' if monthly_review_observed else 'pending']
    if args.focus=='mining':stage_status=['done' if current_work['candidate_milestone_status']=='delivered' else 'pending','done',
        'active' if current_work['active_work']['account'] or current_work['active_work']['registration'] else 'pending','active' if current_work['active_work']['review'] else 'pending','pending','pending']
    if args.activity not in ['preparing','checking']:stage_status=['pending' if s=='active' else s for s in stage_status]
    activity_active=args.activity in ['preparing','checking'] and current['status'] in ['pending','candidate']
    if args.focus=='mining':activity_active=args.activity in ['preparing','checking'] and any(s=='active' for s in stage_status)
    activity_text={'preparing':'准备固定开发检验','checking':'固定检验执行与独立核算','waiting':'等待下一项真实证据','done':'本轮检验已验收'}[args.activity]
    if args.focus=='hsi-hold' and args.activity in ['preparing','checking']:activity_text='已见历史的固定四案单变体诊断'
    if args.phase=='later' and args.activity in ['preparing','checking']:activity_text='固定后续段与连续账户检验'
    if args.phase=='source' and args.activity in ['preparing','checking']:activity_text='发行人现金事件复核与开发源准备'
    if args.focus=='gold' and args.activity in ['preparing','checking']:activity_text='黄金ETF来源、整手与小资金费用预检'
    if args.phase=='implementation' and args.activity in ['preparing','checking']:activity_text='高价ETF执行、现金与独立核算代码准备'
    if args.focus=='ipo' and args.activity in ['preparing','checking']:activity_text='09941现金路径核对，与新时点完整首日源补证并行；准入及温度仍待核'
    if args.focus=='ipo' and ipo_observation:activity_text='当前已核样本未达原热市条件；现金路径与11月19日08:30资料固化待核'
    if args.focus=='validation':activity_text='两项稳定性检验已验收；历史正额尚未成为稳定副业收入。下一轮核现金ETF历史扣费，原纸面待真实新日线。'
    if args.focus=='cash':activity_text='固定2024/2025现金基准与低换手对照；原价扣费模型仍有分派和执行条件，不是新alpha或实际入账。'
    if args.focus=='us-vti':activity_text='本轮36个价格诊断账户已验收。分派未计入现金、汇兑是固定情景；下一步补完整现金与独立原价，不改已有参数。' if us_vti_review.exists() else '普通美股ETF月度趋势的固定价格诊断正在准备，真实现金路径仍待核。'
    ipo_terms=TEAM/'ipo-public-cash-terms-20261117/PUBLIC-TERMS-v1.json'
    if args.focus=='ipo' and ipo_terms.exists():activity_text='普通现金申购手续费公开核为0；专用截止仍有时间口径差异。保留11月19日08:30研究时点，当日决定尚未登记。'
    if args.focus=='paper':
        primary=paper['summaries']['monthly-only-base']
        activity_text=f"用户已选择历史检验通过后转固定候选纸面跟踪。03086四臂规则及真实T0保持；主臂持仓{primary['open_quantity']}份、已闭合{primary['closed_rounds']}轮。接续依赖电脑和OpenD在线，尚未安装后台定时服务。"
    if args.focus=='mining':
        activity_text=f"总目标运行中，稳定盈利尚未证实；历史候选交付只是里程碑。v151单代理残差趋势双期限训练筛退，独立复算及root验收已完成。已验收记录累计{factor_research['unique_new_signals']}个信号、{factor_research['planned_horizon_trials']}个预定期限。正式稳定性统计方法尚未冻结。"+('60／20／20组合A/B/C条件历史保留；C与A/B重叠，不能相加。v153未解除VTI历史来源条件。当前推进组合前向实施准备：年度再平衡与一次持有并列，尚未新增组合钱包或T0。' if accepted_c else '既有组合研究及原纸面按各自真实证据接续，不以新来源说明改变旧金额。')
        forward=accepted_diversified_forward()
        if forward:activity_text=f"总目标运行中，稳定盈利尚未证实。已验收{factor_research['unique_new_signals']}个信号、{factor_research['planned_horizon_trials']}个期限；当前并行研究低下行波动候选，尚不计入已验收数。"+forward['site_summary']+'正式稳定性统计方法尚未冻结；旧历史金额与原03086／SGOV起点保持。'
        if forward and accepted_downside_review():activity_text=f"总目标运行中，稳定盈利尚未证实。已验收{factor_research['unique_new_signals']}个信号、{factor_research['planned_horizon_trials']}个期限；低下行波动首次固定训练已独立复算，两期限均未通过收益排序筛选，不代表低风险配置没有价值。"+forward['site_summary']+'正式稳定性统计方法尚未冻结；原纸面及历史金额保持。'
        continuation=project_layered_evaluation_and_flot(evidence_updates,current_work,cards,registry,args.activity)
        if continuation:activity_text=continuation
    project_hk_cash_addendum(evidence_updates,current_work,registry)
    if 'hk_cash_2024' in evidence_updates:
        activity_text=activity_text.replace('港币现金基准资料核查继续。','港币现金基准2024零普通分派来源局部补强已接受；2025及全期单位条件保留。')
    actual_continuation=project_actual_diversified_continuation(diversified,evidence_updates,current_work,registry)
    if actual_continuation and args.focus=='mining':activity_text=actual_continuation
    intermediate=accepted_intermediate_review()
    if intermediate and args.focus=='mining':
        current_work['owners'].append(dict(name='最新因子筛选',task=intermediate['site_factor']['conclusion'],status='snapshot'))
        activity_text+=f" 最新中间期动量的20／60日固定筛选均未通过；累计{factor_research['unique_new_signals']}个已验收信号、{factor_research['planned_horizon_trials']}个期限，仍无稳定盈利证明。"
    if args.focus=='mining':
        wrapper_owners=[o for o in read(MINING/'TEAM.json')['owners'] if any('hk-usd-cash-wrapper-preflight-owner-20261118-v181/' in p for p in o['write_paths'])]
        if wrapper_owners:
            wrapper_active=any(o['status']=='ACTIVE' for o in wrapper_owners)
            current_work['owners'].append(dict(name='下一机制预检',status='active' if wrapper_active else 'snapshot',
                task=('正在核查' if wrapper_active else '已交回')+'03196美元货币ETF港币柜台的官方身份、整手与费用可行性；这一步尚未计算历史收益，不增加有效因子或盈利策略数。'))
    wrapper_source=project_hk_usd_cash_source(evidence_updates,current_work,registry)
    wrapper_activity=project_hk_usd_activity(evidence_updates,current_work,registry)
    tip_source_work=project_tip_source_work(current_work) if args.focus=='mining' else None
    tip_history,tip_source_review,tip_account_review=project_tip_history(current_work,cards,registry,evidence_updates)
    tip_continuation,tip_B_source_review,tip_B_account_review=project_tip_continuation(current_work,cards,registry)
    next_factor=next_factor_progress(args.activity) if args.focus=='mining' else None
    paper_progress=paper_progress_text(paper,new_paper,diversified)
    if tip_B_account_review and args.focus=='mining':
        current_work['owners'].append(dict(name='价格延迟因子验收' if next_factor['root_accepted'] else '下一因子训练与复核',status='active' if next_factor['active_at_snapshot'] else 'snapshot',task=next_factor['task']))
    for owner in current_work['owners']:
        if owner['name']=='两套固定纸面':owner.update(name='三套固定纸面',status='snapshot',task=paper_progress)
    amihud=accepted_amihud_review()
    filing_event=filing_event_projection() if args.focus=='mining' else None
    form4=form4_projection() if args.focus=='mining' else None
    merger=merger_projection() if args.focus=='mining' else None
    merger_execution_control=civitas_projection() if merger else None
    merger_cost_control=merger_cost_projection() if merger else None
    merger_review=merger_review_projection() if merger else None
    merger_stress=merger_stress_projection() if merger else None
    ief_result=ief_result_projection() if args.focus=='mining' else None
    southbound=southbound_projection() if args.focus=='mining' else None
    pdbc_preflight=pdbc_preflight_projection() if args.focus=='mining' else None
    if args.focus=='mining':
        team=read(MINING/'TEAM.json')
        checking=args.activity in ['preparing','checking']
        filing_active=checking and any(o['status']=='ACTIVE' and any('us-filing-source-pilot-20261119-v208/' in p for p in o['write_paths']) for o in team['owners'])
        if filing_event:
            filing_task=('四家公司八份原始公告已核实。20日事件诊断已完成，下方可查看每一例及费用敏感性。'
                         if filing_event['result'] else '四家公司八份原始公告已核实。20日事件诊断等待验收。')
            if filing_event.get('expansion'):
                filing_task='四家公司48份新增财报已核实并独立复算。下方对比只买盈利增长和每次公告都买，保留首批八次结果。'
        else:
            filing_task='正在核对美股财报披露时点与当期公告中的盈利数据。' if filing_active else None
        if filing_task:current_work['owners'].append(dict(name='美股财报事件',status='snapshot' if filing_event else 'active',task=filing_task))
        root_running=checking and any(o['owner']=='/root' and o['status']=='ACTIVE' for o in team['owners'])
        audit_running=checking and any(o['status']=='ACTIVE' and any('v187/' in p for p in o['write_paths']) for o in team['owners'])
        current_work['owners']=[o for o in current_work['owners'] if o['name']!='主会话核验与发布']
        current_work['owners'].append(dict(name='主会话核验与发布',status='active' if root_running else 'snapshot',
            task='同步48份财报的同机会比较；跟踪原有纸面账户。' if filing_event and filing_event.get('expansion') else '同步财报事件检验与三ETF组合的首日成本拆解。' if filing_event else '同步TIP固定后段结论、实际日期纸面接续与下一因子审核状态。'))
        current_work['owners'].append(dict(name='Amihud固定筛选',status='snapshot' if amihud or not audit_running else 'active',
            task=amihud['site_factor']['conclusion'] if amihud else 'Amihud固定训练已首跑，独立审计与root验收尚未完成；不展示作者指标，也不增加已验收信号或期限。'))
        activity_text=f"总目标运行中，稳定盈利尚未证实；历史候选交付仍只是里程碑。当前已验收{factor_research['unique_new_signals']}个信号、{factor_research['planned_horizon_trials']}个预定期限。"
        activity_text+=('Amihud双期限固定排序筛选已独立复核并由root接受，结果与限制见因子区。' if amihud else 'Amihud固定筛选正在独立核验，验收前不展示结果或增加计数。')
        if wrapper_source:activity_text+=wrapper_source['site_summary']
        if wrapper_activity:activity_text+=wrapper_activity['site_summary']
        if tip_B_account_review:activity_text+=tip_continuation['conclusion']+' A段原结果保留；A/B各自起账，不合成为连续账户，不是新增IC因子。TIP固定后段筛退。'+next_factor['task']
        elif tip_account_review:activity_text+='TIP固定2015—2019一次持有的A段条件历史已独立核对并由root接受；这是五年累计模型结果，B段仅准备、尚未经济检验，不是稳定盈利或新增IC因子。'
        elif tip_source_work:activity_text+='TIP通胀挂钩国债固定A段源已接受，账户结果等待root接受，不展示作者收益；B段仅准备、尚未经济检验。'
        activity_text+=paper_progress
        if filing_task:activity_text=filing_task+' '+activity_text
    source_paths={'nasdaq':'v103-review/FINAL-REVIEW-v1.json','dividend':'v102-review/FINAL-REVIEW-v1.json','sp500_source':'v106-sp500-development-source/SOURCE-QUALIFICATION-v1.json'}
    if accepted.exists():source_paths['sp500_accepted']=str(accepted.relative_to(TEAM))
    if small_accepted.exists():source_paths['small_nasdaq_accepted']=str(small_accepted.relative_to(TEAM))
    if hsi_review.exists():source_paths['hsi_hold_accepted']=str(hsi_review.relative_to(TEAM))
    if (TEAM/'V108-SMALL-NASDAQ-PROTOCOL-20261117.md').exists():source_paths['small_nasdaq_protocol']='V108-SMALL-NASDAQ-PROTOCOL-20261117.md'
    if (TEAM/'V109-HOLD-DIAGNOSTIC-EXECUTION-20261117.md').exists():source_paths['hsi_hold_protocol']='V109-HOLD-DIAGNOSTIC-EXECUTION-20261117.md'
    if (TEAM/'V110-GOLD-PREFLIGHT-20261117.md').exists():source_paths['gold_preflight_protocol']='V110-GOLD-PREFLIGHT-20261117.md'
    if gold_rule.exists():source_paths['gold_rule']=str(gold_rule.relative_to(TEAM))
    if gold_source.exists():source_paths['gold_window_source']=str(gold_source.relative_to(TEAM))
    if gold_review.exists():source_paths['gold_accepted']=str(gold_review.relative_to(TEAM))
    if ipo_review.exists():source_paths['ipo_primary_accepted']=str(ipo_review.relative_to(TEAM))
    if ipo_observation_path.exists():source_paths['ipo_current_observation']=str(ipo_observation_path.relative_to(TEAM))
    if factor_notes.exists():source_paths['signal_and_rule_notes']=str(factor_notes.relative_to(TEAM))
    if income_review.exists():source_paths['nasdaq_income_distribution']=str(income_review.relative_to(TEAM))
    if dependence_review.exists():source_paths['ipo_allotment_dependence']=str(dependence_review.relative_to(TEAM))
    if (TEAM/'v116-cash-quote-preflight/V116B-ISSUER-NAV-QUALIFICATION-v1.json').exists():source_paths['cash_issuer_nav']='v116-cash-quote-preflight/V116B-ISSUER-NAV-QUALIFICATION-v1.json'
    if cash_review.exists():source_paths['cash_historical_benchmark']=str(cash_review.relative_to(TEAM))
    if us_vti_review.exists():source_paths['US_VTI_price_diagnostic']=str(us_vti_review.relative_to(TEAM))
    if ipo_terms.exists():source_paths['IPO_public_cash_terms']=str(ipo_terms.relative_to(TEAM))
    if cash_bridge_review.exists():source_paths['US_VTI_2025_cash_bridge']=str(cash_bridge_review.relative_to(TEAM))
    if (TEAM/'paper-transition-20261117/USER-CRITERION-v1.json').exists():source_paths['user_paper_transition']='paper-transition-20261117/USER-CRITERION-v1.json'
    stage_names=(['已有规则','收益分布','配售依赖','现金对照','独立核账','新前向观察'] if args.focus=='validation' else ['原前向协议','发售资格与截止','首日源补证','08:30资料固化','分配与资金回流','首日退出证据'] if args.focus=='ipo' else ['规则固定','原价与事件','现金与成本','开发检验','后续历史段','真实日期纸面'])
    if args.focus=='cash':stage_names=['规则固定','历史来源','现金与费用','2024检验','2025与独立核账','实际成交观察']
    if args.focus=='us-vti':stage_names=['规则固定','长历史来源','价格诊断','后续历史段','独立核账','完整现金补证']
    if args.focus=='paper':stage_names=['历史检验','规则冻结','纸面起点','新会话观察','意向接续','月初复核']
    if args.focus=='mining':stage_names=['历史候选里程碑','A/B/C条件历史' if accepted_c else 'A/B条件验收' if accepted_b else 'A段条件验收' if accepted_a else '组合条件资料','组合前向实现准备' if accepted_c else 'C连续账户研究' if accepted_b else 'B段冻结准备' if accepted_a else 'A段账户实现','研究交付核验' if accepted_c else 'C独立核验' if accepted_b else '后续独立核验' if accepted_a else '独立账户核验','持续前向样本','稳定盈利证据']
    if args.focus=='mining' and current_work['active_work']['registration']:stage_names[2]='组合前向程序核验'
    if args.focus=='mining' and accepted_diversified_forward():
        stage_names[2]='组合前向程序已验收';stage_status[2]='done'
    stage_details=[None]*6
    if args.focus=='mining':stage_details=['历史阶段已交付','条件历史已复核' if accepted_c else '各自起账条件通过' if accepted_b else 'A段条件通过' if accepted_a else '有条件采用',
        '尚未激活新组合纸面' if current_work['active_work']['registration'] else '同步时进行中' if stage_status[2]=='active' else '等待实际新进展','同步时进行中' if stage_status[3]=='active' else '等待实际新进展','描述性月报已接受；待新样本','统计方法尚未冻结']
    if args.focus=='mining' and diversified['activated']:
        stage_names[2]='组合实际纸面已激活';stage_details[2]='保留本次实际原T0'
        stage_details[4]=f"组合已观察{diversified['observations']}会话；原两套起点不变"
        stage_details[5]='正式推断未启用；盈利未证'
    if args.focus=='mining' and tip_account_review:
        stage_names[3]='TIP历史验收与后段准备';stage_details[3]='A条件历史已接受；B尚未经济检验'
    if args.focus=='mining' and tip_B_account_review:
        stage_names[3]='本轮核验与公开同步' if next_factor['root_accepted'] else '下一因子训练与复核';stage_details[3]=next_factor['task']
        stage_status[3]='active' if next_factor['active_at_snapshot'] or current_work['active_work']['review'] else 'pending'
        stage_details[1]+='；TIP B固定后段筛退'
    if args.focus=='mining':
        activity_active=args.activity in ['preparing','checking'] and any(s=='active' for s in stage_status)
    if filing_event:
        stage_names[3]='财报事件核验与同步'
        stage_details[3]=filing_task
    extra_sources={
        'mining_goal':MINING/'GOAL.md','mining_scope':MINING/'GOAL-SCOPE-ADDENDUM-v1.json','mining_team':MINING/'TEAM.json',
        'fip_protocol':MINING/'PROTOCOL-v1.json','fip_original':MINING/'RESULT-v1.json','fip_calendar_correction':MINING/'calendar-correction-v2/RESULT.json',
        'fip_corrected_findings':MINING/'calendar-correction-v2/FINDINGS.md',
        'liquidity_factor':ROOT/'reports/hk-liquidity-factor-owner-20261117-v130/RESULT-v1.json',
        'us_anchor_factor':ROOT/'reports/us-anchor-factor-owner-20261117-v132/RESULT-v1.json',
        'old_factor_catalog_review':ROOT/'reports/us-anchor-factor-owner-20261117-v132/OLD-CATALOG-REVIEW-v1.json'}
    if form4:
        extra_sources['form4_root_acceptance']=FORM4_RECEIPT
        if 'annual' in form4:
            extra_sources['form4_annual_root_acceptance']=FORM4_ANNUAL_RECEIPT
            if 'attachment_audit' in form4['annual']:
                extra_sources['form4_attachment_audit_root_acceptance']=FORM4_AUDIT_RECEIPT
        form4_task=('固定40股的2018年全年申报结构已核对，正在逐份核查候选原件的交易场所。'
                    if 'annual' in form4 else '四家公司单季来源试点已复核，下一步核对固定40股的全年申报覆盖。')
        if 'final_review' in form4.get('annual',{}):
            extra_sources['form4_final_root_acceptance']=FORM4_FINAL_RECEIPT
            form4_task='固定样本的 Form 4 原件来源核查已收尾。严格公开市场买入证据不足，本轮未做收益检验。'
        current_work['owners'].append(dict(name='美股 Form 4 披露',status='snapshot',task=form4_task))
    if merger:
        extra_sources['merger_root_acceptance']=MERGER_RECEIPT
        if merger_execution_control:
            extra_sources['merger_civitas_root_acceptance']=CIVITAS_RECEIPT
        if merger_cost_control:
            extra_sources['merger_cost_control']=MERGER_EXECUTION_CHECKS
        if merger_review:
            extra_sources['merger_review_progress']=MERGER_REVIEW_RECEIPT
        if merger_review and 'closeout' in merger_review:
            extra_sources['merger_vote_closeout']=MERGER_CLOSEOUT_RECEIPT
            merger_task='试点补查的 122 份投票申报已全部核过，新增合格事件为 0。PacBio 两个退出日期已对照两家行情发布方，仍需核对可执行性与现金到帐。'
        elif merger_review:
            merger_task='已完成 125 份代理书分类，并从 122 份补取的投票申报提取正文。继续核对 106 份仅分诊的投票材料及可执行价格。'
        else:
            merger_task='正在核对 2019 年第一季度股东批准样例、并购终局和可执行行情。'
        if merger_stress:
            extra_sources['merger_failure_and_timing']=MERGER_STRESS_RECEIPT
            merger_task='固定候选中，PACB 全仓未通过失败压力筛选。已复核 36 个损失情景和 12 个资金排程，组合收益待验证。'
        current_work['owners'].append(dict(name='美股现金并购',status='snapshot',
            task=merger_task))
    if pdbc_preflight:
        extra_sources['pdbc_risk_preflight']=PDBC_PREFLIGHT_RECEIPT
        losses='、'.join(f"{float(row['mark_change_hkd']):,.0f}" for row in pdbc_preflight['tiers'])
        current_work['owners'].append(dict(name='PDBC 商品 ETF',status='snapshot',
            task=f'2015 年两个价格端点由富途 OpenD 与 Yahoo 对照。在固定汇率下，1 万、2 万、3 万港币三档的整股市值变化分别约为 {losses} 港币，均低于 −20%。全仓持有未通过风险初筛。'))
    if ief_result:
        extra_sources['fomc_ief_account']=IEF_RESULT_RECEIPT
        current_work['owners'].append(dict(name='联储降息后的 IEF 持有检验',status='snapshot',
            task='双源、三档本金和两种分派预扣情景已核。9 个降息窗口对照 9 个维持利率窗口，24 个情景的平均匹配差额均为负，固定降息择时规则筛退。'))
    elif args.focus=='mining' and IEF_PREFLIGHT_RECEIPT.exists():
        ief=read(IEF_PREFLIGHT_RECEIPT)
        assert ief['decision']=='SOURCE_PILOT_ONLY_CASH_EVENTS_PENDING' and ief['return_tests']==0
        assert ief['pins']
        for path,expected in ief['pins'].items():
            source=(ROOT/path).resolve()
            assert source.is_relative_to(ROOT) and digest(source)==expected,path
        extra_sources['fomc_ief_preflight']=IEF_PREFLIGHT_RECEIPT
        current_work['owners'].append(dict(name='联储降息后的 IEF 持有检验',status='snapshot',
            task='已核三个预定降息日和一个维持决议。四个窗口的 8 个开盘端点均有两源报价，其中 1 个相差半美分。待补发行人现金事件，暂无收益结果。'))
    if merger and HK_NOV19_RECEIPT.exists():
        hkn=read(HK_NOV19_RECEIPT)
        assert hkn['observed'] is False and hkn['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in hkn['pins'].items())
        extra_sources['hk_03086_nov19_collection']=HK_NOV19_RECEIPT
        current_work['owners'].append(dict(name='03086 · 11月19日纸面',status='snapshot',
            task='收盘后连接本机富途 OpenD 超时，11 月 19 日未取得完整日线。纸面最后确认到 11 月 18 日，盘前登记缺口保留。'))
    elif merger:
        current_work['owners'].append(dict(name='03086 · 11月19日纸面',status='snapshot',
            task='香港时间09:00前的登记缺失。按11月18日可用资料只读核算，11月19日为非月度复核日，四组均持现金，规则未安排买卖。16:30才取完整日线。'))
    for name,file in [('continuous_goal','GOAL-CONTINUOUS-v2.md'),('restored_goal_receipt','GOAL-RESTORED-RECEIPT-v2.json')]:
        if (MINING/file).exists():extra_sources[name]=MINING/file
    for version,folder,review_file in [('v141','us-intraday-persistence-owner-20261117-v141','US-INTRADAY-v141-ROOT-REVIEW-v1.json'),
                                      ('v145','us-max-lottery-owner-20261117-v145','MAX-v145-ROOT-REVIEW-v1.json'),
                                      ('v147','us-dividend-yield-owner-20261118-v147','DIVIDEND-YIELD-v147-ROOT-REVIEW-v1.json')]:
        for file in ['RESULT-v1.json','PROTOCOL-v1.json','FINDINGS.md']:
            extra_sources[version+'_'+file]=ROOT/'reports'/folder/file
        extra_sources[version+'_root_review']=MINING/'acceptance'/review_file
    extra_sources['v145_root_verify']=MINING/'acceptance/MAX-v145-ROOT-VERIFY-v1.json'
    extra_sources['v147_root_verify']=MINING/'acceptance/DIVIDEND-YIELD-v147-ROOT-VERIFY-v1.json'
    residual_review=MINING/'acceptance/RESIDUAL-v151-ROOT-REVIEW-v1.json'
    if residual_review.exists():
        extra_sources['v151_root_review']=residual_review
        extra_sources['v151_result']=ROOT/'reports/us-next-factor-preparation-owner-20261118-v151/RESULT-v1.json'
        extra_sources['v151_protocol']=ROOT/'reports/us-next-factor-preparation-owner-20261118-v151/NEXT-PROTOCOL-v1.json'
        extra_sources['v151_root_verify']=MINING/'acceptance/RESIDUAL-v151-ROOT-VERIFY-v1.json'
    if vti_source_review.exists():extra_sources['v153_root_source_review']=vti_source_review
    if accepted_diversified_forward():
        extra_sources['v160_forward_root_review']=MINING/'acceptance/DIVERSIFIED-FORWARD-v157-v160-ROOT-REVIEW-v1.json'
        extra_sources['v160_package_freeze']=ROOT/'reports/us-diversified-forward-coordinator-20261118-v160/PACKAGE-FREEZE-v1.json'
        extra_sources['v160_root_acceptance']=ROOT/'reports/us-diversified-forward-coordinator-20261118-v160/ROOT-ACCEPTANCE-v1.json'
    if accepted_downside_review():
        extra_sources['v164_root_review']=MINING/'acceptance/DOWNSIDE-v164-ROOT-REVIEW-v1.json'
        extra_sources['v164_result']=ROOT/'reports/us-downside-risk-validation-owner-20261118-v164/RESULT-v1.json'
        extra_sources['v164_protocol']=ROOT/'reports/us-downside-risk-validation-owner-20261118-v164/PROTOCOL-v1.json'
    if accepted_intermediate_review():extra_sources['v177_root_review']=MINING/'acceptance/INTERMEDIATE-v177-ROOT-REVIEW-v1.json'
    if amihud:extra_sources['v186_root_review']=MINING/'acceptance/AMIHUD-v186-ROOT-REVIEW-v1.json'
    if accepted_peer_delay_review():extra_sources['v204_v207_root_review']=MINING/'acceptance/PEER-DELAY-v204-v207-ROOT-REVIEW-v1.json'
    if wrapper_source:extra_sources['v183_v184_root_review']=MINING/'acceptance/HK-USD-CASH-v183-v184-ROOT-REVIEW-v1.json'
    if wrapper_activity:extra_sources['v190_v191_root_review']=MINING/'acceptance/HK-USD-ACTIVITY-v190-v191-ROOT-REVIEW-v1.json'
    if tip_source_work:extra_sources['v192_tip_preparation']=MINING/'acceptance/TIP-PREP-v192-ROOT-REVIEW-v1.json'
    if tip_source_review:extra_sources['v193_v195_tip_source']=MINING/'acceptance/TIP-SOURCE-v193-v195-ROOT-REVIEW-v1.json'
    if tip_account_review:
        extra_sources['v196_v197_tip_account']=MINING/'acceptance/TIP-ACCOUNT-v196-v197-ROOT-REVIEW-v1.json'
        for key in ['result','primary_daily']:extra_sources['tip_accepted_'+key]=tip_accepted_file(tip_account_review,key)
        extra_sources['tip_B_preparation_protocol']=MINING/'tip-continuation-protocol-v198/PROTOCOL-v1.json'
    if tip_B_source_review:extra_sources['v198_v200_tip_B_source']=MINING/'acceptance/TIP-B-SOURCE-v198-v200-ROOT-REVIEW-v1.json'
    if tip_B_account_review:
        extra_sources['v201_v202_tip_B_account']=MINING/'acceptance/TIP-B-ACCOUNT-v201-v202-ROOT-REVIEW-v1.json'
        for key in ['result','primary_daily']:extra_sources['tip_B_accepted_'+key]=tip_accepted_file(tip_B_account_review,key)
    extra_sources['v148_root_review']=MINING/'acceptance/SGOV-QII-v148-ROOT-REVIEW-v1.json'
    extra_sources['v148_classification']=ROOT/'reports/us-cash-tax-fee-source-owner-20261118-v148/SGOV-QII-QUALIFICATION-v2.json'
    extra_sources['v148_source_findings']=ROOT/'reports/us-cash-tax-fee-source-owner-20261118-v148/SOURCE-FINDINGS-v1.md'
    if filing_event:
        for filename in ['FILING-SOURCE-v208-v210-ROOT-v1.json','FILING-EVENT-v211-ROOT-v1.json','FILING-EVENT-v211-EQUAL-OPPORTUNITY.json','FILING-SOURCE-v212-ROOT-v1.json','FILING-EVENT-v214-ROOT-v1.json']:
            path=MINING/'acceptance'/filename
            if path.exists():extra_sources[path.stem]=path
    extra_sources['v149_root_acceptance']=MINING/'acceptance/FORWARD-EVALUATION-v149-ROOT-ACCEPTANCE-v1.json'
    extra_sources['v149_root_completion']=MINING/'acceptance/FORWARD-EVALUATION-v149-ROOT-COMPLETION-v1.json'
    for key,filename in [('v170_layered_measurement','FORWARD-METHOD-v167-v170-ROOT-ACCEPTANCE-v1.json'),('v169_flot_preflight','FLOT-v169-ROOT-REVIEW-v1.json'),('v172_flot_source','FLOT-SOURCE-v172-ROOT-REVIEW-v1.json'),('v173_exit_measurement','FORWARD-EXIT-v171-v173-ROOT-REVIEW-v1.json'),('v175_flot_history','FLOT-ACCOUNT-v174-v175-ROOT-REVIEW-v1.json')]:
        path=MINING/'acceptance'/filename
        if path.exists():extra_sources[key]=path
    cash_addendum=MINING/'acceptance/HK-CASH-v176-ROOT-REVIEW-v1.json'
    if cash_addendum.exists():extra_sources['v176_hk_cash_source_addendum']=cash_addendum
    if diversified['activated']:extra_sources['v179_actual_paper_continuation']=DIVERSIFIED_RECEIPT
    if diversified['activated']:extra_sources['latest_actual_paper_continuation']=ROOT/diversified['root_receipt']
    if next_factor:
        for name in ['PROTOCOL-v1.json','RUN-START-v1.json','OUTPUT-MANIFEST-v1.json']:
            candidate_path=ROOT/'reports/next-factor-candidate-owner-20261118-v204'/name
            if candidate_path.exists():extra_sources['v204_progress_'+name]=candidate_path
    extra_sources['v144_protocol']=ROOT/'reports/us-diversified-carry-owner-20261117-v144/PROTOCOL-v1.json'
    extra_sources['v144_conditional_use']=MINING/'portfolio-source-v144/CONDITIONAL-USE-v1.md'
    portfolio_review=MINING/'acceptance/DIVERSIFIED-v144-A-ROOT-REVIEW-v2.json'
    if portfolio_review.exists():
        extra_sources['v144_A_root_review_v2']=portfolio_review
        extra_sources['v144_A_summaries_v2']=ROOT/'reports/us-diversified-carry-owner-20261117-v144/A-v2/ALL-A-SUMMARIES-v2.json'
        extra_sources['v144_A_primary_result_v2']=ROOT/'reports/us-diversified-carry-owner-20261117-v144/A-v2/accounts/A_main_HKD30000_pressure/result.json'
        extra_sources['v144_fee_scenario_clarification']=MINING/'acceptance/FEE-SCENARIO-CLARIFICATION-v1.md'
        extra_sources['v144_A_concentration']=MINING/'acceptance/DIVERSIFIED-v144-A-CONCENTRATION-v1.json'
    b_review_path=MINING/'acceptance/DIVERSIFIED-v144-B-ROOT-REVIEW-v1.json'
    if b_review_path.exists():
        extra_sources['v144_B_root_review']=b_review_path
        extra_sources['v144_B_summaries']=ROOT/'reports/us-diversified-carry-owner-20261117-v144/B-v1/ALL-B-SUMMARIES-v1.json'
    c_review_path=MINING/'acceptance/DIVERSIFIED-v144-C-ROOT-REVIEW-v1.json'
    if c_review_path.exists():
        extra_sources['v144_C_root_review']=c_review_path
        extra_sources['v144_ABC_total']=ROOT/'reports/us-diversified-carry-owner-20261117-v144/C-v1/ABC-TOTAL-v1.json'
    if archive:extra_sources['old_catalog']=archived
    if gld_path.exists():extra_sources['us_gld_fixed']=gld_path
    if sgov:
        extra_sources.update(sgov_history_review=MINING/'sgov-review/FINAL-REVIEW-v1.json',
                             sgov_missed_entry=MINING/'sgov-sensitivity-v1/RESULT.json',
                             sgov_history_chart=MINING/'sgov-review/SGOV-history-v1.png')
    source_folder=ROOT/'reports/us-action-panel-owner-20261117-v137'
    for p in source_folder.glob('CAPTURE-RECEIPT-v*.json'):extra_sources['source_'+p.stem]=p
    if (source_folder/'QUALIFICATION-v1.json').exists():extra_sources['us_action_panel_qualification']=source_folder/'QUALIFICATION-v1.json'
    if (SGOV_PACKET/'ROOT-ACCEPTANCE-v1.json').exists():
        extra_sources['sgov_paper_root_acceptance']=SGOV_PACKET/'ROOT-ACCEPTANCE-v1.json'
        extra_sources['sgov_paper_policy']=SGOV_PACKET/'POLICY-v1.json'
    if (MINING/'sgov-review/PAPER-ACTIVATION-ACCEPTANCE-v1.json').exists():
        extra_sources['sgov_real_paper_activation']=MINING/'sgov-review/PAPER-ACTIVATION-ACCEPTANCE-v1.json'
    # These legacy rows used the export day as source_date. Keep the published date
    # when their actual content is unchanged, so a refresh is not new evidence.
    legacy_dates=ROOT/'reports/research-tip-continuation-dashboard-owner-20261118-v203/BASELINE-SNAPSHOT-V22.json'
    if legacy_dates.exists():
        original={r['id']:r for r in read(legacy_dates)['registry']}
        for row in registry:
            before=original.get(row['id'])
            if row['id'].startswith(('team-','signal-note-')) and before and \
               {k:v for k,v in row.items() if k!='source_date'}=={k:v for k,v in before.items() if k!='source_date'}:
                row['source_date']=before['source_date']
        extra_sources['published_V22_legacy_record_dates']=legacy_dates
    if southbound:
        extra_sources['hk_southbound_first_eligibility']=SOUTHBOUND_RECEIPT
        march_checked='march_controls' in southbound
        if march_checked:
            extra_sources['hk_southbound_march_matching']=SOUTHBOUND_MARCH_RECEIPT
        if 'control_closeout' in southbound:
            extra_sources['hk_southbound_control_closeout']=HK_CONTROL_CLOSEOUT
        current_work['owners'].insert(0,dict(name='港股通首次开放买入',status='snapshot',
            task=('3 月同批 14 只均已复原沪深资格。上市龄筛后 8 只，再按成交额筛至 4 只。待核当时的行业、指数市值分组和自由流通市值。'
                  if march_checked else '沪深两案各核到一次调入。已算开盘整手与回本门槛。同批指数对照的行业、规模、成交额及事前资格待核。')))
        if 'control_closeout' in southbound:
            current_work['owners'][0]['task']='3 月 4 只通过成交额筛选的对照均不符行业或市值分组。9 月唯一同组对照的富途成交额为目标的 2.0050 倍，超过 2 倍上限。两批均无合格配对，未检验收益。'
    if args.focus=='mining' and ISSUER_TENDER_RECEIPT.exists():
        tender=read(ISSUER_TENDER_RECEIPT)
        assert tender['qualified_candidates']==tender['return_tests']==0 and tender['pins']
        for name,expected in tender['pins'].items():
            path=(ROOT/name).resolve()
            assert path.is_relative_to(ROOT) and digest(path)==expected,name
        extra_sources['us_issuer_tender_preflight']=ISSUER_TENDER_RECEIPT
        current_work['owners'].insert(1,dict(name='美股发行人现金要约',status='snapshot',task=(
            f"SEC 一季度 {tender['q1_initial']} 份初始要约已登记。1 月 {tender['january_initial']} 份中 "
            f"{tender['january_source_excluded']} 份已由原件排除，{tender['january_unknown']} 份仍待核固定价格及不足百股优先条款。")))
    if args.focus=='mining' and TENDER_CLOSEOUT.exists():
        t=read(TENDER_CLOSEOUT)
        assert t['january_initial']==t['january_source_excluded']==38 and t['january_unknown']==t['return_tests']==t['qualified_candidates']==0
        assert all(digest(ROOT/path)==expected for path,expected in t['pins'].items())
        extra_sources['us_issuer_tender_closeout']=TENDER_CLOSEOUT
        current_work['owners'][1]['task']='第一季度登记 151 宗。1 月 38 宗全部排除。3 月 RBNE 原件确认每股 3 美元现金及最多 99 股的优先条款，富途办理和买入后资格待证。尚无通过资格的候选或收益检验。'
    if args.focus=='mining' and TENDER_COVERAGE.exists():
        tc=read(TENDER_COVERAGE)
        te=read(TENDER_EXECUTION)
        for receipt in (tc,te):
            assert receipt['qualified_candidates']==receipt['return_tests']==receipt['actual_orders']==0
            assert all(digest(ROOT/path)==expected for path,expected in receipt['pins'].items())
        extra_sources['us_issuer_tender_coverage']=TENDER_COVERAGE
        extra_sources['us_issuer_tender_execution']=TENDER_EXECUTION
        tf=tc['february']
        feb=(f"2 月 {tf['total']} 宗排除 {tf['excluded']} 宗，{tf['unknown']} 宗未知。"
             if tf['delivered'] else '2 月 63 宗仍在核原件。')
        current_work['owners'][1]['task']=(
            '第一季度登记 151 宗。1 月 38 宗全部排除。'+feb+
            '3 月 50 宗排除 49 宗，只留 RBNE 条款候选，富途办理待证。')
        current_work['owners'].insert(2,dict(name='不足百股要约 · 富途与税费',status='snapshot',
            task='富途曾受理 2023 年 Docebo 的 99 股优先申报，该次券商截止比发行人早 8 天 14 小时。另核 2026 年 Docebo 的跨境申报：20.40 美元定价在 15% 预扣税情景下折至约 18.56 美元，低于正式要约后的参考开盘 19.26 美元。尚无通过账户资格的案例或收益检验。'))
    if args.focus=='mining' and TENDER_BROKER.exists():
        tb=read(TENDER_BROKER)
        assert tb['return_tests']==tb['qualified_candidates']==tb['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in tb['pins'].items())
        extra_sources['us_issuer_tender_broker_first']=TENDER_BROKER
        current_work['owners'].insert(3,dict(name='富途专属公告抽查',status='snapshot',
            task='5 宗历史通知中，4 宗初始价格不固定。2023 年 Docebo 每股 55 美元回购，假设对视同股息部分预扣 15%，估算每股到手 47.95 美元，低于 49.18 和 48.37 美元两个开盘参考。三档本金均未过门槛，未计券商费。RBNE 仍待事件专属证据。'))
    next_exec=MINING/'acceptance/EXECUTION-NEW-MECHANISMS-v281-v282-ROOT-v1.json'
    if args.focus=='mining' and next_exec.exists():
        e=read(next_exec)
        assert e['return_tests']==e['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in e['pins'].items())
        extra_sources['new_execution_mechanisms']=next_exec
        current_work['owners'][4:4]=[
            dict(name='港股 03115 · 月度波动筛选',status='snapshot',
                 task='60 个月仅 44 个月具合格信号，16 个月因收盘时段成交数据缺口未知。按原开盘价、未扣费且有正成交字段，1 万／2 万／3 万档名义可负担 47／59／59 个月。未做收益检验。下一步查官方恒指总收益数据。'),
            dict(name='美股 SPY · 失业率信号筛选',status='snapshot',
                 task='2020–2025 年可见 15 个信号达标月，却只集中于 2 次独立触发，低于事先设定的 3 次。没有运行 SPY 收益回测。')]
    benchmark_breadth=MINING/'acceptance/VOLATILITY-BENCHMARK-AND-US-BREADTH-v287-v290-ROOT-v1.json'
    if args.focus=='mining' and benchmark_breadth.exists():
        b=read(benchmark_breadth)
        assert b['new_paper_accounts']==b['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in b['pins'].items())
        extra_sources['benchmark_and_us_breadth']=benchmark_breadth
        current_work['owners'][6:6]=[
            dict(name='港股 03115 · 独立基准信号',status='snapshot',
                 task='BlackRock 的历史基准覆盖 60 个窗口。2017–2021 年图表指示 55 月持有、5 月持现金，次月第二交易日执行字段有 2 月异常。净总收益基准的身份和发布制度已核，逐日网页历史取值时点仍待证。未做 03115 账户收益回测。'),
            dict(name='美股 VTI＋GLD · 双确认',status='snapshot',
                 task='2021–2023 年开发段压力成本后，1 万／2 万／3 万档净变动分别 −450.72／−85.28／+271.31 港币，三档均落后同参数 VTI 单确认。分派到账为情景，留存期未读，筛退。')]
    odd_lot_gate=MINING/'acceptance/HK-BENCHMARK-ODD-LOT-v289-v290-ROOT-v1.json'
    if args.focus=='mining' and odd_lot_gate.exists():
        o=read(odd_lot_gate)
        assert o['return_tests']==o['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in o['pins'].items())
        extra_sources['hk_benchmark_odd_lot_gate']=odd_lot_gate
        current_work['owners'].insert(8,dict(name='港股 03115 · 历史碎股退出',status='snapshot',
            task='2019 年每手 10 份改为 100 份。按预先固定的规则和两套成本，2020 年 4 月 2 日必要退出时，1 万／2 万／3 万档各余 20／50／80 份碎股。缺历史碎股可执行报价，6 个情景均无法完成账户回放。'))
    tracker_vol=MINING/'acceptance/HK-TRACKER-VOLATILITY-v293-v296-ROOT-v1.json'
    if args.focus=='mining' and tracker_vol.exists():
        tr=read(tracker_vol)
        assert tr['new_paper_accounts']==tr['orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in tr['pins'].items())
        extra_sources['hk_tracker_volatility']=tracker_vol
        current_work['owners'][9:9]=[
            dict(name='港股 02800 · 恒指波动策略',status='snapshot',
                 task='2017–2021 年，1 万港币在 60 个预定开盘都不足一手。2 万／3 万档压力成本后分别 −340.11／−80.22 港币，收盘回撤 22.91%／27.34%，均劣于同档持续持有。固定规则筛退，留存期未运行。'),
            dict(name='美股 VTI · 单确认对照复核',status='snapshot',
                 task='六个月规则与旧 SMA200 在 36 月中有 30 月同方向；三年派息总额获发行人年报佐证，逐次派息到账证据未补齐。保持开发期对照，不开新纸面。')]
    quarter_pilots=MINING/'acceptance/QUARTER-END-PILOTS-v301-v302-ROOT-v1.json'
    if args.focus=='mining' and quarter_pilots.exists():
        q=read(quarter_pilots)
        assert q['new_paper_accounts']==q['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in q['pins'].items())
        extra_sources['hk_us_quarter_end_pilots']=quarter_pilots
        current_work['owners'][11:11]=[
            dict(name='港股 03033 · 季末三日窗口',status='snapshot',
                 task='2021–2023 年季末相对同季普通月毛差 +68.16 基点；12 次机会、8 次模型成交。1 万／2 万／3 万档压力净变动 −397.94／−268.61／−84.40 港币，固定规则筛退。'),
            dict(name='美股 VTI／IEF · 季末再平衡',status='snapshot',
                 task='开发段 11 个窗口仅触发 1 次，原开盘至开盘 −136.28 基点。三档压力净变动 −301.94／−565.22／−828.58 港币，均低于美元现金对照。两条规则的留存期均未运行。')]
    longer_hold=MINING/'acceptance/LONGER-HOLD-PILOTS-v304-v307-ROOT-v1.json'
    if args.focus=='mining' and longer_hold.exists():
        q=read(longer_hold)
        assert q['new_paper_accounts']==q['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in q['pins'].items())
        extra_sources['hk_us_longer_hold_pilots']=longer_hold
        current_work['owners'][13:13]=[
            dict(name='港股 03033／03081 · 固定配置',status='snapshot',
                 task='2021–2023 年，各投入一半且不调仓。1 万／2 万／3 万档压力净变动 −1666.22／−4128.91／−6595.17 港币；最大收盘回撤 33.55%／40.07%／42.17%。两腿都买得起，但净收益和风险均未过门槛。'),
            dict(name='美股 SGOV／VTI／GLD · 调仓门槛',status='snapshot',
                 task='月度偏离 5 个百分点才调仓。1 万档 32 次触发却没有调仓；2 万／3 万档压力净额虽为正，均低于买入后持有的同成本对照。固定规则筛退，留存期未跑。')]
    recovery_pilots=MINING/'acceptance/RECOVERY-PILOTS-v309-v312-ROOT-v1.json'
    if args.focus=='mining' and recovery_pilots.exists():
        q=read(recovery_pilots)
        assert q['new_paper_accounts']==q['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in q['pins'].items())
        extra_sources['hk_us_recovery_pilots']=recovery_pilots
        current_work['owners'][15:15]=[
            dict(name='港股 03033 · 月度修复',status='snapshot',
                 task='2021–2023 年 3 次信号，压力情景仅 1 次完整持有，另有一次入场参考价超过限价。1 万／2 万／3 万档压力净变动 −332.42／−592.80／−855.83 港币，均低于现金。'),
            dict(name='美股 VTI · 急跌后三日反弹',status='snapshot',
                 task='2021–2023 年 6 次触发，剩 3 次非重叠机会，三次原始收益均为负，平均 −215.58 基点。三档压力净变动 −503.33／−898.71／−1246.04 港币。两条规则均筛退，留存期未运行。'),
            dict(name='港股 02823 · 月末汇率来源',status='snapshot',
                 task='原定 TMA 同时点定盘仍为 0／85 个合格月末。港交所免费结算文件仅 23／85 个月末取得 ZIP 文件头，且期货交收口径不同。8 个分派实付日均匹配金管局收盘换汇参考，可用于现金敏感度。')]
    frequent_mechanisms=MINING/'acceptance/FREQUENT-MECHANISMS-v315-v318-ROOT-v1.json'
    if args.focus=='mining' and frequent_mechanisms.exists():
        q=read(frequent_mechanisms)
        assert q['new_paper_accounts']==q['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in q['pins'].items())
        extra_sources['hk_us_frequent_mechanisms']=frequent_mechanisms
        current_work['owners'][15:15]=[
            dict(name='港股 03033 · 低开修复',status='snapshot',
                 task='493 日有 10 次低开后收复昨收，压力成本下只完成 7 笔。1 万／2 万／3 万档净变动 +1.47／+515.33／+1111.54 港币，各档减去最大盈利一笔后均转负，样本未达门槛。'),
            dict(name='港股 03067 · 净值折价',status='snapshot',
                 task='36 个互不重叠窗口，对同资产同季配对毛差 +266.02 基点。三档压力每笔平均 −59.18／−49.47／−40.46 港币，均为负。净值网页首次发布时间仍未核实。'),
            dict(name='美股 VTI · 跌破前低后收复',status='snapshot',
                 task='37 次非重叠，原价毛均 −25.30 基点，低于同期 VTI 全部日内均值 −2.49 基点。三档压力净变动 −2840.17／−3600.24／−4347.88 港币。三条规则均筛退，留存期未运行。')]
    cost_first=MINING/'acceptance/COST-FIRST-v320-v323-ROOT-v1.json'
    if args.focus=='mining' and cost_first.exists():
        q=read(cost_first)
        assert q['new_paper_accounts']==q['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in q['pins'].items())
        extra_sources['small_capital_cost_first']=cost_first
        current_work['owners'][15:15]=[
            dict(name='港美 ETF · 小账户保本门槛',status='snapshot',
                 task='同一历史日开盘示例，1 万档压力保本涨幅：03033／03067 约 2.22%，VTI／GLD 约 1.90%／2.32%（复用美元）。价格档、整手与平台费均计入。'),
            dict(name='港股 03033 · 相对宽基放量',status='snapshot',
                 task='37 次放量越阈，15 个非重叠的 20 日窗口，毛均 −36.82 基点，一万初始压力摩擦中位 141.24 基点。三档压力净变动 −3446.40／−6864.97／−10301.61 港币，回撤约 50%，固定规则筛退。'),
            dict(name='美股 GLD · 避险状态切换',status='snapshot',
                 task='持有 20 个交易日，共 11 笔，毛均 −93.04 基点，低于 GLD 同长滚动基准 +26.97 基点。三档压力净变动 −1138.96／−1725.64／−2355.40 港币。两条候选均未运行留存。')]
    flows_rates=MINING/'acceptance/FUND-FLOWS-RATES-v325-v328-ROOT-v1.json'
    if args.focus=='mining' and flows_rates.exists():
        q=read(flows_rates)
        assert q['new_paper_accounts']==q['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in q['pins'].items())
        extra_sources['fund_flows_and_rates']=flows_rates
        current_work['owners'][15:15]=[
            dict(name='港股 02823 · 净创设公告',status='snapshot',
                 task='84 个月实际公告时点已核。发行人历史工作簿与原公告有 34 月余额差异。18 个完整窗口只剩 17 个非重叠，低于预设 18 个，停在来源和次数筛。'),
            dict(name='美股 IEF · 国债曲线走陡',status='snapshot',
                 task='8 个非重叠窗口，配对毛差 +61.42 基点，低于一万压力摩擦 88.42 基点。三档压力净变动 −127.55／+281.43／+665.26 港币，漏掉最高毛收益一笔后三档都亏。'),
            dict(name='美股 FLOT · 半年净息开关',status='snapshot',
                 task='一万和两万档压力均零持仓。三万档仅一段，净 +248.73 港币，低于静持 +345.19 港币。两条美股候选均筛退，留存未运行。')]
    weekly_creations=MINING/'acceptance/WEEKLY-FUND-CREATIONS-v331-v335-ROOT-v1.json'
    if args.focus=='mining' and weekly_creations.exists():
        q=read(weekly_creations)
        assert q['new_paper_accounts']==q['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in q['pins'].items())
        extra_sources['weekly_fund_creations']=weekly_creations
        current_work['owners'][15:15]=[
            dict(name='港股 02823 · 周净创设',status='snapshot',
                 task='周末份额取到 361／365。23 个非重叠窗口相对同资产配对毛差 −15.11 基点。三档各成交 15 笔，压力净变动 −1817.92／−2582.71／−3253.94 港币。纳入停市日已发布原件后覆盖 365／365，账面结果相同。'),
            dict(name='美股 GLD · 东京份额公告',status='snapshot',
                 task='东京 1326 与纽约 GLD 对应同一信托。交易所验证三个连续周末份额与实际刊登时点，周差 −10 万／+120 万股。本轮未核长历史覆盖，尚未计算策略收益。')]
    gold_filings=MINING/'acceptance/GOLD-FLOW-COVERAGE-v337-v340-ROOT-v1.json'
    if args.focus=='mining' and gold_filings.exists():
        q=read(gold_filings)
        assert q['new_paper_accounts']==q['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in q['pins'].items())
        extra_sources['gold_flow_historical_coverage']=gold_filings
        current_work['owners'][15:15]=[
            dict(name='美股 GLD · 东京历史公告',status='snapshot',
                 task='两条免费官方查询路线核到 2021 首季 0／12 合格周末。近期原件和 2021 半年报仍可读取，历史逐周原件及刊登时分尚未取得。'),
            dict(name='美股 GLD · SEC 季度净份额',status='snapshot',
                 task='37 个报告期末份额独立通过原 accession，公告滞后中位 38 天。10 次信号原价毛均 −43.99 基点，只有 2 对中性配对；三档压力净额 −992.20／−1417.30／−1785.20 港币，开发筛退。'),
            dict(name='港股 03081 · 黄金份额原表',status='snapshot',
                 task='2021 首季 12／12 周末及期初基线取得原表，2021–2023 年索引有 724 条日公告。三柜台合计份额只计一次、一万满预算压力保本中位约 1.34%。尚未计算该规则的收益。')]
    listed_gold=MINING/'acceptance/LISTED-GOLD-CREATION-AND-CFTC-v343-v346-ROOT-v1.json'
    if args.focus=='mining' and listed_gold.exists():
        q=read(listed_gold)
        assert q['new_paper_accounts']==q['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in q['pins'].items())
        extra_sources['listed_gold_and_cftc_clock']=listed_gold
        current_work['owners'][15:15]=[
            dict(name='港股 03081 · 上市份额四周净创设',status='snapshot',
                 task='155／156 个周末可追原件，148 个四周变化中只确认 1 次穿越。三档压力净变动 −78.42／−90.26／−102.37 港币。把所有未知日期都算作信号也最多 11 次，低于预设 12 次。'),
            dict(name='美股研究 · 黄金 CFTC 首发版本',status='snapshot',
                 task='2018–2023 年 313／313 观察周齐全，两条官方数据渠道一致。仅核到 10 个实际发布日期，已见黄金历史值在首发后更正。全期首发时间及版本待证，未计算收益。'),
            dict(name='美股研究 · Cboe 波动率期限',status='snapshot',
                 task='2015–2023 年 2264 个美股交易日均取得 VIX 与 VIX3M。VIX 另有 12 个股票停市日数据，后续不能据此模拟当日股票成交。当前只验证来源覆盖。')]
    vix_rule=MINING/'acceptance/VIX-CURVE-VTI-v349-v352-ROOT-v1.json'
    if args.focus=='mining' and vix_rule.exists():
        q=read(vix_rule)
        assert q['new_paper_accounts']==q['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in q['pins'].items())
        extra_sources['vix_curve_vti_historical']=vix_rule
        current_work['owners'][15:15]=[
            dict(name='美股 VTI · VIX 期限倒挂月度规则',status='snapshot',
                 task='108 次决策、7 段目标现金。1 万／2 万／3 万压力净额 +3098.00／+6935.01／+10930.81 港币，回撤约 11.5%，但只保留静持净收益的 58.54%–61.33%，规则筛退。'),
            dict(name='美股 VIX 期限 · 历史版本与归因',status='snapshot',
                 task='92／108 次决策的指数值有开盘前日期级记录。9 个目标现金月 VTI 有 6 个上涨，平均原价涨约 2.00%。1 万档日均实际股票比重 35.26%，静持 50.88%。留存未运行。'),
            dict(name='美股 USMV · 低波宽基分派资料',status='snapshot',
                 task='从发行人同一基金原表核对 2015–2023 年 37 条分派的除息、登记、支付日期及金额。')]
        if q.get('hk_source_review_complete'):
            current_work['owners'].insert(17,dict(name='港股 VHSI · 香港波动率资料',status='snapshot',task=q['hk_site_summary']))
    usmv_receipt=MINING/'acceptance/USMV-RISK-v355-v358-ROOT-v1.json'
    if args.focus=='mining' and usmv_receipt.exists():
        q=read(usmv_receipt)
        assert q['new_paper_accounts']==q['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in q['pins'].items())
        extra_sources['usmv_risk_historical']=usmv_receipt
        current_work['owners'][15:15]=[
            dict(name='美股 USMV · 低波 ETF 同预算静持',status='snapshot',task=q['account_site_summary']),
            dict(name='美股 USMV · 价格与账户复核',status='snapshot',task=q['audit_site_summary']),
            dict(name='美股 QUAL · 质量因子来源',status='snapshot',task=q['qual_site_summary'].split('下一步',1)[0])]
        if q.get('hk_site_summary'):
            current_work['owners'].insert(17,dict(name='港股低波 · 上市产品核查',status='snapshot',task=q['hk_site_summary']))
        activity_text='USMV 静持已复算并筛退。接下来核对 QUAL 历史价格的股份单位。 '+activity_text
    qual_receipt=MINING/'acceptance/QUAL-AND-HK-PIT-v361-v366-ROOT-v1.json'
    if args.focus=='mining' and qual_receipt.exists():
        q=read(qual_receipt)
        assert q['new_paper_accounts']==q['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in q['pins'].items())
        extra_sources['qual_historical_and_hk_point_in_time']=qual_receipt
        current_work['owners'][15:15]=[
            dict(name='美股 QUAL · 冻结限价与换汇',status='snapshot',task=q['frozen_site_summary']),
            dict(name='美股 QUAL · 假定开盘成交',status='snapshot',task=q['control_site_summary']),
            dict(name='美股 QUAL · 旧单位和独立核算',status='snapshot',task=q['audit_site_summary']),
            dict(name='港股质量 · 挂牌状态与历史股票池',status='snapshot',task=q['hk_site_summary'])]
        activity_text='QUAL 历史测试已结案，开始扩充港股质量因子的时点财报与历史股票池。 '+activity_text.replace(
            'USMV 静持已复算并筛退。接下来核对 QUAL 历史价格的股份单位。 ', '')
    hk_quality_annual=MINING/'acceptance/HK-QUALITY-ANNUAL-v367-v370-ROOT-v1.json'
    if args.focus=='mining' and hk_quality_annual.exists():
        q=read(hk_quality_annual)
        assert q['new_paper_accounts']==q['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in q['pins'].items())
        extra_sources['hk_quality_annual_public_source']=hk_quality_annual
        current_work['owners'][15:15]=[
            dict(name='港股质量 · 年度原件和披露分钟',status='snapshot',task=q['annual_site_summary']),
            dict(name='港股质量 · 五年基本 EPS',status='snapshot',task=q['eps_site_summary']),
            dict(name='港股质量 · 旧财报档复用',status='snapshot',task=q['archive_site_summary'])]
        activity_text='港股质量因子已核一批时点财报，正在排查多期数据及报表口径。 '+activity_text.replace(
            'QUAL 历史测试已结案，开始扩充港股质量因子的时点财报与历史股票池。 ', '')
    hk_quality_sector=MINING/'acceptance/HK-QUALITY-SECTORS-v373-v376-ROOT-v1.json'
    if args.focus=='mining' and hk_quality_sector.exists():
        q=read(hk_quality_sector)
        assert q['new_paper_accounts']==q['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in q['pins'].items())
        extra_sources['hk_quality_sector_and_board_lot']=hk_quality_sector
        current_work['owners'][15:15]=[
            dict(name='港股质量 · 两个时点跨行业财报',status='snapshot',task=q['financial_site_summary']),
            dict(name='港股质量 · 六只股票整手容量',status='snapshot',task=q['capacity_site_summary']),
            dict(name='美股 COWZ · 自由现金流来源',status='snapshot',task=q['cowz_site_summary'])]
        activity_text='港股跨行业财报与整手容量已核。下一项准备核 COWZ 原价和现金分派。 '+activity_text.replace(
            '港股质量因子已核一批时点财报，正在排查多期数据及报表口径。 ', '')
    cowz_result=MINING/'acceptance/COWZ-AND-HK-LOTS-v379-v382-ROOT-v1.json'
    if args.focus=='mining' and cowz_result.exists():
        q=read(cowz_result)
        assert q['new_paper_accounts']==q['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in q['pins'].items())
        extra_sources['cowz_and_hk_lots']=cowz_result
        current_work['owners'][15:15]=[
            dict(name='美股 COWZ · 半仓开发账户',status='snapshot',task=q['half_site_summary']),
            dict(name='美股 COWZ · 四成预算留存准备',status='snapshot',task=q['reduced_site_summary']),
            dict(name='美股 COWZ · 报价与分派复核',status='snapshot',task=q['audit_site_summary']),
            dict(name='港股质量 · 扩大整手筛选',status='snapshot',task=q['hk_site_summary'])]
        activity_text='COWZ 半仓筛退，四成预算已在已见历史完成诊断，正在核验 2024 留存来源。 '+activity_text.replace(
            '港股跨行业财报与整手容量已核。下一项准备核 COWZ 原价和现金分派。 ', '')
    cowz_holdout=MINING/'acceptance/COWZ-2024-v385-v388-ROOT-v1.json'
    cowz_holdout_activity=''
    if args.focus=='mining' and cowz_holdout.exists():
        q=read(cowz_holdout)
        assert q['new_paper_accounts']==q['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in q['pins'].items())
        extra_sources['cowz_2024_holdout']=cowz_holdout
        current_work['owners'][15:15]=[
            dict(name='美股 COWZ · 2024 年冻结留存',status='snapshot',task=q['holdout_site_summary']),
            dict(name='美股 COWZ · 基准和漏单复核',status='snapshot',task=q['comparison_site_summary'])]
        cowz_holdout_activity=q['activity_site_summary']+' '
        activity_text=cowz_holdout_activity+activity_text.replace(
            'COWZ 半仓筛退，四成预算已在已见历史完成诊断，正在核验 2024 留存来源。 ', '')
    bank_reit=MINING/'acceptance/HK-BANK-REIT-v390-v393-ROOT-v1.json'
    bank_reit_activity=''
    if args.focus=='mining' and bank_reit.exists():
        h=read(bank_reit)
        assert h['new_paper_accounts']==h['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in h['pins'].items())
        extra_sources['hk_bank_reit_calibration']=bank_reit
        current_work['owners'][15:15]=[
            dict(name='港股中行＋领展 · 合费整手',status='snapshot',task=h['budget_site_summary']),
            dict(name='港股中行＋领展 · 两段静持诊断',status='snapshot',task=h['account_site_summary']),
            dict(name='港股领展 · 供股与除净',status='snapshot',task=h['action_site_summary'])]
        if cowz_holdout_activity:
            activity_text=activity_text.removeprefix(cowz_holdout_activity)
        bank_reit_activity=h['activity_site_summary']+' '
        activity_text=bank_reit_activity+activity_text
    hk_preopen=MINING/'acceptance/HK-PREOPEN-LOT-v396-v401-ROOT-v1.json'
    hk_preopen_activity=''
    if args.focus=='mining' and hk_preopen.exists():
        h=read(hk_preopen)
        assert h['new_paper_accounts']==h['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in h['pins'].items())
        extra_sources['hk_preopen_lot_screen']=hk_preopen
        current_work['owners'][15:15]=[
            dict(name='港股 · 开盘限价与整手预筛',status='snapshot',task=h['gate_site_summary']),
            dict(name='港股 · 历史股票池扩样',status='snapshot',task=h['universe_site_summary']),
            dict(name='港股金融 · 126 日下行风险',status='snapshot',task=h['factor_site_summary'])]
        if bank_reit_activity:
            activity_text=activity_text.removeprefix(bank_reit_activity)
        hk_preopen_activity=h['activity_site_summary']+' '
        activity_text=hk_preopen_activity+activity_text
    hk_industry_signal=MINING/'acceptance/HK-INDUSTRY-SIGNAL-v402-v405-ROOT-v1.json'
    hk_industry_signal_activity=''
    if args.focus=='mining' and hk_industry_signal.exists():
        h=read(hk_industry_signal)
        assert h['new_paper_accounts']==h['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in h['pins'].items())
        extra_sources['hk_industry_downside_signal']=hk_industry_signal
        current_work['owners'][15:15]=[
            dict(name='港股工商 · 127 日双源原收',status='snapshot',task=h['price_site_summary']),
            dict(name='港股工商 · 发行人公司行动',status='snapshot',task=h['action_site_summary']),
            dict(name='港股工商 · 冻结下行信号',status='snapshot',task=h['signal_site_summary'])]
        if hk_preopen_activity:
            activity_text=activity_text.removeprefix(hk_preopen_activity)
        hk_industry_signal_activity=h['activity_site_summary']+' '
        activity_text=hk_industry_signal_activity+activity_text
    hk_industry_peers=MINING/'acceptance/HK-INDUSTRY-PEERS-v409-v415-ROOT-v1.json'
    hk_industry_peer_activity=''
    if args.focus=='mining' and hk_industry_peers.exists():
        h=read(hk_industry_peers)
        assert h['new_paper_accounts']==h['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in h['pins'].items())
        extra_sources['hk_industry_peer_accounts']=hk_industry_peers
        current_work['owners'][15:15]=[
            dict(name='港股工商 · 13 账户同期基准',status='snapshot',task=h['benchmark_site_summary']),
            dict(name='港股工商 · 同期账本独立复核',status='snapshot',task=h['ledger_site_summary']),
            dict(name='港股工商 · 2022 历史留出准备',status='snapshot',task=h['holdout_site_summary'])]
        if hk_industry_signal_activity:
            activity_text=activity_text.removeprefix(hk_industry_signal_activity)
        hk_industry_peer_activity=h['activity_site_summary']+' '
        activity_text=hk_industry_peer_activity+activity_text
    hk_industry_holdout=MINING/'acceptance/HK-INDUSTRY-HOLDOUT-v416-v420-ROOT-v1.json'
    hk_industry_holdout_activity=''
    if args.focus=='mining' and hk_industry_holdout.exists():
        h=read(hk_industry_holdout)
        assert h['new_paper_accounts']==h['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in h['pins'].items())
        extra_sources['hk_industry_first_holdout']=hk_industry_holdout
        current_work['owners']=[owner for owner in current_work['owners']
                                if owner['name']!='港股工商 · 2022 历史留出准备']
        current_work['owners'][15:15]=[
            dict(name='港股工商 · 2022 首个留出结果',status='snapshot',task=h['holdout_site_summary']),
            dict(name='港股工商 · 留出与开发窗口对照',status='snapshot',task=h['comparison_site_summary']),
            dict(name='港股工商 · 两万及三万档准备',status='snapshot',task=h['coverage_site_summary'])]
        if hk_industry_peer_activity:
            activity_text=activity_text.removeprefix(hk_industry_peer_activity)
        hk_industry_holdout_activity=h['activity_site_summary']+' '
        activity_text=hk_industry_holdout_activity+activity_text
    hk_industry_capitals=MINING/'acceptance/HK-INDUSTRY-LARGER-HOLDOUT-v422-v427-ROOT-v1.json'
    hk_industry_capital_activity=''
    if args.focus=='mining' and hk_industry_capitals.exists():
        h=read(hk_industry_capitals)
        assert h['new_paper_accounts']==h['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in h['pins'].items())
        extra_sources['hk_industry_larger_holdout']=hk_industry_capitals
        current_work['owners']=[owner for owner in current_work['owners']
                                if owner['name']!='港股工商 · 两万及三万档准备']
        current_work['owners'][15:15]=[
            dict(name='港股工商 · 两万港币留出结果',status='snapshot',task=h['capital20_site_summary']),
            dict(name='港股工商 · 三万港币留出结果',status='snapshot',task=h['capital30_site_summary']),
            dict(name='港股工商 · 外币分派及应收复核',status='snapshot',task=h['fx_site_summary']),
            dict(name='港股ETF · 固定月份假设',status='snapshot',task=h['next_candidate_site_summary'])]
        if hk_industry_holdout_activity:
            activity_text=activity_text.removeprefix(hk_industry_holdout_activity)
        hk_industry_capital_activity=h['activity_site_summary']+' '
        activity_text=hk_industry_capital_activity+activity_text
    hk_seasonal=MINING/'acceptance/HK-ETF-SEASONAL-v431-v438-ROOT-v1.json'
    hk_seasonal_activity=''
    if args.focus=='mining' and hk_seasonal.exists():
        h=read(hk_seasonal)
        assert h['new_paper_accounts']==h['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in h['pins'].items())
        extra_sources['hk_etf_seasonal']=hk_seasonal
        current_work['owners']=[owner for owner in current_work['owners']
                                if owner['name']!='港股ETF · 固定月份假设']
        current_work['owners'][15:15]=[
            dict(name='盈富基金 · 固定月份开发',status='snapshot',task=h['tracker_development_site_summary']),
            dict(name='盈富基金 · 固定月份留出',status='snapshot',task=h['tracker_holdout_site_summary']),
            dict(name='安硕恒指 · 低整手固定月份',status='snapshot',task=h['low_lot_site_summary']),
            dict(name='美股 · 等权与市值加权',status='snapshot',task=h['us_equal_weight_site_summary'])]
        if hk_industry_capital_activity:
            activity_text=activity_text.removeprefix(hk_industry_capital_activity)
        hk_seasonal_activity=h['activity_site_summary']+' '
        activity_text=hk_seasonal_activity+activity_text
    us_weights=MINING/'acceptance/US-RSP-XLP-v441-v448-ROOT-v1.json'
    if args.focus=='mining' and us_weights.exists():
        h=read(us_weights)
        assert h['new_paper_accounts']==h['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in h['pins'].items())
        extra_sources['us_equal_weight_and_staples']=us_weights
        current_work['owners']=[owner for owner in current_work['owners']
                                if owner['name']!='美股 · 等权与市值加权']
        current_work['owners'][15:15]=[
            dict(name='美股 RSP · 固定等权对照',status='snapshot',task=h['rsp_site_summary']),
            dict(name='美股 RSP · 整股投入差异',status='snapshot',task=h['exposure_site_summary']),
            dict(name='美股 XLP · 日常消费防御留出',status='snapshot',task=h['xlp_site_summary'])]
        if hk_seasonal_activity:
            activity_text=activity_text.removeprefix(hk_seasonal_activity)
        activity_text=h['activity_site_summary']+' '+activity_text
    short_credit=MINING/'acceptance/US-SHORT-CREDIT-v450-v453-ROOT-v1.json'
    if args.focus=='mining' and short_credit.exists():
        bond=read(short_credit)
        assert bond['new_paper_accounts']==bond['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in bond['pins'].items())
        extra_sources['us_short_credit_vs_treasury']=short_credit
        current_work['owners'][15:15]=[
            dict(name='美股 VCSH／VGSH · 短期公司债与国债',status='snapshot',task=bond['account_site_summary']),
            dict(name='短期债券 · 分派税与成本',status='snapshot',task=bond['tax_site_summary'])]
        if us_weights.exists():
            activity_text=activity_text.removeprefix(read(us_weights)['activity_site_summary']+' ')
        activity_text=bond['activity_site_summary']+' '+activity_text
    credit_forward=MINING/'acceptance/US-SHORT-CREDIT-SGOV-v455-v461-ROOT-v1.json'
    if args.focus=='mining' and credit_forward.exists():
        credit=read(credit_forward)
        assert credit['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in credit['pins'].items())
        extra_sources['us_short_credit_sgov_forward']=credit_forward
        current_work['owners'][15:15]=[
            dict(name='美股 SGOV · 短债同期参照',status='snapshot',task=credit['sgov_site_summary']),
            dict(name='VCSH／VGSH · 纸面开盘准备',status='snapshot',task=credit['forward_site_summary'])]
        if short_credit.exists():
            activity_text=activity_text.removeprefix(read(short_credit)['activity_site_summary']+' ')
        activity_text=credit['activity_site_summary']+' '+activity_text
    credit_and_holiday=MINING/'acceptance/US-CREDIT-T0-HK-HOLIDAY-v459-v466-ROOT-v1.json'
    if args.focus=='mining' and credit_and_holiday.exists():
        h=read(credit_and_holiday)
        assert h['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in h['pins'].items())
        extra_sources['us_credit_t0_hk_holiday']=credit_and_holiday
        current_work['owners']=[owner for owner in current_work['owners']
                                if owner['name']!='VCSH／VGSH · 纸面开盘准备']
        current_work['owners'][15:15]=[
            dict(name='VCSH／VGSH · 真实日期纸面',status='snapshot',task=h['paper_site_summary']),
            dict(name='SGOV · 既有纸面行情修订',status='snapshot',task=h['sgov_review_site_summary']),
            dict(name='02823 · 港股复市折价筛查',status='snapshot',task=h['holiday_site_summary']),
            dict(name='02822／02823 · 同指数价差',status='snapshot',task=h['a50_peer_site_summary']),
            dict(name='美股 · 信贷环境来源覆盖',status='snapshot',task=h['credit_regime_site_summary'])]
        if credit_forward.exists():
            activity_text=activity_text.removeprefix(read(credit_forward)['activity_site_summary']+' ')
        activity_text=h['activity_site_summary']+' '+activity_text
    credit_t0=MINING/'acceptance/US-CREDIT-LOCAL-T0-v472-v473-ROOT-v1.json'
    if args.focus=='mining' and credit_t0.exists():
        registered=read(credit_t0)
        assert registered['new_paper_accounts']==12 and registered['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in registered['pins'].items())
        extra_sources['us_credit_local_t0']=credit_t0
        for owner in current_work['owners']:
            if owner['name']=='VCSH／VGSH · 真实日期纸面':
                owner['task']=registered['paper_site_summary']
        if credit_and_holiday.exists():
            activity_text=activity_text.removeprefix(read(credit_and_holiday)['activity_site_summary']+' ')
        activity_text=registered['activity_site_summary']+' '+activity_text
    credit_rotation=MINING/'acceptance/US-NFCI-ROTATION-v475-v477-ROOT-v1.json'
    if args.focus=='mining' and credit_rotation.exists():
        rotation=read(credit_rotation)
        assert rotation['new_paper_accounts']==rotation['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in rotation['pins'].items())
        extra_sources['us_nfci_credit_rotation']=credit_rotation
        current_work['owners'][15:15]=[
            dict(name='美股 NFCICREDIT · 短债轮动',status='snapshot',task=rotation['rotation_site_summary']),
            dict(name='短债轮动 · 交易成本拆分',status='snapshot',task=rotation['friction_site_summary'])]
        if credit_t0.exists():
            activity_text=activity_text.removeprefix(read(credit_t0)['activity_site_summary']+' ')
        activity_text=rotation['activity_site_summary']+' '+activity_text
    placement_lapse=MINING/'acceptance/HK-PLACING-CANCELLATION-v478-v486-ROOT-v1.json'
    if args.focus=='mining' and placement_lapse.exists():
        placement=read(placement_lapse)
        assert placement['new_paper_accounts']==placement['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in placement['pins'].items())
        extra_sources['hk_placement_lapse']=placement_lapse
        current_work['owners'][15:15]=[
            dict(name='港股 · 配售失效公告',status='snapshot',task=placement['source_site_summary']),
            dict(name='港股配售 · 整手往返成本',status='snapshot',task=placement['cost_site_summary'])]
        if credit_rotation.exists():
            activity_text=activity_text.removeprefix(read(credit_rotation)['activity_site_summary']+' ')
        activity_text=placement['activity_site_summary']+' '+activity_text
    sgov_nov19=ROOT/'reports/us-sgov-nov19-public-source-recheck-20261120-v488/RESULT-v1.json'
    if args.focus=='mining' and sgov_nov19.exists():
        recheck=read(sgov_nov19)
        assert recheck['verdict']=='UNKNOWN_UNCHANGED' and recheck['original_ledger_writes']==0
        extra_sources['sgov_nov19_source_recheck']=sgov_nov19
        current_work['owners'][17:17]=[dict(name='美股 SGOV · 11月19日来源复核',status='snapshot',
            task='发行人分派记录未变，Nasdaq 尚无19日日线；原T0的UNKNOWN继续保留。')]
    treasury_frn=MINING/'acceptance/US-TFLO-SGOV-v489-v496-ROOT-v1.json'
    if args.focus=='mining' and treasury_frn.exists():
        frn=read(treasury_frn)
        assert frn['new_paper_accounts']==frn['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in frn['pins'].items())
        extra_sources['us_treasury_frn']=treasury_frn
        current_work['owners'][15:15]=[
            dict(name='美股 TFLO／SGOV · 三档持有比较',status='snapshot',task=frn['later_site_summary']),
            dict(name='美股 TFLO · 较低利率诊断',status='snapshot',task=frn['early_site_summary']),
            dict(name='港股 ETF · 双柜台成本',status='snapshot',task=frn['hk_site_summary'])]
        if placement_lapse.exists():
            activity_text=activity_text.removeprefix(read(placement_lapse)['activity_site_summary']+' ')
        activity_text=frn['activity_site_summary']+' '+activity_text
    iyr_real_rate=MINING/'acceptance/US-IYR-DFII10-v499-v503-ROOT-v1.json'
    if args.focus=='mining' and iyr_real_rate.exists():
        reit=read(iyr_real_rate)
        assert reit['new_paper_accounts']==reit['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in reit['pins'].items())
        extra_sources['us_iyr_dfii10']=iyr_real_rate
        current_work['owners'][15:15]=[
            dict(name='美股 IYR · 实际利率月度择时',status='snapshot',task=reit['iyr_site_summary']),
            dict(name='美股 IYR · 信号与交易成本',status='snapshot',task=reit['diagnostic_site_summary']),
            dict(name='港股 01200 · 住宅买卖登记',status='active',task=reit['hk_site_summary'])]
        if treasury_frn.exists():
            activity_text=activity_text.removeprefix(read(treasury_frn)['activity_site_summary']+' ')
        activity_text=reit['activity_site_summary']+' '+activity_text
    midland_registration=MINING/'acceptance/HK-MIDLAND-REGISTRATION-v503-v510-ROOT-v1.json'
    if args.focus=='mining' and midland_registration.exists():
        midland=read(midland_registration)
        assert midland['new_paper_accounts']==midland['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in midland['pins'].items())
        extra_sources['hk_midland_registration']=midland_registration
        current_work['owners']=[owner for owner in current_work['owners'] if owner['name']!='港股 01200 · 住宅买卖登记']
        current_work['owners'][15:15]=[
            dict(name='港股 01200 · 住宅登记择时',status='snapshot',task=midland['history_site_summary']),
            dict(name='港股 01200 · 2026失效复验',status='snapshot',task=midland['latest_site_summary']),
            dict(name='港股 01200 · 实物分派和账本',status='snapshot',task=midland['corporate_site_summary'])]
        if iyr_real_rate.exists():
            activity_text=activity_text.removeprefix(read(iyr_real_rate)['activity_site_summary']+' ')
        activity_text=midland['activity_site_summary']+' '+activity_text
    us_em_dollar=MINING/'acceptance/US-EM-DOLLAR-v512-v517-ROOT-v1.json'
    if args.focus=='mining' and us_em_dollar.exists():
        usd=read(us_em_dollar)
        assert usd['new_paper_accounts']==usd['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in usd['pins'].items())
        extra_sources['us_em_dollar']=us_em_dollar
        current_work['owners'][15:15]=[
            dict(name='美股 EEM／EWZ／INDA · 美元月度信号',status='snapshot',task=usd['account_site_summary']),
            dict(name='美元月度信号 · 2026追加历史检验',status='snapshot',task=usd['latest_site_summary']),
            dict(name='美股新兴市场ETF · 版本与小账户成本',status='snapshot',task=usd['source_site_summary']),
            dict(name='港股 · 证监会淡仓周报预检',status='active',task=usd['hk_site_summary'])]
        if midland_registration.exists():
            activity_text=activity_text.removeprefix(read(midland_registration)['activity_site_summary']+' ')
        activity_text=usd['activity_site_summary']+' '+activity_text
    sfc_shorts=MINING/'acceptance/HK-SFC-BREADTH-v521-v526-ROOT-v1.json'
    if args.focus=='mining' and sfc_shorts.exists():
        shorts=read(sfc_shorts)
        assert shorts['new_paper_accounts']==shorts['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in shorts['pins'].items())
        extra_sources['sfc_short_readiness']=sfc_shorts
        current_work['owners']=[owner for owner in current_work['owners'] if owner['name']!='港股 · 证监会淡仓周报预检']
        current_work['owners'][15:15]=[
            dict(name='港股 · 淡仓因子扣费结果',status='snapshot',task=shorts['economic_site_summary']),
            dict(name='港股 · 淡仓历史整手',status='snapshot',task=shorts['lot_site_summary']),
            dict(name='港股 · 周报时点及并股',status='snapshot',task=shorts['version_site_summary'])]
        if us_em_dollar.exists():
            activity_text=activity_text.removeprefix(read(us_em_dollar)['activity_site_summary']+' ')
        activity_text=shorts['activity_site_summary']+' '+activity_text
    repurchase_accounts=MINING/'acceptance/US-REPURCHASE-v528-v534-ROOT-v1.json'
    if args.focus=='mining' and repurchase_accounts.exists():
        repurchase=read(repurchase_accounts)
        assert repurchase['new_paper_accounts']==repurchase['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in repurchase['pins'].items())
        extra_sources['us_repurchase_accounts']=repurchase_accounts
        current_work['owners'][15:15]=[
            dict(name='美股 · 实际回购扣费结果',status='snapshot',task=repurchase['economic_site_summary']),
            dict(name='美股 · 回购信号追加历史检验',status='snapshot',task=repurchase['history_site_summary']),
            dict(name='美股 · 股数、拆股与披露时钟',status='snapshot',task=repurchase['report_site_summary'])]
        if sfc_shorts.exists():
            activity_text=activity_text.removeprefix(read(sfc_shorts)['activity_site_summary']+' ')
        activity_text=repurchase['activity_site_summary']+' '+activity_text
    gaap_earnings=MINING/'acceptance/EARNINGS-HIBOR-v535-v539-ROOT-v1.json'
    if args.focus=='mining' and gaap_earnings.exists():
        earnings=read(gaap_earnings)
        assert earnings['new_paper_accounts']==earnings['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in earnings['pins'].items())
        extra_sources['us_earnings_gaap']=gaap_earnings
        current_work['owners'][15:15]=[
            dict(name='美股 · GAAP业绩公告与扣费',status='snapshot',task=earnings['economic_site_summary']),
            dict(name='美股 · 首报EPS与收盘时钟',status='snapshot',task=earnings['clock_site_summary']),
            dict(name='港股 00823 · HIBOR预筛',status='snapshot',task=earnings['hk_site_summary'])]
        if repurchase_accounts.exists():
            activity_text=activity_text.removeprefix(read(repurchase_accounts)['activity_site_summary']+' ')
        activity_text=earnings['activity_site_summary']+' '+activity_text
    holdings_13f=MINING/'acceptance/US-13F-v541-v546-ROOT-v1.json'
    if args.focus=='mining' and holdings_13f.exists():
        holdings=read(holdings_13f)
        assert holdings['new_paper_accounts']==holdings['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in holdings['pins'].items())
        extra_sources['us_13f_rotation']=holdings_13f
        current_work['owners'][15:15]=[
            dict(name='美股 · 伯克希尔 13F 扣费',status='snapshot',task=holdings['economic_site_summary']),
            dict(name='美股 · 13F 原报与证券连续性',status='snapshot',task=holdings['clock_site_summary'])]
        if gaap_earnings.exists():
            activity_text=activity_text.removeprefix(read(gaap_earnings)['activity_site_summary']+' ')
        activity_text=holdings['activity_site_summary']+' '+activity_text
    activism_13d=MINING/'acceptance/US-13D-v548-v552-ROOT-v1.json'
    if args.focus=='mining' and activism_13d.exists():
        activism=read(activism_13d)
        assert activism['new_paper_accounts']==activism['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in activism['pins'].items())
        extra_sources['us_13d_activism']=activism_13d
        current_work['owners'][15:15]=[
            dict(name='美股 · 13D 公开买入与已提行动',status='snapshot',task=activism['screen_site_summary']),
            dict(name='美股 · 13D 原报与历史股类',status='snapshot',task=activism['market_site_summary'])]
        if holdings_13f.exists():
            activity_text=activity_text.removeprefix(read(holdings_13f)['activity_site_summary']+' ')
        activity_text=activism['activity_site_summary']+' '+activity_text
    director_proxy=MINING/'acceptance/US-DIRECTOR-PROXY-v555-v560-ROOT-v1.json'
    director_proxy_recheck=director_proxy.with_name('US-DIRECTOR-PROXY-v555-v560-ROOT-v2.json')
    if director_proxy_recheck.exists():
        director_proxy=director_proxy_recheck
    if args.focus=='mining' and director_proxy.exists():
        proxy=read(director_proxy)
        assert proxy['new_paper_accounts']==proxy['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in proxy['pins'].items())
        extra_sources['us_director_proxy']=director_proxy
        current_work['owners'][15:15]=[
            dict(name='美股 · 董事提名扣费诊断',status='snapshot',task=proxy['economic_site_summary']),
            dict(name='美股 · 具名提名首次公开时点',status='snapshot',task=proxy['clock_site_summary'])]
        if activism_13d.exists():
            activity_text=activity_text.removeprefix(read(activism_13d)['activity_site_summary']+' ')
        activity_text=proxy['activity_site_summary']+' '+activity_text
    dfan_review=MINING/'acceptance/US-DFAN14A-v563-v570-ROOT-v1.json'
    if args.focus=='mining' and dfan_review.exists():
        dfan=read(dfan_review)
        assert dfan['new_paper_accounts']==dfan['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in dfan['pins'].items())
        extra_sources['us_dfan14a_cohort']=dfan_review
        current_work['owners'][15:15]=[
            dict(name='美股 · 董事提名跨季扣费',status='snapshot',task=dfan['economic_site_summary']),
            dict(name='美股 · 股东方直接披露范围',status='snapshot',task=dfan['source_site_summary'])]
        if director_proxy.exists():
            activity_text=activity_text.removeprefix(read(director_proxy)['activity_site_summary']+' ')
        activity_text=dfan['activity_site_summary']+' '+activity_text
    auction_review=MINING/'acceptance/US-TEN-YEAR-AUCTION-v573-v577-ROOT-v1.json'
    if args.focus=='mining' and auction_review.exists():
        auction=read(auction_review)
        assert auction['new_paper_accounts']==auction['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in auction['pins'].items())
        extra_sources['us_ten_year_auction']=auction_review
        current_work['owners'][15:15]=[
            dict(name='美股 · 十年期拍卖需求扣费',status='snapshot',task=auction['economic_site_summary']),
            dict(name='美股 · 名义美债拍卖原件与入场',status='snapshot',task=auction['source_site_summary'])]
        if dfan_review.exists():
            activity_text=activity_text.removeprefix(read(dfan_review)['activity_site_summary']+' ')
        activity_text=auction['activity_site_summary']+' '+activity_text
    hk_monthly_review=MINING/'acceptance/HK-HKMA-AND-NBS-v579-v580-ROOT-v1.json'
    if args.focus=='mining' and hk_monthly_review.exists():
        hk_monthly=read(hk_monthly_review)
        assert hk_monthly['new_paper_accounts']==hk_monthly['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in hk_monthly['pins'].items())
        extra_sources['hk_hkma_and_nbs']=hk_monthly_review
        current_work['owners'][15:15]=[
            dict(name='港股 · 银行体系总结余',status='snapshot',task=hk_monthly['hkma_site_summary']),
            dict(name='港股 · 制造业新订单月报',status='snapshot',task=hk_monthly['nbs_site_summary'])]
        if auction_review.exists():
            activity_text=activity_text.removeprefix(read(auction_review)['activity_site_summary']+' ')
        activity_text=hk_monthly['activity_site_summary']+' '+activity_text
    nbs_review=MINING/'acceptance/HK-NBS-2800-v582-v586-ROOT-v1.json'
    if args.focus=='mining' and nbs_review.exists():
        nbs=read(nbs_review)
        assert nbs['new_paper_accounts']==nbs['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in nbs['pins'].items())
        extra_sources['hk_nbs_2800']=nbs_review
        current_work['owners'][15:15]=[
            dict(name='港股 · 新订单信号整手扣费',status='snapshot',task=nbs['economic_site_summary']),
            dict(name='港股 · 制造业月报来源时钟',status='snapshot',task=nbs['source_site_summary'])]
        if hk_monthly_review.exists():
            activity_text=activity_text.removeprefix(read(hk_monthly_review)['activity_site_summary']+' ')
        activity_text=nbs['activity_site_summary']+' '+activity_text
    payroll_review=MINING/'acceptance/US-PAYROLL-VTI-v589-v593-ROOT-v1.json'
    if args.focus=='mining' and payroll_review.exists():
        payroll=read(payroll_review)
        assert payroll['new_paper_accounts']==payroll['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in payroll['pins'].items())
        extra_sources['us_payroll_vti']=payroll_review
        current_work['owners'][15:15]=[
            dict(name='美股 · 非农初值信号扣费',status='snapshot',task=payroll['economic_site_summary']),
            dict(name='美股 · 非农初值发布时钟',status='snapshot',task=payroll['source_site_summary'])]
        if nbs_review.exists():
            activity_text=activity_text.removeprefix(read(nbs_review)['activity_site_summary']+' ')
        activity_text=payroll['activity_site_summary']+' '+activity_text
    h8_review=MINING/'acceptance/US-H8-XLF-v597-v601-ROOT-v1.json'
    if args.focus=='mining' and h8_review.exists():
        h8=read(h8_review)
        assert h8['new_paper_accounts']==h8['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in h8['pins'].items())
        extra_sources['us_h8_xlf']=h8_review
        current_work['owners'][15:15]=[
            dict(name='美股 · 商业贷款与 XLF 扣费',status='snapshot',task=h8['economic_site_summary']),
            dict(name='美股 · H.8 商业贷款公布日',status='snapshot',task=h8['source_site_summary']),
            dict(name='美股 · ICI 国内股票 ETF 净发行',status='snapshot',task=h8['ici_site_summary'])]
        if payroll_review.exists():
            activity_text=activity_text.removeprefix(read(payroll_review)['activity_site_summary']+' ')
        activity_text=h8['activity_site_summary']+' '+activity_text
    eia_review=MINING/'acceptance/US-EIA-XLE-v603-v608-ROOT-v1.json'
    if args.focus=='mining' and eia_review.exists():
        eia=read(eia_review)
        assert eia['new_paper_accounts']==eia['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in eia['pins'].items())
        extra_sources['us_eia_xle']=eia_review
        current_work['owners'][15:15]=[
            dict(name='美股 · EIA 原油库存与 XLE',status='snapshot',task=eia['economic_site_summary']),
            dict(name='美股 · EIA 原始库存报告',status='snapshot',task=eia['source_site_summary'])]
        if h8_review.exists():
            activity_text=activity_text.removeprefix(read(h8_review)['activity_site_summary']+' ')
        activity_text=eia['activity_site_summary']+' '+activity_text
    g19_review=MINING/'acceptance/US-G19-XLY-v610-v613-ROOT-v1.json'
    if args.focus=='mining' and g19_review.exists():
        g19=read(g19_review)
        assert g19['new_paper_accounts']==g19['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in g19['pins'].items())
        extra_sources['us_g19_xly']=g19_review
        current_work['owners'][15:15]=[
            dict(name='美股 · 循环消费信贷与 XLY',status='snapshot',task=g19['economic_site_summary']),
            dict(name='美股 · G.19 初值与发布日',status='snapshot',task=g19['source_site_summary'])]
        if eia_review.exists():
            activity_text=activity_text.removeprefix(read(eia_review)['activity_site_summary']+' ')
        activity_text=g19['activity_site_summary']+' '+activity_text
    link_review=MINING/'acceptance/HK-RETAIL-LINK-v615-v618-ROOT-v1.json'
    if args.focus=='mining' and link_review.exists():
        link=read(link_review)
        assert link['new_paper_accounts']==link['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in link['pins'].items())
        extra_sources['hk_retail_link']=link_review
        current_work['owners'][15:15]=[
            dict(name='港股 · 零售销货量与领展',status='snapshot',task=link['economic_site_summary']),
            dict(name='港股 · 销货量初值与领展整手',status='snapshot',task=link['source_site_summary'])]
        if g19_review.exists():
            activity_text=activity_text.removeprefix(read(g19_review)['activity_site_summary']+' ')
        activity_text=link['activity_site_summary']+' '+activity_text
    credit_first=MINING/'acceptance/US-VCSH-VGSH-FIRST-PAPER-v620-ROOT-v1.json'
    if args.focus=='mining' and credit_first.exists():
        first=read(credit_first)
        assert first['new_paper_accounts']==first['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in first['pins'].items())
        extra_sources['us_vcsh_first_paper']=credit_first
        for owner in current_work['owners']:
            if owner['name']=='VCSH／VGSH · 真实日期纸面':
                owner['task']=first['paper_site_summary']
        current_work['owners'][15:15]=[
            dict(name='港股 · 03086 纸面取证',status='snapshot',task=first['hk_gap_site_summary'])]
    hyg_review=MINING/'acceptance/US-HYG-DISCOUNT-v622-v628-ROOT-v1.json'
    if args.focus=='mining' and hyg_review.exists():
        hyg=read(hyg_review)
        assert hyg['new_paper_accounts']==hyg['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in hyg['pins'].items())
        extra_sources['us_hyg_discount']=hyg_review
        current_work['owners'][15:15]=[
            dict(name='美股 · HYG 净值折价',status='snapshot',task=hyg['economic_site_summary']),
            dict(name='美股 · HYG 净值披露时点',status='snapshot',task=hyg['source_site_summary']),
            dict(name='美股 · HYG 美元留存',status='snapshot',task=hyg['wallet_site_summary'])]
        if link_review.exists():
            activity_text=activity_text.removeprefix(read(link_review)['activity_site_summary']+' ')
        activity_text=hyg['activity_site_summary']+' '+activity_text
    credit_relative_review=MINING/'acceptance/US-CREDIT-RELATIVE-v629-v631-ROOT-v1.json'
    if args.focus=='mining' and credit_relative_review.exists():
        credit_relative=read(credit_relative_review)
        assert credit_relative['new_paper_accounts']==credit_relative['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in credit_relative['pins'].items())
        extra_sources['us_credit_relative']=credit_relative_review
        current_work['owners'][15:15]=[
            dict(name='美股 · HYG／VCSH 相对强弱',status='snapshot',task=credit_relative['economic_site_summary']),
            dict(name='美股 · 月末信号独立复算',status='snapshot',task=credit_relative['source_site_summary']),
            dict(name='美股 · 轮动换仓交收',status='snapshot',task=credit_relative['timing_site_summary'])]
        if hyg_review.exists():
            activity_text=activity_text.removeprefix(hyg['activity_site_summary']+' ')
        activity_text=credit_relative['activity_site_summary']+' '+activity_text
    hk_income_review=MINING/'acceptance/HK-03110-INCOME-v633-v636-ROOT-v1.json'
    if args.focus=='mining' and hk_income_review.exists():
        hk_income=read(hk_income_review)
        assert hk_income['new_paper_accounts']==hk_income['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in hk_income['pins'].items())
        extra_sources['hk_03110_income']=hk_income_review
        current_work['owners'][15:15]=[
            dict(name='港股 · 03110 高息 ETF',status='snapshot',task=hk_income['economic_site_summary']),
            dict(name='港股 · 03110 分派与整手',status='snapshot',task=hk_income['source_site_summary']),
            dict(name='港股 · 03110 开盘持有参照',status='snapshot',task=hk_income['timing_site_summary'])]
        if credit_relative_review.exists():
            activity_text=activity_text.removeprefix(credit_relative['activity_site_summary']+' ')
        activity_text=hk_income['activity_site_summary']+' '+activity_text
    hk_rate_review=MINING/'acceptance/HK-02819-YIELD-v638-v642-ROOT-v1.json'
    if args.focus=='mining' and hk_rate_review.exists():
        hk_rate=read(hk_rate_review)
        assert hk_rate['new_paper_accounts']==hk_rate['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in hk_rate['pins'].items())
        extra_sources['hk_02819_yield_trend']=hk_rate_review
        current_work['owners'][15:15]=[
            dict(name='港股 · 02819 利率趋势',status='snapshot',task=hk_rate['economic_site_summary']),
            dict(name='港股 · 五年期利率接续',status='snapshot',task=hk_rate['source_site_summary']),
            dict(name='港股 · 02819 整手与卖出',status='snapshot',task=hk_rate['timing_site_summary'])]
        if hk_income_review.exists():
            activity_text=activity_text.removeprefix(hk_income['activity_site_summary']+' ')
        activity_text=hk_rate['activity_site_summary']+' '+activity_text
    regional_review=MINING/'acceptance/US-VTI-VEA-v644-v647-ROOT-v1.json'
    if args.focus=='mining' and regional_review.exists():
        regional=read(regional_review)
        assert regional['new_paper_accounts']==regional['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in regional['pins'].items())
        extra_sources['us_vti_vea_rotation']=regional_review
        current_work['owners'][15:15]=[
            dict(name='美股 · VTI／VEA 区域轮动',status='snapshot',task=regional['economic_site_summary']),
            dict(name='美股 · 区域 ETF 分派核对',status='snapshot',task=regional['source_site_summary']),
            dict(name='美股 · 区域轮动空仓与回撤',status='snapshot',task=regional['timing_site_summary'])]
        if hk_rate_review.exists():
            activity_text=activity_text.removeprefix(hk_rate['activity_site_summary']+' ')
        activity_text=regional['activity_site_summary']+' '+activity_text
    fomc_overnight_review=MINING/'acceptance/US-VTI-FOMC-OVERNIGHT-v649-v652-ROOT-v1.json'
    if args.focus=='mining' and fomc_overnight_review.exists():
        fomc_overnight=read(fomc_overnight_review)
        assert fomc_overnight['new_paper_accounts']==fomc_overnight['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in fomc_overnight['pins'].items())
        extra_sources['us_vti_fomc_overnight']=fomc_overnight_review
        current_work['owners'][15:15]=[
            dict(name='美股 · FOMC 公布前隔夜',status='snapshot',task=fomc_overnight['economic_site_summary']),
            dict(name='美股 · FOMC 提前排程',status='snapshot',task=fomc_overnight['source_site_summary']),
            dict(name='美股 · 隔夜成本与成交',status='snapshot',task=fomc_overnight['timing_site_summary'])]
        if regional_review.exists():
            activity_text=activity_text.removeprefix(regional['activity_site_summary']+' ')
        activity_text=fomc_overnight['activity_site_summary']+' '+activity_text
    stock_bond_review=MINING/'acceptance/US-DGRO-VGSH-v654-v657-ROOT-v1.json'
    if args.focus=='mining' and stock_bond_review.exists():
        stock_bond=read(stock_bond_review)
        assert stock_bond['new_paper_accounts']==stock_bond['actual_orders']==0
        assert all(digest(ROOT/path)==expected for path,expected in stock_bond['pins'].items())
        extra_sources['us_dgro_vgsh']=stock_bond_review
        current_work['owners'][15:15]=[
            dict(name='美股 · DGRO／VGSH 股债组合',status='snapshot',task=stock_bond['economic_site_summary']),
            dict(name='美股 · 股债行情与分派',status='snapshot',task=stock_bond['source_site_summary']),
            dict(name='美股 · 股债分派与整股',status='snapshot',task=stock_bond['timing_site_summary'])]
        if fomc_overnight_review.exists():
            activity_text=activity_text.removeprefix(fomc_overnight['activity_site_summary']+' ')
        activity_text=stock_bond['activity_site_summary']+' '+activity_text
    stock_bond_plan_review=MINING/'acceptance/US-DGRO-VGSH-FORWARD-PLAN-v664-ROOT-v1.json'
    if args.focus=='mining' and stock_bond_plan_review.exists():
        bond_plan=read(stock_bond_plan_review)
        assert bond_plan['actual_orders']==bond_plan['forward_fills']==bond_plan['preopen_intents']==0
        assert all(digest(ROOT/path)==expected for path,expected in bond_plan['pins'].items())
        extra_sources['us_dgro_vgsh_forward_plan']=stock_bond_plan_review
        owners=[dict(name='美股 · DGRO／VGSH 纸面准备',status='snapshot',task=bond_plan['paper_site_summary']),
                dict(name='美股 · 股债入场证据演练',status='snapshot',task=bond_plan['clock_site_summary'])]
        current_work['owners']=owners+current_work.get('owners',[])
        activity_text=activity_text.removeprefix(stock_bond['activity_site_summary']+' ')
        activity_text=bond_plan['activity_site_summary']+' '+activity_text
    stock_bond_daily_review=MINING/'acceptance/US-DGRO-VGSH-DAILY-v670-ROOT-v1.json'
    if args.focus=='mining' and stock_bond_daily_review.exists():
        bond_daily=read(stock_bond_daily_review)
        assert bond_daily['actual_orders']==bond_daily['forward_fills']==bond_daily['real_date_observations']==0
        assert all(digest(ROOT/path)==expected for path,expected in bond_daily['pins'].items())
        extra_sources['us_dgro_vgsh_daily']=stock_bond_daily_review
        owners=[dict(name='美股 · DGRO／VGSH 日账',status='snapshot',task=bond_daily['daily_site_summary']),
                dict(name='美股 · 股债发行人及结算',status='snapshot',task=bond_daily['source_site_summary'])]
        current_work['owners']=owners+[owner for owner in current_work.get('owners',[]) if owner['name']!='美股 · 股债入场证据演练']
        activity_text=activity_text.removeprefix(bond_plan['activity_site_summary']+' ')
        activity_text=bond_daily['activity_site_summary']+' '+activity_text
    concentration_review=MINING/'acceptance/US-IVV-CONCENTRATION-v672-v674-ROOT-v1.json'
    if args.focus=='mining' and concentration_review.exists():
        concentration=read(concentration_review)
        assert concentration['actual_orders']==concentration['new_paper_accounts']==0
        assert all(digest(ROOT/path)==expected for path,expected in concentration['pins'].items())
        extra_sources['us_ivv_concentration']=concentration_review
        owners=[dict(name='美股 · 季度集中度轮动',status='snapshot',task=concentration['economic_site_summary']),
                dict(name='美股 · 季报权重与整股',status='snapshot',task=concentration['source_site_summary']),
                dict(name='美股 · 低仓位静持比较',status='snapshot',task=concentration['risk_site_summary'])]
        current_work['owners']=owners+current_work.get('owners',[])
        activity_text=activity_text.removeprefix(bond_daily['activity_site_summary']+' ')
        activity_text=concentration['activity_site_summary']+' '+activity_text
    cornerstone_review=MINING/'acceptance/HK-CORNERSTONE-UNLOCK-v676-v679-ROOT-v1.json'
    if args.focus=='mining' and cornerstone_review.exists():
        cornerstone=read(cornerstone_review)
        assert cornerstone['actual_orders']==cornerstone['new_paper_accounts']==0 and not cornerstone['returns_computed']
        assert all(digest(ROOT/path)==expected for path,expected in cornerstone['pins'].items())
        extra_sources['hk_cornerstone_unlock']=cornerstone_review
        owners=[dict(name='港股 · 基石锁定期到期',status='snapshot',task=cornerstone['universe_site_summary']),
                dict(name='港股 · 配发条款与可售日期',status='snapshot',task=cornerstone['clock_site_summary']),
                dict(name='港股 · 解禁后整手预算',status='snapshot',task=cornerstone['lot_site_summary'])]
        current_work['owners']=owners+current_work.get('owners',[])
        activity_text=activity_text.removeprefix(concentration['activity_site_summary']+' ')
        activity_text=cornerstone['activity_site_summary']+' '+activity_text
        batch_review=MINING/'acceptance/HK-CORNERSTONE-BATCH-v681-v684-ROOT-v1.json'
        if batch_review.exists():
            batch=read(batch_review)
            assert batch['actual_orders']==batch['new_paper_accounts']==0 and not batch['returns_computed']
            assert all(digest(ROOT/path)==expected for path,expected in batch['pins'].items())
            extra_sources['hk_cornerstone_batch']=batch_review
            owners=[dict(name='港股 · 基石合同批提',status='snapshot',task=batch['archive_site_summary']),
                    dict(name='港股 · 解禁整手账批核',status='snapshot',task=batch['capacity_site_summary']),
                    dict(name='港股 · 锁定期变更',status='snapshot',task=batch['exception_site_summary'])]
            current_work['owners']=owners+current_work.get('owners',[])
            activity_text=batch['activity_site_summary']+' '+activity_text.removeprefix(cornerstone['activity_site_summary']+' ')
            qualified_review=MINING/'acceptance/HK-CORNERSTONE-QUALIFIED-v686-v689-ROOT-v1.json'
            if qualified_review.exists():
                qualified=read(qualified_review)
                assert qualified['actual_orders']==qualified['new_paper_accounts']==0 and not qualified['returns_computed']
                assert all(digest(ROOT/path)==expected for path,expected in qualified['pins'].items())
                extra_sources['hk_cornerstone_qualified']=qualified_review
                owners=[dict(name='港股 · 解禁时钟与停牌',status='snapshot',task=qualified['clock_site_summary']),
                        dict(name='港股 · 盈富基金同日对照',status='snapshot',task=qualified['benchmark_site_summary']),
                        dict(name='港股 · 解禁扣费账本',status='snapshot',task=qualified['ledger_site_summary'])]
                current_work['owners']=owners+current_work.get('owners',[])
                activity_text=qualified['activity_site_summary']+' '+activity_text.removeprefix(batch['activity_site_summary']+' ')
                historical_review=MINING/'acceptance/HK-CORNERSTONE-HISTORICAL-v689-ROOT-v1.json'
                if historical_review.exists():
                    historical=read(historical_review)
                    assert historical['actual_orders']==historical['new_paper_accounts']==0 and historical['returns_computed']
                    assert historical['decision']=='DO_NOT_ADVANCE_TO_PAPER' and not historical['stable_profitability_proven']
                    assert all(digest(ROOT/path)==expected for path,expected in historical['pins'].items())
                    extra_sources['hk_cornerstone_history']=historical_review
                    owners=[dict(name='港股 · 解禁历史扣费结果',status='snapshot',task=historical['economics_site_summary']),
                            dict(name='港股 · 解禁回撤与漏单',status='snapshot',task=historical['risk_site_summary']),
                            dict(name='港股 · 解禁对照与阶段决定',status='snapshot',task=historical['control_site_summary'])]
                    current_work['owners']=owners+current_work.get('owners',[])
                    activity_text=historical['activity_site_summary']+' '+activity_text.removeprefix(qualified['activity_site_summary']+' ')
                    closure_review=MINING/'acceptance/HK-CORNERSTONE-CONTROLS-CGN-v698-v700-ROOT-v1.json'
                    if closure_review.exists():
                        closure=read(closure_review)
                        assert closure['actual_orders']==closure['new_paper_accounts']==0 and not closure['stable_profitability_proven']
                        assert all(digest(ROOT/path)==expected for path,expected in closure['pins'].items())
                        extra_sources['hk_cornerstone_controls_cgn']=closure_review
                        owners=[dict(name='港股 · 解禁前窗与低组',status='snapshot',task=closure['cornerstone_site_summary']),
                                dict(name='港股 · 中广核季度上网电量',status='snapshot',task=closure['cgn_site_summary']),
                                dict(name='美股 · USDA 玉米因子取源',status='snapshot',task=closure['us_site_summary'])]
                        current_work['owners']=owners+current_work.get('owners',[])
                        activity_text=closure['activity_site_summary']+' '+activity_text.removeprefix(historical['activity_site_summary']+' ')
                        itb_review=MINING/'acceptance/US-FHFA-ITB-DEVELOPMENT-v705-v709-ROOT-v1.json'
                        if itb_review.exists():
                            itb=read(itb_review)
                            assert itb['actual_orders']==itb['new_paper_accounts']==0 and not itb['holdout_prices_read']
                            assert itb['decision']=='REJECT_DEVELOPMENT_RISK_AND_STATIC_CONTROL' and not itb['stable_profitability_proven']
                            assert all(digest(ROOT/path)==expected for path,expected in itb['pins'].items())
                            extra_sources['us_fhfa_itb_development']=itb_review
                            owners=[dict(name='美股 · FHFA 房价首报与ITB',status='snapshot',task=itb['clock_site_summary']),
                                    dict(name='美股 · ITB 扣费与静持',status='snapshot',task=itb['pnl_site_summary']),
                                    dict(name='美股 · ITB 回撤和收益集中',status='snapshot',task=itb['risk_site_summary'])]
                            current_work['owners']=owners+current_work.get('owners',[])
                            activity_text=itb['activity_site_summary']+' '+activity_text.removeprefix(closure['activity_site_summary']+' ')
                            fdic_review=MINING/'acceptance/US-FDIC-KRE-DEVELOPMENT-v710-v713-ROOT-v1.json'
                            if fdic_review.exists():
                                fdic=read(fdic_review)
                                assert fdic['actual_orders']==fdic['new_paper_accounts']==0 and not fdic['holdout_prices_read']
                                assert fdic['decision']=='REJECT_DEVELOPMENT_RISK' and not fdic['stable_profitability_proven']
                                assert all(digest(ROOT/path)==expected for path,expected in fdic['pins'].items())
                                extra_sources['us_fdic_kre_development']=fdic_review
                                owners=[dict(name='美股 · FDIC 首发净息差与KRE',status='snapshot',task=fdic['clock_site_summary']),
                                        dict(name='美股 · KRE 扣费与静持',status='snapshot',task=fdic['pnl_site_summary']),
                                        dict(name='美股 · KRE 回撤与段界',status='snapshot',task=fdic['risk_site_summary'])]
                                current_work['owners']=owners+current_work.get('owners',[])
                                activity_text=fdic['activity_site_summary']+' '+activity_text.removeprefix(itb['activity_site_summary']+' ')
                                mgm_review=MINING/'acceptance/HK-MACAO-DSEC-MGM-DEVELOPMENT-v716-v719-ROOT-v1.json'
                                if mgm_review.exists():
                                    mgm=read(mgm_review)
                                    assert mgm['actual_orders']==mgm['new_paper_accounts']==0 and not mgm['holdout_prices_read']
                                    assert mgm['decision']=='HOLD_DEVELOPMENT_INSUFFICIENT_ROUNDS' and not mgm['stable_profitability_proven']
                                    assert all(digest(ROOT/path)==expected for path,expected in mgm['pins'].items())
                                    extra_sources['hk_macao_dsec_mgm_development']=mgm_review
                                    owners=[dict(name='港股 · 澳门留宿游客与02282',status='snapshot',task=mgm['clock_site_summary']),
                                            dict(name='港股 · 02282 扣费与静持',status='snapshot',task=mgm['pnl_site_summary']),
                                            dict(name='港股 · 02282 回撤与收益集中',status='snapshot',task=mgm['risk_site_summary'])]
                                    current_work['owners']=owners+current_work.get('owners',[])
                                    activity_text=mgm['activity_site_summary']+' '+activity_text.removeprefix(fdic['activity_site_summary']+' ')
                                    cathay_review=MINING/'acceptance/HK-CATHAY-CARGO-00293-DEVELOPMENT-v723-v726-ROOT-v1.json'
                                    if cathay_review.exists():
                                        cathay=read(cathay_review)
                                        assert cathay['actual_orders']==cathay['new_paper_accounts']==0 and not cathay['holdout_account_prices_used']
                                        assert cathay['decision']=='REJECT_LOT_AND_DEVELOPMENT_RISK' and not cathay['stable_profitability_proven']
                                        assert all(digest(ROOT/path)==expected for path,expected in cathay['pins'].items())
                                        extra_sources['hk_cathay_cargo_00293_development']=cathay_review
                                        owners=[dict(name='港股 · 国泰货运载运率与00293',status='snapshot',task=cathay['clock_site_summary']),
                                                dict(name='港股 · 00293 整手与扣费',status='snapshot',task=cathay['pnl_site_summary']),
                                                dict(name='港股 · 00293 供股与回撤',status='snapshot',task=cathay['risk_site_summary'])]
                                        current_work['owners']=owners+current_work.get('owners',[])
                                        activity_text=cathay['activity_site_summary']+' '+activity_text.removeprefix(mgm['activity_site_summary']+' ')
                                        csx_review=MINING/'acceptance/US-AAR-CSX-DEVELOPMENT-v728-v733-ROOT-v1.json'
                                        if csx_review.exists():
                                            csx=read(csx_review)
                                            assert csx['actual_orders']==csx['new_paper_accounts']==0 and not csx['holdout_prices_read']
                                            assert csx['decision']=='HOLD_DEVELOPMENT_INSUFFICIENT_DEPTH' and not csx['stable_profitability_proven']
                                            assert all(digest(ROOT/path)==expected for path,expected in csx['pins'].items())
                                            extra_sources['us_aar_csx_development']=csx_review
                                            owners=[dict(name='美股 · AAR 联运周报与CSX',status='snapshot',task=csx['clock_site_summary']),
                                                    dict(name='美股 · CSX 扣费与静持',status='snapshot',task=csx['pnl_site_summary']),
                                                    dict(name='美股 · CSX 回撤与成交深度',status='snapshot',task=csx['risk_site_summary'])]
                                            current_work['owners']=owners+current_work.get('owners',[])
                                            activity_text=csx['activity_site_summary']+' '+activity_text.removeprefix(cathay['activity_site_summary']+' ')
                                            eqt_review=MINING/'acceptance/US-EIA-GAS-EQT-DEVELOPMENT-v735-v739-ROOT-v1.json'
                                            if eqt_review.exists():
                                                eqt=read(eqt_review)
                                                assert eqt['actual_orders']==eqt['new_paper_accounts']==0 and not eqt['stable_profitability_proven']
                                                assert eqt['decision']=='THREE_TIERS_TESTED_ONLY_30K_DEVELOPMENT_PASS_FRAGILE'
                                                assert all(digest(ROOT/path)==expected for path,expected in eqt['pins'].items())
                                                extra_sources['us_eia_gas_eqt_development']=eqt_review
                                                owners=[dict(name='美股 · EIA 同期库存与EQT',status='snapshot',task=eqt['clock_site_summary']),
                                                        dict(name='美股 · EQT 三档四日扣费',status='snapshot',task=eqt['pnl_site_summary']),
                                                        dict(name='美股 · EQT 回撤与漏单',status='snapshot',task=eqt['risk_site_summary'])]
                                                current_work['owners']=owners+current_work.get('owners',[])
                                                activity_text=eqt['activity_site_summary']+' '+activity_text.removeprefix(csx['activity_site_summary']+' ')
                                                eqt_holdout=MINING/'acceptance/US-EIA-GAS-EQT-HOLDOUT-v740-v744-ROOT-v1.json'
                                                if eqt_holdout.exists():
                                                    holdout=read(eqt_holdout)
                                                    assert holdout['actual_orders']==holdout['new_paper_accounts']==0
                                                    assert holdout['decision']=='REJECT_FIXED_HOLDOUT_NET' and not holdout['stable_profitability_proven']
                                                    assert all(digest(ROOT/path)==expected for path,expected in holdout['pins'].items())
                                                    extra_sources['us_eia_gas_eqt_holdout']=eqt_holdout
                                                    owners=[dict(name='美股 · EQT 四日样本外',status='snapshot',task=holdout['pnl_site_summary']),
                                                            dict(name='美股 · EQT 样本外执行与静持',status='snapshot',task=holdout['risk_site_summary'])]
                                                    current_work['owners']=owners+current_work.get('owners',[])
                                                    activity_text=holdout['activity_site_summary']+' '+activity_text.removeprefix(eqt['activity_site_summary']+' ')
                                                    rvd_development=MINING/'acceptance/HK-RVD-OFFICE-02778-DEVELOPMENT-v745-v748-ROOT-v1.json'
                                                    if rvd_development.exists():
                                                        rvd=read(rvd_development)
                                                        assert rvd['actual_orders']==rvd['new_paper_accounts']==0
                                                        assert rvd['decision']=='NO_DEVELOPMENT_PASS' and not rvd['stable_profitability_proven']
                                                        assert all(digest(ROOT/path)==expected for path,expected in rvd['pins'].items())
                                                        extra_sources['hk_rvd_office_02778_development']=rvd_development
                                                        owners=[dict(name='港股 · 甲级写字楼租金与02778',status='snapshot',task=rvd['clock_site_summary']),
                                                                dict(name='港股 · 02778 整手与扣费',status='snapshot',task=rvd['pnl_site_summary']),
                                                                dict(name='港股 · 02778 成交覆盖与漏单',status='snapshot',task=rvd['risk_site_summary'])]
                                                        current_work['owners']=owners+current_work.get('owners',[])
                                                        activity_text=rvd['activity_site_summary']+' '+activity_text.removeprefix(holdout['activity_site_summary']+' ')
                                                        dar_review=MINING/'acceptance/US-CARB-LCFS-DAR-DEVELOPMENT-v750-v753-ROOT-v1.json'
                                                        if dar_review.exists():
                                                            dar=read(dar_review)
                                                            assert dar['actual_orders']==dar['new_paper_accounts']==0
                                                            assert dar['decision']=='CARB_DAR_DEVELOPMENT_REJECTED_EPA_D4_SOURCE_STOP' and not dar['stable_profitability_proven']
                                                            assert all(digest(ROOT/path)==expected for path,expected in dar['pins'].items())
                                                            extra_sources['us_carb_lcfs_dar_development']=dar_review
                                                            owners=[dict(name='美股 · EPA D4 与加州 LCFS 取源',status='snapshot',task=dar['source_site_summary']),
                                                                    dict(name='美股 · DAR 月报规则与扣费',status='snapshot',task=dar['pnl_site_summary']),
                                                                    dict(name='美股 · DAR 限价、顺延与静持',status='snapshot',task=dar['sensitivity_site_summary'])]
                                                            current_work['owners']=owners+current_work.get('owners',[])
                                                            activity_text=dar['activity_site_summary']+' '+activity_text.removeprefix(rvd['activity_site_summary']+' ')
                                                            diversified_gap=MINING/'acceptance/ACTUAL-DIVERSIFIED-NOV20-SOURCE-STOP-v756-ROOT-v1.json'
                                                            if diversified_gap.exists():
                                                                gap=read(diversified_gap)
                                                                assert gap['decision']=='SOURCE_TIMEOUT_KEEP_EXISTING_JOURNAL' and gap['actual_orders']==0
                                                                assert all(digest(ROOT/path)==expected for path,expected in gap['pins'].items())
                                                                extra_sources['diversified_paper_nov20_source_timeout']=diversified_gap
                                                                current_work['owners'].insert(3,dict(name='美股 · 60／20／20 纸面来源',status='snapshot',task=gap['source_site_summary']))
                                                            xli_review=MINING/'acceptance/US-DURABLE-CORE-XLI-DEVELOPMENT-v757-v760-ROOT-v1.json'
                                                            if xli_review.exists():
                                                                xli=read(xli_review)
                                                                assert xli['actual_orders']==xli['new_paper_accounts']==0
                                                                assert xli['decision']=='M3_CORE_ORDERS_XLI_DEVELOPMENT_REJECTED' and not xli['stable_profitability_proven']
                                                                assert all(digest(ROOT/path)==expected for path,expected in xli['pins'].items())
                                                                extra_sources['us_durable_core_xli_development']=xli_review
                                                                owners=[dict(name='美股 · 核心资本品订单初值',status='snapshot',task=xli['source_site_summary']),
                                                                        dict(name='美股 · XLI 月度信号与扣费',status='snapshot',task=xli['pnl_site_summary']),
                                                                        dict(name='美股 · XLI 执行顺延与静持',status='snapshot',task=xli['sensitivity_site_summary'])]
                                                                current_work['owners']=owners+current_work.get('owners',[])
                                                                activity_text=xli['activity_site_summary']+' '+activity_text.removeprefix(dar['activity_site_summary']+' ')
                                                                bidu_review=MINING/'acceptance/HK-BAIDU-ADR-PARITY-DEVELOPMENT-v762-v765-ROOT-v1.json'
                                                                if bidu_review.exists():
                                                                    bidu=read(bidu_review)
                                                                    assert bidu['actual_orders']==bidu['new_paper_accounts']==0
                                                                    assert bidu['decision']=='NO_FILL_DEVELOPMENT_AT_FIXED_PARITY_LIMIT' and not bidu['stable_profitability_proven']
                                                                    assert all(digest(ROOT/path)==expected for path,expected in bidu['pins'].items())
                                                                    extra_sources['hk_baidu_adr_parity_development']=bidu_review
                                                                    owners=[dict(name='港股 · 百度 ADS 股比与时钟',status='snapshot',task=bidu['source_site_summary']),
                                                                            dict(name='港股 · 百度开盘限价与整手',status='snapshot',task=bidu['pnl_site_summary']),
                                                                            dict(name='港股 · 百度汇率与静持参照',status='snapshot',task=bidu['sensitivity_site_summary'])]
                                                                    current_work['owners']=owners+current_work.get('owners',[])
                                                                    activity_text=bidu['activity_site_summary']+' '+activity_text.removeprefix(xli['activity_site_summary']+' ')
                                                                    ccb_development=MINING/'acceptance/HK-CCB-AH-DEVELOPMENT-v767-v770-ROOT-v1.json'
                                                                    ccb_holdout=MINING/'acceptance/HK-CCB-AH-HOLDOUT-v771-v774-ROOT-v1.json'
                                                                    if ccb_development.exists() and ccb_holdout.exists():
                                                                        ccb_develop=read(ccb_development)
                                                                        ccb=read(ccb_holdout)
                                                                        assert ccb_develop['decision']=='CCB_AH_DEVELOPMENT_ELIGIBLE_20K_30K'
                                                                        assert ccb['decision']=='CCB_AH_HOLDOUT_NET_POSITIVE_SPARSE_EVIDENCE'
                                                                        for evidence in (ccb_develop,ccb):
                                                                            assert evidence['actual_orders']==evidence['new_paper_accounts']==0
                                                                            assert not evidence['stable_profitability_proven']
                                                                            assert all(digest(ROOT/path)==expected for path,expected in evidence['pins'].items())
                                                                        extra_sources['hk_ccb_ah_development']=ccb_development
                                                                        extra_sources['hk_ccb_ah_holdout']=ccb_holdout
                                                                        owners=[dict(name='港股 · 建行 A／H 月末与除息',status='snapshot',task=ccb_develop['source_site_summary']),
                                                                                dict(name='港股 · 建行三档开发',status='snapshot',task=ccb_develop['pnl_site_summary']),
                                                                                dict(name='港股 · 建行两档样本外',status='snapshot',task=ccb['pnl_site_summary']),
                                                                                dict(name='港股 · 建行样本覆盖与静持',status='snapshot',task=ccb['sensitivity_site_summary'])]
                                                                        current_work['owners']=owners+current_work.get('owners',[])
                                                                        activity_text=ccb['activity_site_summary']+' '+activity_text.removeprefix(bidu['activity_site_summary']+' ')
                                                                        cutoff_path=MINING/'hk-ccb-ah-forward-prep-20261121-v776/THRESHOLD-v1.json'
                                                                        if cutoff_path.exists():
                                                                            cutoff=read(cutoff_path)
                                                                            assert cutoff['status']=='REFERENCE_CUTOFF_FROZEN_MONTH_END_UNOBSERVED'
                                                                            assert len(cutoff['warmup'])==12 and cutoff['current_month_decision'] is None
                                                                            assert cutoff['new_paper_accounts']==cutoff['actual_orders']==0
                                                                            assert all(digest(ROOT/path)==expected for path,expected in cutoff['pins'].items())
                                                                            extra_sources['hk_ccb_ah_month_end_cutoff']=cutoff_path
                                                                            cutoff_pct=float(cutoff['strict_upper_cutoff'])
                                                                            detail=(f"{cutoff['reference_month']}比率阈值 {cutoff_pct:.4%}，按此前12个合格月末计算。"
                                                                                    '等待两地月末合格收盘、同日官方汇率和除息核验，目前无信号或新增纸面账。')
                                                                            current_work['owners'].insert(0,dict(name='港股 · 建行真实月末观察',status='snapshot',task=detail))
                                                                        dealer_review=MINING/'acceptance/US-IEF-DEALER-AUCTION-DEVELOPMENT-v777-v778-ROOT-v1.json'
                                                                        if dealer_review.exists():
                                                                            dealer=read(dealer_review)
                                                                            assert dealer['decision']=='REJECT_ALL_CAPITAL_TIERS' and not dealer['later_returns_read']
                                                                            assert dealer['actual_orders']==dealer['new_paper_accounts']==0
                                                                            assert all(digest(ROOT/path)==expected for path,expected in dealer['pins'].items())
                                                                            extra_sources['us_ief_dealer_auction_development']=dealer_review
                                                                            current_work['owners'].insert(0,dict(name='美股 · IEF 拍卖承接比例',status='snapshot',task=dealer['site_summary']))
    if args.focus=='mining':
        recent_reviews=(
            ('US-VTI-INITIAL-CLAIMS-v779-v780-ROOT-v1.json','us_vti_initial_claims_monthly','美股 · 初请失业金与 VTI'),
            ('US-VTI-SKEW-v781-v783-ROOT-v1.json','us_vti_skew_daily','美股 · SKEW 日度风控与 VTI'),
        )
        for filename,source_key,title in recent_reviews:
            review_path=MINING/'acceptance'/filename
            if not review_path.exists():
                continue
            review=read(review_path)
            assert review['decision'] in {'SOURCE_AND_RULE_QUALIFIED','DEVELOPMENT_REJECT','DEVELOPMENT_ELIGIBLE'}
            assert review['actual_orders']==review['new_paper_accounts']==0 and not review['later_returns_computed']
            assert all(digest(ROOT/path)==expected for path,expected in review['pins'].items())
            extra_sources[source_key]=review_path
            current_work['owners'].insert(0,dict(name=title,status='snapshot',task=review['site_summary']))
        skew_holdout_path=MINING/'acceptance/US-VTI-SKEW-HOLDOUT-v784-ROOT-v1.json'
        if skew_holdout_path.exists():
            skew_holdout=read(skew_holdout_path)
            assert skew_holdout['decision']=='HOLDOUT_REJECT' and not skew_holdout['qualified_capitals']
            assert skew_holdout['actual_orders']==skew_holdout['new_paper_accounts']==0
            assert all(digest(ROOT/path)==expected for path,expected in skew_holdout['pins'].items())
            extra_sources['us_vti_skew_holdout']=skew_holdout_path
            current_work['owners'].insert(0,dict(name='美股 · SKEW 后段核验',status='snapshot',task=skew_holdout['site_summary']))
        hkd_hurdle_path=MINING/'acceptance/HK-03152-HIBOR-HURDLE-v785-v786-ROOT-v1.json'
        if hkd_hurdle_path.exists():
            hkd_hurdle=read(hkd_hurdle_path)
            assert hkd_hurdle['decision']=='CONDITIONAL_CASH_COST_BENCHMARK'
            assert hkd_hurdle['actual_orders']==hkd_hurdle['new_paper_accounts']==0
            assert all(digest(ROOT/path)==expected for path,expected in hkd_hurdle['pins'].items())
            extra_sources['hk_03152_hibor_hurdle']=hkd_hurdle_path
            current_work['owners'].insert(0,dict(name='港股 · 03152 港币利率门槛',status='snapshot',task=hkd_hurdle['site_summary']))
        recovery_path=MINING/'acceptance/ACTUAL-PAPER-RECOVERY-v787-ROOT-v1.json'
        if recovery_path.exists():
            recovery=read(recovery_path)
            assert recovery['decision']=='WINDOW_RESUME_PATCH_VERIFIED_OFFLINE'
            assert recovery['actual_orders']==recovery['new_paper_accounts']==0
            assert all(digest(ROOT/path)==expected for path,expected in recovery['pins'].items())
            extra_sources['paper_overlap_recovery_v787']=recovery_path
            current_work['owners'].insert(0,dict(name='纸面 · 三资产续采',status='snapshot',task=recovery['site_summary']))
        cash_spread_path=MINING/'acceptance/HK-03110-CASH-SPREAD-v788-v790-ROOT-v1.json'
        if cash_spread_path.exists():
            cash_spread=read(cash_spread_path)
            assert cash_spread['decision']=='DEVELOPMENT_REJECT' and not cash_spread['qualified_capitals_hkd']
            assert cash_spread['actual_orders']==cash_spread['new_paper_accounts']==0
            assert all(digest(ROOT/path)==expected for path,expected in cash_spread['pins'].items())
            extra_sources['hk_03110_cash_spread']=cash_spread_path
            current_work['owners'].insert(0,dict(name='港股 · 03110 分派利差',status='snapshot',task=cash_spread['site_summary']))
        fed_reserves_path=MINING/'acceptance/US-VTI-FED-RESERVE-BALANCES-v791-v792-ROOT-v1.json'
        if fed_reserves_path.exists():
            fed_reserves=read(fed_reserves_path)
            assert fed_reserves['decision'] in {'DEVELOPMENT_REJECT','DEVELOPMENT_QUALIFIED'}
            assert fed_reserves['actual_orders']==fed_reserves['new_paper_accounts']==0
            assert all(digest(ROOT/path)==expected for path,expected in fed_reserves['pins'].items())
            extra_sources['us_vti_fed_reserves']=fed_reserves_path
            current_work['owners'].insert(0,dict(name='美股 · 联储准备金与 VTI',status='snapshot',task=fed_reserves['site_summary']))
        spx_expiry_path=MINING/'acceptance/US-VTI-SPX-EXPIRY-v793-v795-ROOT-v1.json'
        if spx_expiry_path.exists():
            spx_expiry=read(spx_expiry_path)
            assert spx_expiry['decision'] in {'DEVELOPMENT_REJECT','DEVELOPMENT_QUALIFIED','LATER_REJECT','LATER_QUALIFIED'}
            assert spx_expiry['actual_orders']==spx_expiry['new_paper_accounts']==0
            assert all(digest(ROOT/path)==expected for path,expected in spx_expiry['pins'].items())
            extra_sources['us_vti_standard_spx_expiry']=spx_expiry_path
            current_work['owners'].insert(0,dict(name='美股 · SPX 到期后 VTI 反弹',status='snapshot',task=spx_expiry['site_summary']))
        hk_bond_portfolio_path=MINING/'acceptance/HK-03110-BOND-EXECUTION-v796-v800-ROOT-v1.json'
        if hk_bond_portfolio_path.exists():
            hk_bond_portfolio=read(hk_bond_portfolio_path)
            assert hk_bond_portfolio['decision']=='EXECUTION_REJECT' and not hk_bond_portfolio['qualified_capitals_hkd']
            assert hk_bond_portfolio['actual_orders']==hk_bond_portfolio['new_paper_accounts']==0
            assert all(digest(ROOT/path)==expected for path,expected in hk_bond_portfolio['pins'].items())
            extra_sources['hk_03110_bond_execution']=hk_bond_portfolio_path
            current_work['owners'].insert(0,dict(name='港股 · 小资金股债组合',status='snapshot',task=hk_bond_portfolio['site_summary']))
        tbill_carrier_path=MINING/'acceptance/HK-US-TBILL-CARRIER-v804-ROOT-v1.json'
        if tbill_carrier_path.exists():
            tbill_carrier=read(tbill_carrier_path)
            assert tbill_carrier['decision']=='KEEP_COST_CANDIDATE_20000_AND_30000'
            assert tbill_carrier['actual_orders']==tbill_carrier['new_paper_accounts']==0
            assert all(digest(ROOT/path)==expected for path,expected in tbill_carrier['pins'].items())
            extra_sources['hk_us_tbill_carrier']=tbill_carrier_path
            current_work['owners'].insert(0,dict(name='港美 · 短国债执行成本',status='snapshot',task=tbill_carrier['site_summary']))
        consumer_path=MINING/'us-consumer-relative-20261125-v805/RESULT-v1.json'
        bond_observation=MINING/'us-short-credit-forward-20261120-v459/live/events/000004-body.json'
        bond_gap=MINING/'us-short-credit-forward-20261120-v459/live/events/000005-body.json'
        if all(path.exists() for path in (consumer_path,bond_observation,bond_gap)):
            consumer=read(consumer_path)
            assert consumer['decision']=='CHECK_CASH_ACCOUNTS' and not consumer['holdout_scored']
            extra_sources.update(consumer_relative_development=consumer_path, vcsh_nov23=bond_observation, vcsh_nov24_gap=bond_gap)
            current_work['owners'][0:0]=[
                dict(name='美股 · 消费板块相对强弱',status='snapshot',task='14个开发季度毛收益方向通过初筛，下一步核三档整股及压力费；未打开留存期。'),
                dict(name='纸面 · VCSH／VGSH',status='snapshot',task='11月23日新增四笔模型成交，累计八笔、实际订单零。11月24日因第二行情源与发行人时点未过验证留为缺口。'),
            ]
            holdout_path=consumer_path.with_name('HOLDOUT-ACCOUNTS-v1.json')
            if holdout_path.exists():
                holdout=read(holdout_path)
                assert holdout['stage']=='holdout' and not holdout['advance_capitals'] and holdout['actual_orders']==0
                assert all(digest(ROOT/path)==expected for path,expected in holdout['pins'].items())
                extra_sources['consumer_relative_holdout']=holdout_path
                current_work['owners'][0]['task']='三档正常压力留存净额355／1366／2378港元，均落后同预算静持，且去最佳一轮均转负。筛退。'
        stabilization_path=MINING/'hk-ipo-stabilization-20261125-v807/PROTOCOL.md'
        bond_recovery=MINING/'us-bond-source-recovery-20261125-v806/RESULT-v1.json'
        if stabilization_path.exists() and bond_recovery.exists():
            recovery=read(bond_recovery)
            assert not recovery['issuer_eligible'] and recovery['new_observations']==recovery['actual_orders']==0
            assert all(digest(ROOT/path)==expected for path,expected in recovery['pins'].items())
            extra_sources.update(hk_ipo_stabilization=stabilization_path, vcsh_recovery_nov24=bond_recovery)
            current_work['owners'][0:0]=[
                dict(name='港股 · 新股稳价结束',status='snapshot',task='已核三个实际市场买入标签与一手金额，待全批公告及对照资格。未评分。'),
                dict(name='纸面 · 11月24日源复核',status='snapshot',task='债券替代查询缺正式收盘，发行人日期仍是11月23日，原账保留缺口。'),
            ]
            stabilization_overlap=stabilization_path.with_name('OVERLAP-v4.json')
            if stabilization_overlap.exists():
                overlap=read(stabilization_overlap)
                assert not overlap['scored_returns'] and not overlap['holdout_payoffs_opened']
                extra_sources['hk_ipo_stabilization_overlap']=stabilization_overlap
                extra_sources['hk_ipo_stabilization_sector_review']=stabilization_path.with_name('FINDINGS.md')
                current_work['owners'][0]['task']='185宗开发候选已筛，10个价格和流动性组合无严格同业对照。仅1对属同一汽车技术链，策略暂停收益回放。'
        rail_path=MINING/'us-rail-dwell-20261125-v808/SOURCE-COVERAGE-v1.json'
        quote24=MINING/'us-short-credit-forward-20261120-v459/captures/20261125T023708739603Z/evidence.json'
        if rail_path.exists() and quote24.exists():
            rail=read(rail_path)
            assert not rail['scored_returns'] and rail['paired_weeks']==432
            assert read(quote24)['eligible'] is True
            extra_sources.update(us_rail_dwell=rail_path, vcsh_nov24_verified_quotes=quote24)
            current_work['owners'][0:0]=[
                dict(name='美股 · 东部铁路同业',status='snapshot',task='432周同口径数据、431周双边原件目录，三档整股预检通过；待首发时点、未跑收益。'),
                dict(name='纸面 · 11月24日双报价通过',status='snapshot',task='VCSH／VGSH双源价已通过，发行人时点仍未合格，原账续至11月23日。'),
            ]
            rail_clock=rail_path.with_name('WEEKLY-CLOCK-PREFLIGHT-v1.json')
            if rail_clock.exists():
                clock_detail=read(rail_clock)
                assert not clock_detail['returns_computed'] and clock_detail['first_public_versions_verified']==0
                extra_sources.update(us_rail_dwell_clock=rail_clock, us_rail_dividend_readiness=rail_path.with_name('DIVIDEND-READINESS-v1.json'))
                current_work['owners'][0]['task']='7份原件与汇总一致，2019一份链接失效。抽查无法证实历史首发时点。CSX三十笔分派双源一致，未测收益。'
            rail_delayed=rail_path.with_name('DEVELOPMENT-DELAYED-v1.json')
            if rail_delayed.exists():
                delayed=read(rail_delayed)
                assert not delayed['qualifying_capitals'] and not delayed['holdout_scored']
                assert all(digest(ROOT/path)==expected for path,expected in delayed['pins'].items())
                extra_sources['us_rail_dwell_delayed']=rail_delayed
                current_work['owners'][0]['task']='铁路延迟诊断：28日正常压力仅三万档略胜同业静持，56日各情景未过。无本金晋级，留存未评分。'
        hurricane=MINING/'us-hurricane-retail-20261125-v809/PREFLIGHT-v1.json'
        if hurricane.exists():
            probe=read(hurricane)
            assert len(probe['advisories'])==4 and not probe['returns_computed']
            extra_sources.update(us_hurricane_retail=hurricane, us_hurricane_retail_filing_clocks=hurricane.with_name('DISCLOSURE-CLOCKS-v1.json'))
            current_work['owners'].insert(0,dict(name='美股 · 飓风预警与家装门店',status='snapshot',task='四份原始警报时钟可读，2024佛州两家门店份额差约0.45个百分点，低于预检门槛。未评分。'))
            hurricane_gate=hurricane.with_name('2024-EXPOSURE-GATE-v1.json')
            if hurricane_gate.exists():
                gate=read(hurricane_gate)
                assert len(gate['warning_events_checked'])==5 and gate['qualifying_count']==0 and not gate['returns_computed']
                extra_sources['us_hurricane_retail_exposure_gate']=hurricane_gate
                current_work['owners'][0]['task']='2024抽核五条本土原始警报，同业门店份额差均不足1个百分点；旧年门店表时点欠齐，当前规则筛退。'
        insurance=MINING/'us-hurricane-insurance-20261125-v810/EXPOSURE-v1.json'
        if insurance.exists():
            insurance_gate=read(insurance)
            assert insurance_gate['gross_state_ranking_count']==3
            assert insurance_gate['usable_event_net_ranking_count']==0 and not insurance_gate['returns_computed']
            extra_sources['us_hurricane_insurance_exposure_gate']=insurance
            current_work['owners'].insert(0,dict(name='美股 · 飓风与住宅保险',status='snapshot',task=insurance_gate['site_summary']))
        sgov_recovery=MINING/'sgov-review/nov18-continuation/events/000001-body.json'
        if sgov_recovery.exists():
            recovery_entry=read(sgov_recovery)
            recovered=recovery_entry['payload']
            completion=sgov_recovery.with_name('000001-completion.json')
            assert read(completion)['material_sha256']['body']==digest(sgov_recovery)
            assert recovery_entry['kind']=='RECOVER_CASH_OBSERVATION' and recovered['date']=='2026-11-18'
            assert recovered['actual_orders']==0 and not recovered['eligible_as_timely_new_validation_sample']
            assert len(recovered['rows'])==4 and all(row['action']=='CASH' and not row['trades'] for row in recovered['rows'].values())
            extra_sources.update(sgov_nov18_cash_recovery=sgov_recovery, sgov_nov18_cash_recovery_seal=completion)
            current_work['owners'].insert(0,dict(name='纸面 · SGOV 现金补核',status='snapshot',task=recovered['site_summary']))
        crack=MINING/'us-eia-refiner-crack-20261125-v811/DEVELOPMENT-DIAGNOSTIC-v1.json'
        if crack.exists():
            diagnostic=read(crack)
            assert diagnostic['signals']==48 and diagnostic['hold_states']==27 and not diagnostic['holdout_scored']
            assert not diagnostic['diagnostic_gate_capitals'] and not diagnostic['paper_activated']
            extra_sources['us_refiner_crack_development']=crack
            current_work['owners'].insert(0,dict(name='美股 · 炼油价差与 VLO',status='snapshot',task='EIA 当期原件开发 48 期。三档压力净亏 820／750／1,260 港元，回撤约 42%–44%，筛退。第二行情源仅覆盖 40 个重叠日，留存未测。'))
        restructuring=MINING/'us-restructuring-savings-20261125-v812/BODY-SCREEN-v1.json'
        if restructuring.exists():
            screen=read(restructuring)
            metadata=restructuring.with_name('DEVELOPMENT-METADATA-v2.json')
            assert screen['metadata_counts']==read(metadata)['counts'] and not screen['returns_computed']
            assert len(screen['body_nominations'])==8 and not screen['first_disclosure_verification_completed']
            extra_sources.update(us_restructuring_body_screen=restructuring, us_restructuring_edgar_metadata=metadata)
            current_work['owners'].insert(0,dict(name='美股 · 首次重组节省披露',status='snapshot',task=screen['site_summary']))
            prior_screen=restructuring.with_name('PRIOR-SCREEN-v1.json')
            if prior_screen.exists():
                prior_result=read(prior_screen)
                assert prior_result['events_checked']==8 and not prior_result['returns_computed']
                extra_sources['us_restructuring_prior_screen']=prior_screen
                current_work['owners'][0]['task']=prior_result['site_summary']
                completed_screen=prior_screen.with_name('PRIORITY-COMPLETE-v1.json')
                if completed_screen.exists():
                    completed=read(completed_screen)
                    assert completed['priority_reviewed']==completed['priority_count']==40 and not completed['returns_computed']
                    assert all(digest(completed_screen.with_name(name))==expected for name,expected in completed['pins'].items())
                    extra_sources['us_restructuring_priority_complete']=completed_screen
                    current_work['owners'][0]['task']=completed['site_summary']
                    clocks_path=completed_screen.with_name('NOMINATED-CLOCKS-v1.json')
                    if clocks_path.exists():
                        clocks=read(clocks_path)
                        multi_path=clocks_path.with_name('MULTI-ITEM-REVIEW-v1.json')
                        assert len(clocks['events'])==clocks['events_checked']==6 and not clocks['returns_computed']
                        assert len(read(multi_path)['body_checks'])==clocks['multi_item_bodies_screened']==16
                        extra_sources.update(us_restructuring_nominated_clocks=clocks_path, us_restructuring_multi_item=multi_path)
                        current_work['owners'][0]['task']=clocks['site_summary']
                        gate_path=clocks_path.with_name('HISTORICAL-EXECUTION-GATE-v1.json')
                        if gate_path.exists():
                            gate=read(gate_path)
                            other_path=gate_path.with_name('OTHER-ITEMS-v1.json')
                            quotes_path=gate_path.with_name('PRE-EVENT-NEXT-WAVE-v1.json')
                            alternate_path=gate_path.with_name('ALTERNATE-PRE-EVENT-COVERAGE-v1.json')
                            assert gate['new_body_checks']==len(read(other_path)['body_checks'])
                            assert gate['multi_item_bodies_screened']==gate['new_body_checks']+clocks['multi_item_bodies_screened']
                            assert gate['event_quotes_probed']==len(read(quotes_path)['rows']) and not gate['returns_computed']
                            recovered=[row for row in read(alternate_path)['coverage'] if row['rows']]
                            assert gate['event_quotes_with_rows_after_alternate']==gate['event_quotes_with_rows']+len(recovered)
                            assert all(digest(alternate_path.parent/row['file'])==row['sha256'] for row in recovered)
                            extra_sources.update(us_restructuring_execution_gate=gate_path, us_restructuring_other_items=other_path, us_restructuring_pre_event_next_wave=quotes_path, us_restructuring_alternate_quotes=alternate_path)
                            current_work['owners'][0]['task']=gate['site_summary']
                            permits_path=gate_path.parent.parent/'us-census-permits-itb-20261125-v813/DEVELOPMENT-GATE-v1.json'
                            if permits_path.exists():
                                permits=read(permits_path)
                                assert permits['official_covers']==66 and permits['accounts']==72
                                assert not permits['qualifying_capitals'] and not permits['holdout_priced']
                                assert all(digest(permits_path.parent.parent/name)==expected for name,expected in permits['inputs'].items())
                                extra_sources['us_census_permits_itb_development']=permits_path
                                current_work['owners'].insert(0,dict(name='美股 · 单户住宅许可与 ITB',status='snapshot',task=permits['site_summary']))
                                sloos_path=permits_path.parent.parent/'us-sloos-kre-20261125-v814/DEVELOPMENT-GATE-v1.json'
                                if sloos_path.exists():
                                    sloos=read(sloos_path)
                                    assert sloos['release_quotes_verified']==20 and sloos['independently_recomputed']==18
                                    assert not sloos['holdout_read'] and not sloos['qualifying_capitals']
                                    assert all(digest(sloos_path.parent.parent/name)==expected for name,expected in sloos['pins'].items())
                                    extra_sources['us_sloos_kre_development']=sloos_path
                                    current_work['owners'].insert(0,dict(name='美股 · 小企业信贷调查与 KRE',status='snapshot',task=sloos['site_summary']))
                                    forex_path=sloos_path.parent.parent/'hk-hkma-liquidity-20261125-v815/DEVELOPMENT-GATE-v1.json'
                                    if forex_path.exists():
                                        forex=read(forex_path)
                                        assert forex['episodes']==24 and forex['accounts']==108
                                        assert not forex['holdout_returns_computed'] and not forex['qualifying_capitals']
                                        assert all(digest(forex_path.parent.parent/name)==expected for name,expected in forex['pins'].items())
                                        extra_sources['hk_forex_liquidity_development']=forex_path
                                        current_work['owners'].insert(0,dict(name='港股 · 港元流动性与 02800',status='snapshot',task=forex['site_summary']))
                                        tender_path=forex_path.parent.parent/'hk-efb-tender-20261125-v816/DEVELOPMENT-GATE-v1.json'
                                        if tender_path.exists():
                                            tender=read(tender_path)
                                            assert tender['releases_verified']==418 and tender['independently_recomputed']==72
                                            assert not tender['holdout_returns_computed'] and not tender['qualifying_capitals']
                                            assert all(digest(tender_path.parent.parent/name)==expected for name,expected in tender['pins'].items())
                                            extra_sources['hk_efb_tender_development']=tender_path
                                            current_work['owners'].insert(0,dict(name='港股 · 91天短票与 02800',status='snapshot',task=tender['site_summary']))
                                            jolts_path=tender_path.parent.parent/'us-jolts-iwm-20261125-v817/RESEARCH-GATE-v1.json'
                                            if jolts_path.exists():
                                                jolts=read(jolts_path)
                                                assert jolts['development_releases']==66 and jolts['development_accounts']==72
                                                assert all(digest(jolts_path.parent/name)==expected for name,expected in jolts['pins'].items())
                                                extra_sources['us_jolts_iwm']=jolts_path
                                                current_work['owners'].insert(0,dict(name='美股 · 职位空缺与 IWM',status='snapshot',task=jolts['site_summary']))
                                                form4_path=jolts_path.parent.parent/'us-form4-cluster-20261125-v818/SOURCE-GATE-v1.json'
                                                if form4_path.exists():
                                                    followup=form4_path.with_name('SOURCE-GATE-v2.json')
                                                    routed=form4_path.with_name('SOURCE-GATE-v3.json')
                                                    if routed.exists():
                                                        form4_path=routed
                                                    elif followup.exists():
                                                        form4_path=followup
                                                    cluster_sources=read(form4_path)
                                                    assert cluster_sources['form4_pairs_with_timestamps']==178 and cluster_sources['forms_checked']==356
                                                    assert cluster_sources['strict_source_pairs']==5 and not cluster_sources['returns_computed']
                                                    if form4_path in (followup,routed):
                                                        assert cluster_sources['strict_2018_pairs']==3 and cluster_sources['entry_anchors_2019']==4
                                                    if form4_path==routed:
                                                        assert cluster_sources['oas_mapped_entry_open_usd']==3.18 and cluster_sources['entry_route_probes_2018']==3
                                                    assert all(digest(form4_path.parent/name)==expected for name,expected in cluster_sources['pins'].items())
                                                    extra_sources['us_form4_cluster_sources']=form4_path
                                                    current_work['owners'].insert(0,dict(name='美股 · Form 4 多人买入',status='snapshot',task=cluster_sources['site_summary']))
                                                    execution=form4_path.with_name('DEVELOPMENT-GATE-v1.json')
                                                    if execution.exists():
                                                        test=read(execution)
                                                        assert (test['events'],test['positive'],test['open_limit_eligible'])==(7,6,2)
                                                        assert test['returns_computed'] and not test['portfolio_results'] and test['actual_orders']==0
                                                        assert all(digest(execution.parent/name)==expected for name,expected in test['pins'].items())
                                                        extra_sources['us_form4_cluster_development']=execution
                                                        current_work['owners'][0]['task']=test['site_summary']
                                                        extension=execution.with_name('2019H1-GATE-v1.json')
                                                        if extension.exists():
                                                            coverage=read(extension)
                                                            assert (coverage['original_files'],coverage['eligible_events'],coverage['missing_open_events'])==(32,2,1)
                                                            assert not coverage['promoted'] and not coverage['initial_eligible_with_price']
                                                            assert all(digest(extension.parent/name)==expected for name,expected in coverage['pins'].items())
                                                            extra_sources['us_form4_cluster_h1']=extension
                                                            current_work['owners'][0]['task']=coverage['site_summary']
                                                    breakeven=form4_path.parent.parent/'us-breakeven-tip-20261125-v819/DEVELOPMENT-GATE-v1.json'
                                                    if breakeven.exists():
                                                        bond_test=read(breakeven)
                                                        assert (bond_test['signals'],bond_test['initial_values'],bond_test['cases'])==(60,1484,48)
                                                        assert not bond_test['positive_pressure_capitals'] and not bond_test['holdout_returns_computed']
                                                        assert all(digest(breakeven.parent/name)==expected for name,expected in bond_test['pins'].items())
                                                        extra_sources['us_breakeven_tip_development']=breakeven
                                                        current_work['owners'].insert(0,dict(name='美股 · 通胀补偿与 TIP',status='snapshot',task=bond_test['site_summary']))
                                                    dollar=form4_path.parent.parent/'us-dollar-gld-20261125-v820/DEVELOPMENT-GATE-v1.json'
                                                    if dollar.exists():
                                                        gold_test=read(dollar)
                                                        assert (gold_test['signals'],gold_test['holding_signals'],gold_test['matching_cross_source_account_pairs'])==(42,18,36)
                                                        assert not gold_test['positive_pressure_capitals'] and not gold_test['holdout_returns_computed']
                                                        assert all(digest(dollar.parent/name)==expected for name,expected in gold_test['pins'].items())
                                                        extra_sources['us_broad_dollar_gld_development']=dollar
                                                        current_work['owners'].insert(0,dict(name='美股 · 广义美元与 GLD',status='snapshot',task=gold_test['site_summary']))
                                                    balanced=form4_path.parent.parent/'us-vti-ief-rebalance-20261125-v821/RESEARCH-GATE-v1.json'
                                                    if balanced.exists():
                                                        balanced_test=read(balanced)
                                                        assert (balanced_test['development_accounts'],balanced_test['holdout_accounts'])==(72,72)
                                                        assert not balanced_test['paper_promoted']
                                                        assert all(digest(balanced.parent/name)==expected for name,expected in balanced_test['pins'].items())
                                                        extra_sources['us_vti_ief_rebalance_holdout']=balanced
                                                        current_work['owners'].insert(0,dict(name='美股 · VTI 与 IEF 年度再平衡',status='snapshot',task=balanced_test['site_summary']))
                                                    treasury=form4_path.parent.parent/'us-vti-sgov-cash-replacement-20261125-v822/RESEARCH-GATE-v1.json'
                                                    if treasury.exists():
                                                        carry_test=read(treasury)
                                                        assert (carry_test['development_pairs'],carry_test['later_pairs'],carry_test['negative_low_yield_capital_count'])==(24,24,3)
                                                        assert carry_test['all_stock_legs_equal'] and not carry_test['promoted']
                                                        assert all(digest(treasury.parent/name)==expected for name,expected in carry_test['pins'].items())
                                                        extra_sources['us_vti_sgov_cash_replacement']=treasury
                                                        current_work['owners'].insert(0,dict(name='美股 · VTI 与 SGOV 现金替代',status='snapshot',task=carry_test['site_summary']))
                                                    custody=form4_path.parent.parent/'us-sgov-fee-cash-benchmark-20261125-v823/RESEARCH-GATE-v1.json'
                                                    if custody.exists():
                                                        fee_review=read(custody)
                                                        assert (fee_review['pairs'],fee_review['fee_cases'])==(24,3) and not fee_review['candidate_promoted']
                                                        assert all(digest(custody.parent/name)==expected for name,expected in fee_review['pins'].items())
                                                        extra_sources['us_sgov_fee_cash_benchmark']=custody
                                                        current_work['owners'].insert(0,dict(name='美股 · SGOV 分派费与货基对照',status='snapshot',task=fee_review['site_summary']))
                                                        cash_usd=custody.parent.parent/'hk-09096-usd-cash-20261125-v824/RESEARCH-GATE-v1.json'
                                                        if cash_usd.exists():
                                                            usd_cash_review=read(cash_usd)
                                                            assert usd_cash_review['common_quote_days']==492 and not usd_cash_review['candidate_promoted']
                                                            assert all(digest(cash_usd.parent/name)==expected for name,expected in usd_cash_review['pins'].items())
                                                            extra_sources['hk_09096_usd_cash']=cash_usd
                                                            current_work['owners'].insert(0,dict(name='港股 · 09096 美元现金对照',status='snapshot',task=usd_cash_review['site_summary']))
                                                            copper=cash_usd.parent.parent/'us-cper-gld-xli-20261125-v825/RESEARCH-GATE-v1.json'
                                                            if copper.exists():
                                                                copper_review=read(copper)
                                                                assert (copper_review['validation_cash_wins'],copper_review['validation_cases'])==(0,24)
                                                                assert all(digest(copper.parent/name)==expected for name,expected in copper_review['pins'].items())
                                                                extra_sources['us_cper_gld_xli']=copper
                                                                current_work['owners'].insert(0,dict(name='美股 · 铜与黄金相对走势择时',status='snapshot',task=copper_review['site_summary']))
                                                                cot=copper.parent.parent/'us-cftc-es-crowding-20261125-v826/RESEARCH-GATE-v1.json'
                                                                if cot.exists():
                                                                    cot_review=read(cot)
                                                                    assert (cot_review['observations'],cot_review['months'])==(208,24) and not cot_review['holdout_opened']
                                                                    assert all(digest(cot.parent/name)==expected for name,expected in cot_review['pins'].items())
                                                                    extra_sources['us_cftc_es_crowding']=cot
                                                                    current_work['owners'].insert(0,dict(name='美股 · 标普期货净空拥挤',status='snapshot',task=cot_review['site_summary']))
                                                                    buyback=cot.parent.parent/'hk-buyback-breadth-hsi-20261125-v827/RESEARCH-GATE-v1.json'
                                                                    if buyback.exists():
                                                                        buyback_review=read(buyback)
                                                                        assert (buyback_review['validation_cases'],buyback_review['above_interest_cash'])==(12,12)
                                                                        assert all(digest(buyback.parent/name)==expected for name,expected in buyback_review['pins'].items())
                                                                        extra_sources['hk_buyback_breadth_hsi']=buyback
                                                                        current_work['owners'].insert(0,dict(name='港股 · 回购广度择时',status='snapshot',task=buyback_review['site_summary']))
                                                                        forward_buyback=buyback.parent.parent/'hk-buyback-breadth-forward-20261125-v828/RESEARCH-GATE-v1.json'
                                                                        if forward_buyback.exists():
                                                                            forward_buyback_review=read(forward_buyback)
                                                                            assert forward_buyback_review['complete_blocks']==0 and forward_buyback_review['actual_orders']==0
                                                                            assert all(digest(forward_buyback.parent/name)==expected for name,expected in forward_buyback_review['pins'].items())
                                                                            extra_sources['hk_buyback_breadth_forward']=forward_buyback
                                                                            current_work['owners'].insert(0,dict(name='港股 · 回购广度前向取证',status='snapshot',task=forward_buyback_review['site_summary']))
                                                                            static_mix=forward_buyback.parent.parent/'hk-buyback-static-mix-20261125-v829/RESEARCH-GATE-v1.json'
                                                                            if static_mix.exists():
                                                                                mix_review=read(static_mix)
                                                                                assert (mix_review['cases'],mix_review['orders'])==(24,0)
                                                                                assert all(digest(static_mix.parent/name)==expected for name,expected in mix_review['pins'].items())
                                                                                extra_sources['hk_buyback_static_mix']=static_mix
                                                                                current_work['owners'].insert(0,dict(name='港股 · 回购策略与静态整手对照',status='snapshot',task=mix_review['site_summary']))
                                                                                g17=static_mix.parent.parent/'us-g17-manufacturing-20261125-v830/RESEARCH-GATE-v1.json'
                                                                                if g17.exists():
                                                                                    g17_review=read(g17)
                                                                                    assert (g17_review['development_cash_wins'],g17_review['validation_cash_wins'])==(2,24)
                                                                                    assert all(digest(g17.parent/name)==expected for name,expected in g17_review['pins'].items())
                                                                                    extra_sources['us_g17_manufacturing']=g17
                                                                                    current_work['owners'].insert(0,dict(name='美股 · 制造业产量择时',status='snapshot',task=g17_review['site_summary']))
                                                                                delay=forward_buyback.parent/'DELAY-GATE-v1.json'
                                                                                if delay.exists():
                                                                                    delay_review=read(delay)
                                                                                    assert delay_review['valid_blocks']==0 and delay_review['actual_orders']==0
                                                                                    assert all(digest(delay.parent/name)==expected for name,expected in delay_review['pins'].items())
                                                                                    extra_sources['hk_buyback_first_open_delay']=delay
                                                                                    current_work['owners'].insert(0,dict(name='港股 · 回购首开错过记录',status='snapshot',task=delay_review['site_summary']))
                                                                                    cp=static_mix.parent.parent/'us-cp-credit-quality-20261126-v831/RESEARCH-GATE-v1.json'
                                                                                    if cp.exists():
                                                                                        cp_review=read(cp)
                                                                                        assert (cp_review['snapshots'],cp_review['qualified_months'],cp_review['months'])==(48,23,24)
                                                                                        assert all(digest(cp.parent/name)==expected for name,expected in cp_review['pins'].items())
                                                                                        extra_sources['us_cp_credit_quality']=cp
                                                                                        current_work['owners'].insert(0,dict(name='美股 · 商业票据信用利差',status='snapshot',task=cp_review['site_summary']))
                                                                                        cover=cp.parent.parent/'hk-sfc-cover-breadth-20261126-v832/RESEARCH-GATE-v1.json'
                                                                                        if cover.exists():
                                                                                            cover_review=read(cover)
                                                                                            assert (cover_review['strict_price_blocks'],cover_review['scheduled_blocks'])==(23,25)
                                                                                            assert all(digest(cover.parent/name)==expected for name,expected in cover_review['pins'].items())
                                                                                            extra_sources['hk_sfc_cover_market_breadth']=cover
                                                                                            current_work['owners'].insert(0,dict(name='港股 · 淡仓回补市场广度',status='snapshot',task=cover_review['site_summary']))
                                                                                            buyback_transfer=cover.parent.parent/'hk-buyback-breadth-2026-transfer-20261126-v833/RESEARCH-GATE-v1.json'
                                                                                            if buyback_transfer.exists():
                                                                                                transfer_review=read(buyback_transfer)
                                                                                                assert (transfer_review['blocks'],transfer_review['cases'],transfer_review['above_cash'])==(21,12,1)
                                                                                                assert all(digest(buyback_transfer.parent/name)==expected for name,expected in transfer_review['pins'].items())
                                                                                                extra_sources['hk_buyback_2026_transfer']=buyback_transfer
                                                                                                current_work['owners'].insert(0,dict(name='港股 · 回购广度2026迁移',status='snapshot',task=transfer_review['site_summary']))
                                                                                                public03086=cover.parent.parent/'hk-03086-public-recovery-20261126-v834/RESEARCH-GATE-v1.json'
                                                                                                if public03086.exists():
                                                                                                    public03086_review=read(public03086)
                                                                                                    assert (public03086_review['checked_sessions'],public03086_review['orders'])==(5,0)
                                                                                                    assert all(digest(public03086.parent/name)==expected for name,expected in public03086_review['pins'].items())
                                                                                                    extra_sources['hk_03086_public_recovery']=public03086
                                                                                                    current_work['owners'].insert(0,dict(name='港股 · 03086公开行情补核',status='snapshot',task=public03086_review['site_summary']))
                                                                                                sgov_public=cover.parent.parent/'us-sgov-public-bridge-20261126-v835/RESEARCH-GATE-v1.json'
                                                                                                if sgov_public.exists():
                                                                                                    sgov_review=read(sgov_public)
                                                                                                    assert (sgov_review['checked_sessions'],sgov_review['orders'],sgov_review['formal_intent'])==(5,0,False)
                                                                                                    assert all(digest(sgov_public.parent/name)==expected for name,expected in sgov_review['pins'].items())
                                                                                                    extra_sources['us_sgov_public_recovery']=sgov_public
                                                                                                    current_work['owners'].insert(0,dict(name='美股 · SGOV公开行情补核',status='snapshot',task=sgov_review['site_summary']))
                                                                                                ads_gate=cover.parent.parent/'us-ads-iwm-20261126-v836/RESEARCH-GATE-v1.json'
                                                                                                if ads_gate.exists():
                                                                                                    ads_review=read(ads_gate)
                                                                                                    assert (ads_review['orders'],ads_review['holdout_opened'])==(0,False)
                                                                                                    assert all(digest(ads_gate.parent/name)==expected for name,expected in ads_review['pins'].items())
                                                                                                    extra_sources['us_ads_iwm_development']=ads_gate
                                                                                                    current_work['owners'].insert(0,dict(name='美股 · 实时景气状态与小盘ETF',status='snapshot',task=ads_review['site_summary']))
                                                                                                overtime_gate=cover.parent.parent/'us-bls-overtime-xli-20261126-v837/RESEARCH-GATE-v1.json'
                                                                                                if overtime_gate.exists():
                                                                                                    overtime_review=read(overtime_gate)
                                                                                                    assert (overtime_review['orders'],overtime_review['holdout_opened'])==(0,False)
                                                                                                    assert all(digest(overtime_gate.parent/name)==expected for name,expected in overtime_review['pins'].items())
                                                                                                    extra_sources['us_bls_overtime_xli_development']=overtime_gate
                                                                                                    current_work['owners'].insert(0,dict(name='美股 · 制造业加班工时与工业ETF',status='snapshot',task=overtime_review['site_summary']))
                                                                                                lot_gate=cover.parent.parent/'hk-board-lot-event-20261126-v838/RESEARCH-GATE-v1.json'
                                                                                                if lot_gate.exists():
                                                                                                    lot_review=read(lot_gate)
                                                                                                    assert (lot_review['orders'],lot_review['returns_read'])==(0,False)
                                                                                                    assert all(digest(lot_gate.parent/name)==expected for name,expected in lot_review['pins'].items())
                                                                                                    extra_sources['hk_board_lot_decrease_sources']=lot_gate
                                                                                                    current_work['owners'].insert(0,dict(name='港股 · 每手股数下调公告',status='snapshot',task=lot_review['site_summary']))
                                                                                                lot_audit=cover.parent.parent/'hk-board-lot-audit-20261126-v839/RESEARCH-GATE-v1.json'
                                                                                                if lot_audit.exists():
                                                                                                    lot_entry_review=read(lot_audit)
                                                                                                    assert (lot_entry_review['orders'],lot_entry_review['returns_read'])==(0,False)
                                                                                                    assert all(digest(lot_audit.parent/name)==expected for name,expected in lot_entry_review['pins'].items())
                                                                                                    extra_sources['hk_board_lot_entry_audit']=lot_audit
                                                                                                    current_work['owners'].insert(0,dict(name='港股 · 降手入场核验',status='snapshot',task=lot_entry_review['site_summary']))
                                                                                                lot_returns=cover.parent.parent/'hk-board-lot-returns-20261126-v840/RESEARCH-GATE-v1.json'
                                                                                                if lot_returns.exists():
                                                                                                    lot_returns_review=read(lot_returns)
                                                                                                    assert (lot_returns_review['orders'],lot_returns_review['holdout_opened'])==(0,False)
                                                                                                    assert all(digest(lot_returns.parent/name)==expected for name,expected in lot_returns_review['pins'].items())
                                                                                                    extra_sources['hk_board_lot_returns']=lot_returns
                                                                                                    current_work['owners'].insert(0,dict(name='港股 · 降手后历史收益',status='snapshot',task=lot_returns_review['site_summary']))
                                                                                                refunding=cover.parent.parent/'us-refunding-duration-source-20261126-v841/RESEARCH-GATE-v1.json'
                                                                                                if refunding.exists():
                                                                                                    refunding_review=read(refunding)
                                                                                                    assert (refunding_review['orders'],refunding_review['returns_computed'])==(0,False)
                                                                                                    assert all(digest(refunding.parent/name)==expected for name,expected in refunding_review['pins'].items())
                                                                                                    extra_sources['us_refunding_duration_sources']=refunding
                                                                                                    current_work['owners'].insert(0,dict(name='美股 · 美债季度供给资料',status='snapshot',task=refunding_review['site_summary']))
                                                                                                russell_event=cover.parent.parent/'us-russell-reconstitution-iwm-20261126-v842/RESEARCH-GATE-v1.json'
                                                                                                if russell_event.exists():
                                                                                                    russell_review=read(russell_event)
                                                                                                    assert (russell_review['orders'],russell_review['holdout_opened'])==(0,False)
                                                                                                    assert all(digest(russell_event.parent/name)==expected for name,expected in russell_review['pins'].items())
                                                                                                    extra_sources['us_russell_reconstitution_iwm']=russell_event
                                                                                                    current_work['owners'].insert(0,dict(name='美股 · 罗素2000重构事件',status='snapshot',task=russell_review['site_summary']))
                                                                                                hkd_carry=cover.parent.parent/'hk-03110-03152-carry-20261122-v801/RESEARCH-GATE-v1.json'
                                                                                                if hkd_carry.exists():
                                                                                                    carry_review=read(hkd_carry)
                                                                                                    assert (carry_review['orders'],carry_review['new_paper'])==(0,False)
                                                                                                    assert all(digest(hkd_carry.parent/name)==expected for name,expected in carry_review['pins'].items())
                                                                                                    extra_sources['hk_03110_03152_carry_result']=hkd_carry
                                                                                                    current_work['owners'].insert(0,dict(name='港股 · 半仓高股息与港元货基',status='snapshot',task=carry_review['site_summary']))
                                                                                                hkd_reference=cover.parent.parent/'hk-hkd-carry-cash-comparison-20261126-v843/RESEARCH-GATE-v1.json'
                                                                                                if hkd_reference.exists():
                                                                                                    hkd_reference_review=read(hkd_reference)
                                                                                                    assert (hkd_reference_review['orders'],hkd_reference_review['new_paper'])==(0,False)
                                                                                                    assert all(digest(hkd_reference.parent/name)==expected for name,expected in hkd_reference_review['pins'].items())
                                                                                                    extra_sources['hk_03152_issuer_nav_comparison']=hkd_reference
                                                                                                    current_work['owners'].insert(0,dict(name='港股 · 03152同期现金参照',status='snapshot',task=hkd_reference_review['site_summary']))
                                                                                                cash_bounds=cover.parent.parent/'hk-03152-execution-bounds-20261126-v844/RESEARCH-GATE-v1.json'
                                                                                                if cash_bounds.exists():
                                                                                                    cash_bounds_review=read(cash_bounds)
                                                                                                    assert (cash_bounds_review['orders'],cash_bounds_review['new_paper'])==(0,False)
                                                                                                    assert all(digest(cash_bounds.parent/name)==expected for name,expected in cash_bounds_review['pins'].items())
                                                                                                    extra_sources['hk_03152_execution_bounds']=cash_bounds
                                                                                                    current_work['owners'].insert(0,dict(name='港股 · 03152成交价格边界',status='snapshot',task=cash_bounds_review['site_summary']))
    oil_rig_gate=MINING/'us-oil-rig-xle-20261126-v845/RESEARCH-GATE-v1.json'
    if oil_rig_gate.exists():
        oil_rig_review=read(oil_rig_gate)
        assert (oil_rig_review['orders'],oil_rig_review['new_paper'])==(0,False)
        assert all(digest(ROOT/name)==expected for name,expected in oil_rig_review['pins'].items())
        extra_sources['us_oil_rig_source_pilot']=oil_rig_gate
        current_work['owners'].insert(0,dict(name='美股 · 钻机来源与短债纸面',status='snapshot',task=oil_rig_review['site_summary']))
    oil_rig_development=MINING/'us-oil-rig-xle-development-20261126-v846/RESEARCH-GATE-v1.json'
    if oil_rig_development.exists():
        review=read(oil_rig_development)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(oil_rig_development.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_oil_rig_development']=oil_rig_development
        current_work['owners'].insert(0,dict(name='美股 · 钻机择时开发结果',status='snapshot',task=review['site_summary']))
    pce_source=MINING/'us-pce-composition-20261126-v847/RESEARCH-GATE-v1.json'
    if pce_source.exists():
        review=read(pce_source)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(pce_source.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_pce_composition_source']=pce_source
        current_work['owners'].insert(0,dict(name='美股 · 实际消费结构',status='snapshot',task=review['site_summary']))
    pce_development=MINING/'us-pce-composition-development-20261126-v848/RESEARCH-GATE-v1.json'
    if pce_development.exists():
        review=read(pce_development)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(pce_development.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_pce_composition_development']=pce_development
        current_work['owners'].insert(0,dict(name='美股 · 消费结构开发结果',status='snapshot',task=review['site_summary']))
    rfs_source=MINING/'us-epa-rfs-20261126-v849/RESEARCH-GATE-v1.json'
    if rfs_source.exists():
        review=read(rfs_source)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(rfs_source.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_epa_rfs_source']=rfs_source
        current_work['owners'].insert(0,dict(name='美股 · 炼油合规事件',status='snapshot',task=review['site_summary']))
    nfib_source=MINING/'us-nfib-capex-iwm-20261126-v850/RESEARCH-GATE-v1.json'
    if nfib_source.exists():
        review=read(nfib_source)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(nfib_source.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_nfib_capex_iwm_source']=nfib_source
        current_work['owners'].insert(0,dict(name='美股 · 小企业资本开支',status='snapshot',task=review['site_summary']))
    nfib_dates=MINING/'us-nfib-capex-dates-20261126-v851/RESEARCH-GATE-v1.json'
    if nfib_dates.exists():
        review=read(nfib_dates)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(nfib_dates.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_nfib_capex_iwm_dates']=nfib_dates
        current_work['owners'].insert(0,dict(name='美股 · 小企业开支历史覆盖',status='snapshot',task=review['site_summary']))
    nfib_development=MINING/'us-nfib-capex-development-20261126-v852/RESEARCH-GATE-v1.json'
    if nfib_development.exists():
        review=read(nfib_development)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(nfib_development.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_nfib_capex_iwm_development']=nfib_development
        current_work['owners'].insert(0,dict(name='美股 · 小企业开支开发结果',status='snapshot',task=review['site_summary']))
    mub_source=MINING/'us-mub-nav-20261126-v853/RESEARCH-GATE-v1.json'
    if mub_source.exists():
        review=read(mub_source)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(mub_source.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_mub_nav_development']=mub_source
        current_work['owners'].insert(0,dict(name='美股 · 市政债净值折价',status='snapshot',task=review['site_summary']))
    kw_development=MINING/'us-kw-term-premium-ief-20261126-v854/RESEARCH-GATE-v1.json'
    if kw_development.exists():
        review=read(kw_development)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(kw_development.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_kw_term_premium_ief']=kw_development
        current_work['owners'].insert(0,dict(name='美股 · 期限溢价与中期美债',status='snapshot',task=review['site_summary']))
    spf_development=MINING/'us-spf-recess-revision-iwm-20261126-v855/RESEARCH-GATE-v1.json'
    if spf_development.exists():
        review=read(spf_development)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(spf_development.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_spf_recess_revision_iwm']=spf_development
        current_work['owners'].insert(0,dict(name='美股 · 收缩概率修正',status='snapshot',task=review['site_summary']))
    wsts_development=MINING/'us-wsts-forecast-soxx-20261126-v856/RESEARCH-GATE-v1.json'
    if wsts_development.exists():
        review=read(wsts_development)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(wsts_development.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_wsts_forecast_soxx']=wsts_development
        current_work['owners'].insert(0,dict(name='美股 · 半导体行业预测修正',status='snapshot',task=review['site_summary']))
    sgov_cash_continuity=MINING/'us-sgov-cash-continuity-20261126-v857/RESEARCH-GATE-v1.json'
    if sgov_cash_continuity.exists():
        review=read(sgov_cash_continuity)
        assert (review['orders'],review['timely_observations'])==(0,0)
        assert all(digest(sgov_cash_continuity.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_sgov_cash_continuity']=sgov_cash_continuity
        current_work['owners'].insert(0,dict(name='美股 · SGOV现金连续性补核',status='snapshot',task=review['site_summary']))
    hk_dual_execution=MINING/'hk-03110-03152-dual-execution-20261126-v858/RESEARCH-GATE-v1.json'
    if hk_dual_execution.exists():
        review=read(hk_dual_execution)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(hk_dual_execution.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03110_03152_dual_execution']=hk_dual_execution
        current_work['owners'].insert(0,dict(name='港股 · 高股息与货基成交边界',status='snapshot',task=review['site_summary']))
    hk_buyback_close_fix=MINING/'hk-buyback-breadth-forward-20261125-v828/CLOSE-READER-GATE-v1.json'
    if hk_buyback_close_fix.exists():
        review=read(hk_buyback_close_fix)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(hk_buyback_close_fix.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_buyback_close_fix']=hk_buyback_close_fix
        current_work['owners'].insert(0,dict(name='港股 · 回购纸面收盘取证修正',status='snapshot',task=review['site_summary']))
    hk_03086_score_plan=MINING/'hk-03086-forward-score-20261126-v859/RESEARCH-GATE-v1.json'
    if hk_03086_score_plan.exists():
        review=read(hk_03086_score_plan)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(hk_03086_score_plan.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03086_score_plan']=hk_03086_score_plan
        current_work['owners'].insert(0,dict(name='港股 · 03086前向计分预登记',status='snapshot',task=review['site_summary']))
    hk_03086_static_reference=MINING/'hk-03086-static-reference-20261126-v860/RESEARCH-GATE-v1.json'
    if hk_03086_static_reference.exists():
        review=read(hk_03086_static_reference)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(hk_03086_static_reference.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03086_static_reference']=hk_03086_static_reference
        current_work['owners'].insert(0,dict(name='港股 · 03086简单持有对照',status='snapshot',task=review['site_summary']))
    hk_03086_static_observe=MINING/'hk-03086-static-observe-20261126-v861/RESEARCH-GATE-v1.json'
    if hk_03086_static_observe.exists():
        review=read(hk_03086_static_observe)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(hk_03086_static_observe.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03086_static_observe']=hk_03086_static_observe
        current_work['owners'].insert(0,dict(name='港股 · 03086静持开盘取证',status='snapshot',task=review['site_summary']))
    vcsh_issuer_diagnosis=MINING/'us-vcsh-vgsh-watermark-20261126-v862/RESEARCH-GATE-v1.json'
    if vcsh_issuer_diagnosis.exists():
        review=read(vcsh_issuer_diagnosis)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(vcsh_issuer_diagnosis.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['vcsh_issuer_diagnosis']=vcsh_issuer_diagnosis
        current_work['owners'].insert(0,dict(name='美股 · 短债发行人日期核验',status='snapshot',task=review['site_summary']))
    aehr_overlap=MINING/'us-aehr-catalyst-overlap-20261126-v863/RESEARCH-GATE-v1.json'
    if aehr_overlap.exists():
        review=read(aehr_overlap)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(aehr_overlap.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_aehr_catalyst_overlap']=aehr_overlap
        current_work['owners'].insert(0,dict(name='美股 · AEHR重组与同期订单',status='snapshot',task=review['site_summary']))
    cor3m=MINING/'us-cor3m-rsp-20261126-v864/RESEARCH-GATE-v1.json'
    if cor3m.exists():
        review=read(cor3m)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(cor3m.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_cor3m_rsp']=cor3m
        current_work['owners'].insert(0,dict(name='美股 · 隐含相关性轮动',status='snapshot',task=review['site_summary']))
    trf=MINING/'us-cboe-trf-ivv-20261126-v865/RESEARCH-GATE-v1.json'
    if trf.exists():
        review=read(trf)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(trf.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_cboe_trf_ivv']=trf
        current_work['owners'].insert(0,dict(name='美股 · 场外成交占比',status='snapshot',task=review['site_summary']))
    buyback_schedule=MINING/'hk-buyback-calendar-20261126-v866/RESEARCH-GATE-v1.json'
    if buyback_schedule.exists():
        review=read(buyback_schedule)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(buyback_schedule.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_buyback_schedule']=buyback_schedule
        current_work['owners'].insert(0,dict(name='港股 · 回购策略复核日历',status='snapshot',task=review['site_summary']))
    buyback_retry=MINING/'hk-buyback-retry-20261127-v867/RESEARCH-GATE-v1.json'
    if buyback_retry.exists():
        review=read(buyback_retry)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(buyback_retry.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_buyback_retry_nov30']=buyback_retry
        current_work['owners'].insert(0,dict(name='前向 · 港股错过与美股续账',status='snapshot',task=review['site_summary']))
    hk_03086_nov26=MINING/'hk-03086-close-nov26-20261127-v868/RESEARCH-GATE-v1.json'
    if hk_03086_nov26.exists():
        review=read(hk_03086_nov26)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(hk_03086_nov26.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03086_nov26']=hk_03086_nov26
        current_work['owners'].insert(0,dict(name='港股 · 03086第六场收盘补核',status='snapshot',task=review['site_summary']))
    vix9d_screen=MINING/'us-vix9d-ivv-20261127-v869/RESEARCH-GATE-v1.json'
    if vix9d_screen.exists():
        review=read(vix9d_screen)
        assert (review['status'],review['orders'],review['new_paper'])==('SCREENED_OUT',0,False)
        assert all(digest(vix9d_screen.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_vix9d_screen']=vix9d_screen
        current_work['owners'].insert(0,dict(name='美股 · IVV 短期恐慌反弹',status='snapshot',task=review['site_summary']))
    ivv_month_turn=MINING/'us-ivv-month-turn-20261127-v870/RESEARCH-GATE-v1.json'
    if ivv_month_turn.exists():
        review=read(ivv_month_turn)
        assert (review['status'],review['orders'],review['new_paper'])==('LATER_SCREENED_OUT',0,False)
        assert all(digest(ivv_month_turn.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_ivv_month_turn']=ivv_month_turn
        current_work['owners'].insert(0,dict(name='美股 · IVV 月末月初',status='snapshot',task=review['site_summary']))
    dual_etf_preflight=MINING/'hk-03110-03152-paper-preflight-20261127-v871/RESEARCH-GATE-v1.json'
    if dual_etf_preflight.exists():
        review=read(dual_etf_preflight)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(dual_etf_preflight.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_dual_etf_preflight']=dual_etf_preflight
        current_work['owners'].insert(0,dict(name='港股 · 03110／03152 开盘预检',status='snapshot',task=review['site_summary']))
    dual_etf_register=MINING/'hk-03110-03152-paper-register-20261127-v872/RESEARCH-GATE-v1.json'
    if dual_etf_register.exists():
        review=read(dual_etf_register)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(dual_etf_register.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_dual_etf_register']=dual_etf_register
        current_work['owners'].insert(0,dict(name='港股 · 双ETF盘前登记',status='snapshot',task=review['site_summary']))
    dual_etf_open=MINING/'hk-03110-03152-paper-open-20261127-v873/RESEARCH-GATE-v1.json'
    if dual_etf_open.exists():
        review=read(dual_etf_open)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(dual_etf_open.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_dual_etf_open']=dual_etf_open
        current_work['owners'].insert(0,dict(name='港股 · 双ETF竞价观察',status='snapshot',task=review['site_summary']))
    dual_etf_score=MINING/'hk-03110-03152-forward-score-20261127-v874/RESEARCH-GATE-v1.json'
    if dual_etf_score.exists():
        review=read(dual_etf_score)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(dual_etf_score.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_dual_etf_score']=dual_etf_score
        current_work['owners'].insert(0,dict(name='港股 · 双ETF年度计分',status='snapshot',task=review['site_summary']))
    ivv_realized_risk=MINING/'us-ivv-realized-risk-20261127-v875/RESEARCH-GATE-v1.json'
    if ivv_realized_risk.exists():
        review=read(ivv_realized_risk)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(ivv_realized_risk.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_ivv_realized_risk']=ivv_realized_risk
        current_work['owners'].insert(0,dict(name='美股 · IVV 波动率调仓',status='snapshot',task=review['site_summary']))
    hk_tbill_repeat=MINING/'hk-03440-transfer-20261127-v876/RESEARCH-GATE-v1.json'
    if hk_tbill_repeat.exists():
        review=read(hk_tbill_repeat)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(hk_tbill_repeat.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_tbill_repeat']=hk_tbill_repeat
        current_work['owners'].insert(0,dict(name='港股 · 03440 次年核算',status='snapshot',task=review['site_summary']))
    sgov_carrier=MINING/'us-sgov-carrier-transfer-20261127-v877/RESEARCH-GATE-v1.json'
    if sgov_carrier.exists():
        review=read(sgov_carrier)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(sgov_carrier.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_sgov_carrier']=sgov_carrier
        current_work['owners'].insert(0,dict(name='港美 · 03440／SGOV 同期估值',status='snapshot',task=review['site_summary']))
    hk_carrier_fx=MINING/'hk-us-carrier-fx-20261127-v878/RESEARCH-GATE-v1.json'
    if hk_carrier_fx.exists():
        review=read(hk_carrier_fx)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(hk_carrier_fx.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_carrier_fx']=hk_carrier_fx
        current_work['owners'].insert(0,dict(name='港美 · 短债换汇临界点',status='snapshot',task=review['site_summary']))
    hk_carrier_forward=MINING/'hk-03440-paper-forward-20261127-v879/RESEARCH-GATE-v1.json'
    if hk_carrier_forward.exists():
        review=read(hk_carrier_forward)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(hk_carrier_forward.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_carrier_forward']=hk_carrier_forward
        current_work['owners'].insert(0,dict(name='港股 · 03440 前向准备',status='snapshot',task=review['site_summary']))
    hk_carrier_open=MINING/'hk-03440-paper-open-20261127-v880/RESEARCH-GATE-v1.json'
    if hk_carrier_open.exists():
        review=read(hk_carrier_open)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(hk_carrier_open.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_carrier_open']=hk_carrier_open
        current_work['owners'].insert(0,dict(name='港股 · 03440 竞价取证',status='snapshot',task=review['site_summary']))
    hk_auction_audit=MINING/'hkex-auction-public-audit-20261127-v881/RESEARCH-GATE-v1.json'
    if hk_auction_audit.exists():
        review=read(hk_auction_audit)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(hk_auction_audit.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_auction_audit']=hk_auction_audit
        current_work['owners'].insert(0,dict(name='港股 · 交易所竞价量审查',status='snapshot',task=review['site_summary']))
    hk_official_shadow=MINING/'hk-03440-official-shadow-20261127-v882/RESEARCH-GATE-v1.json'
    if hk_official_shadow.exists():
        review=read(hk_official_shadow)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(hk_official_shadow.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_official_shadow']=hk_official_shadow
        current_work['owners'].insert(0,dict(name='港股 · 03440 盘后独立复核',status='snapshot',task=review['site_summary']))
    hk_carrier_nav=MINING/'hk-03440-daily-valuation-20261127-v883/RESEARCH-GATE-v1.json'
    if hk_carrier_nav.exists():
        review=read(hk_carrier_nav)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(hk_carrier_nav.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_carrier_nav']=hk_carrier_nav
        current_work['owners'].insert(0,dict(name='港股 · 双货基逐日估值',status='snapshot',task=review['site_summary']))
    hk_carrier_daily_source=MINING/'hk-03440-daily-source-20261127-v884/RESEARCH-GATE-v1.json'
    if hk_carrier_daily_source.exists():
        review=read(hk_carrier_daily_source)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(hk_carrier_daily_source.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_carrier_daily_source']=hk_carrier_daily_source
        current_work['owners'].insert(0,dict(name='港股 · 短债估值来源',status='snapshot',task=review['site_summary']))
    rsp_reversal=MINING/'us-rsp-ivv-relative-reversal-20261127-v885/RESEARCH-GATE-v1.json'
    if rsp_reversal.exists():
        review=read(rsp_reversal)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(rsp_reversal.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_rsp_reversal']=rsp_reversal
        current_work['owners'].insert(0,dict(name='美股 · 等权／市值权重反转',status='snapshot',task=review['site_summary']))
    hk_carrier_capacity=MINING/'hk-03440-auction-capacity-20261127-v886/RESEARCH-GATE-v1.json'
    if hk_carrier_capacity.exists():
        review=read(hk_carrier_capacity)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(hk_carrier_capacity.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_carrier_capacity']=hk_carrier_capacity
        current_work['owners'].insert(0,dict(name='港股 · 03440 开盘覆盖',status='snapshot',task=review['site_summary']))
    hk_carrier_paired=MINING/'hk-03440-paired-auction-capacity-20261127-v887/RESEARCH-GATE-v1.json'
    if hk_carrier_paired.exists():
        review=read(hk_carrier_paired)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(hk_carrier_paired.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_carrier_paired']=hk_carrier_paired
        current_work['owners'].insert(0,dict(name='港股 · 双ETF配对开盘',status='snapshot',task=review['site_summary']))
    hk_carrier_fx_observed=MINING/'hk-us-carrier-observed-fx-20261127-v888/RESEARCH-GATE-v1.json'
    if hk_carrier_fx_observed.exists():
        review=read(hk_carrier_fx_observed)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(hk_carrier_fx_observed.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_carrier_fx_observed']=hk_carrier_fx_observed
        current_work['owners'].insert(0,dict(name='港美 · 短债外汇参考复算',status='snapshot',task=review['site_summary']))
    hk_public_fee=MINING/'hk-us-public-fees-20261127-v889/RESEARCH-GATE-v1.json'
    if hk_public_fee.exists():
        review=read(hk_public_fee)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(hk_public_fee.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_public_fee']=hk_public_fee
        current_work['owners'].insert(0,dict(name='港美 · 公开收费核验',status='snapshot',task=review['site_summary']))
    us_downside_beta=MINING/'us-downside-beta-20261127-v890/RESEARCH-GATE-v1.json'
    if us_downside_beta.exists():
        review=read(us_downside_beta)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(us_downside_beta.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_downside_beta']=us_downside_beta
        current_work['owners'].insert(0,dict(name='美股 · 下行贝塔补偿',status='snapshot',task=review['site_summary']))
    hk_exposure_benchmark=MINING/'hk-03086-exposure-benchmark-20261127-v891/RESEARCH-GATE-v1.json'
    if hk_exposure_benchmark.exists():
        review=read(hk_exposure_benchmark)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(hk_exposure_benchmark.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_exposure_benchmark']=hk_exposure_benchmark
        current_work['owners'].insert(0,dict(name='港股 · 03086 整手持有参照',status='snapshot',task=review['site_summary']))
    hk_dual_capacity=MINING/'hk-03110-03152-auction-capacity-20261127-v892/RESEARCH-GATE-v1.json'
    if hk_dual_capacity.exists():
        review=read(hk_dual_capacity)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(hk_dual_capacity.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_dual_capacity']=hk_dual_capacity
        current_work['owners'].insert(0,dict(name='港股 · 03110／03152 双腿开盘覆盖',status='snapshot',task=review['site_summary']))
    us_regional_mix=MINING/'us-vti-vea-static-mix-20261127-v893/RESEARCH-GATE-v1.json'
    if us_regional_mix.exists():
        review=read(us_regional_mix)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(us_regional_mix.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_regional_mix']=us_regional_mix
        current_work['owners'].insert(0,dict(name='美股 · VTI／VEA 地域分散',status='snapshot',task=review['site_summary']))
    hk_buyback_static_2026=MINING/'hk-buyback-2026-static-mix-20261127-v894/RESEARCH-GATE-v1.json'
    if hk_buyback_static_2026.exists():
        review=read(hk_buyback_static_2026)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(hk_buyback_static_2026.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_buyback_static_2026']=hk_buyback_static_2026
        current_work['owners'].insert(0,dict(name='港股 · 回购广度静态参照',status='snapshot',task=review['site_summary']))
    hk_buyback_early=MINING/'hk-buyback-2022-cash-mechanism-20261127-v895/RESEARCH-GATE-v1.json'
    if hk_buyback_early.exists():
        review=read(hk_buyback_early)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(hk_buyback_early.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_buyback_early']=hk_buyback_early
        current_work['owners'].insert(0,dict(name='港股 · 回购广度早期检验',status='snapshot',task=review['site_summary']))
    us_gross_pit=MINING/'us-gross-profitability-pit-20261127-v896/RESEARCH-GATE-v1.json'
    if us_gross_pit.exists():
        review=read(us_gross_pit)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(us_gross_pit.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_gross_pit']=us_gross_pit
        current_work['owners'].insert(0,dict(name='美股 · 毛利润因子数据资格',status='snapshot',task=review['site_summary']))
    us_dgro_exdiv=MINING/'us-dgro-exdiv-reversal-20261127-v897/RESEARCH-GATE-v1.json'
    if us_dgro_exdiv.exists():
        review=read(us_dgro_exdiv)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(us_dgro_exdiv.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_dgro_exdiv']=us_dgro_exdiv
        current_work['owners'].insert(0,dict(name='美股 · DGRO 除息后强弱',status='snapshot',task=review['site_summary']))
    hk_dual_open_2026=MINING/'hk-dual-2026-open-evidence-20261127-v898/RESEARCH-GATE-v1.json'
    if hk_dual_open_2026.exists():
        review=read(hk_dual_open_2026)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(hk_dual_open_2026.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_dual_open_2026']=hk_dual_open_2026
        current_work['owners'].insert(0,dict(name='港股 · 组合年初竞价取证',status='snapshot',task=review['site_summary']))
    hk_dual_lot=MINING/'hk-03110-board-lot-auction-20261127-v899/RESEARCH-GATE-v1.json'
    if hk_dual_lot.exists():
        review=read(hk_dual_lot)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(hk_dual_lot.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_dual_lot']=hk_dual_lot
        current_work['owners'].insert(0,dict(name='港股 · 03110 整手与竞价覆盖',status='snapshot',task=review['site_summary']))
    hk_treasury_counters=MINING/'hk-03440-09440-counters-20261127-v900/RESEARCH-GATE-v1.json'
    if hk_treasury_counters.exists():
        review=read(hk_treasury_counters)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(hk_treasury_counters.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_treasury_counters']=hk_treasury_counters
        current_work['owners'].insert(0,dict(name='港股 · 同基金双柜台比较',status='snapshot',task=review['site_summary']))
    hk_counter_holding=MINING/'hk-03440-09440-holding-20261127-v901/RESEARCH-GATE-v1.json'
    if hk_counter_holding.exists():
        review=read(hk_counter_holding)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(hk_counter_holding.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_counter_holding']=hk_counter_holding
        current_work['owners'].insert(0,dict(name='港股 · 双柜台持有期检验',status='snapshot',task=review['site_summary']))
    hk_one_lot=MINING/'hk-03440-one-lot-sensitivity-20261127-v902/RESEARCH-GATE-v1.json'
    if hk_one_lot.exists():
        review=read(hk_one_lot)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(hk_one_lot.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_one_lot']=hk_one_lot
        current_work['owners'].insert(0,dict(name='港股 · 03440 整手与分派费',status='snapshot',task=review['site_summary']))
    us_cfo_pit=MINING/'us-cfo-assets-pit-20261127-v903/RESEARCH-GATE-v1.json'
    if us_cfo_pit.exists():
        review=read(us_cfo_pit)
        assert (review['orders'],review['new_paper'],review['returns_touched'])==(0,False,False)
        assert all(digest(us_cfo_pit.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_cfo_pit']=us_cfo_pit
        current_work['owners'].insert(0,dict(name='美股 · 经营现金流数据资格',status='snapshot',task=review['site_summary']))
    us_cfo_alias=MINING/'us-cfo-assets-alias-20261127-v904/RESEARCH-GATE-v1.json'
    if us_cfo_alias.exists():
        review=read(us_cfo_alias)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(us_cfo_alias.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_cfo_alias']=us_cfo_alias
        current_work['owners'].insert(0,dict(name='美股 · 经营现金流因子检验',status='snapshot',task=review['site_summary']))
    us_asset_growth=MINING/'us-asset-growth-pit-20261127-v905/RESEARCH-GATE-v1.json'
    if us_asset_growth.exists():
        review=read(us_asset_growth)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(us_asset_growth.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_asset_growth']=us_asset_growth
        current_work['owners'].insert(0,dict(name='美股 · 低资产增长因子',status='snapshot',task=review['site_summary']))
    us_low_accrual=MINING/'us-low-accrual-filing-20261127-v907/RESEARCH-GATE-v1.json'
    if us_low_accrual.exists():
        review=read(us_low_accrual)
        assert (review['orders'],review['new_paper'])==(0,False)
        assert all(digest(us_low_accrual.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_low_accrual']=us_low_accrual
        current_work['owners'].insert(0,dict(name='美股 · 低应计盈利因子',status='snapshot',task=review['site_summary']))
    us_accrual_roster=MINING/'us-accrual-voo-universe-20261127-v908/RESEARCH-GATE-v1.json'
    if us_accrual_roster.exists():
        review=read(us_accrual_roster)
        assert (review['orders'],review['new_paper'],review['returns_read'])==(0,False,False)
        assert all(digest(us_accrual_roster.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_accrual_roster']=us_accrual_roster
        current_work['owners'].insert(0,dict(name='美股 · 低应计独立样本名单',status='snapshot',task=review['site_summary']))
    us_accrual_symbols=MINING/'us-accrual-sec-symbols-20261127-v909/RESEARCH-GATE-v1.json'
    if us_accrual_symbols.exists():
        review=read(us_accrual_symbols)
        assert (review['orders'],review['new_paper'],review['returns_read'])==(0,False,False)
        assert all(digest(us_accrual_symbols.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_accrual_symbols']=us_accrual_symbols
        current_work['owners'].insert(0,dict(name='美股 · 低应计历史证券代码',status='snapshot',task=review['site_summary']))
    us_accrual_financials=MINING/'us-accrual-sec-financials-20261127-v910/RESEARCH-GATE-v1.json'
    if us_accrual_financials.exists():
        review=read(us_accrual_financials)
        assert (review['orders'],review['new_paper'],review['returns_read'])==(0,False,False)
        assert all(digest(us_accrual_financials.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_accrual_financials']=us_accrual_financials
        current_work['owners'].insert(0,dict(name='美股 · 低应计复验财报覆盖',status='snapshot',task=review['site_summary']))
    us_accrual_quotes=MINING/'us-accrual-quote-source-20261127-v911/RESEARCH-GATE-v1.json'
    if us_accrual_quotes.exists():
        review=read(us_accrual_quotes)
        assert (review['orders'],review['new_paper'],review['strategy_returns_computed'])==(0,False,False)
        assert all(digest(us_accrual_quotes.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_accrual_quotes']=us_accrual_quotes
        current_work['owners'].insert(0,dict(name='美股 · 低应计行情口径试查',status='snapshot',task=review['site_summary']))
    us_accrual_quote_coverage=MINING/'us-accrual-quote-coverage-20261127-v912/RESEARCH-GATE-v1.json'
    if us_accrual_quote_coverage.exists():
        review=read(us_accrual_quote_coverage)
        assert (review['orders'],review['new_paper'],review['strategy_returns_computed'])==(0,False,False)
        assert all(digest(us_accrual_quote_coverage.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_accrual_quote_coverage']=us_accrual_quote_coverage
        current_work['owners'].insert(0,dict(name='美股 · 低应计全期日线覆盖',status='snapshot',task=review['site_summary']))
    nov30_plan=MINING/'hk-buyback-nov30-seal-20261127-v913/RESEARCH-GATE-v1.json'
    if nov30_plan.exists():
        review=read(nov30_plan)
        assert (review['orders'],review['simulated_fills'])==(0,0)
        assert all(digest(nov30_plan.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_buyback_nov30_plan']=nov30_plan
        current_work['owners'].insert(0,dict(name='港股 · 回购纸面登记',status='snapshot',task=review['site_summary']))
    accrual_actions=MINING/'us-accrual-actions-20261127-v914/RESEARCH-GATE-v1.json'
    if accrual_actions.exists():
        review=read(accrual_actions)
        assert (review['orders'],review['new_paper'],review['returns_computed'])==(0,False,False)
        assert all(digest(accrual_actions.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_accrual_actions']=accrual_actions
        current_work['owners'].insert(0,dict(name='美股 · 低应计公司行动',status='snapshot',task=review['site_summary']))
    accrual_crosscheck=MINING/'us-accrual-actions-20261127-v915/RESEARCH-GATE-v1.json'
    if accrual_crosscheck.exists():
        review=read(accrual_crosscheck)
        assert (review['orders'],review['new_paper'],review['returns_computed'])==(0,False,False)
        assert all(digest(accrual_crosscheck.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_accrual_crosscheck']=accrual_crosscheck
        current_work['owners'].insert(0,dict(name='美股 · 拆股及退市行情复核',status='snapshot',task=review['site_summary']))
    accrual_basis=MINING/'us-accrual-nominal-basis-20261127-v916/RESEARCH-GATE-v1.json'
    if accrual_basis.exists():
        review=read(accrual_basis)
        assert (review['orders'],review['new_paper'],review['returns_computed'])==(0,False,False)
        assert all(digest(accrual_basis.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_accrual_basis']=accrual_basis
        current_work['owners'].insert(0,dict(name='美股 · 名义收盘与退市清算',status='snapshot',task=review['site_summary']))
    accrual_complex=MINING/'us-accrual-complex-basis-20261127-v917/RESEARCH-GATE-v1.json'
    if accrual_complex.exists():
        review=read(accrual_complex)
        assert (review['orders'],review['new_paper'],review['returns_computed'])==(0,False,False)
        assert all(digest(accrual_complex.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_accrual_complex']=accrual_complex
        current_work['owners'].insert(0,dict(name='美股 · 分拆报价与旧证券',status='snapshot',task=review['site_summary']))
    accrual_diagnostic=MINING/'us-accrual-historical-diagnostic-20261127-v918/RESEARCH-GATE-v1.json'
    if accrual_diagnostic.exists():
        review=read(accrual_diagnostic)
        assert (review['orders'],review['new_paper'],review['returns_computed'],review['account_scored'])==(0,False,True,False)
        assert all(digest(accrual_diagnostic.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_accrual_diagnostic']=accrual_diagnostic
        current_work['owners'].insert(0,dict(name='美股 · 低应计历史复验',status='snapshot',task=review['site_summary']))
    net_equity=MINING/'us-net-equity-cash-pit-20261127-v919/RESEARCH-GATE-v1.json'
    if net_equity.exists():
        review=read(net_equity)
        assert (review['orders'],review['new_paper'],review['returns_computed'])==(0,False,False)
        assert all(digest(net_equity.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_net_equity_cash']=net_equity
        current_work['owners'].insert(0,dict(name='美股 · 普通股现金净融资',status='snapshot',task=review['site_summary']))
    equity_pilot=MINING/'us-net-equity-cash-audit-20261129-v920/RESEARCH-GATE-v1.json'
    if equity_pilot.exists():
        review=read(equity_pilot)
        assert (review['orders'],review['new_paper'],review['returns_computed'])==(0,False,False)
        assert all(digest(equity_pilot.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_net_equity_cash_pilot']=equity_pilot
        current_work['owners'].insert(0,dict(name='美股 · 净融资原表抽查',status='snapshot',task=review['site_summary']))
    equity_queue=MINING/'us-net-equity-cash-queue-20261129-v921/RESEARCH-GATE-v1.json'
    if equity_queue.exists():
        review=read(equity_queue)
        assert (review['orders'],review['new_paper'],review['returns_computed'])==(0,False,False)
        assert all(digest(equity_queue.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_net_equity_cash_queue']=equity_queue
        current_work['owners'].insert(0,dict(name='美股 · 净融资缺口排序',status='snapshot',task=review['site_summary']))
    equity_structured=MINING/'us-net-equity-cash-structured-20261129-v922/RESEARCH-GATE-v1.json'
    if equity_structured.exists():
        review=read(equity_structured)
        assert (review['orders'],review['new_paper'],review['returns_computed'])==(0,False,False)
        assert all(digest(equity_structured.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_net_equity_cash_structured']=equity_structured
        current_work['owners'].insert(0,dict(name='美股 · 净融资主表批筛',status='snapshot',task=review['site_summary']))
    equity_expand=MINING/'us-net-equity-cash-expand-20261129-v923/RESEARCH-GATE-v1.json'
    if equity_expand.exists():
        review=read(equity_expand)
        assert (review['orders'],review['new_paper'],review['returns_computed'])==(0,False,False)
        assert all(digest(equity_expand.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_net_equity_cash_expand']=equity_expand
        current_work['owners'].insert(0,dict(name='美股 · 净融资覆盖上限',status='snapshot',task=review['site_summary']))
    margin_pit=MINING/'us-operating-margin-pit-20261129-v924/RESEARCH-GATE-v1.json'
    if margin_pit.exists():
        review=read(margin_pit)
        assert (review['orders'],review['new_paper'],review['returns_computed'])==(0,False,True)
        assert all(digest(margin_pit.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_operating_margin_pit']=margin_pit
        current_work['owners'].insert(0,dict(name='美股 · 营业利润率同比',status='snapshot',task=review['site_summary']))
    earnings_reaction=MINING/'us-earnings-reaction-20261129-v925/RESEARCH-GATE-v1.json'
    if earnings_reaction.exists():
        review=read(earnings_reaction)
        assert (review['orders'],review['new_paper'],review['returns_computed'])==(0,False,True)
        assert all(digest(earnings_reaction.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_earnings_reaction']=earnings_reaction
        current_work['owners'].insert(0,dict(name='美股 · 业绩申报后日内强弱',status='snapshot',task=review['site_summary']))
    sector_breadth=MINING/'us-sector-breadth-20261129-v926/RESEARCH-GATE-v1.json'
    if sector_breadth.exists():
        review=read(sector_breadth)
        assert (review['orders'],review['new_paper'],review['returns_computed'])==(0,False,True)
        assert all(digest(sector_breadth.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_sector_breadth']=sector_breadth
        current_work['owners'].insert(0,dict(name='美股 · 行业相对广度',status='snapshot',task=review['site_summary']))
    sector_rotation=MINING/'us-sector-quarterly-rotation-20261129-v927/RESEARCH-GATE-v1.json'
    if sector_rotation.exists():
        review=read(sector_rotation)
        assert (review['orders'],review['new_paper'],review['returns_computed'])==(0,False,True)
        assert all(digest(sector_rotation.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_sector_rotation']=sector_rotation
        current_work['owners'].insert(0,dict(name='美股 · 行业ETF季度轮动',status='snapshot',task=review['site_summary']))
    spym_exposure=MINING/'us-spym-volatility-sizing-20261129-v928/RESEARCH-GATE-v1.json'
    if spym_exposure.exists():
        review=read(spym_exposure)
        assert (review['orders'],review['new_paper'],review['returns_computed'])==(0,False,True)
        assert all(digest(spym_exposure.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_spym_exposure']=spym_exposure
        current_work['owners'].insert(0,dict(name='美股 · SPYM 固定仓位',status='snapshot',task=review['site_summary']))
    hk_preopen=MINING/'hk-03086-close-nov27-20261129-v929/RESEARCH-GATE-v1.json'
    if hk_preopen.exists():
        review=read(hk_preopen)
        assert (review['orders'],review['new_paper'],review['returns_computed'])==(0,False,False)
        assert all(digest(hk_preopen.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_nov30_preopen_check']=hk_preopen
        current_work['owners'].insert(0,dict(name='港股 · 月末前收盘及开盘准备',status='snapshot',task=review['site_summary']))
    bond_nov27=MINING/'us-vcsh-vgsh-nov27-20261129-v930/RESEARCH-GATE-v1.json'
    if bond_nov27.exists():
        review=read(bond_nov27)
        assert (review['orders'],review['new_paper'],review['returns_computed'])==(0,False,False)
        assert all(digest(bond_nov27.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_bond_nov27_evidence_gap']=bond_nov27
        current_work['owners'].insert(0,dict(name='美股 · 债券ETF半日缺证',status='snapshot',task=review['site_summary']))
    bond_source_bridge=MINING/'us-vcsh-vgsh-source-bridge-20261129-v931/RESEARCH-GATE-v1.json'
    if bond_source_bridge.exists():
        review=read(bond_source_bridge)
        assert (review['orders'],review['new_paper'],review['returns_computed'])==(0,False,False)
        assert all(digest(bond_source_bridge.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_bond_nov27_source_bridge']=bond_source_bridge
        current_work['owners'].insert(0,dict(name='美股 · 債券ETF報價源比對',status='snapshot',task=review['site_summary']))
    sector_dispersion=MINING/'us-sector-dispersion-20261129-v932/RESEARCH-GATE-v1.json'
    if sector_dispersion.exists():
        review=read(sector_dispersion)
        assert (review['orders'],review['new_paper'],review['account_cases'])==(0,False,72)
        assert all(digest(sector_dispersion.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_sector_dispersion']=sector_dispersion
        current_work['owners'].insert(0,dict(name='美股 · 行業回報離散度',status='snapshot',task=review['site_summary']))
    sector_dispersion_matched=MINING/'us-sector-dispersion-matched-20261129-v933/RESEARCH-GATE-v1.json'
    if sector_dispersion_matched.exists():
        review=read(sector_dispersion_matched)
        assert (review['orders'],review['new_paper'],review['account_cases'])==(0,False,48)
        assert all(digest(sector_dispersion_matched.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_sector_dispersion_matched']=sector_dispersion_matched
        current_work['owners'].insert(0,dict(name='美股 · 離散度低倉位對照',status='snapshot',task=review['site_summary']))
    sector_dispersion_source=MINING/'us-sector-dispersion-source-20261129-v934/RESEARCH-GATE-v1.json'
    if sector_dispersion_source.exists():
        review=read(sector_dispersion_source)
        assert (review['orders'],review['new_paper'],review['matched_signals'],review['subset_cases'])==(0,False,71,6)
        assert all(digest(sector_dispersion_source.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_sector_dispersion_source']=sector_dispersion_source
        current_work['owners'].insert(0,dict(name='美股 · 離散度雙源覆核',status='snapshot',task=review['site_summary']))
    spy_return_concentration=MINING/'us-spy-return-concentration-20261129-v935/RESEARCH-GATE-v1.json'
    if spy_return_concentration.exists():
        review=read(spy_return_concentration)
        assert (review['orders'],review['new_paper'],review['development_months'],review['passed'])==(0,False,46,False)
        assert all(digest(spy_return_concentration.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_spy_return_concentration']=spy_return_concentration
        current_work['owners'].insert(0,dict(name='美股 · SPY上漲日集中度',status='snapshot',task=review['site_summary']))
    hk_tech_gold_relative=MINING/'hk-tech-gold-relative-20261129-v936/RESEARCH-GATE-v1.json'
    if hk_tech_gold_relative.exists():
        review=read(hk_tech_gold_relative)
        assert (review['orders'],review['new_paper'],review['account_cases'],review['quarterly_signals'])==(0,False,36,11)
        assert all(digest(hk_tech_gold_relative.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_tech_gold_relative']=hk_tech_gold_relative
        current_work['owners'].insert(0,dict(name='港股 · 恒科黃金季度輪換',status='snapshot',task=review['site_summary']))
    hk_special_cash_dividend=MINING/'hk-special-cash-dividend-20261129-v937/RESEARCH-GATE-v1.json'
    if hk_special_cash_dividend.exists():
        review=read(hk_special_cash_dividend)
        assert (review['orders'],review['new_paper'],review['forms_checked'],review['official_price_pairs'])==(0,False,125,0)
        assert all(digest(hk_special_cash_dividend.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_special_cash_dividend']=hk_special_cash_dividend
        current_work['owners'].insert(0,dict(name='港股 · 特別現金股息來源',status='snapshot',task=review['site_summary']))
    hk_special_dividend_single=MINING/'hk-special-dividend-01953-20261129-v938/RESEARCH-GATE-v1.json'
    if hk_special_dividend_single.exists():
        review=read(hk_special_dividend_single)
        assert (review['orders'],review['new_paper'],review['account_cases'])==(0,False,24)
        assert all(digest(hk_special_dividend_single.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_special_dividend_single']=hk_special_dividend_single
        current_work['owners'].insert(0,dict(name='港股 · 01953特息單事件',status='snapshot',task=review['site_summary']))
    hk_special_dividend_expansion=MINING/'hk-special-dividend-expansion-20261129-v939/RESEARCH-GATE-v1.json'
    if hk_special_dividend_expansion.exists():
        review=read(hk_special_dividend_expansion)
        assert (review['orders'],review['new_paper'],review['forms_checked'],review['entry_events'])==(0,False,548,3)
        assert all(digest(hk_special_dividend_expansion.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_special_dividend_expansion']=hk_special_dividend_expansion
        current_work['owners'].insert(0,dict(name='港股 · 特息樣本擴充',status='snapshot',task=review['site_summary']))
    hk_special_dividend_replay=MINING/'hk-special-dividend-replay-20261129-v940/RESEARCH-GATE-v1.json'
    if hk_special_dividend_replay.exists():
        review=read(hk_special_dividend_replay)
        assert (review['orders'],review['new_paper'],review['events'],review['account_cases'])==(0,False,3,24)
        assert all(digest(hk_special_dividend_replay.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_special_dividend_replay']=hk_special_dividend_replay
        current_work['owners'].insert(0,dict(name='港股 · 特息扣費回放',status='snapshot',task=review['site_summary']))
    hk_special_dividend_fx=MINING/'hk-special-dividend-01209-20261129-v941/RESEARCH-GATE-v1.json'
    if hk_special_dividend_fx.exists():
        review=read(hk_special_dividend_fx)
        assert (review['orders'],review['new_paper'],review['combined_cases'])==(0,False,24)
        assert all(digest(hk_special_dividend_fx.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_special_dividend_fx']=hk_special_dividend_fx
        current_work['owners'].insert(0,dict(name='港股 · 01209外幣特息回放',status='snapshot',task=review['site_summary']))
    sofr_effr=MINING/'us-sofr-effr-spy-20261129-v942/RESEARCH-GATE-v1.json'
    if sofr_effr.exists():
        review=read(sofr_effr)
        assert (review['orders'],review['new_paper'],review['development_months'],review['cash_months'])==(0,False,46,0)
        assert all(digest(sofr_effr.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_sofr_effr']=sofr_effr
        current_work['owners'].insert(0,dict(name='美股 · 隔夜融資利差',status='snapshot',task=review['site_summary']))
    spy_session_lead=MINING/'us-spy-session-lead-20261129-v943/RESEARCH-GATE-v1.json'
    if spy_session_lead.exists():
        review=read(spy_session_lead)
        assert (review['orders'],review['new_paper'],review['development_months'],review['source_disagreements'])==(0,False,46,0)
        assert all(digest(spy_session_lead.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_spy_session_lead']=spy_session_lead
        current_work['owners'].insert(0,dict(name='美股 · SPY盤中與隔夜',status='snapshot',task=review['site_summary']))
    buyback_influence=MINING/'hk-buyback-exposure-influence-20261129-v944/RESEARCH-GATE-v1.json'
    if buyback_influence.exists():
        review=read(buyback_influence)
        assert (review['orders'],review['new_paper'],review['blocks'],review['negative_after_removal'])==(0,False,25,7)
        assert all(digest(buyback_influence.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_buyback_exposure_influence']=buyback_influence
        current_work['owners'].insert(0,dict(name='港股 · 回購廣度',status='snapshot',task=review['site_summary']))
    sgov_half_day=MINING/'us-sgov-nov27-20261129-v945/RESEARCH-GATE-v1.json'
    if sgov_half_day.exists():
        review=read(sgov_half_day)
        assert (review['orders'],review['new_paper'],review['public_through'],review['new_timely_observations'])==(0,False,'2026-11-27',0)
        assert all(digest(sgov_half_day.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['sgov_half_day']=sgov_half_day
        current_work['owners'].insert(0,dict(name='美股 · SGOV半日補核',status='snapshot',task=review['site_summary']))
    breadth_confirmation=MINING/'us-rsp-ivv-breadth-confirmation-20261129-v946/RESEARCH-GATE-v1.json'
    if breadth_confirmation.exists():
        review=read(breadth_confirmation)
        assert (review['orders'],review['new_paper'],review['development_months'],review['validation_months'],review['passed'])==(0,False,47,36,False)
        assert all(digest(breadth_confirmation.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_ivv_breadth_confirmation']=breadth_confirmation
        current_work['owners'].insert(0,dict(name='美股 · 等權廣度確認',status='snapshot',task=review['site_summary']))
    buyback_release=MINING/'hk-buyback-release-audit-20261129-v947/RESEARCH-GATE-v1.json'
    if buyback_release.exists():
        review=read(buyback_release)
        assert (review['orders'],review['new_paper'],review['rows_verified'],review['reports_verified'])==(0,False,12,1)
        assert all(digest(buyback_release.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_buyback_release_audit']=buyback_release
        current_work['owners'].insert(0,dict(name='港股 · 回購披露時間',status='snapshot',task=review['site_summary']))
    buyback_release_batch=MINING/'hk-buyback-release-batch-20261129-v948/RESEARCH-GATE-v1.json'
    if buyback_release_batch.exists():
        review=read(buyback_release_batch)
        assert (review['orders'],review['new_paper'],review['rows_verified'],review['combined_reports'])==(0,False,48,5)
        assert all(digest(buyback_release_batch.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_buyback_release_batch']=buyback_release_batch
        current_work['owners'].insert(0,dict(name='港股 · 回購披露覆核',status='snapshot',task=review['site_summary']))
    buyback_release_window=MINING/'hk-buyback-release-window-20261129-v949/RESEARCH-GATE-v1.json'
    if buyback_release_window.exists():
        review=read(buyback_release_window)
        assert (review['orders'],review['new_paper'],review['rows_verified'],review['combined_reports'],review['confirmed_codes'])==(0,False,232,20,49)
        assert all(digest(buyback_release_window.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_buyback_release_window']=buyback_release_window
        current_work['owners'].insert(0,dict(name='港股 · 回購近期二十日',status='snapshot',task=review['site_summary']))
    buyback_release_early=MINING/'hk-buyback-release-early-20261129-v950/RESEARCH-GATE-v1.json'
    if buyback_release_early.exists():
        review=read(buyback_release_early)
        assert (review['orders'],review['new_paper'],review['strict_early'],review['strict_recent'],review['early_with_corroboration'])==(0,False,93,49,94)
        assert all(digest(buyback_release_early.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_buyback_release_early']=buyback_release_early
        current_work['owners'].insert(0,dict(name='港股 · 回購訊號時點',status='snapshot',task=review['site_summary']))
    consumer_risk=MINING/'us-consumer-risk-appetite-20261129-v951/RESEARCH-GATE-v1.json'
    if consumer_risk.exists():
        review=read(consumer_risk)
        assert (review['orders'],review['new_paper'],review['development_quarters'],review['source_disagreements'])==(0,False,15,0)
        assert all(digest(consumer_risk.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_consumer_risk_appetite']=consumer_risk
        current_work['owners'].insert(0,dict(name='美股 · 消費相對強度',status='snapshot',task=review['site_summary']))
    stock_bond_correlation=MINING/'us-vti-ief-correlation-20261129-v952/RESEARCH-GATE-v1.json'
    if stock_bond_correlation.exists():
        review=read(stock_bond_correlation)
        assert (review['orders'],review['new_paper'],review['development_quarters'],review['bond_off_quarters'])==(0,False,19,1)
        assert all(digest(stock_bond_correlation.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_stock_bond_correlation']=stock_bond_correlation
        current_work['owners'].insert(0,dict(name='美股 · 股債相關性',status='snapshot',task=review['site_summary']))
    hk_cash_continuity=MINING/'hk-03086-cash-continuity-20261129-v953/RESEARCH-GATE-v1.json'
    if hk_cash_continuity.exists():
        review=read(hk_cash_continuity)
        assert (review['orders'],review['new_paper'],review['late_diagnostic_sessions'],review['new_timely_observations'])==(0,False,7,0)
        assert all(digest(hk_cash_continuity.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03086_cash_continuity']=hk_cash_continuity
        current_work['owners'].insert(0,dict(name='港股 · 03086現金覆核',status='snapshot',task=review['site_summary']))
    hk_open_readback=MINING/'hk-buyback-open-readback-20261129-v954/RESEARCH-GATE-v1.json'
    if hk_open_readback.exists():
        review=read(hk_open_readback)
        assert (review['orders'],review['new_paper'],review['offline_rejections'],review['real_open_present'])==(0,False,5,False)
        assert all(digest(hk_open_readback.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_buyback_open_readback']=hk_open_readback
        current_work['owners'].insert(0,dict(name='港股 · 回購開盤覆算',status='snapshot',task=review['site_summary']))
    hk_open_completion=MINING/'hk-buyback-open-completion-20261129-v955/RESEARCH-GATE-v1.json'
    if hk_open_completion.exists():
        review=read(hk_open_completion)
        assert (review['orders'],review['new_paper'],review['offline_rejections'],review['official_receipt_exists'])==(0,False,5,False)
        assert all(digest(hk_open_completion.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_buyback_open_completion']=hk_open_completion
        current_work['owners'].insert(0,dict(name='港股 · 回購落檔時鐘',status='snapshot',task=review['site_summary']))
    credit_equity_lead=MINING/'us-credit-equity-lead-20261129-v956/RESEARCH-GATE-v1.json'
    if credit_equity_lead.exists():
        review=read(credit_equity_lead)
        assert (review['orders'],review['new_paper'],review['development_months'],review['disagreements'])==(0,False,36,0)
        assert all(digest(credit_equity_lead.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_credit_equity_lead']=credit_equity_lead
        current_work['owners'].insert(0,dict(name='美股 · 信用強弱',status='snapshot',task=review['site_summary']))
    money_sleeve_headroom=MINING/'hk-money-sleeve-headroom-20261129-v957/RESEARCH-GATE-v1.json'
    if money_sleeve_headroom.exists():
        review=read(money_sleeve_headroom)
        assert (review['orders'],review['new_paper'],review['case_count'],review['small_2025_extra_per_side'])==(0,False,6,'24.03')
        assert all(digest(money_sleeve_headroom.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_money_sleeve_headroom']=money_sleeve_headroom
        current_work['owners'].insert(0,dict(name='港股 · 貨基費用餘量',status='snapshot',task=review['site_summary']))
    treasury_fee_breakeven=MINING/'hk-03440-fee-breakeven-20261129-v958/RESEARCH-GATE-v1.json'
    if treasury_fee_breakeven.exists():
        review=read(treasury_fee_breakeven)
        assert (review['orders'],review['new_paper'],review['cases'],review['small_2025_cash_gap'])==(0,False,24,'-61.870')
        assert all(digest(treasury_fee_breakeven.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03440_fee_breakeven']=treasury_fee_breakeven
        current_work['owners'].insert(0,dict(name='港股 · 短債分派費',status='snapshot',task=review['site_summary']))
    iwm_january=MINING/'us-iwm-january-seasonal-20261129-v959/RESEARCH-GATE-v1.json'
    if iwm_january.exists():
        review=read(iwm_january)
        assert (review['orders'],review['new_paper'],review['valid_years'],review['relative_wins'])==(0,False,4,1)
        assert all(digest(iwm_january.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_iwm_january']=iwm_january
        current_work['owners'].insert(0,dict(name='美股 · IWM一月效應',status='snapshot',task=review['site_summary']))
    buyback_exposure_net=MINING/'hk-buyback-exposure-net-20261129-v960/RESEARCH-GATE-v1.json'
    if buyback_exposure_net.exists():
        review=read(buyback_exposure_net)
        assert (review['orders'],review['new_paper'],review['scenario_count'],review['smaller_drawdown'])==(0,False,36,12)
        assert all(digest(buyback_exposure_net.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_buyback_exposure_net']=buyback_exposure_net
        current_work['owners'].insert(0,dict(name='港股 · 回購同倉費後',status='snapshot',task=review['site_summary']))
    iwm_turn_month=MINING/'us-iwm-turn-of-month-20261129-v961/RESEARCH-GATE-v1.json'
    if iwm_turn_month.exists():
        review=read(iwm_turn_month)
        assert (review['orders'],review['new_paper'],review['development_pairs'],review['validation_pairs'],review['passed'])==(0,False,44,58,False)
        assert all(digest(iwm_turn_month.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_iwm_turn_month']=iwm_turn_month
        current_work['owners'].insert(0,dict(name='美股 · IWM月末月初',status='snapshot',task=review['site_summary']))
    buyback_friction=MINING/'hk-buyback-cost-attribution-20261129-v962/RESEARCH-GATE-v1.json'
    if buyback_friction.exists():
        review=read(buyback_friction)
        assert (review['orders'],review['new_paper'],review['historical_cases'],review['later_wins_before'],review['later_wins_after'])==(0,False,36,1,6)
        assert all(digest(buyback_friction.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_buyback_friction']=buyback_friction
        current_work['owners'].insert(0,dict(name='港股 · 回購交易損耗',status='snapshot',task=review['site_summary']))
    treasury_entry=MINING/'hk-03440-entry-headroom-20261129-v963/RESEARCH-GATE-v1.json'
    if treasury_entry.exists():
        review=read(treasury_entry)
        assert (review['orders'],review['new_paper'],review['cases'],review['old_limit_positive_2025'],review['old_limit_positive_2026'])==(0,False,24,0,8)
        assert all(digest(treasury_entry.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03440_entry_headroom']=treasury_entry
        current_work['owners'].insert(0,dict(name='港股 · 短債入場價',status='snapshot',task=review['site_summary']))
    iwm_three_week=MINING/'us-iwm-three-week-reversal-20261129-v964/RESEARCH-GATE-v1.json'
    if iwm_three_week.exists():
        review=read(iwm_three_week)
        assert (review['orders'],review['new_paper'],review['qualified'],review['triggers'],review['later_window_scored'])==(0,False,249,20,False)
        assert all(digest(iwm_three_week.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_iwm_three_week']=iwm_three_week
        current_work['owners'].insert(0,dict(name='美股 · IWM連跌反轉',status='snapshot',task=review['site_summary']))
    sgov_month_input=MINING/'us-sgov-month-end-input-20261129-v965/RESEARCH-GATE-v1.json'
    if sgov_month_input.exists():
        review=read(sgov_month_input)
        assert (review['orders'],review['new_paper'],review['covered'],review['target'],review['formal_signal'])==(0,False,19,20,None)
        assert all(digest(sgov_month_input.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_sgov_month_end_input']=sgov_month_input
        current_work['owners'].insert(0,dict(name='美股 · SGOV月評取證',status='snapshot',task=review['site_summary']))
    nasdaq_income=MINING/'hk-03086-income-stability-20261129-v966/RESEARCH-GATE-v1.json'
    if nasdaq_income.exists():
        review=read(nasdaq_income)
        assert (review['orders'],review['new_paper'],review['complete_months'],review['negative_months'],review['rolling_positive'])==(0,False,34,11,21)
        assert all(digest(nasdaq_income.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03086_income_stability']=nasdaq_income
        current_work['owners'].insert(0,dict(name='港股 · 03086月度收益',status='snapshot',task=review['site_summary']))
    spy_iwm_lead=MINING/'us-spy-iwm-weekly-lead-20261129-v967/RESEARCH-GATE-v1.json'
    if spy_iwm_lead.exists():
        review=read(spy_iwm_lead)
        assert (review['orders'],review['new_paper'],review['triggers'],review['controls'],review['validation_scored'])==(0,False,24,63,False)
        assert all(digest(spy_iwm_lead.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_spy_iwm_weekly_lead']=spy_iwm_lead
        current_work['owners'].insert(0,dict(name='美股 · 大小盤週度領先',status='snapshot',task=review['site_summary']))
    buyback_months=MINING/'hk-buyback-month-concentration-20261129-v968/RESEARCH-GATE-v1.json'
    if buyback_months.exists():
        review=read(buyback_months)
        assert (review['orders'],review['new_paper'],review['cases'],review['ex_best_wins'])==(0,False,36,[0,6,2])
        assert all(digest(buyback_months.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_buyback_month_concentration']=buyback_months
        current_work['owners'].insert(0,dict(name='港股 · 回購月度集中度',status='snapshot',task=review['site_summary']))
    high_dividend_receipts=MINING/'hk-03110-distribution-composition-20261129-v969/RESEARCH-GATE-v1.json'
    if high_dividend_receipts.exists():
        review=read(high_dividend_receipts)
        assert (review['orders'],review['new_paper'],review['cases'],review['receipt_months'])==(0,False,96,2)
        assert all(digest(high_dividend_receipts.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03110_distribution_composition']=high_dividend_receipts
        current_work['owners'].insert(0,dict(name='港股 · 高息分派成分',status='snapshot',task=review['site_summary']))
    iwm_preholiday=MINING/'us-iwm-preholiday-session-20261129-v970/RESEARCH-GATE-v1.json'
    if iwm_preholiday.exists():
        review=read(iwm_preholiday)
        assert (review['orders'],review['new_paper'],review['valid_pairs'],review['cost_cases'])==(0,False,[33,39],24)
        assert all(digest(iwm_preholiday.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_iwm_preholiday_session']=iwm_preholiday
        current_work['owners'].insert(0,dict(name='美股 · IWM節前日內',status='snapshot',task=review['site_summary']))
    buyback_breadth_audit=MINING/'hk-buyback-signal-breadth-audit-20261129-v971/RESEARCH-GATE-v1.json'
    if buyback_breadth_audit.exists():
        review=read(buyback_breadth_audit)
        assert (review['orders'],review['new_paper'],review['counts'],review['minimum_after_deletion'])==(0,False,[170,200],25)
        assert all(digest(buyback_breadth_audit.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_buyback_signal_breadth_audit']=buyback_breadth_audit
        current_work['owners'].insert(0,dict(name='港股 · 回購成分核對',status='snapshot',task=review['site_summary']))
    bond_cash_hurdle=MINING/'us-bond-paper-cash-hurdle-20261129-v972/RESEARCH-GATE-v1.json'
    if bond_cash_hurdle.exists():
        review=read(bond_cash_hurdle)
        assert (review['orders'],review['new_paper'],review['accounts'],review['observations'])==(0,False,8,4)
        assert all(digest(bond_cash_hurdle.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_bond_paper_cash_hurdle']=bond_cash_hurdle
        current_work['owners'].insert(0,dict(name='美股 · 短債紙面現金比較',status='snapshot',task=review['site_summary']))
    nasdaq_half_day=MINING/'us-nasdaq-half-day-coverage-20261129-v973/RESEARCH-GATE-v1.json'
    if nasdaq_half_day.exists():
        review=read(nasdaq_half_day)
        assert (review['orders'],review['new_paper'],review['checked_tickers'],review['current_available'])==(0,False,6,0)
        assert all(digest(nasdaq_half_day.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_nasdaq_half_day_coverage']=nasdaq_half_day
        current_work['owners'].insert(0,dict(name='美股 · 半日日線覆蓋',status='snapshot',task=review['site_summary']))
    spy_volume=MINING/'us-spy-volume-continuation-20261129-v974/RESEARCH-GATE-v1.json'
    if spy_volume.exists():
        review=read(spy_volume)
        assert (review['orders'],review['new_paper'],review['qualified'],review['triggers'],review['passed'])==(0,False,249,46,False)
        assert all(digest(spy_volume.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_spy_volume_continuation']=spy_volume
        current_work['owners'].insert(0,dict(name='美股 · 放量延續',status='snapshot',task=review['site_summary']))
    bond_underwater=MINING/'us-bond-paper-underwater-20261129-v975/RESEARCH-GATE-v1.json'
    if bond_underwater.exists():
        review=read(bond_underwater)
        assert (review['orders'],review['new_paper'],review['cases'],review['vcsh_later_days'])==(0,False,16,[228,226])
        assert all(digest(bond_underwater.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_bond_historical_underwater']=bond_underwater
        current_work['owners'].insert(0,dict(name='美股 · 短債回本時間',status='snapshot',task=review['site_summary']))
    dividend_hsi=MINING/'hk-03110-broad-hsi-comparison-20261129-v976/RESEARCH-GATE-v1.json'
    if dividend_hsi.exists():
        review=read(dividend_hsi)
        assert (review['orders'],review['new_paper'],review['cases'],review['matched'],review['wins'])==(0,False,12,8,8)
        assert all(digest(dividend_hsi.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03110_broad_hsi_comparison']=dividend_hsi
        current_work['owners'].insert(0,dict(name='港股 · 高息及恆指對照',status='snapshot',task=review['site_summary']))
    small_hsi_reference=MINING/'hk-hsi-small-lot-benchmark-20261129-v977/RESEARCH-GATE-v1.json'
    if small_hsi_reference.exists():
        review=read(small_hsi_reference)
        assert (review['orders'],review['new_paper'],review['scored'],review['checked'],review['passes_preflight'])==(0,False,False,4,['03403'])
        assert all(digest(small_hsi_reference.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_hsi_small_lot_benchmark']=small_hsi_reference
        current_work['owners'].insert(0,dict(name='港股 · 小額恒指對照',status='snapshot',task=review['site_summary']))
    small_esg_result=MINING/'hk-03403-conditional-benchmark-20261129-v978/RESEARCH-GATE-v1.json'
    if small_esg_result.exists():
        review=read(small_esg_result)
        assert (review['orders'],review['new_paper'],review['conditional_years'],review['pressure_cents'])==(0,False,[2025],[47228,147482])
        assert all(digest(small_esg_result.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03403_conditional_benchmark']=small_esg_result
        current_work['owners'].insert(0,dict(name='港股 · 03403費後對照',status='snapshot',task=review['site_summary']))
    dividend_exit=MINING/'hk-03110-03152-exit-sensitivity-20261129-v979/RESEARCH-GATE-v1.json'
    if dividend_exit.exists():
        review=read(dividend_exit)
        assert (review['orders'],review['new_paper'],review['scenarios'],review['positive_early'])==(0,False,24,18)
        assert all(digest(dividend_exit.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03110_03152_exit_sensitivity']=dividend_exit
        current_work['owners'].insert(0,dict(name='港股 · 高息組合退出敏感性',status='snapshot',task=review['site_summary']))
    dual_opening_regime=MINING/'hk-03110-03152-opening-regime-20261129-v980/RESEARCH-GATE-v1.json'
    if dual_opening_regime.exists():
        review=read(dual_opening_regime)
        assert (review['orders'],review['new_paper'],review['planned'],review['scored'],review['branches'])==(0,False,4,1,12)
        assert all(digest(dual_opening_regime.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03110_03152_opening_regime']=dual_opening_regime
        current_work['owners'].insert(0,dict(name='港股 · 高息組合競價容量',status='snapshot',task=review['site_summary']))
    short_credit_deployed_fx=MINING/'us-short-credit-deployed-fx-20261129-v981/RESEARCH-GATE-v1.json'
    if short_credit_deployed_fx.exists():
        review=read(short_credit_deployed_fx)
        assert (review['orders'],review['new_paper'],review['history'],review['paper'],review['paper_beats_cash'])==(0,False,40,8,0)
        assert all(digest(short_credit_deployed_fx.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_short_credit_deployed_fx']=short_credit_deployed_fx
        current_work['owners'].insert(0,dict(name='美股 · 短債實投換匯',status='snapshot',task=review['site_summary']))
    asset_turnover=MINING/'us-asset-turnover-pit-20261129-v982/RESEARCH-GATE-v1.json'
    if asset_turnover.exists():
        review=read(asset_turnover)
        assert (review['orders'],review['new_paper'],review['months'],review['passed'])==(0,False,72,False)
        assert all(digest(asset_turnover.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_asset_turnover_pit']=asset_turnover
        current_work['owners'].insert(0,dict(name='美股 · 資產周轉因子',status='snapshot',task=review['site_summary']))
    rolling_cash_horizon=MINING/'hk-03152-rolling-cash-horizon-20261129-v983/RESEARCH-GATE-v1.json'
    if rolling_cash_horizon.exists():
        review=read(rolling_cash_horizon)
        assert (review['orders'],review['new_paper'],review['cases'],review['short_pos'],review['long_pos'])==(0,False,36,49,703)
        assert all(digest(rolling_cash_horizon.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03152_rolling_cash_horizon']=rolling_cash_horizon
        current_work['owners'].insert(0,dict(name='港股 · 03152持有時長',status='snapshot',task=review['site_summary']))
    matched_cash_horizon=MINING/'hk-cash-carrier-matched-horizon-20261129-v984/RESEARCH-GATE-v1.json'
    if matched_cash_horizon.exists():
        review=read(matched_cash_horizon)
        assert (review['orders'],review['new_paper'],review['cases'],review['short_negative'],review['long_2026_negative'])==(0,False,36,12,3)
        assert all(digest(matched_cash_horizon.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_cash_carrier_matched_horizon']=matched_cash_horizon
        current_work['owners'].insert(0,dict(name='港股 · 短債貨基同日對照',status='snapshot',task=review['site_summary']))
    sgov_month_end_public=MINING/'us-sgov-month-end-public-capture-20261129-v985/RESEARCH-GATE-v1.json'
    if sgov_month_end_public.exists():
        review=read(sgov_month_end_public)
        assert (review['orders'],review['new_paper'],review['covered_days'],review['required_days'],review['formal_intent'])==(0,False,19,20,False)
        assert all(digest(sgov_month_end_public.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_sgov_month_end_public_capture']=sgov_month_end_public
        current_work['owners'].insert(0,dict(name='美股 · SGOV月末獨立取證',status='snapshot',task=review['site_summary']))
    ah_premium_source=MINING/'hk-ah-premium-source-20261129-v986/RESEARCH-GATE-v1.json'
    if ah_premium_source.exists():
        review=read(ah_premium_source)
        assert (review['orders'],review['new_paper'],review['months'],review['official_checks'],review['scored_returns'])==(0,False,72,7,False)
        assert all(digest(ah_premium_source.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_ah_premium_source']=ah_premium_source
        current_work['owners'].insert(0,dict(name='港股 · A/H溢價來源',status='snapshot',task=review['site_summary']))
    ah_execution=MINING/'hk-ah-premium-execution-inputs-20261129-v987/RESEARCH-GATE-v1.json'
    if ah_execution.exists():
        review=read(ah_execution)
        assert (review['orders'],review['new_paper'],review['payouts'],review['paired_days'],review['monthly_opens'],review['scored_returns'])==(0,False,12,1476,72,False)
        assert all(digest(ah_execution.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_ah_premium_execution_inputs']=ah_execution
        current_work['owners'].insert(0,dict(name='港股 · A/H執行資料',status='snapshot',task=review['site_summary']))
    ah_premium_timing=MINING/'hk-ah-premium-timing-20261129-v988/RESEARCH-GATE-v1.json'
    if ah_premium_timing.exists():
        review=read(ah_premium_timing)
        assert (review['orders'],review['new_paper'],review['official_points'],review['signals'],review['full_timing'])==(0,False,108,72,False)
        assert all(digest(ah_premium_timing.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_ah_premium_timing']=ah_premium_timing
        current_work['owners'].insert(0,dict(name='港股 · A/H官方歷史核對',status='snapshot',task=review['site_summary']))
    ah_premium_fees=MINING/'hk-ah-premium-fee-replay-20261129-v989/RESEARCH-GATE-v1.json'
    if ah_premium_fees.exists():
        review=read(ah_premium_fees)
        assert (review['orders'],review['new_paper'],review['cases'],review['passed_tiers'],review['holdout_scored'])==(0,False,36,0,False)
        assert all(digest(ah_premium_fees.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_ah_premium_fee_replay']=ah_premium_fees
        current_work['owners'].insert(0,dict(name='港股 · A/H溢價費後結果',status='snapshot',task=review['site_summary']))
    hk_short_rate_spread=MINING/'hk-short-rate-spread-20261129-v990/RESEARCH-GATE-v1.json'
    if hk_short_rate_spread.exists():
        review=read(hk_short_rate_spread)
        assert (review['orders'],review['new_paper'],review['tiers'],review['high_negative'],review['holdout_scored'])==(0,False,3,3,False)
        assert all(digest(hk_short_rate_spread.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_short_rate_spread']=hk_short_rate_spread
        current_work['owners'].insert(0,dict(name='港股 · 港美短端息差',status='snapshot',task=review['site_summary']))
    us_short_credit_horizons=MINING/'us-short-credit-horizons-20261129-v991/RESEARCH-GATE-v1.json'
    if us_short_credit_horizons.exists():
        review=read(us_short_credit_horizons)
        assert (review['orders'],review['new_paper'],review['tiers'],review['rejected_tiers'],review['short_pairs'],review['long_pairs'],review['holdout_scored'])==(0,False,3,3,196,183,False)
        assert all(digest(us_short_credit_horizons.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_short_credit_horizons']=us_short_credit_horizons
        current_work['owners'].insert(0,dict(name='美股 · 短債持有期成本',status='snapshot',task=review['site_summary']))
    hk_dual_auction_participation=MINING/'hk-dual-auction-participation-20261129-v992/RESEARCH-GATE-v1.json'
    if hk_dual_auction_participation.exists():
        review=read(hk_dual_auction_participation)
        assert (review['orders'],review['new_paper'],review['nov_windows'],review['oct_windows'])==(0,False,12,1)
        assert all(digest(hk_dual_auction_participation.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_dual_auction_participation']=hk_dual_auction_participation
        current_work['owners'].insert(0,dict(name='港股 · 雙ETF競價分得量',status='snapshot',task=review['site_summary']))
    us_defensive_rate_rotation=MINING/'us-defensive-rate-rotation-20261129-v993/RESEARCH-GATE-v1.json'
    if us_defensive_rate_rotation.exists():
        review=read(us_defensive_rate_rotation)
        assert (review['orders'],review['new_paper'],review['months'],review['passed'],review['holdout_scored'])==(0,False,47,False,False)
        assert all(digest(us_defensive_rate_rotation.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_defensive_rate_rotation']=us_defensive_rate_rotation
        current_work['owners'].insert(0,dict(name='美股 · 防禦行業利率輪換',status='snapshot',task=review['site_summary']))
    us_financial_label_repair=MINING/'us-financial-label-repair-20261129-v994/RESEARCH-GATE-v1.json'
    if us_financial_label_repair.exists():
        review=read(us_financial_label_repair)
        assert (review['orders'],review['new_paper'],review['new_labels'],review['upper20'],review['upper60'])==(0,False,0,12,12)
        assert all(digest(us_financial_label_repair.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_financial_label_repair']=us_financial_label_repair
        current_work['owners'].insert(0,dict(name='美股 · 財務因子行情補證',status='snapshot',task=review['site_summary']))
    us_cmcsa_dividend_basis=MINING/'us-cmcsa-dividend-basis-20261129-v995/RESEARCH-GATE-v1.json'
    if us_cmcsa_dividend_basis.exists():
        review=read(us_cmcsa_dividend_basis)
        assert (review['orders'],review['new_paper'],review['eligible'],review['full20'],review['full60'])==(0,False,23,3,0)
        assert all(digest(us_cmcsa_dividend_basis.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_cmcsa_dividend_basis']=us_cmcsa_dividend_basis
        current_work['owners'].insert(0,dict(name='美股 · CMCSA分派口徑',status='snapshot',task=review['site_summary']))
    us_spgi_dividend_basis=MINING/'us-spgi-dividend-basis-20261129-v996/RESEARCH-GATE-v1.json'
    if us_spgi_dividend_basis.exists():
        review=read(us_spgi_dividend_basis)
        assert (review['orders'],review['new_paper'],review['eligible'],review['full20'],review['full60'])==(0,False,34,13,4)
        assert all(digest(us_spgi_dividend_basis.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_spgi_dividend_basis']=us_spgi_dividend_basis
        current_work['owners'].insert(0,dict(name='美股 · SPGI分派口徑',status='snapshot',task=review['site_summary']))
    us_bdx_dividend_basis=MINING/'us-bdx-dividend-basis-20261129-v997/RESEARCH-GATE-v1.json'
    if us_bdx_dividend_basis.exists():
        review=read(us_bdx_dividend_basis)
        assert (review['orders'],review['new_paper'],review['eligible'],review['full20'],review['full60'])==(0,False,21,15,8)
        assert all(digest(us_bdx_dividend_basis.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_bdx_dividend_basis']=us_bdx_dividend_basis
        current_work['owners'].insert(0,dict(name='美股 · BDX分派口徑',status='snapshot',task=review['site_summary']))
    us_financial_label_reassessment=MINING/'us-financial-label-reassessment-20261129-v998/RESEARCH-GATE-v1.json'
    if us_financial_label_reassessment.exists():
        review=read(us_financial_label_reassessment)
        assert (review['orders'],review['new_paper'],review['labels'],review['rejected_factors'])==(0,False,78,2)
        assert all(digest(us_financial_label_reassessment.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_financial_label_reassessment']=us_financial_label_reassessment
        current_work['owners'].insert(0,dict(name='美股 · 財務因子補證複算',status='snapshot',task=review['site_summary']))
    us_sector_residual_momentum=MINING/'us-sector-residual-momentum-20261129-v999/RESEARCH-GATE-v1.json'
    if us_sector_residual_momentum.exists():
        review=read(us_sector_residual_momentum)
        assert (review['orders'],review['new_paper'],review['months'],review['holdout_scored'],review['total_pass'],review['price_pass'])==(0,False,46,False,True,False)
        assert all(digest(us_sector_residual_momentum.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_sector_residual_momentum']=us_sector_residual_momentum
        current_work['owners'].insert(0,dict(name='美股 · 行業殘差動量',status='snapshot',task=review['site_summary']))
    us_sector_residual_accounts=MINING/'us-sector-residual-accounts-20261129-v1000/RESEARCH-GATE-v1.json'
    if us_sector_residual_accounts.exists():
        review=read(us_sector_residual_accounts)
        assert (review['orders'],review['new_paper'],review['tiers'],review['qualified'],review['accounts'])==(0,False,3,0,60)
        assert all(digest(us_sector_residual_accounts.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_sector_residual_accounts']=us_sector_residual_accounts
        current_work['owners'].insert(0,dict(name='美股 · 行業殘差動量賬戶',status='snapshot',task=review['site_summary']))
    us_sector_residual_half_budget=MINING/'us-sector-residual-half-budget-20261129-v1001/RESEARCH-GATE-v1.json'
    if us_sector_residual_half_budget.exists():
        review=read(us_sector_residual_half_budget)
        assert (review['orders'],review['new_paper'],review['development_pass'],review['holdout_pass'],review['holdout_months'],review['holdout_scored'])==(0,False,3,0,35,True)
        assert all(digest(us_sector_residual_half_budget.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_sector_residual_half_budget']=us_sector_residual_half_budget
        current_work['owners'].insert(0,dict(name='美股 · 行業殘差動量半額留存',status='snapshot',task=review['site_summary']))
    us_spym_split_currency=MINING/'us-spym-split-currency-20261129-v1002/RESEARCH-GATE-v1.json'
    if us_spym_split_currency.exists():
        review=read(us_spym_split_currency)
        assert (review['orders'],review['new_paper'],review['tiers'],review['positive_3w_weak'],review['stress_3w_weak'])==(0,False,3,'4.88','-10.02')
        assert all(digest(us_spym_split_currency.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_spym_split_currency']=us_spym_split_currency
        current_work['owners'].insert(0,dict(name='美股 · SPYM分幣種現金基準',status='snapshot',task=review['site_summary']))
    us_spym_hkd_fund_reserve=MINING/'us-spym-hkd-fund-reserve-20261129-v1003/RESEARCH-GATE-v1.json'
    if us_spym_hkd_fund_reserve.exists():
        review=read(us_spym_hkd_fund_reserve)
        assert (review['orders'],review['new_paper'],review['tiers'],review['combined_periods'],review['all_stress_pass'],review['miss_stress_fail'])==(0,False,3,2,3,3)
        assert all(digest(us_spym_hkd_fund_reserve.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_spym_hkd_fund_reserve']=us_spym_hkd_fund_reserve
        current_work['owners'].insert(0,dict(name='港美 · SPYM及港元貨幣基金',status='snapshot',task=review['site_summary']))
    hk_03053_auction_capacity=MINING/'hk-03053-auction-capacity-20261129-v1004/RESEARCH-GATE-v1.json'
    if hk_03053_auction_capacity.exists():
        review=read(hk_03053_auction_capacity)
        assert (review['orders'],review['new_paper'],review['tiers'],review['sessions'],review['ordinary_positive'],review['covered_tiers'])==(0,False,3,13,3,0)
        assert all(digest(hk_03053_auction_capacity.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03053_auction_capacity']=hk_03053_auction_capacity
        current_work['owners'].insert(0,dict(name='港股 · 03053開盤競價容量',status='snapshot',task=review['site_summary']))
    hk_03053_continuous_capacity=MINING/'hk-03053-continuous-capacity-20261129-v1005/RESEARCH-GATE-v1.json'
    if hk_03053_continuous_capacity.exists():
        review=read(hk_03053_continuous_capacity)
        assert (review['orders'],review['new_paper'],review['sessions'],review['covered_tiers'],review['capture_day'],review['open_d'])==(0,False,13,3,'2026-11-30','TimeoutError')
        assert all(digest(hk_03053_continuous_capacity.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03053_continuous_capacity']=hk_03053_continuous_capacity
        current_work['owners'].insert(0,dict(name='港股 · 03053連續交易容量',status='snapshot',task=review['site_summary']))
    us_spym_03053_execution_margin=MINING/'us-spym-03053-execution-margin-20261129-v1006/RESEARCH-GATE-v1.json'
    if us_spym_03053_execution_margin.exists():
        review=read(us_spym_03053_execution_margin)
        assert (review['orders'],review['new_forward'],review['min_positive_shares'])==(0,False,[3,3,2])
        assert all(digest(us_spym_03053_execution_margin.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_spym_03053_execution_margin']=us_spym_03053_execution_margin
        current_work['owners'].insert(0,dict(name='港美 · SPYM及03053成交成本餘量',status='snapshot',task=review['site_summary']))
    hk_03053_capture_clock=MINING/'hk-03053-capture-clock-20261129-v1008/RESEARCH-GATE-v1.json'
    if hk_03053_capture_clock.exists():
        review=read(hk_03053_capture_clock)
        assert (review['orders'],review['new_forward'],review['offline_checks'])==(0,False,6)
        assert all(digest(hk_03053_capture_clock.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03053_capture_clock']=hk_03053_capture_clock
        current_work['owners'].insert(0,dict(name='港股 · 03053取證時鐘',status='snapshot',task=review['site_summary']))
    us_spym_03053_earning_cash=MINING/'us-spym-03053-earning-cash-20261129-v1007/RESEARCH-GATE-v1.json'
    if us_spym_03053_earning_cash.exists():
        review=read(us_spym_03053_earning_cash)
        assert (review['orders'],review['new_forward'],review['cases'],review['above_both'],review['weak_savings_positive'])==(0,False,6,6,2)
        assert all(digest(us_spym_03053_earning_cash.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_spym_03053_earning_cash']=us_spym_03053_earning_cash
        current_work['owners'].insert(0,dict(name='港美 · 03053有息港幣對照',status='snapshot',task=review['site_summary']))
    us_sector_quarterly_reversal=MINING/'us-sector-quarterly-reversal-20261129-v1009/RESEARCH-GATE-v1.json'
    if us_sector_quarterly_reversal.exists():
        review=read(us_sector_quarterly_reversal)
        assert (review['orders'],review['new_paper'],review['quarters'],review['gross_pass'],review['holdout_scored'])==(0,False,15,True,False)
        assert all(digest(us_sector_quarterly_reversal.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_sector_quarterly_reversal']=us_sector_quarterly_reversal
        current_work['owners'].insert(0,dict(name='美股 · 行業季度反轉',status='snapshot',task=review['site_summary']))
    us_sector_quarterly_reversal_accounts=MINING/'us-sector-quarterly-reversal-accounts-20261129-v1010/RESEARCH-GATE-v1.json'
    if us_sector_quarterly_reversal_accounts.exists():
        review=read(us_sector_quarterly_reversal_accounts)
        assert (review['orders'],review['new_paper'],review['accounts'],review['passing_tiers'],review['holdout_scored'])==(0,False,60,0,False)
        assert all(digest(us_sector_quarterly_reversal_accounts.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_sector_quarterly_reversal_accounts']=us_sector_quarterly_reversal_accounts
        current_work['owners'].insert(0,dict(name='美股 · 行業季度反轉扣費',status='snapshot',task=review['site_summary']))
    us_front_end_small_caps=MINING/'us-front-end-small-caps-20261129-v1011/RESEARCH-GATE-v1.json'
    if us_front_end_small_caps.exists():
        review=read(us_front_end_small_caps)
        assert (review['orders'],review['new_paper'],review['quarters'],review['gross_pass'],review['holdout_scored'])==(0,False,19,True,False)
        assert all(digest(us_front_end_small_caps.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_front_end_small_caps']=us_front_end_small_caps
        current_work['owners'].insert(0,dict(name='美股 · 兩年利率與小盤輪動',status='snapshot',task=review['site_summary']))
    us_front_end_small_caps_accounts=MINING/'us-front-end-small-caps-accounts-20261129-v1012/RESEARCH-GATE-v1.json'
    if us_front_end_small_caps_accounts.exists():
        review=read(us_front_end_small_caps_accounts)
        assert (review['orders'],review['new_paper'],review['accounts'],review['passing_tiers'],review['holdout_scored'])==(0,False,60,0,False)
        assert all(digest(us_front_end_small_caps_accounts.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_front_end_small_caps_accounts']=us_front_end_small_caps_accounts
        current_work['owners'].insert(0,dict(name='美股 · 兩年利率輪動扣費',status='snapshot',task=review['site_summary']))
    hk_rights_cost_ceiling=MINING/'hk-rights-cost-ceiling-20261129-v1013/RESEARCH-GATE-v1.json'
    if hk_rights_cost_ceiling.exists():
        review=read(hk_rights_cost_ceiling)
        assert (review['orders'],review['new_paper'],review['cases'],review['scored_cases'])==(0,False,2,0)
        assert all(digest(hk_rights_cost_ceiling.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_rights_cost_ceiling']=hk_rights_cost_ceiling
        current_work['owners'].insert(0,dict(name='港股 · 零繳供股權價格上限',status='snapshot',task=review['site_summary']))
    hk_us_split_equity=MINING/'hk-us-split-equity-20261129-v1014/RESEARCH-GATE-v1.json'
    if hk_us_split_equity.exists():
        review=read(hk_us_split_equity)
        assert (review['orders'],review['new_paper'],review['cases'],review['passing_tiers'],review['history_years'])==(0,False,12,3,2)
        assert all(digest(hk_us_split_equity.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_us_split_equity']=hk_us_split_equity
        current_work['owners'].insert(0,dict(name='港美 · 半額股票分散',status='snapshot',task=review['site_summary']))
    hk_us_split_equity_stress_years=MINING/'hk-us-split-equity-stress-years-20261129-v1015/RESEARCH-GATE-v1.json'
    if hk_us_split_equity_stress_years.exists():
        review=read(hk_us_split_equity_stress_years)
        assert (review['orders'],review['new_paper'],review['cases'],review['passing_tiers'],review['history_years'])==(0,False,12,0,2)
        assert all(digest(hk_us_split_equity_stress_years.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_us_split_equity_stress_years']=hk_us_split_equity_stress_years
        current_work['owners'].insert(0,dict(name='港美 · 半額股票分散壓力年',status='snapshot',task=review['site_summary']))
    us_sector_downside_variance=MINING/'us-sector-downside-variance-20261129-v1016/RESEARCH-GATE-v1.json'
    if us_sector_downside_variance.exists():
        review=read(us_sector_downside_variance)
        assert (review['orders'],review['new_paper'],review['quarters'],review['same_picks'],review['gross_pass'],review['holdout_scored'])==(0,False,14,True,False,False)
        assert all(digest(us_sector_downside_variance.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_sector_downside_variance']=us_sector_downside_variance
        current_work['owners'].insert(0,dict(name='美股 · 行業下行波動佔比',status='snapshot',task=review['site_summary']))
    us_sgov_month_end_source_provenance=MINING/'us-sgov-month-end-source-provenance-20261129-v1017/RESEARCH-GATE-v1.json'
    if us_sgov_month_end_source_provenance.exists():
        review=read(us_sgov_month_end_source_provenance)
        assert (review['orders'],review['new_forward'],review['days'],review['matching_days'],review['future_payment_excluded'])==(0,False,19,19,True)
        assert all(digest(us_sgov_month_end_source_provenance.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_sgov_month_end_source_provenance']=us_sgov_month_end_source_provenance
        current_work['owners'].insert(0,dict(name='美股 · SGOV月末來源與分派',status='snapshot',task=review['site_summary']))
    us_tbill_carrier_fee_screen=MINING/'us-tbill-carrier-fee-screen-20261129-v1018/RESEARCH-GATE-v1.json'
    if us_tbill_carrier_fee_screen.exists():
        review=read(us_tbill_carrier_fee_screen)
        assert (review['orders'],review['new_forward'],review['funds'],review['cases'],review['fee_sensitivity_10k_negative'])==(0,False,6,72,6)
        assert all(digest(us_tbill_carrier_fee_screen.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_tbill_carrier_fee_screen']=us_tbill_carrier_fee_screen
        current_work['owners'].insert(0,dict(name='美股 · 短債載體費用預篩',status='snapshot',task=review['site_summary']))
    us_bil_rate_regime_history=MINING/'us-bil-rate-regime-history-20261129-v1019/RESEARCH-GATE-v1.json'
    if us_bil_rate_regime_history.exists():
        review=read(us_bil_rate_regime_history)
        assert (review['orders'],review['new_forward'],review['scenarios'],review['days'],review['low_rate_usd_loss_cases'])==(0,False,216,1508,6)
        assert all(digest(us_bil_rate_regime_history.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_bil_rate_regime_history']=us_bil_rate_regime_history
        current_work['owners'].insert(0,dict(name='美股 · BIL低利率歷史',status='snapshot',task=review['site_summary']))
    us_bil_annual_yield_gate=MINING/'us-bil-annual-yield-gate-20261129-v1020/RESEARCH-GATE-v1.json'
    if us_bil_annual_yield_gate.exists():
        review=read(us_bil_annual_yield_gate)
        assert (review['orders'],review['new_forward'],review['scenarios'],review['windows'],review['both_fee_hkd_passing_tiers'])==(0,False,24,6,2)
        assert all(digest(us_bil_annual_yield_gate.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_bil_annual_yield_gate']=us_bil_annual_yield_gate
        current_work['owners'].insert(0,dict(name='美股 · BIL年初利率門檻',status='snapshot',task=review['site_summary']))
    us_bil_continuous_comparison=MINING/'us-bil-continuous-comparison-20261129-v1021/RESEARCH-GATE-v1.json'
    if us_bil_continuous_comparison.exists():
        review=read(us_bil_continuous_comparison)
        assert (review['orders'],review['new_forward'],review['scenarios'],review['hkd_lagged_static'],review['usd_lagged_static'])==(0,False,24,12,11)
        assert all(digest(us_bil_continuous_comparison.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_bil_continuous_comparison']=us_bil_continuous_comparison
        current_work['owners'].insert(0,dict(name='美股 · BIL連續持有對照',status='snapshot',task=review['site_summary']))
    us_bil_entry_window=MINING/'us-bil-entry-window-20261129-v1022/RESEARCH-GATE-v1.json'
    if us_bil_entry_window.exists():
        review=read(us_bil_entry_window)
        assert (review['orders'],review['new_forward'],review['windows'],review['disjoint'],review['cases'],review['early_losses'])==(0,False,5,3,90,36)
        assert all(digest(us_bil_entry_window.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_bil_entry_window']=us_bil_entry_window
        current_work['owners'].insert(0,dict(name='美股 · BIL入場時點',status='snapshot',task=review['site_summary']))
    us_sector_trend_efficiency=MINING/'us-sector-trend-efficiency-20261129-v1023/RESEARCH-GATE-v1.json'
    if us_sector_trend_efficiency.exists():
        review=read(us_sector_trend_efficiency)
        assert (review['orders'],review['new_forward'],review['periods'],review['passes_gross'],review['holdout_scored'])==(0,False,15,False,False)
        assert all(digest(us_sector_trend_efficiency.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_sector_trend_efficiency']=us_sector_trend_efficiency
        current_work['owners'].insert(0,dict(name='美股 · 行業趨勢效率',status='snapshot',task=review['site_summary']))
    us_sector_realized_correlation=MINING/'us-sector-realized-correlation-20261129-v1024/RESEARCH-GATE-v1.json'
    if us_sector_realized_correlation.exists():
        review=read(us_sector_realized_correlation)
        assert (review['orders'],review['new_forward'],review['periods'],review['on_count'],review['passes_gross'],review['holdout_scored'])==(0,False,15,8,False,False)
        assert all(digest(us_sector_realized_correlation.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_sector_realized_correlation']=us_sector_realized_correlation
        current_work['owners'].insert(0,dict(name='美股 · 行業實際同步度',status='snapshot',task=review['site_summary']))
    us_spym_03053_cash_fallback=MINING/'us-spym-03053-cash-fallback-20261129-v1025/RESEARCH-GATE-v1.json'
    if us_spym_03053_cash_fallback.exists():
        review=read(us_spym_03053_cash_fallback)
        assert (review['orders'],review['new_forward'],review['tiers'],review['missed_positive'],review['beats_savings_min'])==(0,False,3,2,[2,2,2])
        assert all(digest(us_spym_03053_cash_fallback.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_spym_03053_cash_fallback']=us_spym_03053_cash_fallback
        current_work['owners'].insert(0,dict(name='港美 · 03053部分成交及儲蓄',status='snapshot',task=review['site_summary']))
    hk_03110_cash_stress=MINING/'hk-03110-cash-stress-20261129-v1026/RESEARCH-GATE-v1.json'
    if hk_03110_cash_stress.exists():
        review=read(hk_03110_cash_stress)
        assert (review['orders'],review['new_forward'],review['cases'],review['early_negative'],review['recent_above_both'])==(0,False,12,12,6)
        assert all(digest(hk_03110_cash_stress.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03110_cash_stress']=hk_03110_cash_stress
        current_work['owners'].insert(0,dict(name='港股 · 03110有息現金壓力',status='snapshot',task=review['site_summary']))
    hk_03152_partial_execution=MINING/'hk-03152-partial-execution-20261129-v1027/RESEARCH-GATE-v1.json'
    if hk_03152_partial_execution.exists():
        review=read(hk_03152_partial_execution)
        assert (review['orders'],review['new_forward'],review['cases'],review['threshold_original'],review['threshold_extra'])==(0,False,6,[2,3],[3,4])
        assert all(digest(hk_03152_partial_execution.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03152_partial_execution']=hk_03152_partial_execution
        current_work['owners'].insert(0,dict(name='港股 · 03152部分成交',status='snapshot',task=review['site_summary']))
    hk_03152_economic_quantity_coverage=MINING/'hk-03152-economic-quantity-coverage-20261129-v1028/RESEARCH-GATE-v1.json'
    if hk_03152_economic_quantity_coverage.exists():
        review=read(hk_03152_economic_quantity_coverage)
        assert (review['orders'],review['new_forward'],review['nov_windows'],review['oct_windows'],review['normal25'],review['miss10'])==(0,False,12,1,[5,5,5],[0,0,0])
        assert all(digest(hk_03152_economic_quantity_coverage.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03152_economic_quantity_coverage']=hk_03152_economic_quantity_coverage
        current_work['owners'].insert(0,dict(name='港股 · 03152最低份數與競價',status='snapshot',task=review['site_summary']))
    us_treasury_curve_xlf=MINING/'us-treasury-curve-xlf-20261129-v1029/RESEARCH-GATE-v1.json'
    if us_treasury_curve_xlf.exists():
        review=read(us_treasury_curve_xlf)
        assert (review['orders'],review['new_forward'],review['periods'],review['dual_source'],review['xlf_quarters'],review['passed'])==(0,False,15,15,7,False)
        assert all(digest(us_treasury_curve_xlf.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_treasury_curve_xlf']=us_treasury_curve_xlf
        current_work['owners'].insert(0,dict(name='美股 · 利率斜率與金融ETF',status='snapshot',task=review['site_summary']))
    us_h10_yen_ewj=MINING/'us-h10-yen-ewj-20261129-v1030/RESEARCH-GATE-v1.json'
    if us_h10_yen_ewj.exists():
        review=read(us_h10_yen_ewj)
        assert (review['orders'],review['new_forward'],review['periods'],review['dual_source'],review['ewj_quarters'],review['passed'])==(0,False,11,11,5,False)
        assert all(digest(us_h10_yen_ewj.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_h10_yen_ewj']=us_h10_yen_ewj
        current_work['owners'].insert(0,dict(name='美股 · 日圓周報與日本ETF',status='snapshot',task=review['site_summary']))
    us_sector_paid_dividend_growth=MINING/'us-sector-paid-dividend-growth-20261129-v1031/RESEARCH-GATE-v1.json'
    if us_sector_paid_dividend_growth.exists():
        review=read(us_sector_paid_dividend_growth)
        assert (review['orders'],review['new_forward'],review['periods'],review['sectors'],review['passed'],review['holdout_scored'])==(0,False,15,9,False,False)
        assert all(digest(us_sector_paid_dividend_growth.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_sector_paid_dividend_growth']=us_sector_paid_dividend_growth
        current_work['owners'].insert(0,dict(name='美股 · 行業已付分派增長',status='snapshot',task=review['site_summary']))
    us_xle_xlu_static_account=MINING/'us-xle-xlu-static-account-20261129-v1032/RESEARCH-GATE-v1.json'
    if us_xle_xlu_static_account.exists():
        review=read(us_xle_xlu_static_account)
        assert (review['orders'],review['new_forward'],review['cases'],review['positive_primary'],review['failed_both'],review['holdout_scored'])==(0,False,48,6,3,False)
        assert all(digest(us_xle_xlu_static_account.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_xle_xlu_static_account']=us_xle_xlu_static_account
        current_work['owners'].insert(0,dict(name='美股 · XLE／XLU靜持帳戶',status='snapshot',task=review['site_summary']))
    hk_03110_gold_allocation=MINING/'hk-03110-gold-allocation-20261129-v1033/RESEARCH-GATE-v1.json'
    if hk_03110_gold_allocation.exists():
        review=read(hk_03110_gold_allocation)
        assert (review['orders'],review['new_forward'],review['cases'],review['pressure_filled'],review['passing'],review['holdout_scored'])==(0,False,6,2,0,False)
        assert all(digest(hk_03110_gold_allocation.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03110_gold_allocation']=hk_03110_gold_allocation
        current_work['owners'].insert(0,dict(name='港股 · 股息ETF與黃金靜持',status='snapshot',task=review['site_summary']))
    hk_03110_annual_entry=MINING/'hk-03110-annual-entry-20261130-v1034/RESEARCH-GATE-v1.json'
    if hk_03110_annual_entry.exists():
        review=read(hk_03110_annual_entry)
        assert (review['orders'],review['new_forward'],review['years'],review['pressure_positive'],review['pressure_missed_traded'])==(0,False,8,[4,4,4],[2,2,2])
        assert all(digest(hk_03110_annual_entry.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03110_annual_entry']=hk_03110_annual_entry
        current_work['owners'].insert(0,dict(name='港股 · 03110八年入場對照',status='snapshot',task=review['site_summary']))
    hk_03110_continuous_wallet=MINING/'hk-03110-continuous-wallet-20261130-v1035/RESEARCH-GATE-v1.json'
    if hk_03110_continuous_wallet.exists():
        review=read(hk_03110_continuous_wallet)
        assert (review['orders'],review['new_forward'],review['cases'],review['normal_above_static'],review['missed_negative'],review['below_initial_2023'])==(0,False,12,3,3,3)
        assert all(digest(hk_03110_continuous_wallet.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03110_continuous_wallet']=hk_03110_continuous_wallet
        current_work['owners'].insert(0,dict(name='港股 · 03110同一筆本金',status='snapshot',task=review['site_summary']))
    hk_03110_missed_year_paths=MINING/'hk-03110-missed-year-paths-20261130-v1036/RESEARCH-GATE-v1.json'
    if hk_03110_missed_year_paths.exists():
        review=read(hk_03110_missed_year_paths)
        assert (review['orders'],review['new_forward'],review['opportunities'],review['paths'],review['single_miss_beats_static'])==(0,False,7,384,[5,5,5])
        assert all(digest(hk_03110_missed_year_paths.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03110_missed_year_paths']=hk_03110_missed_year_paths
        current_work['owners'].insert(0,dict(name='港股 · 03110漏單年份',status='snapshot',task=review['site_summary']))
    hk_03086_drawdown_duration=MINING/'hk-03086-drawdown-duration-20261130-v1037/RESEARCH-GATE-v1.json'
    if hk_03086_drawdown_duration.exists():
        review=read(hk_03086_drawdown_duration)
        assert (review['orders'],review['new_forward'],review['days'],review['underwater'],review['longest'])==(0,False,706,[647,605],[172,84])
        assert all(digest(hk_03086_drawdown_duration.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03086_drawdown_duration']=hk_03086_drawdown_duration
        current_work['owners'].insert(0,dict(name='港股 · 03086回撤恢復時間',status='snapshot',task=review['site_summary']))
    hk_03086_monthly_uncertainty=MINING/'hk-03086-monthly-uncertainty-20261130-v1038/RESEARCH-GATE-v1.json'
    if hk_03086_monthly_uncertainty.exists():
        review=read(hk_03086_monthly_uncertainty)
        assert (review['orders'],review['new_forward'],review['months'],review['missing_nasdaq'])==(0,False,34,2)
        assert all(digest(hk_03086_monthly_uncertainty.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03086_monthly_uncertainty']=hk_03086_monthly_uncertainty
        current_work['owners'].insert(0,dict(name='港股 · 03086月收益樣本敏感度',status='snapshot',task=review['site_summary']))
    hk_us_sp500_wrapper=MINING/'hk-us-sp500-wrapper-20261130-v1039/RESEARCH-GATE-v1.json'
    if hk_us_sp500_wrapper.exists():
        review=read(hk_us_sp500_wrapper)
        assert (review['orders'],review['new_forward'],review['cases'],review['pressure_hk_lead'],review['base_hk_lead'])==(0,False,12,6,2)
        assert all(digest(hk_us_sp500_wrapper.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_us_sp500_wrapper']=hk_us_sp500_wrapper
        current_work['owners'].insert(0,dict(name='港美 · 標普500交易載體比較',status='snapshot',task=review['site_summary']))
    hk_us_sp500_observed_fx=MINING/'hk-us-sp500-observed-fx-20261130-v1040/RESEARCH-GATE-v1.json'
    if hk_us_sp500_observed_fx.exists():
        review=read(hk_us_sp500_observed_fx)
        assert (review['orders'],review['new_forward'],review['cases'],review['fx_sources'],review['pressure_2025_reversals'])==(0,False,24,2,[2,2])
        assert all(digest(hk_us_sp500_observed_fx.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_us_sp500_observed_fx']=hk_us_sp500_observed_fx
        current_work['owners'].insert(0,dict(name='港美 · 標普載體與歷史匯率',status='snapshot',task=review['site_summary']))
    hk_us_sp500_2026_wrapper=MINING/'hk-us-sp500-2026-wrapper-20261130-v1041/RESEARCH-GATE-v1.json'
    if hk_us_sp500_2026_wrapper.exists():
        review=read(hk_us_sp500_2026_wrapper)
        assert (review['orders'],review['new_forward'],review['us_days'],review['corrected_marks'],review['h10_hk_leads'])==(0,False,220,1,6)
        assert all(digest(hk_us_sp500_2026_wrapper.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_us_sp500_2026_wrapper']=hk_us_sp500_2026_wrapper
        current_work['owners'].insert(0,dict(name='港美 · 標普載體2026歷史',status='snapshot',task=review['site_summary']))
    hk_03195_trend_hold_gap=MINING/'hk-03195-trend-hold-gap-20261130-v1042/RESEARCH-GATE-v1.json'
    if hk_03195_trend_hold_gap.exists():
        review=read(hk_03195_trend_hold_gap)
        assert (review['orders'],review['new_forward'],review['cases'],review['static_leads'],review['independent_2026_pressure'])==(0,False,4,4,True)
        assert all(digest(hk_03195_trend_hold_gap.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03195_trend_hold_gap']=hk_03195_trend_hold_gap
        current_work['owners'].insert(0,dict(name='港股 · 03195趨勢與同份數靜持',status='snapshot',task=review['site_summary']))
    hk_03195_us_close_signal=MINING/'hk-03195-us-close-signal-20261130-v1043/RESEARCH-GATE-v1.json'
    if hk_03195_us_close_signal.exists():
        review=read(hk_03195_us_close_signal)
        assert (review['orders'],review['new_forward'],review['holdout_scored'],review['eligible'],review['trigger'],review['plans'],review['pressure_negative'],review['independent_gross'])==(0,False,False,370,41,28,3,True)
        assert all(digest(hk_03195_us_close_signal.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03195_us_close_signal']=hk_03195_us_close_signal
        current_work['owners'].insert(0,dict(name='港股 · 美股收盤與03195',status='snapshot',task=review['site_summary']))
    hk_03086_interest_benchmark=MINING/'hk-03086-interest-benchmark-20261130-v1044/RESEARCH-GATE-v1.json'
    if hk_03086_interest_benchmark.exists():
        review=read(hk_03086_interest_benchmark)
        assert (review['orders'],review['new_forward'],review['months'],review['capital'],review['independent_pressure'])==(0,False,34,30000,True)
        assert all(digest(hk_03086_interest_benchmark.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03086_interest_benchmark']=hk_03086_interest_benchmark
        current_work['owners'].insert(0,dict(name='港股 · 03086對有息現金',status='snapshot',task=review['site_summary']))
    hk_03086_cost_sensitivity=MINING/'hk-03086-cost-sensitivity-20261130-v1045/RESEARCH-GATE-v1.json'
    if hk_03086_cost_sensitivity.exists():
        review=read(hk_03086_cost_sensitivity)
        assert (review['orders'],review['new_forward'],review['scenarios'],review['both_positive'],review['independent_cases'])==(0,False,30,20,6)
        assert all(digest(hk_03086_cost_sensitivity.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03086_cost_sensitivity']=hk_03086_cost_sensitivity
        current_work['owners'].insert(0,dict(name='港股 · 03086費用與滑點',status='snapshot',task=review['site_summary']))
    us_sector_market_down_days=MINING/'us-sector-market-down-days-20261130-v1046/RESEARCH-GATE-v1.json'
    if us_sector_market_down_days.exists():
        review=read(us_sector_market_down_days)
        assert (review['orders'],review['new_forward'],review['holdout_scored'],review['quarters'],review['same_picks'],review['pass_screen'],review['independent_gross'])==(0,False,False,14,True,False,True)
        assert all(digest(us_sector_market_down_days.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_sector_market_down_days']=us_sector_market_down_days
        current_work['owners'].insert(0,dict(name='美股 · 大盤下跌日的耐跌行業',status='snapshot',task=review['site_summary']))
    hk_03152_interest_hurdle=MINING/'hk-03152-interest-hurdle-20261130-v1047/RESEARCH-GATE-v1.json'
    if hk_03152_interest_hurdle.exists():
        review=read(hk_03152_interest_hurdle)
        assert (review['orders'],review['new_forward'],review['cases'],review['long_positive'],review['independent_2025'])==(0,False,36,703,True)
        assert all(digest(hk_03152_interest_hurdle.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03152_interest_hurdle']=hk_03152_interest_hurdle
        current_work['owners'].insert(0,dict(name='港股 · 03152有息現金門檻',status='snapshot',task=review['site_summary']))
    hk_03152_interest_2026=MINING/'hk-03152-interest-2026-20261130-v1048/RESEARCH-GATE-v1.json'
    if hk_03152_interest_2026.exists():
        review=read(hk_03152_interest_2026)
        assert (review['orders'],review['new_forward'],review['cases'],review['long_2026_each'],review['independent_1w'])==(0,False,36,76,True)
        assert all(digest(hk_03152_interest_2026.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03152_interest_2026']=hk_03152_interest_2026
        current_work['owners'].insert(0,dict(name='港股 · 03152有息現金2026延展',status='snapshot',task=review['site_summary']))
    hk_03152_forward_interest=MINING/'hk-03152-forward-interest-reference-20261130-v1049/RESEARCH-GATE-v1.json'
    if hk_03152_forward_interest.exists():
        review=read(hk_03152_forward_interest)
        assert (review['orders'],review['new_forward'],review['checkpoints'],review['offline_checks'],review['registered'])==(0,False,4,5,0)
        assert all(digest(hk_03152_forward_interest.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03152_forward_interest']=hk_03152_forward_interest
        current_work['owners'].insert(0,dict(name='港股 · 03152前向有息現金參照',status='snapshot',task=review['site_summary']))
    us_sector_52week_high=MINING/'us-sector-52week-high-20261130-v1050/RESEARCH-GATE-v1.json'
    if us_sector_52week_high.exists():
        review=read(us_sector_52week_high)
        assert (review['orders'],review['new_forward'],review['holdout_scored'],review['quarters'],review['same_picks'],review['independent_gross'],review['pass_screen'])==(0,False,False,11,True,True,False)
        assert all(digest(us_sector_52week_high.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_sector_52week_high']=us_sector_52week_high
        current_work['owners'].insert(0,dict(name='美股 · 行業接近52週高點',status='snapshot',task=review['site_summary']))
    us_sector_annual_momentum_accounts=MINING/'us-sector-annual-momentum-accounts-20261130-v1051/RESEARCH-GATE-v1.json'
    if us_sector_annual_momentum_accounts.exists():
        review=read(us_sector_annual_momentum_accounts)
        assert (review['orders'],review['new_forward'],review['holdout_scored'],review['quarters'],review['pass_capitals'],review['independent_1w'])==(0,False,False,11,[20000,30000],True)
        assert all(digest(us_sector_annual_momentum_accounts.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_sector_annual_momentum_accounts']=us_sector_annual_momentum_accounts
        current_work['owners'].insert(0,dict(name='美股 · 行業年度動量帳戶',status='snapshot',task=review['site_summary']))
    us_sector_annual_momentum_holdout=MINING/'us-sector-annual-momentum-holdout-20261130-v1052/RESEARCH-GATE-v1.json'
    if us_sector_annual_momentum_holdout.exists():
        review=read(us_sector_annual_momentum_holdout)
        assert (review['orders'],review['new_forward'],review['holdout_scored'],review['quarters'],review['pass_capitals'],review['independent_primary'])==(0,False,True,11,[],6)
        assert all(digest(us_sector_annual_momentum_holdout.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_sector_annual_momentum_holdout']=us_sector_annual_momentum_holdout
        current_work['owners'].insert(0,dict(name='美股 · 行業年度動量後段',status='snapshot',task=review['site_summary']))
    paper_capture_calendar=MINING/'paper-capture-calendar-20261130-v1053/RESEARCH-GATE-v1.json'
    if paper_capture_calendar.exists():
        review=read(paper_capture_calendar)
        assert (review['orders'],review['new_forward'],review['windows'],review['independent'])==(0,False,7,True)
        assert all(digest(paper_capture_calendar.parent/name)==expected for name,expected in review['pins'].items())
        windows=read(paper_capture_calendar.parent/'WINDOWS-v1.json')
        assert len(windows)==len({row['id'] for row in windows})==review['windows']
        assert all(row['from'].endswith('+08:00') and row['until'].endswith('+08:00') and
                   datetime.fromisoformat(row['from'])<datetime.fromisoformat(row['until']) for row in windows)
        assert [row['from'] for row in windows]==sorted(row['from'] for row in windows)
        current_work['capture_windows']=windows
        extra_sources['paper_capture_calendar']=paper_capture_calendar
        current_work['owners'].insert(0,dict(name='港美 · 紙面取證日程',status='snapshot',task=review['site_summary']))
    us_spy_intraday_recovery=MINING/'us-spy-intraday-recovery-20261130-v1054/RESEARCH-GATE-v1.json'
    if us_spy_intraday_recovery.exists():
        review=read(us_spy_intraday_recovery)
        assert (review['orders'],review['new_forward'],review['holdout_scored'],review['months'],review['trigger'],review['same'],review['independent'])==(0,False,False,46,3,True,True)
        assert all(digest(us_spy_intraday_recovery.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_spy_intraday_recovery']=us_spy_intraday_recovery
        current_work['owners'].insert(0,dict(name='美股 · SPY盤中下探收回',status='snapshot',task=review['site_summary']))
    hk_nasdaq_lot_comparison=MINING/'hk-nasdaq-lot-comparison-20261130-v1055/RESEARCH-GATE-v1.json'
    if hk_nasdaq_lot_comparison.exists():
        review=read(hk_nasdaq_lot_comparison)
        assert (review['orders'],review['new_forward'],review['products'],review['ordinary_auction'],review['independent'])==(0,False,3,0,True)
        assert all(digest(hk_nasdaq_lot_comparison.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_nasdaq_lot_comparison']=hk_nasdaq_lot_comparison
        current_work['owners'].insert(0,dict(name='港股 · 納指ETF整手對照',status='snapshot',task=review['site_summary']))
    hk_02834_sources=MINING/'hk-02834-source-qualification-20261130-v1056/RESEARCH-GATE-v1.json'
    if hk_02834_sources.exists():
        review=read(hk_02834_sources)
        assert (review['orders'],review['new_forward'],review['matched_dates'],review['exceptions'],review['annual_cash_years'],review['one_lot_sessions'],review['two_lot_sessions'])==(0,False,716,37,2,7,6)
        assert all(digest(hk_02834_sources.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_02834_sources']=hk_02834_sources
        current_work['owners'].insert(0,dict(name='港股 · 02834來源資格',status='snapshot',task=review['site_summary']))
    hk_02834_month_open=MINING/'hk-02834-month-open-reconcile-20261130-v1057/RESEARCH-GATE-v1.json'
    if hk_02834_month_open.exists():
        review=read(hk_02834_month_open)
        assert (review['orders'],review['new_forward'],review['month_starts'],review['higher_grade'],review['sina_pairs'],review['independent'])==(0,False,3,1,3,True)
        assert all(digest(hk_02834_month_open.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_02834_month_open']=hk_02834_month_open
        current_work['owners'].insert(0,dict(name='港股 · 02834三個月初開盤',status='snapshot',task=review['site_summary']))
    hk_02834_distribution_audit=MINING/'hk-02834-distribution-audit-20261130-v1058/RESEARCH-GATE-v1.json'
    if hk_02834_distribution_audit.exists():
        review=read(hk_02834_distribution_audit)
        assert (review['orders'],review['new_forward'],review['h1_proven'],review['h2_title_count'],review['h2_hits'],review['independent'])==(0,False,True,112,0,True)
        assert all(digest(hk_02834_distribution_audit.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_02834_distribution_audit']=hk_02834_distribution_audit
        current_work['owners'].insert(0,dict(name='港股 · 02834分派證據',status='snapshot',task=review['site_summary']))
    hk_02834_monthly_replay=MINING/'hk-02834-monthly-replay-20261130-v1059/RESEARCH-GATE-v1.json'
    if hk_02834_monthly_replay.exists():
        review=read(hk_02834_monthly_replay)
        assert (review['orders'],review['new_forward'],review['cases'],review['pressure_2026_losing'],review['independent'])==(0,False,24,2,True)
        assert all(digest(hk_02834_monthly_replay.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_02834_monthly_replay']=hk_02834_monthly_replay
        current_work['owners'].insert(0,dict(name='港股 · 02834月度帳戶',status='snapshot',task=review['site_summary']))
    hk_03034_exit_source=MINING/'hk-03034-exit-source-20261130-v1060/RESEARCH-GATE-v1.json'
    if hk_03034_exit_source.exists():
        review=read(hk_03034_exit_source)
        assert (review['orders'],review['new_forward'],review['cases'],review['first_zero'],review['second_zero'],review['independent'])==(0,False,4,True,True,True)
        assert all(digest(hk_03034_exit_source.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03034_exit_source']=hk_03034_exit_source
        current_work['owners'].insert(0,dict(name='港股 · 03034零成交日',status='snapshot',task=review['site_summary']))
    sgov_month_end_redundancy=MINING/'us-sgov-month-end-redundancy-20261130-v1061/RESEARCH-GATE-v1.json'
    if sgov_month_end_redundancy.exists():
        review=read(sgov_month_end_redundancy)
        assert (review['orders'],review['new_forward'],review['tests'],review['independent'])==(0,False,8,True)
        assert all(digest(sgov_month_end_redundancy.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['sgov_month_end_redundancy']=sgov_month_end_redundancy
        current_work['owners'].insert(0,dict(name='美股 · SGOV月末備用來源',status='snapshot',task=review['site_summary']))
    hk_03034_retry=MINING/'hk-03034-one-session-retry-20261130-v1062/RESEARCH-GATE-v1.json'
    if hk_03034_retry.exists():
        review=read(hk_03034_retry)
        assert (review['orders'],review['new_forward'],review['cases'],review['independent'],review['first_print_unknown'])==(0,False,2,True,True)
        assert all(digest(hk_03034_retry.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03034_retry']=hk_03034_retry
        current_work['owners'].insert(0,dict(name='港股 · 03034隔場重試',status='snapshot',task=review['site_summary']))
    hk_03071_cash=MINING/'hk-03071-cash-carrier-20261130-v1063/RESEARCH-GATE-v1.json'
    if hk_03071_cash.exists():
        review=read(hk_03071_cash)
        assert (review['orders'],review['new_forward'],review['independent'],review['june_endpoint_missing'])==(0,False,True,True)
        assert all(digest(hk_03071_cash.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03071_cash']=hk_03071_cash
        current_work['owners'].insert(0,dict(name='港股 · 03071港元貨基',status='snapshot',task=review['site_summary']))
    hk_03086_score_evidence=MINING/'hk-03086-score-evidence-20261130-v1064/RESEARCH-GATE-v1.json'
    if hk_03086_score_evidence.exists():
        review=read(hk_03086_score_evidence)
        assert (review['orders'],review['new_forward'],review['independent'],review['tests'],review['eligible_months'])==(0,False,True,7,0)
        assert all(digest(hk_03086_score_evidence.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03086_score_evidence']=hk_03086_score_evidence
        current_work['owners'].insert(0,dict(name='港股 · 03086逐月證據',status='snapshot',task=review['site_summary']))
    hk_03086_month_end_public=MINING/'hk-03086-month-end-public-20261130-v1065/RESEARCH-GATE-v1.json'
    if hk_03086_month_end_public.exists():
        review=read(hk_03086_month_end_public)
        assert (review['orders'],review['new_forward'],review['independent'],review['tests'],review['formal_intent'])==(0,False,True,6,False)
        assert all(digest(hk_03086_month_end_public.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03086_month_end_public']=hk_03086_month_end_public
        current_work['owners'].insert(0,dict(name='港股 · 03086月末公開取證',status='snapshot',task=review['site_summary']))
    hk_03086_stability_score=MINING/'hk-03086-stability-scoring-20261130-v1066/RESEARCH-GATE-v1.json'
    if hk_03086_stability_score.exists():
        review=read(hk_03086_stability_score)
        assert (review['orders'],review['new_forward'],review['independent'],review['tests'],review['official_months'])==(0,False,True,7,0)
        assert all(digest(hk_03086_stability_score.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03086_stability_score']=hk_03086_stability_score
        current_work['owners'].insert(0,dict(name='港股 · 03086穩定性核算',status='snapshot',task=review['site_summary']))
    us_avuv_iwm=MINING/'us-avuv-iwm-quarterly-20261130-v1067/RESEARCH-GATE-v1.json'
    if us_avuv_iwm.exists():
        review=read(us_avuv_iwm)
        assert (review['orders'],review['new_forward'],review['independent'],review['total_return_gate_evaluated'])==(0,False,True,False)
        assert all(digest(us_avuv_iwm.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_avuv_iwm']=us_avuv_iwm
        current_work['owners'].insert(0,dict(name='美股 · 小盤價值季確認',status='snapshot',task=review['site_summary']))
    us_avuv_bound=MINING/'us-avuv-iwm-signal-bound-20261130-v1068/RESEARCH-GATE-v1.json'
    if us_avuv_bound.exists():
        review=read(us_avuv_bound)
        assert (review['orders'],review['new_forward'],review['independent'],review['max_iwm_choices'],review['formal_source_gate_evaluated'])==(0,False,True,1,False)
        assert all(digest(us_avuv_bound.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_avuv_bound']=us_avuv_bound
        current_work['owners'].insert(0,dict(name='美股 · 小盤切換次數上界',status='snapshot',task=review['site_summary']))
    hk_premia_frn=MINING/'hk-premia-frn-board-lot-20261130-v1069/RESEARCH-GATE-v1.json'
    if hk_premia_frn.exists():
        review=read(hk_premia_frn)
        assert (review['orders'],review['new_forward'],review['independent'],review['max_open_coverage'],review['any_half_budget_affordable'])==(0,False,True,1,False)
        assert all(digest(hk_premia_frn.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_premia_frn']=hk_premia_frn
        current_work['owners'].insert(0,dict(name='港股 · 浮息美債整手',status='snapshot',task=review['site_summary']))
    us_usfr_cash=MINING/'us-usfr-distribution-price-20261130-v1070/RESEARCH-GATE-v1.json'
    if us_usfr_cash.exists():
        review=read(us_usfr_cash)
        assert (review['orders'],review['new_forward'],review['independent'],review['accounts'],review['issuer_events'])==(0,False,True,96,36)
        assert all(digest(us_usfr_cash.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_usfr_cash']=us_usfr_cash
        current_work['owners'].insert(0,dict(name='美股 · USFR費後對照',status='snapshot',task=review['site_summary']))
    us_usfr_2026=MINING/'us-usfr-2026-20261130-v1071/RESEARCH-GATE-v1.json'
    if us_usfr_2026.exists():
        review=read(us_usfr_2026)
        assert (review['orders'],review['new_forward'],review['independent_accounts'],
                review['accounts'],review['issuer_events'])==(0,False,6,288,31)
        assert all(digest(us_usfr_2026.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_usfr_2026']=us_usfr_2026
        current_work['owners'].insert(0,dict(name='美股 · 2026浮息短債復檢',status='snapshot',task=review['site_summary']))
    season=MINING/'us-sector-same-quarter-20261130-v1072/RESEARCH-GATE-v1.json'
    if season.exists():
        review=read(season)
        assert (review['orders'],review['new_forward'],review['independent'],review['quarters'],
                review['passed'],review['holdout_scored'])==(0,False,True,13,False,False)
        assert all(digest(season.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_sector_season']=season
        current_work['owners'].insert(0,dict(name='美股 · 行業同季訊號',status='snapshot',task=review['site_summary']))
    min_vol=MINING/'us-min-vol-relative-quarter-20261130-v1073/RESEARCH-GATE-v1.json'
    if min_vol.exists():
        review=read(min_vol)
        assert (review['orders'],review['new_forward'],review['independent'],review['quarters'],
                review['passed'],review['holdout_scored'])==(0,False,True,23,False,False)
        assert all(digest(min_vol.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_min_vol_switch']=min_vol
        current_work['owners'].insert(0,dict(name='美股 · 低波季度切換',status='snapshot',task=review['site_summary']))
    minute_03053=MINING/'hk-03053-minute-source-20261130-v1074/RESEARCH-GATE-v1.json'
    if minute_03053.exists():
        review=read(minute_03053)
        assert (review['orders'],review['new_forward'],review['independent'],review['sessions'],
                review['minute_capacity_qualified'])==(0,False,True,5,False)
        assert all(digest(minute_03053.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03053_minutes']=minute_03053
        current_work['owners'].insert(0,dict(name='港股 · 03053 分鐘證據',status='snapshot',task=review['site_summary']))
    schd=MINING/'us-schd-dividend-20261130-v1075/RESEARCH-GATE-v1.json'
    if schd.exists():
        review=read(schd)
        assert (review['orders'],review['new_forward'],review['independent_accounts'],review['accounts'],
                review['schd_positive'])==(0,False,6,576,0)
        assert all(digest(schd.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_schd_dividend']=schd
        current_work['owners'].insert(0,dict(name='美股 · 高分派費後復檢',status='snapshot',task=review['site_summary']))
    cash_months=MINING/'hk-03440-forward-monthly-20261130-v1076/RESEARCH-GATE-v1.json'
    if cash_months.exists():
        review=read(cash_months)
        assert (review['orders'],review['new_forward'],review['independent'],review['checks'],
                review['verified_opening_dates'],review['terminal_exit_verified'])==(0,False,True,6,0,False)
        assert all(digest(cash_months.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03440_monthly_scoring']=cash_months
        current_work['owners'].insert(0,dict(name='港股 · 短債紙面月度計分',status='snapshot',task=review['site_summary']))
    sgov_months=MINING/'us-sgov-paper-monthly-20261130-v1077/RESEARCH-GATE-v1.json'
    if sgov_months.exists():
        review=read(sgov_months)
        assert (review['orders'],review['new_forward'],review['independent'],review['checks'],
                review['complete_months'],review['complete_original_path'])==(0,False,True,5,0,False)
        assert all(digest(sgov_months.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_sgov_monthly_evidence']=sgov_months
        current_work['owners'].insert(0,dict(name='美股 · SGOV 月度證據',status='snapshot',task=review['site_summary']))
    gldm=MINING/'us-spym-gldm-static-20261130-v1078/RESEARCH-GATE-v1.json'
    if gldm.exists():
        review=read(gldm)
        assert (review['orders'],review['new_forward'],review['independent_accounts'],
                review['cases'],review['passing_capitals'])==(0,False,3,288,[])
        assert all(digest(gldm.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_spym_gldm_static']=gldm
        current_work['owners'].insert(0,dict(name='美股 · 股票及黃金配比',status='snapshot',task=review['site_summary']))
    nasdaq_capital=MINING/'hk-03086-capital-lot-20261130-v1079/RESEARCH-GATE-v1.json'
    if nasdaq_capital.exists():
        review=read(nasdaq_capital)
        assert (review['orders'],review['new_forward'],review['independent'],review['accounts'],
                review['reference_pressure_shares'])==(0,False,True,18,[0,0,200])
        assert all(digest(nasdaq_capital.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03086_capital_lot']=nasdaq_capital
        current_work['owners'].insert(0,dict(name='港股 · 03086三檔整手',status='snapshot',task=review['site_summary']))
    qqqm=MINING/'us-qqqm-monthly-small-20261130-v1080/RESEARCH-GATE-v1.json'
    if qqqm.exists():
        review=read(qqqm)
        assert (review['orders'],review['new_forward'],review['independent'],review['comparisons'],
                review['window_2022_positive'])==(0,False,True,48,0)
        assert all(digest(qqqm.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_qqqm_small']=qqqm
        current_work['owners'].insert(0,dict(name='美股 · QQQM 整股複檢',status='snapshot',task=review['site_summary']))
    icsh=MINING/'us-icsh-carry-regimes-20261130-v1081/RESEARCH-GATE-v1.json'
    if icsh.exists():
        review=read(icsh)
        assert (review['orders'],review['new_forward'],review['independent'],review['accounts'],
                review['issuer_icsh_events'])==(0,False,True,768,70)
        assert all(digest(icsh.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_icsh_regimes']=icsh
        current_work['owners'].insert(0,dict(name='美股 · ICSH 超短債費後',status='snapshot',task=review['site_summary']))
    cash_new=MINING/'hk-money-market-new-listings-20261130-v1082/RESEARCH-GATE-v1.json'
    if cash_new.exists():
        review=read(cash_new)
        assert (review['orders'],review['new_forward'],review['independent'],review['sessions'],
                review['unscored'])==(0,False,True,5,48)
        assert all(digest(cash_new.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_new_money_market']=cash_new
        current_work['owners'].insert(0,dict(name='港股 · 新港元貨幣基金',status='snapshot',task=review['site_summary']))
    nasdaq_margin=MINING/'hk-03034-slippage-budget-20261130-v1083/RESEARCH-GATE-v1.json'
    if nasdaq_margin.exists():
        review=read(nasdaq_margin)
        assert (review['orders'],review['new_forward'],review['independent'],review['extra_three_net_cents'])==(0,False,True,-316)
        assert all(digest(nasdaq_margin.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03034_slippage_margin']=nasdaq_margin
        current_work['owners'].insert(0,dict(name='港股 · 03034 滑點餘量',status='snapshot',task=review['site_summary']))
    recovery=MINING/'us-sector-drawdown-recovery-20261130-v1084/RESEARCH-GATE-v1.json'
    if recovery.exists():
        review=read(recovery)
        assert (review['orders'],review['new_forward'],review['independent'],review['quarters'],review['passed'])==(0,False,True,14,False)
        assert all(digest(recovery.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_sector_drawdown_recovery']=recovery
        current_work['owners'].insert(0,dict(name='美股 · 行業回撤修復',status='snapshot',task=review['site_summary']))
    credit_chart=MINING/'us-short-credit-nasdaq-chart-20261130-v1085/RESEARCH-GATE-v1.json'
    if credit_chart.exists():
        review=read(credit_chart)
        assert (review['orders'],review['new_forward'],review['observations'],review['new_fills'])==(0,True,5,0)
        assert all(digest(credit_chart.parent/name)==expected for name,expected in review['pins'].items())
        assert all(digest(ROOT/name)==expected for name,expected in review['official_event_pins'].items())
        extra_sources['us_short_credit_official_chart']=credit_chart
        current_work['owners'].insert(0,dict(name='紙面 · VCSH／VGSH 第五場',status='snapshot',task=review['site_summary']))
    sgov_chart=MINING/'us-sgov-official-chart-20261130-v1086/RESEARCH-GATE-v1.json'
    if sgov_chart.exists():
        review=read(sgov_chart)
        assert (review['orders'],review['new_forward'],review['common_fields'])==(0,False,90)
        assert all(digest(sgov_chart.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_sgov_official_chart']=sgov_chart
        current_work['owners'].insert(0,dict(name='美股 · SGOV 公開報價',status='snapshot',task=review['site_summary']))
    volume_filter=MINING/'us-spy-distribution-filter-20261130-v1087/RESEARCH-GATE-v1.json'
    if volume_filter.exists():
        review=read(volume_filter)
        assert (review['orders'],review['new_forward'],review['months'],review['passed'])==(0,False,46,False)
        assert all(digest(volume_filter.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_spy_volume_filter']=volume_filter
        current_work['owners'].insert(0,dict(name='美股 · SPY 放量下跌過濾',status='snapshot',task=review['site_summary']))
    hk_cost_gap=MINING/'hk-nasdaq-cross-timezone-cost-20261130-v1088/RESEARCH-GATE-v1.json'
    if hk_cost_gap.exists():
        review=read(hk_cost_gap)
        assert (review['orders'],review['new_forward'],review['sessions'],review['returns_scored'])==(0,False,5,False)
        assert all(digest(hk_cost_gap.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_nasdaq_cross_timezone']=hk_cost_gap
        current_work['owners'].insert(0,dict(name='港股 · 納指跨時區價差',status='snapshot',task=review['site_summary']))
    vix_matched=MINING/'us-vix-equal-risk-static-20261130-v1089/RESEARCH-GATE-v1.json'
    if vix_matched.exists():
        review=read(vix_matched)
        assert (review['orders'],review['new_forward'],review['cases'],review['holdout_scored'])==(0,False,36,False)
        assert all(digest(vix_matched.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_vix_equal_risk_static']=vix_matched
        current_work['owners'].insert(0,dict(name='美股 · VIX 同回撤對照',status='snapshot',task=review['site_summary']))
    vix_crisis=MINING/'us-vix-crisis-concentration-20261130-v1090/RESEARCH-GATE-v1.json'
    if vix_crisis.exists():
        review=read(vix_crisis)
        assert (review['orders'],review['new_forward'],review['dominated_capitals'],review['holdout_scored'])==(0,False,3,False)
        assert all(digest(vix_crisis.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_vix_crisis_concentration']=vix_crisis
        current_work['owners'].insert(0,dict(name='美股 · VIX 避險集中度',status='snapshot',task=review['site_summary']))
    equity_gold=MINING/'us-spym-gldm-quarter-rebalance-20261130-v1091/RESEARCH-GATE-v1.json'
    if equity_gold.exists():
        review=read(equity_gold)
        assert (review['orders'],review['new_forward'],review['windows'],review['passed'])==(0,False,3,False)
        assert all(digest(equity_gold.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_equity_gold_quarterly']=equity_gold
        current_work['owners'].insert(0,dict(name='美股 · 股票與黃金再平衡',status='snapshot',task=review['site_summary']))
    hk_index_reversal=MINING/'hk-tech-hsi-quarter-reversal-20261130-v1092/RESEARCH-GATE-v1.json'
    if hk_index_reversal.exists():
        review=read(hk_index_reversal)
        assert (review['orders'],review['new_forward'],review['quarters'],review['passed'])==(0,False,11,False)
        assert all(digest(hk_index_reversal.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_tech_hsi_quarter_reversal']=hk_index_reversal
        current_work['owners'].insert(0,dict(name='港股 · 恒科恒指季度反轉',status='snapshot',task=review['site_summary']))
    money_hurdle=MINING/'hk-money-market-holding-hurdle-20261130-v1093/RESEARCH-GATE-v1.json'
    if money_hurdle.exists():
        review=read(money_hurdle)
        assert (review['orders'],review['new_forward'],review['cases'],review['nav_sheets'])==(0,False,48,9)
        assert all(digest(money_hurdle.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_money_market_holding_hurdle']=money_hurdle
        current_work['owners'].insert(0,dict(name='港股 · 貨幣 ETF 回本期',status='snapshot',task=review['site_summary']))
    money_paid=MINING/'hk-money-market-paid-cash-20261130-v1094/RESEARCH-GATE-v1.json'
    if money_paid.exists():
        review=read(money_paid)
        assert (review['orders'],review['new_forward'],review['cases'],review['peer_leads'])==(0,False,36,36)
        assert all(digest(money_paid.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_money_market_paid_cash']=money_paid
        current_work['owners'].insert(0,dict(name='港股 · 貨幣 ETF 有息對照',status='snapshot',task=review['site_summary']))
    tbill_paid=MINING/'hk-03440-paid-cash-20261130-v1095/RESEARCH-GATE-v1.json'
    if tbill_paid.exists():
        review=read(tbill_paid)
        assert (review['orders'],review['new_forward'],review['cases'],review['compared'])==(0,False,48,48)
        assert all(digest(tbill_paid.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03440_paid_cash']=tbill_paid
        current_work['owners'].insert(0,dict(name='港股 · 03440 有息現金對照',status='snapshot',task=review['site_summary']))
    spym_reserve=MINING/'us-spym-hkd-nav-reserve-20261130-v1096/RESEARCH-GATE-v1.json'
    if spym_reserve.exists():
        review=read(spym_reserve)
        assert (review['orders'],review['new_forward'],review['cases'],review['matched_review'])==(0,False,6,3)
        assert all(digest(spym_reserve.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_spym_hkd_nav_reserve']=spym_reserve
        current_work['owners'].insert(0,dict(name='港美 · SPYM 與港元有息儲備',status='snapshot',task=review['site_summary']))
    rolling_nav=MINING/'hk-03152-rolling-nav-cash-20261130-v1097/RESEARCH-GATE-v1.json'
    if rolling_nav.exists():
        review=read(rolling_nav)
        assert (review['orders'],review['new_forward'],review['pairs'],review['one_wan_wins'])==(0,False,931,0)
        assert all(digest(rolling_nav.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03152_rolling_nav']=rolling_nav
        current_work['owners'].insert(0,dict(name='港股 · 03152 半年有息現金對照',status='snapshot',task=review['site_summary']))
    sector_sync=MINING/'us-sector-correlation-quarter-20261130-v1098/RESEARCH-GATE-v1.json'
    if sector_sync.exists():
        review=read(sector_sync)
        assert (review['orders'],review['new_forward'],review['quarters'],review['passed'])==(0,False,12,False)
        assert all(digest(sector_sync.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_sector_correlation_quarter']=sector_sync
        current_work['owners'].insert(0,dict(name='美股 · 行業同步性季度擇時',status='snapshot',task=review['site_summary']))
    tbill_rolling=MINING/'hk-03440-rolling-nav-cash-20261130-v1099/RESEARCH-GATE-v1.json'
    if tbill_rolling.exists():
        review=read(tbill_rolling)
        assert (review['orders'],review['new_forward'],review['cases'],review['pairs'])==(0,False,12,1078)
        assert all(digest(tbill_rolling.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03440_rolling_nav']=tbill_rolling
        current_work['owners'].insert(0,dict(name='港股 · 03440 入場日期敏感性',status='snapshot',task=review['site_summary']))
    cash_settle=MINING/'hk-03152-settlement-calendar-20261130-v1100/RESEARCH-GATE-v1.json'
    if cash_settle.exists():
        review=read(cash_settle)
        assert (review['orders'],review['new_forward'],review['cases'],review['changes'])==(0,False,9,24)
        assert all(digest(cash_settle.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03152_settlement_calendar']=cash_settle
        current_work['owners'].insert(0,dict(name='港股 · 03152 交收日補正',status='snapshot',task=review['site_summary']))
    trend_settle=MINING/'hk-03086-settlement-forward-20261130-v1101/RESEARCH-GATE-v1.json'
    if trend_settle.exists():
        review=read(trend_settle)
        assert (review['orders'],review['new_forward'],review['tests'],review['legacy_events'])==(0,False,5,5)
        assert all(digest(trend_settle.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03086_settlement_forward']=trend_settle
        current_work['owners'].insert(0,dict(name='港股 · 03086 紙面交收日',status='snapshot',task=review['site_summary']))
    regional_dollar=MINING/'us-dollar-regional-quarter-20261130-v1102/RESEARCH-GATE-v1.json'
    if regional_dollar.exists():
        review=read(regional_dollar)
        assert (review['orders'],review['new_forward'],review['quarters'],review['passed'])==(0,False,14,False)
        assert all(digest(regional_dollar.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_dollar_regional_quarter']=regional_dollar
        current_work['owners'].insert(0,dict(name='美股 · 廣義美元與地域配置',status='snapshot',task=review['site_summary']))
    equity_paid=MINING/'hk-us-equity-paid-reserve-20261130-v1103/RESEARCH-GATE-v1.json'
    if equity_paid.exists():
        review=read(equity_paid)
        assert (review['orders'],review['new_forward'],review['cases'],review['years'])==(0,False,72,4)
        assert all(digest(equity_paid.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_us_equity_paid_reserve']=equity_paid
        current_work['owners'].insert(0,dict(name='港美 · 低換手組合與有息現金',status='snapshot',task=review['site_summary']))
    bond_quarter=MINING/'us-credit-short-bond-quarter-20261130-v1104/RESEARCH-GATE-v1.json'
    if bond_quarter.exists():
        review=read(bond_quarter)
        assert (review['orders'],review['new_forward'],review['quarters'],review['passed'])==(0,False,12,False)
        assert all(digest(bond_quarter.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_credit_short_bond_quarter']=bond_quarter
        current_work['owners'].insert(0,dict(name='美股 · 信用強弱與短債輪動',status='snapshot',task=review['site_summary']))
    share_class=MINING/'us-alphabet-share-classes-20261130-v1105/RESEARCH-GATE-v1.json'
    if share_class.exists():
        review=read(share_class)
        assert (review['orders'],review['new_forward'],review['months'],review['switches'])==(0,False,24,0)
        assert all(digest(share_class.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_alphabet_share_classes']=share_class
        current_work['owners'].insert(0,dict(name='美股 · Alphabet 股類折價',status='snapshot',task=review['site_summary']))
    class_cohort=MINING/'us-share-class-cohort-20261130-v1106/RESEARCH-GATE-v1.json'
    if class_cohort.exists():
        review=read(class_cohort)
        assert (review['orders'],review['new_forward'],review['pairs'],review['eligible'])==(0,False,3,0)
        assert all(digest(class_cohort.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_share_class_cohort']=class_cohort
        current_work['owners'].insert(0,dict(name='美股 · 同公司股類折價初篩',status='snapshot',task=review['site_summary']))
    rate_styles=MINING/'us-rate-growth-value-quarter-20261130-v1107/RESEARCH-GATE-v1.json'
    if rate_styles.exists():
        review=read(rate_styles)
        assert (review['orders'],review['new_forward'],review['quarters'],review['account_pass'])==(0,False,16,[])
        assert all(digest(rate_styles.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_rate_growth_value_quarter']=rate_styles
        current_work['owners'].insert(0,dict(name='美股 · 利率與成長／價值季度配置',status='snapshot',task=review['site_summary']))
    style_carriers=MINING/'us-russell-style-carriers-20261130-v1108/RESEARCH-GATE-v1.json'
    if style_carriers.exists():
        review=read(style_carriers)
        assert (review['orders'],review['new_forward'],review['old_parity'],review['passing'])==(0,False,36,[])
        assert all(digest(style_carriers.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_russell_style_carriers']=style_carriers
        current_work['owners'].insert(0,dict(name='美股 · 同風格指數載體',status='snapshot',task=review['site_summary']))
    style_settlement=MINING/'us-style-settlement-sensitivity-20261130-v1109/RESEARCH-GATE-v1.json'
    if style_settlement.exists():
        review=read(style_settlement)
        assert (review['orders'],review['new_forward'],review['cases'],review['parity'],review['passed'])==(0,False,216,72,0)
        assert all(digest(style_settlement.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_style_settlement_sensitivity']=style_settlement
        current_work['owners'].insert(0,dict(name='美股 · 輪動交收等待敏感性',status='snapshot',task=review['site_summary']))
    pff_carry=MINING/'us-pff-carry-spread-20261130-v1110/RESEARCH-GATE-v1.json'
    if pff_carry.exists():
        review=read(pff_carry)
        assert (review['orders'],review['new_forward'],review['quarters'],review['account_pass'])==(0,False,12,[])
        assert all(digest(pff_carry.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_pff_carry_spread']=pff_carry
        current_work['owners'].insert(0,dict(name='美股 · 優先證券利差門檻',status='snapshot',task=review['site_summary']))
    pff_recent=MINING/'us-pff-recent-trigger-20261130-v1111/RESEARCH-GATE-v1.json'
    if pff_recent.exists():
        review=read(pff_recent)
        assert (review['orders'],review['new_forward'],review['quarters'],review['triggered'])==(0,False,11,0)
        assert all(digest(pff_recent.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_pff_recent_trigger']=pff_recent
        current_work['owners'].insert(0,dict(name='美股 · 優先證券後段觸發',status='snapshot',task=review['site_summary']))
    qqqm_hk=MINING/'us-qqqm-hk-signal-20261130-v1112/RESEARCH-GATE-v1.json'
    if qqqm_hk.exists():
        review=read(qqqm_hk)
        assert (review['orders'],review['new_forward'],review['months'],review['disagreements'],review['account_pass'])==(0,False,48,2,[])
        assert all(digest(qqqm_hk.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_qqqm_hk_signal']=qqqm_hk
        current_work['owners'].insert(0,dict(name='美股 · QQQM港股訊號對照',status='snapshot',task=review['site_summary']))
    hk_qqq=MINING/'hk-03455-source-20261130-v1113/RESEARCH-GATE-v1.json'
    if hk_qqq.exists():
        review=read(hk_qqq)
        assert (review['orders'],review['new_forward'],review['session_count'],review['official_actions'],review['account_pass'])==(0,False,434,7,[])
        assert all(digest(hk_qqq.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03455_source']=hk_qqq
        current_work['owners'].insert(0,dict(name='港股 · 03455本地成交與分派',status='snapshot',task=review['site_summary']))
    credit_qqqm=MINING/'us-high-yield-oas-qqqm-20261130-v1114/RESEARCH-GATE-v1.json'
    if credit_qqqm.exists():
        review=read(credit_qqqm)
        assert (review['orders'],review['new_forward'],review['total'],review['held'],review['account_pass'])==(0,False,23,12,[])
        assert all(digest(credit_qqqm.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_high_yield_oas_qqqm']=credit_qqqm
        current_work['owners'].insert(0,dict(name='美股 · 信用利差與QQQM',status='snapshot',task=review['site_summary']))
    reserve_risk=MINING/'us-spym-hkd-reserve-risk-20261130-v1115/RESEARCH-GATE-v1.json'
    if reserve_risk.exists():
        review=read(reserve_risk)
        assert (review['orders'],review['new_forward'],review['accounts'])==(0,False,12)
        assert all(digest(reserve_risk.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_spym_hkd_reserve_risk']=reserve_risk
        current_work['owners'].insert(0,dict(name='港美 · 半額SPYM與港元貨幣基金風險',status='snapshot',task=review['site_summary']))
    mm_carry=MINING/'hk-us-money-fund-carry-20261130-v1116/RESEARCH-GATE-v1.json'
    if mm_carry.exists():
        review=read(mm_carry)
        assert (review['orders'],review['new_forward'],review['windows'],review['target_usd'])==(0,False,12,0)
        assert all(digest(mm_carry.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_us_money_fund_carry']=mm_carry
        current_work['owners'].insert(0,dict(name='港美 · 貨幣基金換匯利差',status='snapshot',task=review['site_summary']))
    peak_distance=MINING/'us-ivv-peak-distance-20261130-v1117/RESEARCH-GATE-v1.json'
    if peak_distance.exists():
        review=read(peak_distance)
        assert (review['orders'],review['new_forward'],review['months'],review['pass_screen'])==(0,False,36,False)
        assert all(digest(peak_distance.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_ivv_peak_distance']=peak_distance
        current_work['owners'].insert(0,dict(name='美股 · IVV距前高月度門檻',status='snapshot',task=review['site_summary']))
    vig_reserve=MINING/'us-vig-paid-reserve-20261130-v1118/RESEARCH-GATE-v1.json'
    if vig_reserve.exists():
        review=read(vig_reserve)
        assert (review['orders'],review['new_forward'],review['cases'],review['pass_capitals'])==(0,False,384,[])
        assert all(digest(vig_reserve.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_vig_paid_reserve']=vig_reserve
        current_work['owners'].insert(0,dict(name='港美 · VIG紅利增長與貨基',status='snapshot',task=review['site_summary']))
    vig_matched=MINING/'us-vig-spym-matched-exposure-20261130-v1119/RESEARCH-GATE-v1.json'
    if vig_matched.exists():
        review=read(vig_matched)
        assert (review['orders'],review['new_forward'],review['pairs'],review['both_brackets'])==(0,False,12,9)
        assert all(digest(vig_matched.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_vig_spym_matched_exposure']=vig_matched
        current_work['owners'].insert(0,dict(name='美股 · VIG與SPYM同投入',status='snapshot',task=review['site_summary']))
    anfci=MINING/'us-anfci-equity-20261130-v1120/RESEARCH-GATE-v1.json'
    if anfci.exists():
        review=read(anfci)
        assert (review['orders'],review['new_forward'],review['months'],review['pass_screen'],review['revision_flips'])==(0,False,48,False,4)
        assert all(digest(anfci.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_anfci_equity']=anfci
        current_work['owners'].insert(0,dict(name='美股 · ANFCI金融條件防禦',status='snapshot',task=review['site_summary']))
    bill_annual=MINING/'hk-03440-annual-entry-20261130-v1121/RESEARCH-GATE-v1.json'
    if bill_annual.exists():
        review=read(bill_annual)
        assert (review['orders'],review['new_forward'],review['anchors'],review['hold_sessions'])==(0,False,215,252)
        assert all(digest(bill_annual.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03440_annual_entry']=bill_annual
        current_work['owners'].insert(0,dict(name='港股 · 03440約一年持有',status='snapshot',task=review['site_summary']))
    bill_risk=MINING/'hk-03440-annual-risk-20261130-v1122/RESEARCH-GATE-v1.json'
    if bill_risk.exists():
        review=read(bill_risk)
        assert (review['orders'],review['new_forward'],review['accounts'],review['daily_marks'])==(0,False,382,96288)
        assert all(digest(bill_risk.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03440_annual_risk']=bill_risk
        current_work['owners'].insert(0,dict(name='港股 · 03440一年逐日回撤',status='snapshot',task=review['site_summary']))
    bill_execution=MINING/'hk-03440-annual-execution-20261130-v1123/RESEARCH-GATE-v1.json'
    if bill_execution.exists():
        review=read(bill_execution)
        assert (review['orders'],review['new_forward'],review['accounts'])==(0,False,382)
        assert all(digest(bill_execution.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03440_annual_execution']=bill_execution
        current_work['owners'].insert(0,dict(name='港股 · 03440一年成交價壓力',status='snapshot',task=review['site_summary']))
    dividend_entry=MINING/'hk-03070-income-entry-20261130-v1124/RESEARCH-GATE-v1.json'
    if dividend_entry.exists():
        review=read(dividend_entry)
        assert (review['orders'],review['new_forward'],review['qualified_openings'])==(0,False,7)
        assert all(digest(dividend_entry.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03070_income_entry']=dividend_entry
        current_work['owners'].insert(0,dict(name='港股 · 03070整手與開盤資格',status='snapshot',task=review['site_summary']))
    dividend_replay=MINING/'hk-03070-annual-replay-20261130-v1125/RESEARCH-GATE-v1.json'
    if dividend_replay.exists():
        review=read(dividend_replay)
        assert (review['orders'],review['new_forward'],review['scored_years'])==(0,False,3)
        assert all(digest(dividend_replay.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_03070_annual_replay']=dividend_replay
        current_work['owners'].insert(0,dict(name='港股 · 03070年度半倉費後回放',status='snapshot',task=review['site_summary']))
    miner_margin=MINING/'us-gold-oil-miner-margin-20261130-v1126/RESEARCH-GATE-v1.json'
    if miner_margin.exists():
        review=read(miner_margin)
        assert (review['orders'],review['new_forward'],review['later_scored'],review['quarters'])==(0,False,False,32)
        assert all(digest(miner_margin.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_gold_oil_miner_margin']=miner_margin
        current_work['owners'].insert(0,dict(name='美股 · 金油變化與金礦股',status='snapshot',task=review['site_summary']))
    miner_wallet=MINING/'us-gold-oil-small-wallet-20261130-v1127/RESEARCH-GATE-v1.json'
    if miner_wallet.exists():
        review=read(miner_wallet)
        assert (review['orders'],review['new_forward'],review['later_scored'],review['accounts'])==(0,False,False,48)
        assert all(digest(miner_wallet.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_gold_oil_small_wallet']=miner_wallet
        current_work['owners'].insert(0,dict(name='美股 · 金油小額費後回放',status='snapshot',task=review['site_summary']))
    yen_hedge=MINING/'us-yen-matched-equity-hedge-20261130-v1128/RESEARCH-GATE-v1.json'
    if yen_hedge.exists():
        review=read(yen_hedge)
        assert (review['orders'],review['new_forward'],review['later_scored'],review['quarters'])==(0,False,False,11)
        assert all(digest(yen_hedge.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_yen_matched_equity_hedge']=yen_hedge
        current_work['owners'].insert(0,dict(name='美股 · 日本股票日元對沖擇時',status='snapshot',task=review['site_summary']))
    order_inventory=MINING/'us-manufacturing-order-inventory-20261130-v1129/RESEARCH-GATE-v1.json'
    if order_inventory.exists():
        review=read(order_inventory)
        assert (review['orders'],review['new_forward'],review['later_scored'],review['quarters'])==(0,False,False,12)
        assert all(digest(order_inventory.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_manufacturing_order_inventory']=order_inventory
        current_work['owners'].insert(0,dict(name='美股 · 製造訂單與庫存',status='snapshot',task=review['site_summary']))
    auction_duration=MINING/'us-auction-quarter-duration-20261130-v1130/RESEARCH-GATE-v1.json'
    if auction_duration.exists():
        review=read(auction_duration)
        assert (review['orders'],review['new_forward'],review['later_scored'],review['auctions'])==(0,False,False,42)
        assert all(digest(auction_duration.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_auction_quarter_duration']=auction_duration
        current_work['owners'].insert(0,dict(name='美股 · 國債拍賣與季度久期',status='snapshot',task=review['site_summary']))
    auction_wallet=MINING/'us-auction-duration-cash-wallet-20261130-v1131/RESEARCH-GATE-v1.json'
    if auction_wallet.exists():
        review=read(auction_wallet)
        assert (review['orders'],review['new_forward'],review['later_scored'],review['accounts'])==(0,False,False,384)
        assert all(digest(auction_wallet.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_auction_duration_cash_wallet']=auction_wallet
        current_work['owners'].insert(0,dict(name='美股 · 拍賣久期費後整股帳',status='snapshot',task=review['site_summary']))
    auction_holdout=MINING/'us-auction-duration-history-holdout-20261130-v1132/RESEARCH-GATE-v1.json'
    if auction_holdout.exists():
        review=read(auction_holdout)
        assert (review['orders'],review['new_forward'],review['history_scored'],review['accounts'])==(0,False,True,864)
        assert all(digest(auction_holdout.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_auction_duration_history_holdout']=auction_holdout
        current_work['owners'].insert(0,dict(name='美股 · 拍賣久期2022–25後段',status='snapshot',task=review['site_summary']))
    small_vol=MINING/'us-rvx-vix-size-quarter-20261130-v1133/RESEARCH-GATE-v1.json'
    if small_vol.exists():
        review=read(small_vol)
        assert (review['orders'],review['new_forward'],review['later_scored'],review['quarters'])==(0,False,False,16)
        assert all(digest(small_vol.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_rvx_vix_size_quarter']=small_vol
        current_work['owners'].insert(0,dict(name='美股 · 大小盤隱含波動差',status='snapshot',task=review['site_summary']))
    nov30_opening=MINING/'hk-nov30-paper-opening-20261130-v1134/RESEARCH-GATE-v1.json'
    if nov30_opening.exists():
        review=read(nov30_opening)
        assert (review['orders'],review['paper_open_cases'],review['completed_blocks'])==(0,18,0)
        assert all(digest(nov30_opening.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_nov30_paper_opening']=nov30_opening
        current_work['owners'].insert(0,dict(name='港股 · 11/30回購紙面入場',status='snapshot',task=review['site_summary']))
    buyback_close=MINING/'hk-buyback-first-close-20261130-v1135/RESEARCH-GATE-v1.json'
    if buyback_close.exists():
        review=read(buyback_close)
        assert (review['orders'],review['new_forward'],review['accounts'])==(0,False,18)
        assert all(digest(buyback_close.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_buyback_first_close']=buyback_close
        current_work['owners'].insert(0,dict(name='港股 · 回購紙面首日收盤準備',status='snapshot',task=review['site_summary']))
    buyback_ledger=MINING/'hk-buyback-first-block-ledger-20261130-v1136/RESEARCH-GATE-v1.json'
    if buyback_ledger.exists():
        review=read(buyback_ledger)
        assert (review['orders'],review['new_forward'],review['accounts'])==(0,False,18)
        assert all(digest(buyback_ledger.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['hk_buyback_first_block_ledger']=buyback_ledger
        current_work['owners'].insert(0,dict(name='港股 · 回購首區塊逐日帳',status='snapshot',task=review['site_summary']))
    sector_volume=MINING/'us-new-mechanism-20261130-v1137/RESEARCH-GATE-v1.json'
    if sector_volume.exists():
        review=read(sector_volume)
        assert (review['orders'],review['new_forward'],review['holdout_scored'],review['development_months'])==(0,False,False,44)
        assert all(digest(sector_volume.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_sector_abnormal_volume']=sector_volume
        current_work['owners'].insert(0,dict(name='美股 · 行業ETF異常成交量',status='snapshot',task=review['site_summary']))
    sector_volume_attribution=MINING/'us-sector-volume-source-attribution-20261130-v1140/RESEARCH-GATE-v1.json'
    if sector_volume_attribution.exists():
        review=read(sector_volume_attribution)
        assert (review['orders'],review['new_forward'],review['disputed_months'])==(0,False,2)
        assert all(digest(sector_volume_attribution.parent/name)==expected for name,expected in review['pins'].items())
        extra_sources['us_sector_volume_source_attribution']=sector_volume_attribution
        current_work['owners'].insert(0,dict(name='美股 · 放量雙源分歧歸因',status='snapshot',task=review['site_summary']))
    mechanism_release = (
        ('us_aud_jpy_quarter', 'us-next-mechanism-20261130-v1138', '美股 · 澳元兌日元季度擇時', 'development_samples', 11),
        ('hk_hsi_expiry_reversal', 'hk-next-mechanism-20261130-v1139', '港股 · 恆指季度期貨到期後反轉', 'pairs', 7),
    )
    for key, directory, name, count_field, samples in mechanism_release:
        gate = MINING/directory/'RESEARCH-GATE-v1.json'
        if gate.exists():
            review=read(gate)
            assert (review['orders'],review['new_forward'],review[count_field])==(0,False,samples)
            assert all(digest(gate.parent/file)==expected for file,expected in review['pins'].items())
            extra_sources[key]=gate
            current_work['owners'].insert(0,dict(name=name,status='snapshot',task=review['site_summary']))
    treasury_coverage=MINING/'hk-03440-annual-coverage-20261130-v1143/RESEARCH-GATE-v1.json'
    if treasury_coverage.exists():
        review=read(treasury_coverage)
        assert (review['orders'],review['new_forward'],review['windows'])==(0,False,13)
        assert all(digest(treasury_coverage.parent/file)==expected for file,expected in review['pins'].items())
        extra_sources['hk_03440_annual_coverage']=treasury_coverage
        current_work['owners'].insert(0,dict(name='港股 · 03440歷史覆蓋與競價容量',status='snapshot',task=review['site_summary']))
    maturity_case=MINING/'us-next-mechanism-20261130-v1141/WEBSITE-GATE-v1.json'
    if maturity_case.exists():
        review=read(maturity_case)
        assert (review['orders'],review['new_forward'],review['events'])==(0,False,1)
        assert all(digest(maturity_case.parent/file)==expected for file,expected in review['pins'].items())
        extra_sources['us_term_bond_case']=maturity_case
        current_work['owners'].insert(0,dict(name='美股 · 目標到期債券ETF',status='snapshot',task=review['site_summary']))
    director_clock=MINING/'hk-next-mechanism-20261130-v1142/RESEARCH-GATE-v1.json'
    if director_clock.exists():
        review=read(director_clock)
        assert (review['orders'],review['new_forward'],review['historical_daily_publication_dates_verified'])==(0,False,0)
        assert all(digest(director_clock.parent/file)==expected for file,expected in review['pins'].items())
        extra_sources['hk_director_publication_clock']=director_clock
        current_work['owners'].insert(0,dict(name='港股 · 董事個人買入公布日',status='snapshot',task=review['site_summary']))
    maturity_wallet=MINING/'us-next-mechanism-20261130-v1141/WEBSITE-COST-GATE-v1.json'
    if maturity_wallet.exists():
        review=read(maturity_wallet)
        assert (review['orders'],review['new_forward'],review['scenarios'])==(0,False,48)
        assert all(digest(maturity_wallet.parent/file)==expected for file,expected in review['pins'].items())
        extra_sources['us_term_bond_case_wallet']=maturity_wallet
        current_work['owners'].insert(0,dict(name='美股 · 到期債券整股成本',status='snapshot',task=review['site_summary']))
    fx_attribution=MINING/'us-term-bond-fx-attribution-20261130-v1146/RESEARCH-GATE-v1.json'
    if fx_attribution.exists():
        review=read(fx_attribution)
        assert (review['orders'],review['new_forward'],review['cases'])==(0,False,12)
        assert all(digest(fx_attribution.parent/file)==expected for file,expected in review['pins'].items())
        extra_sources['us_term_bond_fx_attribution']=fx_attribution
        current_work['owners'].insert(0,dict(name='美股 · 到期債券換匯歸因',status='snapshot',task=review['site_summary']))
    new_development = (
        ('us_inventory_sales_rank', 'us-next-mechanism-20261130-v1144', '美股 · 銷售與存貨增速差', 11),
        ('hk_a_share_holiday_reopen', 'hk-next-mechanism-20261130-v1145', '港股 · 內地長假後A股ETF', 10),
    )
    for key, directory, name, samples in new_development:
        gate = MINING/directory/'WEBSITE-GATE-v1.json'
        if gate.exists():
            review=read(gate)
            assert (review['orders'],review['new_forward'],review['samples'])==(0,False,samples)
            assert all(digest(gate.parent/file)==expected for file,expected in review['pins'].items())
            extra_sources[key]=gate
            current_work['owners'].insert(0,dict(name=name,status='snapshot',task=review['site_summary']))
    next_research = (
        ('us_tip_gldm_defense', 'us-next-mechanism-20261130-v1147', '美股 · 通脹保值債與黃金配置', 192),
        ('hk_gold_real_yield', 'hk-next-mechanism-20261130-v1148', '港股 · 實質利率與黃金', 11),
        ('hk_03053_second_book', 'hk-03053-second-capacity-window-20261130-v1149', '港股 · 03053第二次盘口', 5),
    )
    for key, directory, name, checks in next_research:
        gate = MINING/directory/'WEBSITE-GATE-v1.json'
        if gate.exists():
            review=read(gate)
            assert (review['orders'],review['new_forward'],review['checks'])==(0,False,checks)
            assert all(digest(gate.parent/file)==expected for file,expected in review['pins'].items())
            extra_sources[key]=gate
            current_work['owners'].insert(0,dict(name=name,status='snapshot',task=review['site_summary']))
    current_development = (
        ('us_nasdaq_annual_additions', 'us-next-mechanism-20261130-v1150', '美股 · 納指年度調整新增股'),
        ('hk_gold_tech_rebalance', 'hk-next-mechanism-20261130-v1151', '港股 · 恆科黃金整手再平衡'),
        ('hk_03053_durable_proof', 'hk-03053-capacity-proof-20261130-v1152', '港股 · 03053盘口封存檢查'),
    )
    for key, directory, name in current_development:
        gate = MINING/directory/'WEBSITE-GATE-v1.json'
        if gate.exists():
            review=read(gate)
            assert (review['orders'],review['new_forward'])==(0,False)
            assert all(digest(gate.parent/file)==expected for file,expected in review['pins'].items())
            extra_sources[key]=gate
            current_work['owners'].insert(0,dict(name=name,status='snapshot',task=review['site_summary']))
    capture_readiness=MINING/'hk-03053-capture-readiness-20261130-v1155/WEBSITE-GATE-v1.json'
    if capture_readiness.exists():
        review=read(capture_readiness)
        assert (review['orders'],review['new_forward'],review['windows'])==(0,False,10)
        assert all(digest(capture_readiness.parent/file)==expected for file,expected in review['pins'].items())
        windows=read(capture_readiness.parent/'WINDOWS-v1.json')
        assert len(windows)==len({row['id'] for row in windows})==review['windows']
        assert all(datetime.fromisoformat(row['from']) < datetime.fromisoformat(row['until']) for row in windows)
        current_work['capture_windows']=windows
        for key, folder, title in (
            ('us_january_sector_losses', 'us-next-mechanism-20261130-v1153', '美股 · 虧損行業一月反彈'),
            ('hk_03033_overnight', 'hk-next-mechanism-20261130-v1154', '港股 · 恆科隔夜與盤中分歧'),
        ):
            gate=MINING/folder/'WEBSITE-GATE-v1.json'
            if gate.exists():
                result=read(gate)
                assert (result['orders'],result['new_forward'])==(0,False)
                assert all(digest(gate.parent/file)==expected for file,expected in result['pins'].items())
                extra_sources[key]=gate
                current_work['owners'].insert(0,dict(name=title,status='snapshot',task=result['site_summary']))
        extra_sources['hk_03053_capture_readiness']=capture_readiness
        current_work['owners'].insert(0,dict(name='港股 · 下一輪取證日曆',status='snapshot',task=review['site_summary']))
    january_wallet=MINING/'us-next-mechanism-20261130-v1156/WEBSITE-GATE-v1.json'
    if january_wallet.exists():
        review=read(january_wallet)
        assert (review['orders'],review['new_forward'],review['cases'],review['positive'])==(0,False,24,0)
        assert all(digest(january_wallet.parent/file)==expected for file,expected in review['pins'].items())
        extra_sources['us_january_sector_costs']=january_wallet
        current_work['owners'].insert(0,dict(name='美股 · 一月反彈整股費後',status='snapshot',task=review['site_summary']))
    last_batch = (
        ('us_forward_split_event', 'us-next-mechanism-20261130-v1157', '美股 · 正向拆股事件'),
        ('hk_dividend_reinvest', 'hk-next-mechanism-20261130-v1158', '港股 · 03110分派整手再投資'),
        ('hk_buyback_open_attribution', 'hk-buyback-first-mark-attribution-20261130-v1159', '港股 · 回購首日收益歸因'),
        ('hk_03086_auction_seal', 'hk-03086-static-capture-seal-20261130-v1160', '港股 · 03086靜持競價取證'),
    )
    for key, folder, title in last_batch:
        gate=MINING/folder/'WEBSITE-GATE-v1.json'
        if not gate.exists():
            continue
        result=read(gate)
        assert (result['orders'],result['new_forward'])==(0,False)
        assert all(digest(gate.parent/file)==expected for file,expected in result['pins'].items())
        extra_sources[key]=gate
        current_work['owners'].insert(0,dict(name=title,status='snapshot',task=result['site_summary']))
        if key=='hk_03086_auction_seal':
            window=read(gate.parent/'WINDOW-v1.json')
            windows=[*current_work['capture_windows'],window]
            assert len(windows)==len({row['id'] for row in windows})==11
            assert datetime.fromisoformat(window['from'])<datetime.fromisoformat(window['until'])
            current_work['capture_windows']=sorted(windows,key=lambda row:row['from'])
    close_batch = (
        ('hk_03110_reinvest_later', 'hk-03110-reinvest-later-20261130-v1161', '港股 · 03110復投2026復核'),
        ('us_avuv_static_development', 'us-next-mechanism-20261130-v1162', '美股 · AVUV三分一配置'),
        ('hk_03110_reinvest_auction_source', 'hk-03110-reinvest-auction-source-20261130-v1164', '港股 · 03110歷史競價原件'),
        ('us_avuv_static_later', 'us-avuv-static-later-20261130-v1165', '美股 · AVUV後段三檔'),
        ('hk_nov30_close_sequence', 'hk-nov30-close-sequence-20261130-v1163', '港股 · 11月30日盤後取證'),
    )
    for key, folder, title in close_batch:
        gate=MINING/folder/'WEBSITE-GATE-v1.json'
        if gate.exists():
            result=read(gate)
            assert (result['orders'],result['new_forward'])==(0,False)
            assert all(digest(gate.parent/file)==expected for file,expected in result['pins'].items())
            extra_sources[key]=gate
            current_work['owners'].insert(0,dict(name=title,status='snapshot',task=result['site_summary']))
    avuv_hurdle=MINING/'us-avuv-distribution-hurdle-20261130-v1166/WEBSITE-GATE-v1.json'
    if avuv_hurdle.exists():
        review=read(avuv_hurdle)
        assert (review['orders'],review['new_forward'],review['cases'])==(0,False,6)
        assert all(digest(avuv_hurdle.parent/file)==expected for file,expected in review['pins'].items())
        extra_sources['us_avuv_distribution_hurdle']=avuv_hurdle
        current_work['owners'].insert(0,dict(name='美股 · AVUV分派追平門檻',status='snapshot',task=review['site_summary']))
    cash_rate_ref=MINING/'us-avuv-tbill-opportunity-20261130-v1169/WEBSITE-GATE-v1.json'
    if cash_rate_ref.exists():
        review=read(cash_rate_ref)
        assert (review['orders'],review['new_forward'],review['cases'])==(0,False,12)
        assert all(digest(cash_rate_ref.parent/file)==expected for file,expected in review['pins'].items())
        extra_sources['us_avuv_tbill_opportunity']=cash_rate_ref
        current_work['owners'].insert(0,dict(name='美股 · AVUV有息現金對照',status='snapshot',task=review['site_summary']))
    avuv_evidence_updates = (
        ('hk_pmi_order_inventory', 'hk-next-mechanism-20261130-v1168', '港股 · 訂單庫存與02823'),
        ('us_avuv_distribution_sources', 'us-avuv-distribution-source-20261130-v1167', '美股 · AVUV分派原件'),
        ('us_avuv_equal_spend', 'us-avuv-same-invested-basis-20261130-v1170', '美股 · AVUV同實付對照'),
        ('us_avuv_confirmed_amount_sensitivity', 'us-avuv-confirmed-amount-sensitivity-20261130-v1171', '美股 · AVUV分派費敏感度'),
        ('us_avuv_distribution_components', 'us-avuv-distribution-components-20261130-v1172', '美股 · AVUV九月分派組件'),
        ('us_avuv_idle_matched_cash', 'us-avuv-idle-matched-cash-20261130-v1173', '美股 · AVUV閒置美元同口徑'),
        ('us_avuv_early_distributions', 'us-avuv-early-distribution-archive-20261130-v1175', '美股 · AVUV早期分派來源'),
        ('hk_hkma_curve_steepening', 'hk-hkma-curve-steepening-20261130-v1174', '港股 · 金管局票據利差'),
        ('forward_precision_planning', 'forward-precision-planning-20261130-v1178', '前向 · 獨立樣本精度'),
        ('hk_03110_post_payment_effect', 'hk-next-mechanism-20261130-v1176', '港股 · 03110派息後回流'),
        ('us_pkw_net_buyback_hold', 'us-next-mechanism-20261130-v1177', '美股 · PKW淨回購持有'),
        ('us_bank_stress_disclosure', 'us-next-mechanism-20261130-v1180', '美股 · 銀行壓測結果'),
        ('hk_03070_matched_cash', 'hk-03070-matched-cash-20261130-v1181', '港股 · 03070有息現金對照'),
        ('hk_03110_coverage_quality', 'hk-next-mechanism-20261130-v1179', '港股 · 03110分派覆蓋'),
        ('us_angl_credit_rotation', 'us-next-mechanism-20261130-v1183', '美股 · 降級債壓力後持有'),
        ('hk_03110_coverage_fund', 'hk-03110-coverage-cash-20261130-v1184', '港股 · 03110分派覆蓋現金對照'),
        ('hk_03110_coverage_holdout', 'hk-03110-coverage-holdout-20261130-v1182', '港股 · 03110分派覆蓋留存期'),
        ('us_angl_issuer_cash', 'us-angl-issuer-cash-20261130-v1188', '美股 · ANGL發行人分派'),
        ('us_angl_threshold_audit', 'us-angl-threshold-audit-20261130-v1186', '美股 · ANGL臨界信號複核'),
        ('hk_03110_liquidity_concentration', 'hk-next-mechanism-20261130-v1187', '港股 · 03110成交集中度'),
        ('us_angl_holdout', 'us-angl-holdout-20261130-v1185', '美股 · ANGL留存期'),
        ('us_cms_humana_revision', 'us-next-mechanism-20261130-v1190', '美股 · Humana政策支付'),
        ('hk_03110_volume_stress', 'hk-03110-volume-entry-stress-20261130-v1191', '港股 · 03110限價壓力'),
        ('hk_03110_volume_cash', 'hk-03110-volume-cash-20261130-v1192', '港股 · 03110成交因子現金對照'),
        ('hk_03110_volume_holdout', 'hk-03110-volume-holdout-20261130-v1189', '港股 · 03110成交集中度留存期'),
        ('hk_hkex_short_turnover', 'hk-next-mechanism-20261130-v1194', '港股 · 交易所市場沽空比例'),
        ('us_hum_xlv_exposure', 'us-hum-xlv-exposure-20261130-v1195', '美股 · HUM和XLV投入敞口'),
        ('us_hum_cms_holdout', 'us-hum-cms-holdout-20261130-v1193', '美股 · HUM醫保事件留存期'),
        ('us_xar_aerospace_static', 'us-next-mechanism-20261130-v1196', '美股 · XAR航空國防靜持'),
        ('hk_03033_ipo_share', 'hk-next-mechanism-20261130-v1197', '港股 · 03033募資佔比'),
        ('us_aor_balanced_static', 'us-aor-balanced-static-20261130-v1198', '美股 · AOR股債靜持'),
        ('hk_03033_vcm_cluster', 'hk-next-mechanism-20261130-v1199', '港股 · 恒科冷靜期擴散'),
        ('us_aor_cost_bridge', 'us-aor-cost-bridge-20261130-v1201', '美股 · AOR費用與分派'),
        ('us_moat_development', 'us-next-mechanism-20261130-v1200', '美股 · MOAT開發期'),
        ('us_moat_holdout', 'us-moat-holdout-20261130-v1202', '美股 · MOAT保留期'),
        ('hk_03081_hstech_drawdown', 'hk-next-mechanism-20261130-v1203', '港股 · 恒科回撤與黃金'),
        ('us_mna_merger_spread', 'us-next-mechanism-20261130-v1204', '美股 · MNA併購價差'),
        ('us_amlp_midstream', 'us-midstream-cashflow-20261130-v1205', '美股 · AMLP管道現金流'),
        ('hk_03033_leader_breadth', 'hk-next-mechanism-20261130-v1206', '港股 · 恒科龍頭背離'),
        ('us_pawn_credit_standards', 'us-next-mechanism-20261130-v1207', '美股 · 信用收緊與典當'),
        ('us_avdv_geographic_transfer', 'us-avdv-geographic-transfer-20261130-v1208', '美股 · AVDV非美小盤價值'),
        ('us_pawn_signal_coverage', 'us-pawn-signal-coverage-20261130-v1209', '美股 · 典當訊號留存覆蓋'),
        ('us_hrb_tax_season', 'us-next-mechanism-20261130-v1211', '美股 · HRB報稅旺季'),
        ('us_csd_spin_recovery', 'us-spin-recovery-20261130-v1212', '美股 · CSD分拆股修復'),
        ('hk_option_premium_ratio', 'hk-next-mechanism-20261130-v1210', '港股 · 認沽與認購權利金'),
        ('hk_02823_jump_volatility', 'hk-next-mechanism-20261130-v1213', '港股 · 02823跳躍波動'),
        ('us_cf_corn_planting', 'us-next-mechanism-20261130-v1214', '美股 · CF玉米播種意向'),
        ('us_itb_mortgage_cost', 'us-itb-mortgage-cost-20261130-v1215', '美股 · ITB房貸利率'),
        ('us_itb_mortgage_holdout', 'us-itb-mortgage-holdout-20261130-v1217', '美股 · ITB房貸利率保留期'),
        ('hk_02823_futures_interest', 'hk-next-mechanism-20261130-v1218', '港股 · 期指未平倉比例'),
        ('us_ba_deliveries', 'us-next-mechanism-20261130-v1219', '美股 · 波音半年交機量'),
        ('us_emb_relative', 'us-emb-sovereign-relative-20261130-v1220', '美股 · EMB相對抛售修復'),
        ('hk_02823_limit_sensitivity', 'hk-02823-limit-sensitivity-20261130-v1221', '港股 · 02823限價情境'),
        ('hk_02823_interest_source_bridge', 'hk-02823-interest-source-bridge-20261130-v1224', '港股 · 02823月報接續'),
        ('us_xrt_holiday_sales', 'us-next-mechanism-20261130-v1223', '美股 · XRT假日銷售'),
        ('hk_02823_dtop_holdout', 'hk-02823-interest-dtop-20261130-v1225', '港股 · 02823留存費後'),
        ('hk_02823_2026_blind', 'hk-02823-2026-blind-20261130-v1226', '港股 · 02823季末訊號'),
        ('hk_02823_paid_reserve', 'hk-02823-paid-reserve-20261130-v1227', '港股 · 02823計息儲備'),
        ('hk_02823_2026_closed_cycle', 'hk-02823-2026-historical-20261130-v1228', '港股 · 02823 2026已完結一輪'),
        ('hk_02823_pre_observation', 'hk-02823-forward-registration-20261130-v1229', '港股 · 02823前向預登記'),
        ('hk_02823_forward_sample_bound', 'hk-02823-forward-sample-bound-20261130-v1232', '港股 · 02823可完成的交易輪數'),
        ('hk_03110_land_registration', 'hk-land-registration-demand-20261130-v1230', '港股 · 住宅登記量與03110'),
        ('us_xbi_fda_novel_count', 'us-next-mechanism-20261130-v1231', '美股 · FDA新藥獲批與XBI'),
        ('dec01_paper_recovery', 'dec01-paper-recovery-20261201-v1233', '前向 · 12月1日取證與缺口'),
        ('hk_03110_close_range', 'hk-03110-close-range-20261201-v1234', '港股 · 03110日內收盤位置'),
        ('us_bond_nov30_source_gap', 'us-short-credit-nov30-source-check-20261201-v1236', '美股 · VCSH／VGSH行情缺口'),
        ('sgov_cash_through_nov30', 'us-sgov-cash-through-nov30-20261201-v1237', '美股 · SGOV月末現金連續性'),
        ('us_vti_month_end_drift', 'us-next-mechanism-20261201-v1235', '美股 · 股債偏離與VTI月末回補'),
        ('hk_03110_daily_tail_divergence', 'hk-03110-daily-tail-divergence-20261201-v1239', '港股 · 03110四週漲跌背離'),
        ('hk_03086_late_month_end', 'hk-03086-late-month-end-20261201-v1240', '港股 · 03086月末收盤補核'),
        ('us_jets_fuel_spread', 'us-next-mechanism-20261201-v1238', '美股 · 航煤價差與JETS'),
        ('hk_a50_peer_turnover_share', 'hk-a50-peer-turnover-share-20261201-v1242', '港股 · A50同指數ETF相對成交份額'),
        ('us_an_car_price_sales', 'us-next-mechanism-20261201-v1241', '美股 · 新車價量與AutoNation'),
        ('us_vti_timing_fee_attribution', 'us-vti-month-end-fee-attribution-20261201-v1243', '美股 · VTI月末費率與入場時點'),
        ('us_rhi_hires_gap', 'us-next-mechanism-20261201-v1244', '美股 · 職位空缺與實際招聘'),
        ('hk_a50_asymmetric_beta', 'hk-a50-dividend-asymmetric-beta-20261201-v1245', '港股 · 02823上下行聯動'),
        ('hk_02823_duration_placebo', 'hk-02823-duration-placebo-20261201-v1246', '港股 · 02823同持倉長度對照'),
        ('us_o_monthly_dividend_event', 'us-next-mechanism-20261201-v1248', '美股 · Realty Income月息調升'),
        ('hk_a50_asymmetric_beta_early', 'hk-a50-asymmetric-beta-early-20261201-v1247', '港股 · 02823聯動早期驗證'),
        ('hk_a50_asymmetric_beta_cost', 'hk-a50-asymmetric-beta-cost-diagnostic-20261201-v1249', '港股 · 02823聯動扣費與成交邊界'),
        ('hk_hsi_effective_spillover', 'hk-hsi-effective-spillover-20261201-v1250', '港股 · 恒指調倉生效後外溢'),
        ('us_bdc_nav_discount', 'us-next-mechanism-20261201-v1251', '美股 · BDC賬面折價與入場'),
        ('sgov_original_source_revisions', 'us-sgov-original-source-revisions-20261201-v1252', '美股 · SGOV原賬來源障礙'),
        ('hk_mainboard_turnover_risk', 'hk-mainboard-turnover-risk-20261201-v1253', '港股 · 主板成交額與03110風險'),
        ('us_bdc_nav_absolute_discount', 'us-bdc-absolute-discount-diagnostic-20261201-v1255', '美股 · BDC實際NAV折價'),
        ('us_cwb_bil_half', 'us-next-mechanism-20261201-v1254', '美股 · 可轉債與短債半倉'),
        ('us_cwb_bil_one_third', 'us-cwb-bil-one-third-20261201-v1256', '美股 · 三分之一可轉債與短債'),
        ('hk_a50_highdiv_allocation', 'hk-a50-highdiv-equity-diversification-20261201-v1258', '港股 · A50與高息等額組合'),
        ('us_cwb_funded', 'us-cwb-funded-20261201-v1257', '美股 · 可轉債與短債整股費後'),
        ('us_vti_bil_candidate', 'us-cwb-funded-control-check-20261201-v1259', '美股 · 寬基加短債整股對照'),
        ('us_vti_bil_holdout', 'us-vti-bil-holdout-20261201-v1260', '美股 · 寬基短債留存檢驗'),
        ('us_vti_bil_registration', 'us-vti-bil-forward-registration-20261201-v1261', '美股 · 寬基短債紙面預登記'),
        ('us_reinsurance_renewal', 'us-next-mechanism-20261201-v1262', '美股 · 再保險續約後表現'),
        ('dec01_paper_intake', 'dec01-paper-intake-20261201-v1263', '前向 · 首場意向與短債缺證'),
        ('us_home_retail_open_asr', 'us-next-mechanism-20261201-v1265', '美股 · 建材零售加速回購'),
        ('us_vti_bil_close_evidence', 'us-vti-bil-close-evidence-20261201-v1264', '前向 · 收盤競價取證'),
        ('hk_efb_relative_tenor_demand', 'hk-next-mechanism-20261201-v1267', '港股 · 外匯基金票據期限需求'),
        ('us_dec01_distribution_entitlement', 'us-dec01-distribution-bridge-20261201-v1266', '前向 · 12月1日分派歸屬'),
        ('us_vti_bil_drift_drawdown', 'us-vti-bil-drawdown-attribution-20261201-v1269', '美股 · 寬基短債持倉漂移'),
        ('us_share_class_vote_liquidity', 'us-next-mechanism-20261201-v1268', '美股 · 股東會與雙類股'),
        ('hk_mainboard_avg_trade_size', 'hk-next-mechanism-20261201-v1271', '港股 · 主板單筆成交額'),
        ('us_vti_bil_monthly_trim', 'us-vti-bil-monthly-trim-20261201-v1270', '美股 · 寬基短債月末減倉'),
        ('us_ewj_tokyo_holiday_resume', 'us-next-mechanism-20261201-v1272', '美股 · 日本休市後ETF'),
        ('us_vti_bil_prior_live_probe', 'us-etf-prior-close-preflight-20261201-v1273', '前向 · 雙源前收與競價逐筆'),
        ('hk_02823_exdate_continuation', 'hk-next-mechanism-20261201-v1275', '港股 · A50除息後延續'),
        ('us_vti_bil_futu_close_feasibility', 'us-vti-bil-futu-close-feasibility-20261201-v1274', '前向 · 富途收盤訂單可行性'),
        ('us_vti_bil_opening_limit', 'us-vti-bil-opening-limit-20261201-v1276', '美股 · 普通限價開盤情景'),
        ('us_vti_bil_opening_paper', 'us-vti-bil-opening-forward-20261201-v1277', '前向 · 普通限價開盤登記'),
        ('us_mub_redemption', 'us-next-mechanism-20261201-v1278', '美股 · 市政債贖回反轉'),
        ('hk_03440_prior_absence', 'hk-03440-first-ticket-absence-20261201-v1279', '前向 · 港股首場無票據'),
        ('us_mbb_refinancing', 'us-next-mechanism-20261201-v1280', '美股 · 房貸再融資與機構按揭債'),
        ('hk_southbound_reopen', 'hk-next-mechanism-20261201-v1281', '港股 · 南向長假恢復'),
        ('us_short_credit_issuer_latency', 'us-short-credit-issuer-latency-20261201-v1282', '前向 · 短債發行人更新延遲'),
        ('us_vti_financial_leverage', 'us-next-mechanism-20261201-v1283', '美股 · 證券融資與寬基配置'),
        ('hk_hsi_flash_gdp', 'hk-next-mechanism-20261201-v1284', '港股 · GDP預估與恒指配置'),
        ('us_vti_bil_interest_cash', 'us-vti-bil-interest-cash-20261201-v1286', '美股 · 寬基短債與有息港幣'),
        ('us_vti_bil_historical_fx', 'us-vti-bil-historical-fx-20261201-v1285', '美股 · 寬基短債歷史匯率'),
        ('us_vti_hkd_reserve', 'us-vti-hkd-reserve-20261201-v1287', '港美 · 寬基與港元貨基'),
        ('us_margin_credit_release_bridge', 'us-broker-credit-source-bridge-20261201-v1289', '美股 · 保證金口徑銜接'),
        ('us_margin_credit_funded', 'us-broker-credit-funded-20261201-v1288', '美股 · 保證金擇時整股費後'),
        ('hk_underemployment_first_release', 'hk-next-mechanism-20261201-v1291', '港股 · 就業不足率初值'),
        ('us_vti_staged_entry', 'us-vti-staged-entry-20261201-v1290', '美股 · 寬基分兩次入場'),
        ('us_refiners_summer_fuel', 'us-next-mechanism-20261201-v1293', '美股 · 煉油與夏季汽油'),
        ('hk_us_index_reserve', 'hk-us-sp500-funded-reserve-20261201-v1292', '港美 · 標普櫃檯與港元儲備'),
        ('hk_us_index_matched_exposure', 'hk-us-sp500-exposure-match-20261201-v1294', '港美 · 標普同實際倉位'),
        ('hk_03195_open_capacity', 'hk-03195-opening-capacity-20261201-v1295', '港股 · 03195開盤競價容量'),
        ('us_medicare_enrollment_close', 'us-next-mechanism-20261201-v1297', '美股 · 醫保投保截止'),
        ('hk_03195_future_open_evidence', 'hk-03195-opening-shadow-20261201-v1296', '前向 · 03195開盤取證登記'),
        ('hk_dec02_manual_intake', 'hk-dec02-registration-manual-20261201-v1298', '前向 · 港股次場登記'),
        ('hk_hsif_expiry_flow', 'hk-next-mechanism-20261201-v1299', '港股 · 恒指期貨到期前'),
        ('hk_03195_cts_capacity', 'hk-03195-continuous-capacity-20261201-v1300', '港股 · 03195盤中限價容量'),
        ('us_snap_grocery_mechanism', 'us-next-mechanism-20261201-v1302', '美股 · 食品援助與零售'),
        ('hk_03195_two_hour_capacity', 'hk-03195-two-hour-capacity-20261201-v1301', '港股 · 03195兩小時限價容量'),
        ('hk_03195_two_hour_shadow', 'hk-03195-two-hour-shadow-20261201-v1303', '前向 · 03195盤後兩小時取證'),
        ('us_pkg_carton_mechanism', 'us-next-mechanism-20261201-v1304', '美股 · 瓦楞紙箱出貨'),
        ('us_vti_bil_early_crisis', 'us-vti-bil-early-crisis-20261201-v1305', '美股 · VTI／BIL金融危機'),
        ('hk_dec02_tickets_verified', 'hk-dec02-registration-receipt-20261201-v1306', '前向 · 12月2日港股盤前登記已封'),
        ('us_vti_bil_10mo_funded', 'us-vti-bil-10mo-funded-20261201-v1308', '美股 · VTI十月均線危機費後'),
        ('us_sgov_dec_intent_cutoff', 'us-sgov-december-intent-cutoff-20261201-v1310', '前向 · SGOV十二月原帳缺票'),
        ('us_vti_bil_10mo_later', 'us-vti-bil-10mo-later-20261201-v1309', '美股 · VTI十月均線後段'),
        ('us_vti_bil_dec02_intake', 'us-vti-bil-dec02-intake-20261201-v1311', '前向 · 美股盤前雙軌入口'),
        ('us_arca_close_sample', 'us-arca-close-public-sample-20261201-v1312', '美股 · Arca收盤成交樣本'),
        ('us_rost_nike_inventory', 'us-next-mechanism-20261201-v1313', '美股 · 品牌庫存與折扣零售'),
        ('hk_03195_dec01_two_hour', 'hk-03195-dec01-two-hour-dry-run-20261201-v1314', '港股 · 03195盤後兩小時演練'),
        ('hk_03195_flag_price_bound', 'hk-03195-flag-price-bound-20261201-v1315', '港股 · 03195標記量價格上界'),
        ('us_arca_anonymous_rollover', 'us-arca-anonymous-rollover-20261201-v1317', '美股 · Arca匿名日期實測'),
        ('us_vti_bil_close_join', 'us-vti-bil-close-join-20261201-v1316', '前向 · 美股收盤價與逐筆合併'),
        ('us_vti_bil_reinvest_cost_cap', 'us-vti-bil-reinvest-cost-cap-20261201-v1318', '美股 · VTI／BIL分派再投費用門檻'),
        ('us_schb_share_granularity', 'us-schb-share-granularity-20261201-v1319', '美股 · SCHB整股份數粒度'),
        ('us_vti_hkd_reserve_cash_timing', 'us-vti-hkd-reserve-cash-timing-20261201-v1320', '港美 · 退出後現金時點'),
        ('hk_03086_dec01_source_attempt', 'hk-03086-dec01-source-attempt-20261202-v1321', '港股 · 03086收盤行情取證'),
        ('us_sector_overnight_intraday', 'us-sector-overnight-intraday-20261202-v1322', '美股 · 行業隔夜與日內收益差'),
        ('hk_a50_turnover_reversal', 'hk-a50-turnover-reversal-20261202-v1323', '港股 · A50成交額反轉'),
        ('us_vti_bil_crisis_entry_months', 'us-vti-bil-crisis-entry-months-20261202-v1324', '美股 · 危機期入場月份壓力'),
        ('us_vti_hkd_reserve_quarterly', 'us-vti-hkd-reserve-quarterly-20261202-v1325', '港美 · 港元貨基季度比較'),
        ('us_hkd_reserve_fee_tolerance', 'us-hkd-reserve-fee-tolerance-20261202-v1326', '港美 · 港元貨基渠道費用'),
        ('us_vix_credit_divergence', 'us-vix-credit-divergence-20261202-v1327', '美股 · VIX與信用強弱聯動'),
        ('us_vix_credit_matched_exposure', 'us-vix-credit-matched-exposure-20261202-v1328', '美股 · VIX匹配持倉比較'),
        ('paper_evidence_priority', 'paper-evidence-priority-20261202-v1329', '港美 · 前向證據與下一窗口'),
        ('hk_cathay_passenger', 'hk-cathay-passenger-assessment-20261202-v1330', '港股 · 國泰客運量與客座率'),
        ('us_qqqm_relative_implied_vol', 'us-qqqm-relative-implied-vol-20261202-v1331', '美股 · QQQM相對隱含波動'),
        ('us_qqqm_relative_implied_vol_later', 'us-qqqm-relative-implied-vol-later-20261202-v1332', '美股 · QQQM後段複測'),
        ('us_gldm_downside_hedge_timing', 'us-gldm-downside-hedge-timing-20261202-v1333', '美股 · 黃金對沖月度切換'),
        ('hk_a50_intraday_price_impact', 'hk-a50-intraday-price-impact-20261202-v1334', '港股 · A50單位成交額價格衝擊'),
        ('us_net_share_change', 'us-net-share-change-20261202-v1335', '美股 · 加權股數變化'),
        ('us_cash_margin_change', 'us-cash-margin-change-20261202-v1336', '美股 · 經營現金流率變化'),
        ('us_treasury_belly_duration', 'us-treasury-belly-duration-20261202-v1337', '美股 · 七年美債曲率'),
        ('hk_nbs_service_manufacturing', 'hk-nbs-service-manufacturing-20261202-v1338', '港股 · 服務業與製造業景氣差'),
        ('hk_short_value_concentration', 'hk-short-value-concentration-20261202-v1339', '港股 · 淡倉市值集中度'),
        ('us_vti_bil_income_cadence', 'us-vti-bil-income-cadence-20261202-v1340', '美股 · VTI/BIL 分派現金'),
        ('us_eia_product_inventory_rotation', 'us-eia-product-inventory-rotation-20261202-v1341', '美股 · 成品油庫存與行業輪動'),
        ('us_fed_mbs_share_itb', 'us-fed-mbs-share-itb-20261202-v1342', '美股 · 聯儲按揭債占比'),
        ('us_bil_issuer_qii', 'us-bil-issuer-qii-20261202-v1343', '美股 · BIL 分派稅費情景'),
        ('hk_retail_channel_defensive', 'hk-discrete-clock-screen-20261202-v1344', '港股 · 零售分項與高息股'),
        ('us_sloos_relative_credit_size', 'us-sloos-relative-credit-size-20261202-v1345', '美股 · 大小企業放貸差'),
        ('us_bls_dining_food_employment', 'us-discrete-source-screen-20261202-v1346', '美股 · 餐飲與食品零售就業'),
        ('us_vti_bil_holding_horizons', 'us-vti-bil-holding-horizons-20261202-v1347', '美股 · VTI/BIL 持有期壓力'),
        ('us_share_compensation_intensity', 'us-share-compensation-intensity-20261202-v1349', '美股 · 股權薪酬負擔'),
        ('hk_repurchases_cancel_treasury', 'hk-structural-source-screen-20261202-v1348', '港股 · 回購擬註銷與庫存股'),
        ('us_vti_bil_quarter_equity', 'us-vti-bil-quarter-equity-20261202-v1350', '美股 · VTI 四分之一股倉'),
        ('research_funnel_baseline_audit', 'research-funnel-baseline-audit-20261202-v1351', '研究複核 · 為何篩退'),
        ('hk_half_session_reopen', 'hk-source-first-simple-control-20261202-v1352', '港股 · 半日市後復市'),
        ('hk_cash_fund_platform', 'hk-cash-fund-platform-20261202-v1353', '港元貨基 · 富途渠道與到賬'),
        ('us_short_credit_nov30_paper', 'us-short-credit-nov30-paper-20261202-v1355', '紙面 · VCSH／VGSH 第六場'),
        ('us_equal_weight_rebalance_short', 'market-structural-control-20261202-v1354', '美股 · 等權指數季度重設'),
        ('us_treasury_first_settlement', 'us-tax-calendar-structural-20261202-v1356', '美股 · 十年期國債首發結算'),
        ('us_vti_bil_intraday_risk', 'us-vti-bil-intraday-risk-20261202-v1357', '美股 · VTI／BIL 盤中回撤'),
        ('hk_ipo_cluster_attention', 'hk-distinct-paired-screen-20261202-v1358', '港股 · 多隻新股同日上市'),
        ('us_vti_bil_trim_crisis', 'us-vti-bil-trim-crisis-20261202-v1359', '美股 · 股倉漂移與金融危機'),
        ('us_vti_bil_trend_income', 'us-vti-bil-trend-income-20261202-v1360', '美股 · 十月均線收益持續性'),
        ('us_vti_bil_trend_fx', 'us-vti-bil-trend-fx-20261202-v1362', '美股 · 十月均線換匯壓力'),
        ('us_vti_bil_trend_missed_review', 'us-vti-bil-trend-missed-review-20261202-v1363', '美股 · 十月均線漏複核'),
        ('us_tsmc_monthly_revenue', 'market-distinct-pair-20261202-v1361', '美股 · 台積電營收加速'),
        ('hk_nonresidential_share', 'hk-low-turnover-relative-20261202-v1364', '港股 · 非住宅登記佔比'),
        ('us_vti_trend_hkd_cash', 'us-vti-trend-hkd-cash-20261202-v1365', '港美 · 十月均線與港元貨基'),
        ('us_tips_principal_signal', 'hk-us-distinct-carry-20261202-v1366', '美股 · 通脹債本金調整'),
        ('us_vcsh_yearly_windows', 'us-short-credit-yearly-horizons-20261202-v1367', '美股 · 短債一年與兩年'),
        ('us_vcsh_yearly_hkd_reserve', 'us-short-credit-hkd-reserve-20261202-v1368', '港美 · 短債半倉換匯'),
        ('hk_03110_share_growth', 'hk-distinct-income-20261202-v1369', '港股 · 03110 份額擴張'),
        ('us_bil_continuous_rate', 'us-bil-continuous-rate-regime-20261202-v1370', '美股 · BIL 六年利率週期'),
        ('us_bil_rate_fund_settlement', 'us-bil-rate-fund-settlement-20261202-v1371', '港美 · 貨基轉 BIL 到賬'),
        ('us_housing_start_completion_gap', 'market-distinct-20261202-v1372', '美股 · 單戶住宅開工完工差'),
        ('us_bil_tax_hurdle', 'us-bil-2023-tax-hurdle-20261202-v1373', '美股 · BIL 稅費打平線'),
        ('us_bil_switch_historical_fx', 'us-bil-switch-historical-fx-20261202-v1374', '港美 · 貨基轉 BIL 歷史匯率'),
        ('hk_short_sell_list_net_removal', 'market-new-mechanism-20261202-v1375', '港股 · 可沽空名單淨移除'),
        ('us_dgro_paid_hkd_reserve', 'us-dgro-paid-reserve-20261202-v1376', '港美 · DGRO／VGSH 與港元貨基'),
        ('hk_gwm_haval_mix', 'market-distinct-20261202-v1377', '港股 · 長城汽車哈弗銷量占比'),
        ('us_bil_cwb_dec01_distributions', 'us-dec01-spdr-dividend-20261202-v1379', '美股 · BIL／CWB 十二月首場分派'),
        ('us_tga_small_cap', 'us-tga-small-cap-20261202-v1378', '美股 · 財政部帳戶與小盤'),
        ('hk_hsi_cbbc_new_listings', 'market-distinct-20261202-v1380', '港股 · 恒指牛熊證新上市結構'),
        ('us_vt_bil_diversification', 'us-vt-bil-diversification-20261202-v1381', '美股 · 全球股票與美股比較'),
        ('hk_mainland_visitor_acceleration', 'market-distinct-20261202-v1382', '港股 · 內地旅客同比加速'),
        ('us_flot_bil_credit_carry', 'us-flot-bil-credit-carry-20261202-v1383', '美股 · 浮息信用債與國庫券'),
        ('hk_bank_hkd_ldr', 'market-distinct-20261202-v1384', '港股 · 港元銀行貸存比'),
        ('hk_visitor_small_lot', 'hk-visitor-small-lot-transfer-20261202-v1385', '港股 · 恒指小整手報價'),
        ('us_short_credit_dec01_claims', 'us-short-credit-dec01-entitlement-20261202-v1386', '紙面 · 短債12月分派預核'),
        ('hk_trahk_odd_lot_capability', 'hk-02800-odd-lot-readiness-20261202-v1387', '港股 · 盈富基金碎股'),
        ('us_dec01_close_evidence', 'us-dgro-issuer-layout-20261202-v1388', '紙面 · 美股12月1日收市證據'),
        ('us_bil_2023_qii_archive', 'us-bil-2023-qii-archive-20261202-v1390', '美股 · BIL 2023逐筆分類'),
        ('us_vti_bil_full_income', 'us-vti-bil-full-income-20261202-v1391', '美股 · 股債三年派息'),
        ('hk_mortgage_primary_share', 'market-distinct-20261202-v1389', '港股 · 一手住宅按揭佔比'),
        ('hk_mortgage_preclose_limit', 'hk-mortgage-02800-preclose-limit-20261202-v1394', '港股 · 02800前收限價'),
        ('hk_mortgage_02800_earlier', 'hk-mortgage-02800-holdout-20261202-v1392', '港股 · 一手房按揭早段復驗'),
        ('hk_mortgage_02800_forward_protocol', 'hk-mortgage-02800-forward-20261202-v1395', '紙面 · 02800按揭訊號規則'),
        ('us_dec02_preopen_intake_first', 'us-dec02-preopen-intake-results-20261202-v1393', '紙面 · 美股首場盤前登記'),
        ('hk_mortgage_02800_source_intake', 'hk-mortgage-02800-first-release-intake-20261202-v1396', '紙面 · 02800按揭公報收件'),
        ('us_payroll_sector_gap', 'us-payroll-sector-gap-20261202-v1397', '美股 · 就業差行業輪動'),
        ('hk_mortgage_02800_timing_placebo', 'hk-mortgage-02800-timing-placebo-20261202-v1398', '港股 · 02800時點對照'),
        ('us_continuing_claims_development', 'us-continuing-claims-divergence-20261202-v1399', '美股 · 續領分歧開發'),
        ('us_continuing_claims_holdout', 'us-continuing-claims-holdout-20261202-v1400', '美股 · 續領分歧後段'),
        ('hk_mortgage_02833_archive', 'hk-02833-mortgage-small-lot-source-20261202-v1401', '港股 · 02833歷史小整手'),
        ('hk_mortgage_02800_exact_tick', 'hk-02800-exact-tick-audit-20261202-v1402', '港股 · 02800交易所價位'),
        ('us_dec02_preopen_retry', 'us-dec02-preopen-retry-20261202-v1403', '紙面 · 美股06時登記複查'),
        ('hk_mortgage_02833_account', 'hk-02833-mortgage-small-lot-account-20261202-v1405', '港股 · 02833整手扣費'),
        ('hk_mortgage_02800_window', 'hk-02800-window-dependence-20261202-v1406', '港股 · 02800起點敏感度'),
        ('us_g17_consumer_development', 'us-g17-consumer-output-20261202-v1407', '美股 · 耐用品產量開發'),
        ('us_g17_consumer_funded', 'us-g17-consumer-funded-20261202-v1409', '美股 · 耐用品整股結算'),
        ('us_g17_consumer_prefunded', 'us-g17-consumer-prefunded-20261202-v1410', '美股 · 自有現金周轉'),
        ('us_g17_consumer_holdout', 'us-g17-consumer-holdout-20261202-v1408', '美股 · 耐用品產量後段'),
        ('us_chf_cad_defensive', 'us-chf-cad-defensive-20261202-v1411', '美股 · 瑞郎加元風險開關'),
        ('us_dec02_source_range', 'us-session-source-range-20261202-v1412', '紙面 · 美股行情窗診斷'),
        ('us_msci_eem_reversal', 'us-msci-eem-effective-reversal-20261202-v1414', '美股 · MSCI重配期後'),
        ('us_msci_eem_fee_floor', 'us-msci-eem-fee-floor-20261202-v1416', '美股 · EEM三檔費用'),
        ('hk_02800_cash_opportunity', 'hk-mortgage-02800-cash-opportunity-20261202-v1415', '港股 · 02800有息現金參照'),
        ('hk_02800_third_history', 'hk-mortgage-02800-recent-check-20261202-v1413', '港股 · 02800第三段檢驗'),
        ('us_term_treasury_year_full', 'us-term-treasury-full-year-20261202-v1417', '美股 · 年度到期國債'),
        ('us_term_treasury_2023', 'us-term-treasury-2023-extension-20261202-v1418', '美股 · 到期國債第三年'),
        ('us_term_treasury_2022', 'us-term-treasury-2022-extension-20261202-v1419', '美股 · 到期國債反例'),
        ('us_brkb_paid_buyback_filter', 'us-brkb-buyback-price-20261202-v1420', '美股 · BRK.B回購價'),
        ('us_vtip_stock_development', 'us-vtip-stock-short-bond-20261202-v1421', '美股 · 抗通脹債開發段'),
        ('us_vtip_stock_confirm', 'us-vtip-stock-short-bond-holdout-20261202-v1422', '美股 · 抗通脹債後段'),
        ('us_vtip_source_preflight', 'us-vtip-forward-source-preflight-20261202-v1423', '美股 · 抗通脹債行情預檢'),
        ('us_vtip_forward_qualification', 'us-vtip-forward-qualification-20261202-v1424', '美股 · 抗通脹債前向規則'),
        ('us_dec02_preopen_0730', 'us-dec02-0730-preopen-intake-20261202-v1425', '美股 · 07:30原登記'),
        ('us_vtip_historical_fx', 'us-vtip-historical-usdhkd-20261202-v1426', '美股 · 抗通脹債港滙復算'),
        ('us_vtip_distribution_friction', 'us-vtip-distribution-friction-20261202-v1427', '美股 · 抗通脹債分派稅費'),
        ('hk_forward_curve_monthly', 'hk-hkd-forward-curve-03110-20261202-v1428', '港股 · 港元遠期曲線'),
        ('hk_downside_monthly_03110', 'hk-03110-monthly-downside-shares-20261202-v1429', '港股 · 下行波動佔比'),
        ('hk_windingup_petition_archive', 'hk-windingup-petitions-03110-20261202-v1430', '港股 · 清盤呈請來源'),
        ('hk_03110_refinance_share', 'hk-mortgage-refinance-03110-20261202-v1431', '港股 · 轉按佔比'),
        ('hk_windingup_first_archive', 'hk-windingup-first-vintage-03110-20261202-v1432', '港股 · 清盤首次可見'),
        ('us_sgov_dec01_cash_diagnostic', 'us-sgov-dec01-cash-diagnostic-20261202-v1433', '美股 · SGOV月初現金補核'),
        ('us_credit_dgro_session_clock', 'us-credit-dgro-session-clock-20261202-v1434', '美股 · 短債與股息取證'),
        ('us_sector_momentum_continuity', 'us-sector-momentum-continuity-late-20261202-v1437', '美股 · 行業動量連續性'),
        ('hk_us_late_morning_intake', 'us-dec02-late-morning-intake-20261202-v1438', '港美 · 上午紙面取證'),
        ('us_spy_sector_gap_recovery', 'us-spy-sector-gap-recovery-20261202-v1439', '美股 · 行業缺口修復'),
        ('hk_trade_volume_risk', 'hk-trade-volume-03110-20261202-v1440', '港股 · 實際貿易貨量'),
        ('us_dec02_full_registration', 'us-dec02-full-registration-20261202-v1441', '美股 · 六項首場登記'),
        ('us_short_credit_dgro_dual_quote', 'us-short-credit-dgro-dual-quote-20261202-v1442', '美股 · 短債雙源行情恢復'),
        ('us_qqq_qqqm_nav_structure', 'us-qqq-qqqm-structure-20261202-v1443', '美股 · 同指數淨值比較'),
        ('us_qqq_qqqm_whole_share_wallet', 'us-qqq-qqqm-integer-account-20261202-v1444', '美股 · 納指整股小額比較'),
        ('us_qqqm_one_way_equity_cap', 'us-qqqm-quarter-cap-20261202-v1445', '美股 · 季度單向倉位上限'),
        ('hk_industrial_margin_entry_count', 'hk-industrial-margin-02823-source-20261202-v1446', '港股 · 工業利潤率樣本'),
        ('us_gdi_gdp_first_vintage', 'us-bea-gdi-gdp-first-vintage-20261202-v1447', '美股 · 收入確認與SPY'),
        ('us_cfnai_diffusion', 'us-cfnai-diffusion-20261202-v1448', '美股 · 經濟活動擴散'),
        ('hk_dec02_pm_readiness', 'hk-dec02-pm-readiness-20261202-v1449', '港股 · 收盤取證窗口'),
        ('us_spy_quarter_end_gain_share', 'us-spy-quarter-end-gain-share-20261202-v1450', '美股 · 季內收益分布'),
        ('us_vtip_intraday_portfolio_risk', 'us-vtip-intraday-portfolio-risk-20261202-v1451', '美股 · 抗通脹債盤中回撤'),
        ('us_vti_matched_reserve', 'us-vtip-bil-hkd-matched-reserve-plan-20261202-v1452', '美股 · 同股數三種儲備'),
        ('us_vti_permanent_miss', 'us-vti-matched-reserve-permanent-miss-20261202-v1453', '美股 · VTI永久漏單'),
        ('us_ivv_slow_breadth_momentum', 'us-ivv-slow-breadth-momentum-20261202-v1454', '美股 · 等權中期廣度'),
        ('us_spy_volume_confirmed_month', 'us-spy-volume-confirmed-month-20261202-v1455', '美股 · SPY月趨勢量能'),
        ('hk_02800_distribution_redeployment', 'hk-02800-distribution-redeployment-20261202-v1456', '港股 · 盈富派息後五日'),
        ('hk_03110_tech_a50_joint_risk', 'hk-03110-tech-a50-joint-risk-20261202-v1457', '港股 · 科技加A50共跌'),
        ('us_dec02_issuer_watermarks', 'us-dec02-issuer-watermark-20261202-v1458', '美股 · 兩組發行人取證'),
        ('us_vtip_nasdaq_dec01_quotes', 'us-vtip-nasdaq-dec01-quote-20261202-v1459', '美股 · VTIP三路已收盤行情'),
        ('us_vtip_clocked_rehearsal', 'us-vtip-clocked-rehearsal-20261202-v1460', '美股 · VTIP盤前實鐘演練'),
        ('us_vtip_opening_replay', 'us-vtip-opening-execution-replay-20261202-v1461', '美股 · VTIP開盤限價重放'),
        ('us_sector_distribution_breadth', 'us-sector-distribution-breadth-20261202-v1462', '美股 · 行業分派廣度'),
        ('hk_02800_mortgage_money_fund', 'hk-02800-mortgage-money-fund-20261202-v1464', '港股 · 盈富按揭與港元貨基'),
        ('hk_02823_open_interest_margin', 'hk-02823-open-interest-revision-margin-20261202-v1463', '港股 · 02823持倉報告臨界'),
        ('us_vti_one_share_short', 'us-vti-one-share-short-20261202-v1465', '美股 · VTI少買一股'),
        ('hk_02800_down_day_clustering', 'hk-02800-down-day-precision-correction-20261202-v1467', '港股 · 盈富下跌日分散度'),
        ('hk_02800_simple_decline_account', 'hk-02800-decline-settlement-correction-20261202-v1469', '港股 · 盈富下跌開關費後'),
        ('hk_dec02_manual_close_batch', 'hk-dec02-manual-close-batch-20261202-v1470', '港股 · 收盤批次入口'),
        ('us_sector_tail_balance_spy', 'us-sector-tail-balance-spy-20261202-v1471', '美股 · 行業回報上下尾差'),
        ('us_soma_auction_quarter', 'us-soma-auction-quarter-20261202-v1472', '美股 · 十年期美債續作佔比'),
        ('us_sgov_forward_qualification', 'us-sgov-forward-qualification-20261202-v1473', '美股 · SGOV原帳前向驗收'),
        ('us_vtip_continuous_account', 'us-vtip-continuous-account-20261202-v1474', '美股 · VTI與VTIP七年連續賬'),
        ('us_vtip_same_session_rehearsal', 'us-vtip-same-session-rehearsal-20261202-v1475', '美股 · VTIP同場報價演練'),
        ('us_dgro_first_observation', 'us-dgro-first-observation-20261202-v1476', '美股 · DGRO首場原帳觀察'),
        ('us_vtip_year_concentration', 'us-vtip-year-concentration-20261202-v1477', '美股 · VTIP相對收益集中度'),
        ('us_eia_cushing_gulf', 'us-eia-cushing-gulf-20261202-v1478', '美股 · 庫欣與灣岸原油庫存'),
        ('hk_hibor_inversion_weekly', 'hk-hibor-inversion-weekly-20261202-v1479', '港股 · 隔夜HIBOR倒掛覆蓋'),
        ('us_sloos_relative_demand_iwm', 'us-sloos-relative-demand-iwm-20261202-v1480', '美股 · 小企業相對借款需求'),
        ('hk_us_financials_utilities_lead', 'hk-us-financials-utilities-lead-20261202-v1481', '港股 · 美股金融相對公用事業'),
        ('hk_us_dec02_paper_close_receipts', 'hk-us-dec02-paper-close-receipts-20261202-v1482', '港美 · 12月2日紙面取證'),
        ('us_short_credit_first_paid_claim', 'us-short-credit-first-paid-claim-20261202-v1483', '美股 · 短債首批分派應收'),
        ('hk_03195_morning_evidence_recovery', 'hk-03195-morning-evidence-recovery-20261202-v1484', '港股 · 03195上午證據補齊'),
        ('us_spx_expiry_wrapper_gap', 'us-spx-expiry-wrapper-gap-20261202-v1485', '美股 · SPX結算後同指數ETF'),
        ('us_capex_intensity_change', 'us-capex-intensity-change-20261202-v1486', '美股 · 資本開支佔營收變化'),
        ('us_cash_capex_label_overlay', 'us-cash-capex-label-overlay-20261202-v1487', '美股 · 財務因子收益標籤補證'),
        ('us_em_fx_breadth_eem', 'us-em-fx-breadth-eem-20261202-v1488', '美股 · EEM 匯率廣度'),
        ('us_vtip_rolling_income', 'us-vtip-rolling-income-20261202-v1489', '美股 · VTI＋VTIP 滾動回報'),
        ('hk_a50_yuan_quarter', 'hk-a50-yuan-quarter-20261202-v1490', '港股 · 人民幣方向與A50'),
        ('hk_hsi_implied_dividend_carry', 'hk-hsi-implied-dividend-carry-20261202-v1491', '港股 · 恒指期貨隱含股息'),
        ('us_mub_january_season', 'us-mub-january-season-20261202-v1492', '美股 · 市政債一月季節性'),
        ('us_vtip_2026_history', 'us-vtip-2026-history-20261202-v1493', '美股 · VTI＋VTIP 2026歷史補測'),
        ('hk_03195_dec03_registration', 'hk-03195-dec03-registration-20261203-v1494', '港股 · 03195 第二場紙面登記'),
        ('us_vtip_2018_small_account', 'us-vtip-2018-small-account-20261203-v1495', '美股 · VTI＋VTIP 2018歷史反例'),
        ('hk_02823_continuous_exit', 'hk-02823-continuous-exit-20261203-v1496', '港股 · 02823 跨年退出容量'),
        ('hk_02823_best_cycle_cash', 'hk-02823-best-cycle-cash-20261203-v1498', '港股 · 02823 最大獲利輪次'),
        ('us_vti_bil_through_2026_risk', 'us-vti-bil-through-2026-risk-20261203-v1499', '美股 · VTI＋BIL 連續持倉漂移'),
        ('us_vti_bil_hkd_risk_sensitivity', 'us-vti-bil-hkd-risk-sensitivity-20261203-v1500', '美股 · VTI＋BIL 港元匯率壓力'),
        ('us_vti_bil_intraday_bound', 'us-vti-bil-intraday-bound-20261203-v1501', '美股 · VTI＋BIL 盤中回撤下界'),
        ('us_vti_bil_intraday_peak_check', 'us-vti-bil-intraday-peak-check-20261203-v1502', '美股 · VTI＋BIL 盤中峰值補證'),
        ('us_vti_bil_trim_continuous', 'us-vti-bil-trim-continuous-20261203-v1503', '美股 · VTI＋BIL 月末減倉'),
        ('us_vti_bil_trim_intraday_envelope', 'us-vti-bil-trim-intraday-envelope-20261203-v1504', '美股 · 月末減倉盤中回撤上界'),
        ('us_vti_bil_trim_intraday_h10', 'us-vti-bil-trim-intraday-h10-20261203-v1505', '美股 · 月末減倉港匯壓力'),
        ('us_vti_bil_trim_crisis_intraday', 'us-vti-bil-trim-crisis-intraday-20261203-v1506', '美股 · 月末減倉金融危機盤中'),
        ('hk_fxi_multisession_reopen', 'hk-fxi-multisession-reopen-20261203-v1507', '港股 · FXI跨休市復市'),
        ('us_cftc_gold_silver_positioning', 'us-cftc-gold-silver-positioning-20261203-v1508', '美股 · 金銀管理資金倉位'),
        ('us_tff_treasury_positioning', 'us-tff-treasury-positioning-20261203-v1509', '美股 · 十年國債期貨倉位分歧'),
        ('hk_03195_morning_capacity_clock', 'hk-03195-morning-capacity-clock-20261203-v1510', '港股 · 03195上午何時達到限價量'),
        ('us_vtip_fresh_year_entry', 'us-vtip-fresh-year-entry-20261203-v1511', '美股 · 每月新開一年VTIP帳戶'),
        ('hk_03086_dec01_dec02_public_evidence', 'hk-03086-dec01-dec02-public-evidence-20261203-v1512', '港股 · 03086兩日公開行情旁證'),
        ('us_vtip_fresh_intraday_envelope', 'us-vtip-fresh-intraday-envelope-20261203-v1513', '美股 · VTIP新戶盤中回撤'),
        ('us_vtip_fresh_quarter_entry', 'us-vtip-fresh-quarter-entry-20261203-v1514', '美股 · VTIP新戶三個月'),
        ('us_vtip_quarter_friction', 'us-vtip-quarter-friction-20261203-v1515', '美股 · VTIP三月費用敏感'),
        ('us_arca_dec01_retention', 'us-arca-dec01-retention-20261203-v1516', '美股 · 前場競價可取證範圍'),
        ('us_dec02_one_shot_intake', 'us-dec02-one-shot-intake-20261203-v1517', '美股 · 盤後一次性取證入口'),
        ('hk_esg_small_lot_monthly_capacity', 'hk-esg-small-lot-monthly-capacity-20261203-v1518', '港股 · 小整手ESG月初執行'),
        ('hk_hsi_option_skew_03115', 'hk-hsi-option-skew-03115-20261203-v1519', '港股 · 恒指期權偏斜'),
        ('hk_rights_issue_pressure_03110', 'hk-rights-issue-pressure-03110-20261203-v1520', '港股 · 主板供股籌資壓力'),
        ('hk_rights_issue_pressure_account', 'hk-rights-issue-pressure-account-20261203-v1522', '港股 · 供股壓力扣費整手'),
        ('us_nq_es_asset_manager_relative', 'us-nq-es-asset-manager-relative-20261203-v1523', '美股 · 納指標普期貨資管相對倉位'),
        ('us_ief_bil_settlement_holiday_rebound', 'us-ief-bil-settlement-holiday-rebound-20261203-v1524', '美股 · 固收假日錯位回補'),
        ('hk_wti_trend_03110', 'hk-wti-trend-03110-20261203-v1525', '港股 · WTI與高息ETF'),
        ('hk_paid_dividend_relative_growth', 'hk-paid-dividend-relative-growth-20261203-v1526', '港股 · 實付分派相對增速'),
        ('us_g17_xar_vti_relative', 'us-g17-xar-vti-relative-20261203-v1527', '美股 · G.17兩行產量相對變化'),
        ('hk_rights_issue_reconstruction', 'hk-rights-issue-reconstruction-20261203-v1528', '港股 · 供股及公開發售原件補證'),
        ('hk_rights_issue_control', 'hk-rights-issue-reconciliation-control-20261203-v1529', '港股 · 供股季末歸屬與對賬'),
        ('hk_rights_issue_2024q2_reconciled', 'hk-rights-issue-2024q2-reconciled-20261203-v1531', '港股 · 2024Q2供股與留出邊界'),
        ('hk_rights_issue_2024q1_reconciled', 'hk-rights-issue-2024q1-index-20261203-v1532', '港股 · 2024Q1供股逐筆重建'),
        ('hk_rights_issue_2024q3_reconciled', 'hk-rights-issue-2024q3-index-20261203-v1533', '港股 · 2024Q3供股逐筆重建'),
        ('hk_rights_issue_2024q4_reconciled', 'hk-rights-issue-2024q4-index-20261203-v1534', '港股 · 2024Q4供股逐筆重建'),
        ('hk_rights_issue_2025q1_reconciled', 'hk-rights-issue-2025q1-index-20261203-v1535', '港股 · 2025Q1供股逐筆重建'),
        ('hk_rights_issue_2025q2_reconciled', 'hk-rights-issue-2025q2-index-20261203-v1536', '港股 · 2025Q2供股逐筆重建'),
        ('hk_rights_issue_2023q1_reconciled', 'hk-rights-issue-2023-index-20261203-v1537', '港股 · 2023Q1供股逐筆重建'),
        ('hk_rights_issue_2023q2_reconciled', 'hk-rights-issue-2023q2-index-20261203-v1538', '港股 · 2023Q2供股逐筆重建'),
        ('hk_rights_issue_2023q3_reconciled', 'hk-rights-issue-2023q3-index-20261203-v1539', '港股 · 2023Q3供股逐筆重建'),
        ('hk_rights_issue_03110_episode_screen', 'hk-rights-issue-2023q4-index-20261203-v1540', '港股 · 03110供股留出入場門檻'),
        ('hk_ccass_cns_settlement_efficiency', 'hk-ccass-cns-settlement-efficiency-20261203-v1541', '港股 · CCASS交收效率'),
        ('us_wti_commercial_positioning_xle', 'us-wti-commercial-positioning-xle-20261203-v1542', '美股 · WTI商業倉位與XLE'),
        ('hk_ccass_cns_disclosure_audit', 'hk-ccass-cns-disclosure-audit-20261203-v1543', '港股 · 交收月報歷史披露'),
        ('us_retail_wage_cooling_xrt', 'us-retail-wage-cooling-xrt-20261203-v1544', '美股 · 零售工資與XRT預檢'),
        ('hk_ccass_nov21_disclosure', 'hk-ccass-nov21-disclosure-20261203-v1546', '港股 · 交收披露補齊'),
        ('us_retail_wage_xrt_gross', 'us-retail-wage-xrt-gross-20261203-v1545', '美股 · 零售工資XRT毛篩'),
        ('hk_ccass_cns_gross', 'hk-ccass-cns-development-20261203-v1547', '港股 · 交收效率輪動毛篩'),
        ('us_bank_delinquency_spread', 'us-bank-delinquency-spread-20261203-v1548', '美股 · 貸款拖欠歷史覆蓋'),
        ('us_bank_delinquency_gross', 'us-bank-delinquency-gross-20261203-v1549', '美股 · 貸款拖欠輪動毛篩'),
        ('us_wholesale_inventory_relative', 'us-wholesale-inventory-relative-20261203-v1550', '美股 · 批發存銷比輪動毛篩'),
        ('hk_solar_capacity_relative', 'hk-solar-capacity-relative-20261203-v1551', '港股 · 太陽能裝機訊號覆蓋'),
        ('us_eia_power_sales_relative', 'us-eia-power-sales-relative-20261203-v1552', '美股 · 工業售電輪動毛篩'),
        ('hk_food_price_spread', 'hk-food-price-spread-20261203-v1553', '港股 · 食品價格差輪動毛篩'),
        ('us_bts_domestic_load_factor', 'us-bts-domestic-load-factor-20261203-v1554', '美股 · 國內客座率輪動'),
        ('hk_wh_us_pork_cutout', 'hk-wh-us-pork-cutout-20261203-v1555', '港股 · 00288豬肉價差毛篩'),
        ('hk_wh_us_pork_account', 'hk-wh-us-pork-account-20261203-v1556', '港股 · 00288三檔帳戶'),
        ('hk_wh_us_pork_early_window', 'hk-wh-us-pork-early-window-20261203-v1557', '港股 · 00288早段與現金核對'),
        ('us_factory_construction_share', 'us-factory-construction-share-20261203-v1558', '美股 · 製造建設支出輪動'),
        ('hk_vcm_event_source', 'hk-vcm-event-source-20261203-v1559', '港股 · VCM事件與整手預檢'),
        ('hk_vcm_eligible_controls', 'hk-vcm-eligible-controls-20261203-v1560', '港股 · VCM同期對照覆蓋'),
        ('hk_non_etp_short_turnover', 'hk-market-short-turnover-20261203-v1562', '港股 · 非ETF沽空佔比留存'),
        ('hk_non_etp_short_turnover_accounts', 'hk-market-short-turnover-accounts-20261203-v1563', '港股 · 沽空佔比三檔整手'),
        ('hk_non_etp_short_open_audit', 'hk-short-turnover-alternative-open-20261203-v1564', '港股 · 沽空策略開盤競價'),
        ('us_wti_equity_divergence', 'us-wti-equity-divergence-20261203-v1565', '美股 · 原油與能源股錯位'),
        ('us_dec02_paper_receipt', 'us-dec02-paper-receipt-20261203-v1566', '美股 · 12月2日四路取證'),
        ('us_yahoo_wide_daily_source', 'us-yahoo-wide-daily-source-20261203-v1567', '美股 · Yahoo多日行情校驗'),
        ('us_gldm_bil_static', 'us-gldm-bil-static-20261203-v1568', '美股 · 黃金與短債整股'),
        ('hk_hkd_cash_fund_rolling', 'hk-hkd-cash-fund-rolling-20261203-v1569', '港股 · 港元現金收益對照'),
        ('hk_usd_mmf_paired_capacity', 'hk-03096-hkd-usd-cash-counter-20261203-v1570', '港股 · 美元貨基雙櫃容量'),
        ('us_bil_hkd_relative_carry', 'us-bil-hkd-relative-carry-20261203-v1571', '港美 · 半年貨幣利差'),
        ('us_spym_sptl_pdbc_crisis', 'us-spym-sptl-pdbc-crisis-allocation-20261203-v1572', '美股 · 股長債商品危機'),
        ('us_spym_spts_duration', 'us-spym-spts-duration-20261203-v1573', '美股 · 寬基及短期國債'),
        ('us_spym_spts_intraday_fx', 'us-spym-spts-intraday-fx-20261203-v1574', '美股 · 短債配置盤中壓力'),
        ('us_spym_spts_earlier_period', 'us-spym-spts-earlier-period-20261203-v1575', '美股 · 短債早期行情資格'),
        ('us_spym_spts_2026_followthrough', 'us-spym-spts-2026-followthrough-20261203-v1576', '美股 · 短債配置2026檢驗'),
        ('us_spym_spts_conversion_reserve', 'us-spym-spts-conversion-reserve-20261203-v1577', '港美 · 短債配置換匯對照'),
        ('us_dec02_source_recovery', 'us-dec02-source-recovery-20261203-v1578', '美股 · 12月2日取證源複核'),
        ('us_small_cap_nport_flow', 'us-small-cap-nport-flow-20261203-v1579', '美股 · 小盤ETF公開申贖'),
        ('hk_rmb_counter_activity', 'hk-rmb-counter-activity-20261203-v1580', '港股 · 人民幣產品成交'),
        ('hk_gem_streamlined_transfer', 'hk-distinct-screen-20261203-v1581', '港股 · GEM簡化轉板'),
        ('us_cash_interest_burden', 'us-distinct-screen-20261203-v1582', '美股 · 現金利息負擔'),
        ('us_nasdaq_chart_dec02', 'us-dec02-nasdaq-chart-20261203-v1583', '美股 · Nasdaq圖表取證'),
        ('us_cash_interest_label_coverage', 'us-cash-interest-label-coverage-20261203-v1584', '美股 · 現金利息覆蓋修復'),
        ('us_bdx_early_quote', 'us-bdx-early-quote-qualification-20261203-v1585', '美股 · BDX歷史身份及開盤'),
        ('us_cash_interest_bdx_replay', 'us-cash-interest-bdx-replay-20261203-v1586', '美股 · 現金利息補證復算'),
        ('hk_hsi_am_pm_reversal', 'hk-distinct-screen-20261203-v1587', '港股 · 恒指早弱午強'),
        ('us_aapl_inventory_soxx', 'us-distinct-screen-20261203-v1588', '美股 · 蘋果營收存貨'),
        ('us_dec02_paper_window_check', 'us-dec02-paper-window-20261203-v1591', '港美 · 原紙面源復核'),
        ('us_equity_put_call_extremes', 'us-equity-put-call-extremes-20261203-v1589', '美股 · 個股認沽比例'),
        ('us_equity_put_call_holdout', 'us-equity-put-call-holdout-20261203-v1590', '美股 · 個股認沽留存'),
        ('hk_real_estate_business_expectations', 'hk-distinct-screen-20261203-v1592', '港股 · 地產商業預期'),
        ('us_annual_filing_acceleration', 'us-distinct-screen-20261203-v1593', '美股 · 年報提交提速'),
        ('us_filing_speed_source_bound', 'us-filing-speed-coverage-bound-20261203-v1595', '美股 · 提速資料補證上界'),
        ('us_quarter_end_stock_bond_drift', 'us-quarter-end-stock-bond-drift-20261203-v1594', '美股 · 股債季末偏離'),
        ('hk_reit_fee_unit_dilution', 'hk-distinct-screen-20261203-v1596', '港股 · 冠君管理費份額'),
        ('us_usda_corn_quality_moo', 'us-distinct-screen-20261203-v1597', '美股 · 玉米優良率'),
        ('us_wti_oil_curve_producers', 'us-oil-curve-producer-relative-20261203-v1598', '美股 · 原油近遠月'),
        ('hk_cash_fund_broker_proof', 'hk-cash-fund-platform-proof-20261203-v1599', '港股 · 現金基金渠道'),
        ('hk_credit_card_rollover', 'hk-distinct-screen-20261203-v1600', '港股 · 信用卡循環結欠'),
        ('us_payment_revenue_rotation', 'us-distinct-screen-20261203-v1601', '美股 · 支付公司營收輪動'),
        ('us_term_corporate_fx_annual', 'us-term-corporate-full-year-20261203-v1602', '美股 · 到期公司債逐年換匯'),
        ('us_dec02_paper_source_1830', 'us-dec02-paper-1830-20261203-v1604', '美股 · 原紙面來源'),
        ('us_term_corporate_usd_wallet', 'us-term-corporate-continuous-wallet-20261203-v1603', '美股 · 公司債保留美元'),
        ('hk_private_housing_supply', 'hk-distinct-screen-20261203-v1605', '港股 · 私宅供應'),
        ('us_natural_gas_stock_levels', 'us-distinct-screen-20261203-v1606', '美股 · 天然氣庫存水位'),
        ('hk_private_housing_development_account', 'hk-private-housing-development-account-20261203-v1609', '港股 · 私宅供應整手帳戶'),
        ('us_term_corporate_2025_extension', 'us-term-corporate-2025-extension-20261203-v1607', '美股 · 公司債四年檢驗'),
        ('hk_private_housing_holdout', 'hk-private-housing-holdout-20261203-v1608', '港股 · 私宅供應留存檢驗'),
        ('hk_stale_quote_event', 'hk-distinct-screen-20261203-v1610', '港股 · 零成交日'),
        ('us_bill_auction_demand_gap', 'us-distinct-screen-20261203-v1611', '美股 · 短債拍賣需求差'),
        ('us_term_corporate_qii_wallet', 'us-term-corporate-qii-wallet-20261203-v1612', '美股 · 分派預扣四年檢驗'),
        ('hk_structured_turnover_share', 'hk-distinct-screen-20261203-v1613', '港股 · 結構產品成交佔比'),
        ('us_deferred_revenue_growth', 'us-distinct-screen-20261203-v1614', '美股 · 遞延收入增長'),
        ('us_dec02_paper_delayed_check', 'us-dec02-paper-source-delayed-20261203-v1615', '美股 · 原紙面來源'),
        ('hk_ipo_00977_cash_terms', 'hk-ipo-00977-terms-20261203-v1616', '港股 · 00977申購取證'),
        ('hk_hsi_warrant_activity', 'hk-distinct-screen-20261203-v1617', '港股 · 恒指權證成交結構'),
        ('us_leisure_quits', 'us-distinct-screen-20261203-v1618', '美股 · 休閒酒店離職差'),
        ('progress_export_input_read_audit', 'progress-export-read-audit-20261203-v1619', '研究頁 · 原件重驗耗時'),
        ('us_dec02_nasdaq_ranges', 'us-dec02-nasdaq-range-check-20261203-v1620', '美股 · Nasdaq區間核查'),
        ('us_short_credit_dec02_intake', 'us-short-credit-dec02-intake-20261203-v1621', '美股 · 短債原帳取證'),
        ('hk_market_breadth_low_codes', 'hk-distinct-screen-20261203-v1622', '港股 · 上漲寬度'),
        ('us_major_restructuring_filing', 'us-distinct-screen-20261203-v1623', '美股 · 重大重組公告'),
        ('hk_gaoteng_liquid_cash_baseline', 'hk-gaoteng-hkd-cash-source-20261203-v1624', '港股 · 高騰港元現金基準'),
        ('hk_fxi_relative_market_window', 'hk-distinct-screen-20261203-v1625', '港股 · FXI相對強弱'),
        ('us_ilinet_healthcare_rotation', 'us-distinct-screen-20261203-v1626', '美股 · 流感監測與醫療ETF'),
        ('hk_03086_cash_opportunity_cost', 'hk-03086-gaoteng-cash-comparison-20261203-v1627', '港股 · 03086現金對照'),
        ('hk_03152_gaoteng_cash_pairs', 'hk-03152-gaoteng-rolling-comparison-20261203-v1628', '港股 · 03152半年現金對照'),
        ('hk_hkma_deposit_loan_change', 'hk-distinct-screen-20261203-v1629', '港股 · 貸存比下降'),
        ('us_dividend_reinitiation', 'us-distinct-screen-20261203-v1630', '美股 · 恢復季度股息'),
        ('hk_03455_month_open_source', 'hk-03455-month-opening-sources-20261203-v1632', '港股 · 03455月首來源'),
        ('hk_03440_annual_cash_stress', 'hk-03440-gaoteng-annual-comparison-20261203-v1631', '港股 · 03440一年現金對照'),
        ('hk_us_real_yield_curve_tech', 'hk-distinct-screen-20261203-v1633', '港股 · 美國實質利率曲線'),
        ('us_tax_deadline_muni', 'us-distinct-screen-20261203-v1634', '美股 · 報稅限期市政債'),
        ('hk_gaoteng_futu_product_map', 'hk-gaoteng-futu-channel-20261203-v1635', '港股 · 高騰富途份額'),
        ('hk_03440_missing_open_sensitivity', 'hk-03440-missing-open-sensitivity-20261203-v1636', '港股 · 03440月首補證'),
        ('hk_financial_aa_credit_spread', 'hk-distinct-screen-20261203-v1637', '港股 · 金融與非金融短期資金差'),
        ('us_spym_spy_carrier_2020', 'us-distinct-screen-20261203-v1638', '美股 · 同指數不同ETF'),
        ('us_spts_dividend_fee_floor', 'us-spts-dividend-fee-floor-20261203-v1640', '美股 · 短債分派費用'),
        ('us_spym_spts_gaoteng', 'us-spym-spts-gaoteng-comparison-20261203-v1639', '港美 · 股票短債對高騰'),
        ('hk_us_semiconductor_production', 'hk-distinct-screen-20261203-v1641', '港股 · 半導體相對產出'),
        ('us_fomc_dot_dispersion', 'us-distinct-screen-20261203-v1642', '美股 · 聯儲點陣分歧'),
        ('us_spym_spy_2025_extension', 'us-spym-spy-2025-extension-20261203-v1644', '美股 · 同指數2025續測'),
        ('us_spy_nov_quote_coverage', 'us-spy-nov-source-coverage-20261203-v1645', '美股 · SPY十一月四場取證'),
        ('us_spym_spy_fractional', 'us-spym-spy-fractional-sensitivity-20261203-v1643', '美股 · 同指數碎股成本'),
        ('hk_cn_manufacturing_price_spread', 'hk-distinct-screen-20261203-v1646', '港股 · 製造業投入產出價格差'),
        ('us_stock_tail_defense_choice', 'us-distinct-screen-20261203-v1647', '美股 · 股票弱市防守配置'),
        ('us_spym_spy_2026_extension', 'us-spym-spy-2026-extension-20261203-v1648', '美股 · 同指數2026續測'),
        ('hk_cn_pmi_size_spread', 'hk-distinct-screen-20261203-v1649', '港股 · 製造業規模景氣差'),
        ('us_policy_rate_difference', 'us-distinct-screen-20261203-v1650', '美股 · 歐美政策利率分歧'),
        ('us_short_credit_dec02_market_recovery', 'us-dec02-paper-source-qualification-20261203-v1651', '美股 · 短債市場證據恢復'),
        ('hk_a50_variance_ratio', 'hk-distinct-screen-20261203-v1653', '港股 · A50多日趨勢'),
        ('us_treasury_account_equity_weight', 'us-distinct-screen-20261203-v1654', '美股 · 財政部現金與股倉'),
        ('us_policy_rate_settled_costs', 'us-policy-rate-rotation-settled-20261203-v1652', '美股 · 政策輪動整股交收'),
        ('hk_a50_up_down_volume', 'hk-distinct-screen-20261203-v1656', '港股 · A50漲跌日成交量差'),
        ('us_transport_sector_policy', 'us-distinct-screen-20261203-v1657', '美股 · 交通運輸候選'),
        ('us_policy_rate_net_rebalance', 'us-policy-rate-net-rebalance-20261203-v1655', '美股 · 政策輪動差額調倉'),
        ('hk_down_day_sector_style', 'hk-distinct-screen-20261203-v1659', '港股 · 下跌日風格比較'),
        ('us_unit_labor_cost_small_caps', 'us-distinct-screen-20261203-v1660', '美股 · 單位人工成本與小盤股'),
        ('us_vti_gaoteng_annual_rolling', 'us-vti-gaoteng-annual-rolling-20261203-v1658', '港美 · VTI與港元貨基年度回放'),
        ('hk_tencent_ads_relative', 'hk-distinct-screen-20261203-v1662', '港股 · 騰訊廣告相對增速'),
        ('us_long_short_yield_variance', 'us-distinct-screen-20261203-v1663', '美股 · 長短利率波動差'),
        ('us_vti_gaoteng_2026_funding', 'us-vti-gaoteng-2026-funding-20261203-v1661', '港美 · VTI只換必要美元'),
        ('hk_gold_producer_short_oi', 'hk-distinct-screen-20261203-v1665', '港股 · 黃金生產商空倉'),
        ('us_high_propensity_business_share', 'us-distinct-screen-20261203-v1666', '美股 · 潛在僱主企業申請佔比'),
        ('us_vti_gaoteng_rolling_funding', 'us-vti-gaoteng-rolling-funding-20261203-v1664', '港美 · 一年期按股數換匯'),
        ('hk_disclosure_date_compression', 'hk-distinct-screen-20261203-v1667', '港股 · 科技業績披露時間差'),
        ('us_personal_savings_retail_tilt', 'us-distinct-screen-20261203-v1668', '美股 · 居民儲蓄率與零售'),
        ('us_vti_gaoteng_pricing_stress', 'us-vti-gaoteng-pricing-stress-20261203-v1669', '港美 · 貨基申贖價格壓力'),
        ('hk_dqs_quote_spread_tightening', 'hk-distinct-screen-20261203-v1670', '港股 · 活躍證券報價差'),
        ('us_airfare_jet_fuel_margin', 'us-distinct-screen-20261203-v1671', '美股 · 機票與航油價差'),
        ('us_vtip_disjoint_year_audit', 'us-vtip-disjoint-year-audit-20261203-v1672', '美股 · VTIP不重疊年度'),
        ('hk_pmi_delivery_orders_joint', 'hk-distinct-screen-20261203-v1673', '港股 · 交貨與新訂單'),
        ('us_equity_etf_discount_execution', 'us-distinct-screen-20261203-v1674', '美股 · ETF相對折價'),
        ('us_short_credit_distribution_coverage', 'us-short-credit-distribution-coverage-20261203-v1675', '美股 · 短債分派覆蓋'),
        ('hk_cash_relative_profit_exit', 'hk-distinct-screen-20261203-v1676', '港股 · 相對現金止盈'),
        ('us_gold_inflation_bond_reserve', 'us-distinct-screen-20261203-v1677', '美股 · 黃金與通脹債'),
        ('us_short_credit_gross_ceiling', 'us-short-credit-gross-ceiling-20261203-v1678', '美股 · 短債無摩擦上限'),
        ('hk_gold_cross_listing_ratio', 'hk-distinct-screen-20261203-v1679', '港股 · 港紐黃金相對價'),
        ('us_bil_coupons_fund_spym', 'us-distinct-screen-20261203-v1680', '美股 · 短債分派買股票'),
        ('hk_03195_cash_hurdle', 'hk-03195-cash-hurdle-20261203-v1681', '港股 · 03195有息現金門檻'),
        ('hk_quarterly_two_step_entry', 'hk-distinct-screen-20261203-v1682', '港股 · 季度分批建倉'),
        ('us_quarterly_limit_entry_wait', 'us-distinct-screen-20261203-v1683', '美股 · 季首限價等待'),
        ('us_vti_timing_smaller_static', 'us-vti-timing-smaller-static-20261203-v1684', '美股 · 均線與固定小倉'),
        ('hk_online_game_joint_license', 'hk-distinct-screen-20261203-v1685', '港股 · 兩家遊戲商版號'),
        ('us_xrt_delivery_fail_persistence', 'us-distinct-screen-20261203-v1686', '美股 · 零售ETF未交收'),
        ('us_accrual_missing_label_stress', 'us-accrual-missing-label-stress-20261203-v1687', '美股 · 低應計缺口壓力'),
        ('hk_hstech_same_index_spread', 'hk-distinct-screen-20261203-v1688', '港股 · 恒科ETF價差'),
        ('us_bil_buffer_withdrawal', 'us-distinct-screen-20261203-v1689', '美股 · BIL分派緩衝'),
        ('us_term_bond_delayed_refund', 'us-term-bond-delayed-refund-20261203-v1690', '美股 · 債券退款時點'),
        ('hk_gold_fourth_quarter_holding', 'hk-distinct-screen-20261203-v1691', '港股 · 黃金第四季持有'),
        ('us_dev_exus_quality_sleeve', 'us-distinct-screen-20261203-v1692', '美股 · 海外品質曝險'),
        ('us_vtip_hk_purchasing_power', 'us-vtip-hk-purchasing-power-20261203-v1693', '港美 · 一年期購買力'),
        ('hk_settlement_earlier_exit', 'hk-distinct-screen-20261203-v1694', '港股 · 提早交收退出'),
        ('us_fomc_quarterly_day1', 'us-distinct-screen-20261203-v1695', '美股 · 季末聯儲例會首天'),
        ('us_vtip_real_yield_regime', 'us-vtip-real-yield-regimes-20261203-v1696', '美股 · VTIP實質利率'),
        ('hk_champion_reit_confirmed_distribution', 'hk-distinct-screen-20261203-v1697', '港股 · 冠君分派確認'),
        ('us_confidence_recovery_equity_weight', 'us-distinct-screen-20261203-v1698', '美股 · 信心改善與股倉'),
        ('us_vtip_fresh_two_year', 'us-vtip-fresh-two-year-entry-20261203-v1699', '美股 · VTIP兩年新帳'),
        ('hk_cgn_on_grid_ratio', 'hk-distinct-screen-20261203-v1700', '港股 · 核電上網率'),
        ('us_confidence_timestamp_qualified', 'us-distinct-screen-20261203-v1701', '美股 · 消費者信心補證'),
        ('hk_03195_capture_next_window', 'research-next-capture-20261203-v1702', '港股 · 03195取证日程'),
        ('hk_cash_fund_switch', 'hk-distinct-screen-20261203-v1703', '港股 · 港幣貨基切換'),
        ('us_implied_realized_variance', 'us-distinct-screen-20261203-v1704', '美股 · 隱含與已實現方差'),
        ('us_vtip_two_year_paired_risk', 'us-vtip-two-year-paired-risk-20261203-v1705', '美股 · VTIP兩年收益與回撤'),
        ('hk_hstech_turnover_price', 'hk-distinct-screen-20261203-v1706', '港股 · 恒科成交均價偏離'),
        ('us_implied_correlation_weighting', 'us-distinct-screen-20261203-v1707', '美股 · 隱含相關性與等權'),
        ('hk_gaoteng_periodic_income', 'hk-gaoteng-income-withdrawal-20261203-v1708', '港股 · 港幣貨基定期提款'),
        ('hk_tech_gold_hedge', 'hk-distinct-screen-20261203-v1709', '港股 · 恒科技金對沖'),
        ('us_credit_spread_short_bond', 'us-distinct-screen-20261203-v1710', '美股 · 信用利差短債輪換'),
        ('hk_03195_three_month_rolling', 'hk-03195-fresh-quarter-20261203-v1711', '港股 · 03195三個月帳戶'),
        ('hk_hstech_no_trade_band', 'hk-distinct-screen-20261203-v1712', '港股 · 恒科免調倉區間'),
        ('us_card_delinquency_sector', 'us-distinct-screen-20261203-v1713', '美股 · 信用卡逾期與消費輪換'),
        ('hk_03195_matched_holding_horizon', 'hk-03195-duration-matched-20261203-v1714', '港股 · 03195一年與提前退出'),
        ('hk_03110_dividend_fee_skip', 'hk-distinct-screen-20261203-v1715', '港股 · 03110除淨換手'),
        ('us_dividend_rebalancing_low_weight', 'us-distinct-screen-20261203-v1716', '美股 · 股息補低配'),
        ('us_spym_one_third_annual_stress', 'us-spym-one-third-budget-stress-20261203-v1717', '美股 · 標普三分之一倉早期壓力'),
        ('hk_bank_efbn_share_signal', 'hk-distinct-screen-20261203-v1718', '港股 · 銀行票據持有占比'),
        ('us_treasury_barbell_vs_ief', 'us-distinct-screen-20261203-v1719', '美股 · 長債短券對中期國債'),
        ('us_spym_annual_funding_attribution', 'us-spym-one-third-cost-attribution-20261203-v1720', '美股 · 標普按需換匯壓力歸因'),
        ('hk_hsi_earnings_yield_cash_spread', 'hk-distinct-screen-20261203-v1721', '港股 · 恒指盈利收益差'),
        ('us_xrt_holiday_season', 'us-distinct-screen-20261203-v1722', '美股 · 零售旺季持倉'),
        ('us_spym_five_open_sensitivity', 'us-spym-five-open-sensitivity-20261203-v1723', '美股 · 標普前五場入市敏感度'),
        ('hk_consumption_voucher_landlord', 'hk-distinct-screen-20261203-v1724', '港股 · 消費券與商場業主'),
        ('us_japan_partial_currency_hedge', 'us-distinct-screen-20261203-v1725', '美股 · 日本股票固定半對沖'),
        ('us_spym_position_budget_comparison', 'us-spym-position-budget-paired-20261203-v1726', '美股 · 標普倉位與回撤'),
        ('us_sp500_illiquidity_wrapper', 'us-distinct-screen-20261203-v1728', '美股 · 等權與市值權重流動性'),
        ('us_spym_position_intraday_drawdown', 'us-spym-position-intraday-risk-20261203-v1729', '美股 · 標普盤中倉位回撤'),
        ('hk_hstech_short_interest_divergence', 'hk-distinct-screen-20261203-v1727', '港股 · 恒科櫃台短售背離'),
        ('hk_hsi_positive_point_breadth', 'hk-distinct-screen-20261203-v1731', '港股 · 恒指上漲點數集中度'),
        ('us_spym_position_recovery', 'us-spym-position-recovery-20261203-v1730', '美股 · 標普倉位與虧損修復'),
        ('hk_hstech_same_index_switch_cost', 'hk-distinct-screen-20261203-v1732', '港股 · 恒科同指數換倉回本'),
        ('us_short_credit_issuer_recheck', 'us-short-credit-issuer-recheck-20261203-v1734', '美股 · 短債發行人再核'),
        ('us_spym_joint_monthly_evidence', 'us-spym-joint-outcomes-20261203-v1733', '美股 · 標普收益與等待聯合檢驗'),
        ('hk_hsi_otm_option_volume_ratio', 'hk-distinct-screen-20261203-v1735', '港股 · 恒指價外期權成交比'),
        ('us_bank_stress_cet1_relative', 'us-distinct-screen-20261203-v1736', '美股 · 銀行壓測資本與金融股'),
        ('us_spym_disjoint_annual_cohorts', 'us-spym-disjoint-cohorts-20261203-v1737', '美股 · 標普不重疊一年窗'),
        ('us_bank_stress_spy_recheck', 'us-bank-stress-spy-boundary-recheck-20261203-v1738', '美股 · 銀行壓測補報價'),
        ('hk_reit_nav_discount_frequency', 'hk-distinct-screen-20261203-v1739', '港股 · 冠君淨值折價'),
        ('hk_03195_early_auction_availability', 'hk-03195-historical-month-open-auctions-20261203-v1740', '港股 · 03195歷史月首競價'),
        ('hk_cgn_refueling_source_coverage', 'hk-distinct-screen-20261203-v1741', '港股 · 核電換料計劃披露'),
        ('us_russell_position_state_coverage', 'us-distinct-screen-20261203-v1742', '美股 · 小盤期貨持倉重複性'),
        ('hk_03195_historical_continuous_capacity', 'hk-03195-historical-continuous-availability-20261203-v1743', '港股 · 03195歷史上午價量'),
        ('hk_redchips_relative_hscei', 'hk-distinct-screen-20261203-v1744', '港股 · 紅籌相對國企指數'),
        ('us_energy_tech_diversification', 'us-distinct-screen-20261203-v1745', '美股 · 能源與科技分散'),
        ('hk_03195_two_hour_round_trip_bounds', 'hk-03195-two-hour-round-trip-bounds-20261203-v1746', '港股 · 03195兩小時雙邊費用'),
        ('hk_03110_breakout_breadth', 'hk-distinct-screen-20261203-v1747', '港股 · 03110突破廣度'),
        ('us_growth_value_turnover_buffer', 'us-distinct-screen-20261203-v1748', '美股 · 成長價值換倉門檻'),
        ('hk_03195_limit_order_entry_retry', 'hk-03195-first-week-entry-retry-20261203-v1749', '港股 · 03195月初限價重試'),
        ('hk_hsi_industry_earnings_breadth', 'hk-distinct-screen-20261203-v1750', '港股 · 恆指行業盈利廣度'),
        ('us_ijr_profitability_price', 'us-distinct-screen-20261203-v1751', '美股 · 小盤盈利資格'),
        ('hk_03195_retry_official_execution', 'hk-03195-retry-execution-evidence-20261203-v1752', '港股 · 03195重試官方價量'),
        ('us_ijr_issuer_distribution', 'us-ijr-distributions-20261203-v1753', '美股 · 小盤股息復算'),
        ('hk_hstech_gap_reversal_rate', 'hk-distinct-screen-20261203-v1754', '港股 · 恆科低開收復率'),
        ('hk_us_dec03_observed_evidence', 'hk-us-dec03-evidence-20261203-v1755', '紙面 · 03195價量與短債第八場'),
        ('hk_cnh_sgd_dividend_rotation', 'hk-distinct-screen-20261203-v1756', '港股 · 人民幣相對新元'),
        ('us_ivv_drawdown_equalweight', 'us-distinct-screen-20261203-v1757', '美股 · 大盤回撤轉等權'),
        ('hk_03195_dec03_round_trip', 'hk-03195-dec03-round-trip-20261203-v1758', '港股 · 03195雙邊成本'),
        ('us_treasury_steepening_defense', 'us-distinct-screen-20261203-v1760', '美股 · 利率曲線切換防守'),
        ('hk_mhi_hsi_futures_turnover', 'hk-distinct-screen-20261203-v1761', '港股 · 大小恒指期貨換手'),
        ('us_vtip_longer_entry_delay', 'us-vtip-longer-entry-delay-20261203-v1759', '美股 · VTI／VTIP延後入場'),
        ('hk_03110_dividend_income_dates', 'hk-distinct-screen-20261203-v1763', '港股 · 03110分派構成'),
        ('us_vtip_hkd_before_entry', 'us-vtip-hkd-before-entry-20261203-v1762', '美股 · 延遲入場港幣估值'),
        ('hk_03110_financial_reports_dates', 'hk-03110-distribution-financial-reports-20261203-v1764', '港股 · 03110財報分派時點'),
        ('us_spym_dividend_cash_hurdle', 'us-distinct-screen-20261203-v1765', '美股 · 股息超過現金利息'),
        ('us_industrial_loan_delinquency', 'us-distinct-screen-20261203-v1767', '美股 · 企業逾期與工業股'),
        ('hk_03195_morning_quarter', 'hk-03195-morning-quarter-20261203-v1766', '港股 · 03195上午入場持三月'),
        ('us_payroll_withholding_equity', 'us-distinct-screen-20261203-v1769', '美股 · 工資預扣稅與股倉'),
        ('hk_03195_morning_quarter_2025', 'hk-03195-morning-quarter-2025-20261203-v1768', '港股 · 03195上午持三月後段'),
        ('hk_03067_asymmetric_dividend_beta', 'hk-distinct-screen-20261203-v1771', '港股 · 恆科非對稱敏感度'),
        ('us_gldm_gld_whole_share_granularity', 'us-distinct-screen-20261203-v1772', '美股 · 黃金整股與現金'),
        ('hk_03195_quarter_disjoint', 'hk-03195-quarter-disjoint-20261203-v1770', '港股 · 03195非重疊三月'),
        ('hk_03081_share_class_flows', 'hk-distinct-screen-20261203-v1774', '港股 · 03081兩類份額'),
        ('hk_03195_quarter_exit_auction', 'hk-03195-quarter-exit-auction-20261203-v1773', '港股 · 03195三月退出競價'),
        ('hk_hscei_implied_vol_relative', 'hk-distinct-screen-20261203-v1776', '港股 · 國指相對引伸波幅'),
        ('us_berkshire_insurance_liquidity', 'us-distinct-screen-20261203-v1777', '美股 · 伯克希爾保險流動性'),
        ('hk_03195_quarter_predeclared_exit', 'hk-03195-quarter-predeclared-exit-20261203-v1775', '港股 · 03195事前賣出限價'),
        ('hk_03110_cash_cost_buffer', 'hk-distinct-screen-20261203-v1779', '港股 · 03110換倉費用門檻'),
        ('us_software_goodwill_asset_ratio', 'us-distinct-screen-20261203-v1780', '美股 · 軟件商譽佔比'),
        ('us_spym_budget_increment_paths', 'us-spym-matched-budget-increments-20261203-v1778', '美股 · SPYM加倉代價'),
        ('hk_hsi_dividend_futures_trading', 'hk-distinct-screen-20261203-v1782', '港股 · 股息期貨成交資格'),
        ('us_mub_ief_tax_cost', 'us-distinct-screen-20261203-v1783', '美股 · 市政債與中期國債'),
        ('us_spym_sixth_budget_two_years', 'us-spym-two-year-low-exposure-20261203-v1781', '美股 · SPYM小倉持兩年'),
        ('hk_wh_group_dividend_increase', 'hk-distinct-screen-20261203-v1785', '港股 · 萬洲國際增派'),
        ('us_spym_two_year_risk_fee_headroom', 'us-spym-two-year-risk-fee-20261203-v1784', '美股 · SPYM兩年風險與費用'),
        ('hk_fxi_spy_volume_participation', 'hk-distinct-screen-20261203-v1787', '港股 · FXI相對放量'),
        ('us_spym_public_fee_fund_timing', 'us-spym-public-fee-20261203-v1786', '美股 · SPYM公開費率與貨基時點'),
        ('us_spym_two_year_fx_stress', 'us-spym-two-year-fx-20261203-v1788', '美股 · SPYM兩年換匯壓力'),
        ('hk_rights_direct_takeup', 'hk-pal-acceptance-20261203-v1789', '港股 · 供股直接承接率'),
        ('us_spym_start_delay_fx', 'us-spym-start-delay-fx-20261203-v1790', '美股 · SPYM延遲開倉及換匯'),
        ('hk_resumption_breadth', 'hk-resumption-breadth-20261203-v1791', '港股 · 月末復牌廣度'),
        ('hk_buyback_mandate_usage', 'hk-buyback-mandate-usage-20261204-v1793', '港股 · 回購授權利用率'),
        ('us_spym_missed_order_retry', 'us-spym-missed-order-retry-20261204-v1792', '美股 · SPYM未成交後重試'),
        ('hk_03086_dec03_public_quote', 'hk-03086-dec03-public-evidence-20261204-v1794', '港股 · 03086十二月三日價量'),
        ('hk_hstech_bowley_skew', 'hk-distinct-screen-20261204-v1795', '港股 · 恆科日收益偏度'),
        ('us_spym_holiday_closed_premium', 'us-spym-holiday-closed-premium-20261204-v1796', '美股 · 長假隔夜溢價'),
        ('hk_03110_high_source_gate', 'hk-distinct-screen-20261204-v1798', '港股 · 高息ETF一年高點資格'),
        ('us_spx_settlement_week_hold', 'us-distinct-screen-20261204-v1799', '美股 · SPX月結算周'),
        ('hk_cash_fund_quarterly_ceiling', 'hk-cash-fund-quarterly-ceiling-20261204-v1797', '港股 · 港元貨基季度輪換'),
        ('hk_efbn_tender_tail', 'hk-distinct-screen-20261204-v1801', '港股 · 港元票據中標尾差'),
        ('us_spym_spts_band', 'us-distinct-screen-20261204-v1802', '美股 · 股票短債偏離帶'),
        ('hk_local_bond_cash_execution', 'hk-local-bond-cash-execution-20261204-v1800', '港股 · 港元債券及貨基成交資格'),
        ('hk_gold_cftc_concentration', 'hk-distinct-screen-20261204-v1804', '港股 · 黃金大戶持倉集中度'),
        ('us_spym_weekday_overnight', 'us-distinct-screen-20261204-v1805', '美股 · 普通交易日隔夜收益'),
        ('us_vti_bil_dec02_market_bridge', 'us-vti-bil-dec02-market-bridge-20261204-v1803', '美股 · VTI／BIL首場價量補證'),
        ('hk_champion_leverage_report', 'hk-distinct-screen-20261204-v1807', '港股 · 冠君負債率'),
        ('us_vti_open_venue_price', 'us-vti-opening-definition-20261204-v1806', '美股 · VTI開盤跨場地價差'),
        ('hk_macau_overnight_stay', 'hk-distinct-screen-20261204-v1809', '港股 · 澳門過夜旅客留宿天數'),
        ('us_vtip_listed_venue_open', 'us-vtip-open-source-split-20261204-v1808', '美股 · VTIP上市地開盤證據'),
        ('hk_rmb_trade_remit_deposit', 'hk-distinct-screen-20261204-v1811', '港股 · 人民幣貿易匯款與存款'),
        ('us_spym_two_year_2026_expiry', 'us-spym-two-year-2026-expiry-20261204-v1810', '美股 · SPYM兩年窗口續驗'),
        ('hk_manufacturing_jobs_production', 'hk-distinct-screen-20261204-v1813', '港股 · 製造業用工及產出'),
        ('us_spym_forward_budget_precheck', 'us-spym-forward-budget-precheck-20261204-v1812', '美股 · SPYM小倉前向資格'),
        ('hk_office_grade_rent', 'hk-distinct-screen-20261204-v1815', '港股 · 甲乙級寫字樓租金'),
        ('us_spym_forward_intake', 'us-spym-forward-intake-20261204-v1814', '美股 · SPYM盤前登記演練'),
        ('hk_hstech_intraday_range', 'hk-distinct-screen-20261204-v1817', '港股 · 恒科日內極差及收盤波動'),
        ('us_spym_two_year_cohort_robustness', 'us-spym-two-year-cohort-robustness-20261204-v1816', '美股 · SPYM兩年起始日穩健性'),
        ('us_lqd_ief_rate_match', 'us-distinct-screen-20261204-v1818', '美股 · 公司債與國債利率敏感度'),
        ('hk_terms_of_trade_03110', 'hk-distinct-screen-20261204-v1820', '港股 · 出入口貿易條件'),
        ('us_industrial_capacity_relative', 'us-distinct-screen-20261204-v1821', '美股 · 公用事業產能利用'),
        ('hk_trade_terms_quote_repair', 'hk-terms-trade-quote-repair-20261204-v1822', '港股 · 貿易條件補價核算'),
        ('us_spym_earned_cash', 'us-spym-earned-cash-20261204-v1819', '美股 · SPYM分派與淨值'),
        ('hk_hstech_quarter_auction', 'hk-distinct-screen-20261204-v1824', '港股 · 恒科季初開收市競價'),
        ('us_sector_overnight_downside', 'us-distinct-screen-20261204-v1825', '美股 · 行業隔夜下跌風險'),
        ('us_spym_public_dividend_fee', 'us-spym-public-dividend-fee-20261204-v1823', '美股 · SPYM公開分派費核對'),
        ('hk_hsi_deletion_03110', 'hk-distinct-screen-20261204-v1827', '港股 · 恒指剔除成份'),
        ('us_pdbc_xle_fixed_split', 'us-distinct-screen-20261204-v1828', '美股 · 商品與能源半倉比較'),
        ('us_spym_post_open_sensitivity', 'us-spym-post-open-sensitivity-20261204-v1826', '美股 · SPYM開盤後價格'),
        ('hk_hstech_path_efficiency', 'hk-distinct-screen-20261204-v1830', '港股 · 恒科價格路徑效率'),
        ('us_ijr_iwm_turnover', 'us-distinct-screen-20261204-v1831', '美股 · 小盤成交額輪動'),
        ('hk_gaoteng_distribution_class', 'hk-gaoteng-distribution-class-20261204-v1829', '港股 · 高騰派息類現金流'),
        ('hk_hstech_quarter_first_week', 'hk-distinct-screen-20261204-v1833', '港股 · 恒科季首五日'),
        ('us_vig_schd_distribution_smoothness', 'us-distinct-screen-20261204-v1834', '美股 · 兩類股息基金平滑度'),
        ('hk_gaoteng_paper_cash_benchmark', 'hk-gaoteng-paper-cash-benchmark-20261204-v1832', '登記 · 高騰現金對照原始意向'),
        ('hk_wti_term_hk_dividend', 'hk-distinct-screen-20261204-v1836', '港股 · WTI近遠月與高息股'),
        ('us_vea_clock_gap', 'us-distinct-screen-20261204-v1837', '美股 · 兩地換鐘時間差'),
        ('us_schb_spym_one_sixth', 'us-schb-spym-one-sixth-20261204-v1835', '美股 · SCHB與SPYM整股比較'),
        ('hk_dividend_volume_close_position', 'hk-distinct-screen-20261204-v1839', '港股 · 高成交日收盤位置'),
        ('us_u6_u3_labor_shortfall', 'us-distinct-screen-20261204-v1840', '美股 · 廣義失業差'),
        ('us_schb_spym_2022_downside', 'us-schb-spym-2022-downside-20261204-v1838', '美股 · SCHB拆股前下跌段'),
        ('hk_yen_tff_03110', 'hk-distinct-screen-20261204-v1842', '港股 · 日圓槓桿倉位與高息'),
        ('us_cor3m_vea_spym', 'us-distinct-screen-20261204-v1843', '美股 · 隱含相關性切換'),
        ('research_qualification_repair', 'hk-research-gates-20261204-v1841', '港美 · 高點補證與篩退原因'),
        ('hk_rail_intermodal_03110', 'hk-distinct-screen-20261204-v1845', '港股 · 鐵路聯運訊號'),
        ('us_walmart_cash_retention', 'us-distinct-screen-20261204-v1846', '美股 · 零售現金與行業切換'),
        ('hk_yen_tff_friction_bridge', 'hk-yen-tff-friction-bridge-20261204-v1844', '港股 · 日圓訊號成本拆解'),
        ('hk_pmi_purchase_production', 'hk-distinct-screen-20261204-v1848', '港股 · PMI采购与生产差'),
        ('us_unh_claims_reserve', 'us-distinct-screen-20261204-v1849', '美股 · 医疗赔款准备'),
        ('us_schb_spym_exposure_attribution', 'us-schb-spym-exposure-attribution-20261204-v1847', '美股 · SCHB与SPYM仓位归因'),
        ('hk_hyg_discount_03110', 'hk-distinct-screen-20261204-v1851', '港股 · 美高息債折價與03110'),
        ('us_india_brazil_equal', 'us-distinct-screen-20261204-v1852', '美股 · 印度巴西ETF等額配置'),
        ('hk_03195_exit_evidence_value', 'hk-03195-exit-evidence-value-20261204-v1850', '港股 · 03195退出缺證的影響'),
        ('hk_department_supermarket_growth', 'hk-distinct-screen-20261204-v1854', '港股 · 百貨與超市增長差'),
        ('us_iyr_wider_real_estate', 'us-distinct-screen-20261204-v1855', '美股 · 地產ETF分散度'),
        ('us_spym_disjoint_monthly_path', 'us-spym-disjoint-monthly-path-20261204-v1853', '美股 · SPYM三段逐月損益'),
        ('hk_nonmanufacturing_expectation', 'hk-distinct-screen-20261204-v1857', '港股 · 非製造業預期與恒科'),
        ('us_spym_loss_concentration', 'us-distinct-screen-20261204-v1858', '美股 · SPYM月內虧損集中'),
        ('us_usfr_low_rate_falsification', 'us-usfr-low-rate-falsification-20261204-v1856', '美股 · USFR低息環境換匯'),
        ('hk_a50_us_equal_down_days', 'hk-distinct-screen-20261204-v1860', '港股 · 美股跌日等權與A50'),
        ('us_spym_capital_floor', 'us-distinct-screen-20261204-v1861', '美股 · SPYM半年本金下限'),
        ('us_sgov_gaoteng_calendar_regimes', 'us-sgov-gaoteng-calendar-regimes-20261204-v1859', '美股 · SGOV對港元貨基年度比較'),
        ('hk_gold_dealer_producer_position', 'hk-distinct-screen-20261204-v1863', '港股 · COMEX淨倉差與黃金'),
        ('us_jpm_noninterest_deposits', 'us-distinct-screen-20261204-v1864', '美股 · 無息存款與行業配置'),
        ('us_vti_bil_cash_smoothing', 'us-vti-bil-cash-smoothing-20261204-v1862', '美股 · VTI/BIL分派緩衝'),
        ('hk_ipo_placing_funding_share', 'hk-distinct-screen-20261204-v1866', '港股 · 新上市與配售資金差'),
        ('us_boeing_contract_liability', 'us-distinct-screen-20261204-v1867', '美股 · 預收款與待履約規模'),
        ('us_vti_bil_recovery_duration', 'us-vti-bil-recovery-duration-20261204-v1865', '美股 · VTI/BIL回撤歷時'),
        ('hk_online_retail_relative', 'hk-distinct-screen-20261204-v1869', '港股 · 線上零售相對增長'),
        ('us_sector_dollar_volume_impact', 'us-distinct-screen-20261204-v1870', '美股 · 行業成交額及價格變幅'),
        ('us_pkw_buyback_regime', 'us-pkw-buyback-regime-20261204-v1868', '美股 · PKW回購ETF跨期初篩'),
        ('hk_cathay_passenger_distance_mix', 'hk-distinct-screen-20261204-v1872', '港股 · 國泰航程結構'),
        ('us_exxon_current_debt_share', 'us-distinct-screen-20261204-v1873', '美股 · Exxon近端債務比例'),
        ('hk_03086_minimum_reserve_carry', 'hk-03086-minimum-reserve-carry-20261204-v1871', '港股 · 03086最低現金預留'),
        ('hk_wh_group_pork_cut_spread', 'hk-distinct-screen-20261204-v1875', '港股 · 豬肉分切價格與萬洲'),
        ('us_railroad_margin_pair', 'us-distinct-screen-20261204-v1876', '美股 · 兩家鐵路公司利潤率'),
        ('hk_nasdaq_four_counters_december', 'hk-nasdaq-four-counters-december-open-20261204-v1874', '港股 · 四個納指港元櫃台'),
        ('hk_credit_conditions_vintage_gate', 'hk-distinct-screen-20261204-v1878', '港股 · 信貸條件與版本修訂'),
        ('us_iwm_downside_relative_response', 'us-distinct-screen-20261204-v1879', '美股 · 小盤弱市韌性'),
        ('hk_nasdaq_continuous_capacity', 'hk-nasdaq-continuous-capacity-20261204-v1877', '港股 · 納指四櫃台連續成交'),
        ('hk_mpf_net_contribution_intensity', 'hk-distinct-screen-20261204-v1881', '港股 · 強積金淨供款強度'),
        ('us_mortgage_term_spread', 'us-distinct-screen-20261204-v1882', '美股 · 房貸期限利差'),
        ('hk_03034_partial_fill_order_cost', 'hk-03034-partial-fill-order-cost-20261204-v1880', '港股 · 03034 拆單費用'),
        ('hk_tech_ecommerce_calendar', 'hk-distinct-screen-20261204-v1884', '港股 · 電商促銷里程碑'),
        ('us_vvix_vix_divergence', 'us-distinct-screen-20261204-v1885', '美股 · 隱含波動分歧'),
        ('us_spym_early_liquidation', 'us-spym-early-liquidation-20261204-v1883', '美股 · SPYM提前退出'),
        ('hk_relative_import_prices', 'hk-distinct-screen-20261204-v1887', '港股 · 中日相對進口價格'),
        ('us_cadaud_sector_switch', 'us-distinct-screen-20261204-v1888', '美股 · 加元澳元與行業配置'),
        ('us_short_credit_paper_friction', 'us-short-credit-paper-friction-20261204-v1886', '紙面 · 短債第八場成本歸因'),
        ('hk_private_vacancy_employment', 'hk-distinct-screen-20261204-v1890', '港股 · 私營職缺與就業'),
        ('us_high_volume_up_days', 'us-distinct-screen-20261204-v1891', '美股 · 行業放量上漲日'),
        ('us_sector_win_frequency', 'us-sector-win-frequency-control-20261204-v1892', '美股 · 行業上漲頻率對照'),
        ('hk_03086_cash_gap', 'hk-03086-cash-gap-20261204-v1889', '紙面 · 03086缺口現金診斷'),
        ('hk_high_low_spread_03110', 'hk-distinct-screen-20261204-v1894', '港股 · 高低價估計買賣價差'),
        ('us_rsp_rebalance_window', 'us-distinct-screen-20261204-v1895', '美股 · 標普等權季調窗口'),
        ('us_sgov_dec02_source_bridge', 'us-sgov-dec02-source-bridge-20261204-v1893', '紙面 · SGOV現金及來源缺口'),
        ('hk_hstech_low_friction_carrier', 'hk-distinct-screen-20261204-v1897', '港股 · 恒科成本選櫃台'),
        ('us_treasury_quarter_end_duration', 'us-distinct-screen-20261204-v1898', '美股 · 季末國債久期'),
        ('hk_03195_exit_hourly_proxy', 'hk-03195-historical-hourly-20261204-v1896', '港股 · 03195歷史下午小時線'),
        ('hk_03110_overnight_intraday', 'hk-distinct-screen-20261204-v1900', '港股 · 高息ETF隔夜與日內'),
        ('us_fomc_dissent_duration', 'us-distinct-screen-20261204-v1901', '美股 · FOMC異議與國債久期'),
        ('hk_03195_hourly_provider_calibration', 'hk-03195-hourly-feed-calibration-20261204-v1899', '港股 · 03195小時線對賬'),
        ('hk_03110_friction_discount', 'hk-distinct-screen-20261204-v1903', '港股 · 高息ETF折價門檻'),
        ('us_z1_company_equity_valuation', 'us-distinct-screen-20261204-v1904', '美股 · 企業股權估值與倉位'),
        ('us_spym_fee_size_change', 'us-spym-three-month-fee-resize-20261204-v1905', '美股 · 免固定費後重新定股'),
        ('us_spym_three_month_flat_fee', 'us-spym-three-month-flat-fee-20261204-v1902', '美股 · SPYM三個月固定費'),
        ('hk_03110_price_staleness', 'hk-distinct-screen-20261204-v1907', '港股 · 高息ETF一檔內收盤'),
        ('us_wage_distribution_alfr_only', 'us-distinct-screen-20261204-v1908', '美股 · 工資分位原快照'),
        ('us_wage_distribution_bls_repair', 'us-wage-distribution-source-repair-20261204-v1909', '美股 · 工資分位補初報'),
        ('us_spym_arca_open_codes', 'us-spym-arca-open-conditions-20261204-v1906', '美股 · SPYM開盤成交條件'),
        ('us_short_credit_dec03_intake', 'us-short-credit-dec03-intake-20261204-v1910', '紙面 · 短債12月3日收盤取證'),
        ('us_spym_futu_route', 'us-spym-futu-route-20261204-v1911', '美股 · SPYM富途開盤委託'),
        ('hk_hstech_directional_turnover', 'hk-distinct-screen-20261204-v1912', '港股 · 恒科ETF漲跌日成交份額'),
        ('us_retail_supplier_financing', 'us-distinct-screen-20261204-v1913', '美股 · 零售供應商融資因子'),
        ('us_retail_supplier_financing_repair', 'us-supplier-financing-source-20261204-v1914', '美股 · 供應商融資補兩季'),
        ('hk_gold_high_dividend_spillover', 'hk-distinct-screen-20261204-v1916', '港股 · 黃金與高股息隔日反應'),
        ('us_hkd_equity_geo_switch', 'us-distinct-screen-20261204-v1917', '美股 · 港元匯率地域輪換'),
        ('us_spym_public_book', 'us-spym-public-book-20261204-v1915', '美股 · SPYM公開盤口'),
        ('hk_hstech_ordered_path', 'hk-distinct-screen-20261204-v1919', '港股 · 恆科ETF有序反彈'),
        ('us_insurance_claims_rotation', 'us-distinct-screen-20261204-v1920', '美股 · 保險行業因子'),
        ('us_insurance_claims_2026_holdout', 'us-insurance-2026-holdout-20261204-v1921', '美股 · 保險因子2026留存'),
        ('us_spym_dec04_budget', 'us-spym-dec04-budget-20261204-v1918', '美股 · SPYM前收與預算'),
        ('hk_foreign_repo_share', 'hk-distinct-screen-20261204-v1923', '港股 · 外國官方逆回購份額'),
        ('us_utility_regulatory_assets', 'us-distinct-screen-20261204-v1924', '美股 · 公用事業淨監管資產'),
        ('us_spym_close_revision', 'us-spym-close-revision-20261204-v1922', '美股 · SPYM收盤資料修訂'),
        ('us_dgro_split_date_diagnostic', 'us-dgro-split-date-20261204-v1925', '紙面 · DGRO拆股日曆覆蓋'),
        ('hk_nq_spread_position', 'hk-distinct-screen-20261204-v1927', '港股 · 納指資管價差倉'),
        ('us_tech_stock_compensation', 'us-distinct-screen-20261204-v1928', '美股 · 股權激勵現金流佔比'),
        ('us_dgro_issuer_publication_clock', 'us-dgro-source-clock-20261204-v1926', '紙面 · DGRO發行人資料時鐘'),
        ('us_dgro_nyse_corporate_action_coverage', 'us-dgro-nyse-coverage-20261204-v1929', '紙面 · NYSE拆股覆蓋反例'),
        ('hk_wh_group_shipment_mix', 'hk-distinct-screen-20261204-v1931', '港股 · 萬洲國際出貨構成'),
        ('us_industrial_receivables', 'us-distinct-screen-20261204-v1932', '美股 · 工業流動應收率'),
        ('us_dgro_same_session_archive', 'us-dgro-archive-assembly-20261204-v1930', '紙面 · DGRO同日資料組包'),
        ('us_close_secondary_sources', 'us-close-secondary-20261204-v1933', '美股 · 收盤備用來源'),
        ('hk_listing_count_growth', 'hk-distinct-screen-20261204-v1934', '港股 · 上市公司存量'),
        ('us_defense_pension_liabilities', 'us-distinct-screen-20261204-v1935', '美股 · 國防企業退休負債'),
        ('hk_03152_conditional_marks', 'hk-03152-conditional-marks-20261204-v1936', '紙面 · 03152兩日條件估值'),
        ('hk_mainland_relative_turnover', 'hk-distinct-screen-20261204-v1938', '港股 · 內地企業相對換手'),
        ('us_retail_lease_liability', 'us-distinct-screen-20261204-v1939', '美股 · 家居零售租賃負擔'),
        ('hk_03152_friction', 'hk-03152-friction-20261204-v1937', '紙面 · 03152費用與回本價'),
        ('hk_typhoon_high_dividend', 'hk-distinct-screen-20261204-v1941', '港股 · 風球後高息ETF'),
        ('us_nasdaq_annual_reconstitution', 'us-distinct-screen-20261204-v1942', '美股 · 納指年度換樣窗口'),
        ('us_spym_delayed_entry_budget', 'us-spym-delayed-entry-budget-20261204-v1940', '美股 · SPYM延後入場價差'),
        ('hk_wh_bio_profit_gap', 'hk-distinct-screen-20261204-v1944', '港股 · 萬洲利潤口徑差'),
        ('us_consumer_session_spread', 'us-distinct-screen-20261204-v1945', '美股 · 消費板塊盤中隔夜差'),
        ('us_spym_partial_fill', 'us-spym-partial-fill-20261204-v1943', '美股 · SPYM少成交一股'),
        ('hk_hkd_narrow_money_spread', 'hk-distinct-screen-20261204-v1947', '港股 · 港元狹義貨幣增速差'),
        ('us_rate_shock_defensive', 'us-distinct-screen-20261204-v1948', '美股 · 長債衝擊行業輪換'),
        ('us_short_credit_stability_review', 'us-short-credit-stability-review-20261204-v1946', '紙面 · 短債穩定性驗收'),
        ('hk_reit_property_income_gap', 'hk-distinct-screen-20261204-v1950', '港股 · 冠君物業收入差'),
        ('us_cftc_position_factor', 'us-distinct-screen-20261204-v1951', '美股 · CFTC持倉因子'),
        ('us_short_credit_late_evidence', 'us-short-credit-late-qualification-20261204-v1949', '紙面 · 短債美東17:30取證'),
        ('us_dollar_position_static_priority', 'us-dollar-position-static-priority-20261204-v1952', '美股 · 美元期貨因子對照'),
        ('hk_approved_undrawn_mortgage', 'hk-distinct-screen-20261204-v1954', '港股 · 按揭已批未提取'),
        ('us_spym_stale_high_switch', 'us-distinct-screen-20261204-v1955', '美股 · 未創新高轉短債'),
        ('us_sgov_dec03_public_evidence', 'us-sgov-dec03-public-evidence-20261204-v1953', '紙面 · SGOV 12/03取證'),
        ('hk_power_coal_intensity', 'hk-distinct-screen-20261204-v1957', '港股 · 供電煤耗與利用小時'),
        ('us_tic_official_treasury_flow', 'us-distinct-screen-20261204-v1958', '美股 · 海外官方購債'),
        ('us_spym_cash_yield_hurdle', 'us-spym-cash-yield-hurdle-20261204-v1956', '美股 · SPYM現金收益門檻'),
        ('hk_hstech_month_end_reversal', 'hk-distinct-screen-20261204-v1960', '港股 · 恒科月末反轉'),
        ('us_pharma_rnd_intensity', 'us-distinct-screen-20261204-v1961', '美股 · 製藥研發強度'),
        ('us_spym_odd_lot_auction', 'us-spym-odd-lot-auction-20261204-v1959', '美股 · SPYM零股開盤競價'),
        ('hk_dividend_lead_tech', 'hk-distinct-screen-20261204-v1963', '港股 · 高息股領先恒科'),
        ('us_energy_gold_mix', 'us-distinct-screen-20261204-v1964', '美股 · 能源股與黃金'),
        ('hk_gaoteng_futu_redemption', 'hk-gaoteng-futu-shareclass-20261204-v1962', '港美 · 高騰贖回費用'),
        ('hk_rrr_a50_event', 'hk-distinct-screen-20261204-v1966', '港股 · 全面降準生效'),
        ('us_commercial_paper_term_gap', 'us-distinct-screen-20261204-v1967', '美股 · 商業票據期限差'),
        ('us_vtip_live_intent_intake', 'us-vtip-live-intent-intake-20261204-v1965', '紙面 · VTI／VTIP盤前登記'),
        ('hk_index_options_turnover_gap', 'hk-distinct-screen-20261204-v1969', '港股 · 國指恒指期權成交差'),
        ('us_staples_inventory_turn', 'us-distinct-screen-20261204-v1970', '美股 · 消費品庫存周轉'),
        ('us_vtip_open_observer', 'us-vtip-open-observer-20261204-v1968', '紙面 · VTI／VTIP開盤證據'),
        ('hk_ccass_isi_si', 'hk-distinct-screen-20261204-v1972', '港股 · 投資者交收筆數'),
        ('us_sofr_distribution_width', 'us-distinct-screen-20261204-v1973', '美股 · SOFR成交分布'),
        ('us_vtip_first_session_valuation', 'us-vtip-first-session-valuations-20261204-v1971', '紙面 · VTI／VTIP首日估值'),
        ('hk_wh_lunar_new_year', 'hk-distinct-screen-20261204-v1975', '港股 · 萬洲春節前效應'),
        ('us_fomc_growth_response', 'us-distinct-screen-20261204-v1976', '美股 · FOMC成長股反應'),
        ('us_vtip_distribution_transition', 'us-vtip-distribution-transition-20261204-v1974', '紙面 · VTI／VTIP分派再投'),
        ('hk_a50_board_lot_utilization', 'hk-distinct-screen-20261204-v1978', '港股 · A50整手資金利用率'),
        ('us_russell_sp500_futures_open_interest', 'us-distinct-screen-20261204-v1979', '美股 · 羅素相對標普期貨未平倉量'),
        ('us_vtip_issuer_cash_sources', 'us-vti-vtip-bil-issuer-evidence-20261204-v1977', '紙面 · VTI／VTIP／BIL分派來源'),
        ('hk_exchange_fund_bill_bid_yield', 'hk-distinct-screen-20261204-v1981', '港股 · 外匯基金票據拍賣'),
        ('us_growth_staples_static_blend', 'us-distinct-screen-20261204-v1982', '美股 · 成長與必需消費組合'),
        ('us_vtip_loss_recovery', 'us-vtip-loss-recovery-20261204-v1980', '紙面候選 · VTI／VTIP歷史回撤恢復'),
        ('hk_style_momentum_winsor_single_day', 'hk-distinct-screen-20261204-v1984', '港股 · 去極值風格動量'),
        ('us_auto_serious_delinquency_transition', 'us-distinct-screen-20261204-v1985', '美股 · 汽車貸款嚴重拖欠與可選消費'),
        ('us_short_credit_source_reuse', 'us-short-credit-source-reuse-20261204-v1983', '紙面 · 短債行情及發行人憑據'),
        ('hk_03086_review_cash_reserve', 'hk-distinct-screen-20261204-v1987', '港股 · 03086月評前現金預留'),
        ('us_gold_broad_commodity_cash_blend', 'us-distinct-screen-20261204-v1988', '美股 · 黃金及廣義商品分散'),
        ('us_spym_joint_execution_cash', 'us-spym-joint-friction-20261204-v1986', '美股 · SPYM聯合交易壓力'),
        ('us_short_credit_dec03_0950', 'us-short-credit-dec03-refresh-20261204-v1992', '紙面 · 短債12/03行情及發行人'),
        ('hk_03195_historical_trade_cover', 'hk-distinct-screen-20261204-v1990', '港股 · 03195歷史普通成交證據'),
        ('us_stock_tips_joint_loss_reserve', 'us-distinct-screen-20261204-v1991', '美股 · 股債同跌的儲備切換'),
        ('hk_03086_reserve_arrival_stress', 'hk-03086-reserve-arrival-20261204-v1989', '港股 · 03086備款時點壓力'),
        ('us_short_credit_issuer_year_boundary', 'us-short-credit-year-boundary-20261204-v1993', '紙面 · 短債跨年分派驗證'),
        ('us_implied_realized_variance_gap', 'us-distinct-screen-20261204-v1995', '美股 · 隱含及實現波動差'),
        ('hk_03086_redemption_missed_entries', 'hk-distinct-screen-20261204-v1994', '港股 · 03086備款漏單重算'),
        ('hk_02819_cash_payment_vs_cash_yield', 'hk-distinct-screen-20261204-v1997', '港股 · 02819分派與貨基收益'),
        ('us_energy_retirement_liability_share', 'us-distinct-screen-20261204-v1998', '美股 · 能源退役義務比率'),
        ('hk_03086_all_original_entry_miss_sets', 'hk-03086-missed-combinations-20261204-v1996', '港股 · 03086原入場日多次漏單'),
        ('us_gold_commodity_reduced_risk_budget', 'us-gold-commodity-risk-budget-20261204-v1999', '美股 · 商品總風險預算'),
        ('hk_sfc_short_reduction_persistence', 'hk-distinct-screen-20261204-v2000', '港股 · 淡倉持續減倉'),
        ('us_fda_medical_device_recall', 'us-distinct-screen-20261204-v2001', '美股 · 醫療器械召回'),
        ('us_spym_delay_stressed_limit', 'us-spym-delayed-limit-qualification-20261204-v2002', '美股 · SPYM遲價限價容量'),
        ('hk_a50_net_creation_price_decline', 'hk-distinct-screen-20261204-v2004', '港股 · A50淨創設與下跌'),
        ('us_industrial_restructuring_breadth', 'us-distinct-screen-20261204-v2005', '美股 · 工業重組支出與寬基'),
        ('us_short_credit_dec03_morning', 'us-short-credit-dec03-morning-20261204-v2003', '紙面 · 短債第九場核對'),
        ('hk_hstech_expiration_weak_market', 'hk-distinct-screen-20261204-v2007', '港股 · 恒科期指末日現貨'),
        ('us_downside_persistence_sector', 'us-distinct-screen-20261204-v2008', '美股 · 下跌聚集與防禦週期板塊'),
        ('us_spym_daily_joint_friction', 'us-spym-joint-friction-daily-20261204-v2006', '美股 · SPYM聯合摩擦逐日核算'),
        ('hk_03195_official_csv_month_quote', 'hk-03195-data-marketplace-20261204-v2012', '港股 · 03195逐筆月檔報價'),
        ('hk_electric_tariff_plan_surprise', 'hk-distinct-screen-20261204-v2010', '港股 · 港燈基本費偏差'),
        ('us_period_filings_reporting_lag', 'us-distinct-screen-20261204-v2011', '美股 · 公司財報提交速度'),
        ('us_spym_per_10k_net_value', 'us-spym-net-value-per-10k-20261204-v2009', '美股 · SPYM每萬港元收益'),
        ('hk_xiaomi_handset_gross_per_unit', 'hk-distinct-screen-20261204-v2014', '港股 · 小米手機單台毛利'),
        ('us_covered_call_vs_small_nasdaq', 'us-distinct-screen-20261204-v2015', '美股 · 備兌基金與低倉納指'),
        ('us_spym_dec04_late_previous_close', 'us-spym-dec04-prev-close-late-20261204-v2016', '美股 · SPYM前收覆核'),
        ('us_short_credit_dec03_after1100', 'us-short-credit-dec03-after1100-20261204-v2013', '紙面 · 短債11時後核對'),
        ('hk_green_retail_bond_cash_reference', 'hk-distinct-screen-20261204-v2018', '港股 · 綠色零售債券利率比較'),
        ('us_merger_arbitrage_etf_bil', 'us-distinct-screen-20261204-v2019', '美股 · 併購價差ETF對照'),
        ('us_spym_bzx_snapshot_coverage_review', 'us-spym-bzx-window-review-20261204-v2017', '美股 · SPYM BZX旁證驗收'),
        ('hk_a50_dividend_fx_batching', 'hk-distinct-screen-20261204-v2021', '港股 · A50人民幣股息換匯'),
        ('us_em_local_bond_stock_cash', 'us-distinct-screen-20261204-v2022', '美股 · 本幣新興債儲備'),
        ('hk_03086_temporary_reserve_drawdown', 'hk-03086-stage-cash-daily-risk-20261204-v2020', '港股 · 03086臨時備款日末風險'),
        ('hk_loan_use_growth', 'hk-distinct-screen-20261204-v2023', '港股 · 貸款用途增長差'),
        ('us_emlc_distributions_verified', 'us-distinct-screen-20261204-v2024', '美股 · EMLC分派復核及費後結果'),
        ('hk_03086_q1_reserve_calendar', 'hk-03086-q1-reserve-calendar-20261204-v2025', '港股 · 03086年初備款日曆'),
        ('hk_credit_card_distress', 'hk-distinct-screen-20261204-v2026', '港股 · 信用卡壞賬訊號'),
        ('us_beverage_effective_tax', 'us-distinct-screen-20261204-v2027', '美股 · 飲料企業所得稅負'),
        ('us_sgov_revision_offline', 'us-sgov-revision-reconcile-20261204-v2028', '美股 · SGOV成交量修訂離線復核'),
        ('hk_a50_distribution_selection', 'hk-distinct-screen-20261204-v2029', '港股 · A50分派率選基'),
        ('us_jaaa_cash_event_source', 'us-distinct-screen-20261204-v2030', '美股 · JAAA分派核驗'),
        ('us_dgro_split_positive_control', 'us-dgro-split-control-20261204-v2031', '美股 · DGRO拆股資料正對照'),
        ('us_jaaa_tax_archive_replay', 'us-jaaa-2023-distribution-20261204-v2032', '美股 · JAAA分派補證及費後復算'),
        ('us_dgro_split_cross_issuer', 'us-dgro-split-cross-source-20261204-v2034', '美股 · DGRO跨來源拆股核驗'),
        ('hk_reit_prime_hibor', 'hk-distinct-screen-20261204-v2033', '港股 · 冠君利率差'),
        ('hk_quarterly_spending_reserve', 'hk-distinct-screen-20261204-v2035', '港股 · 季度支出備款'),
        ('us_sector_leadership_persistence', 'us-distinct-screen-20261204-v2036', '美股 · 行業領漲延續'),
        ('us_dgro_symbol_actions', 'us-dgro-symbol-actions-20261204-v2037', '美股 · DGRO逐標的公司行動'),
        ('hk_03115_inverse_lot_hedge', 'hk-distinct-screen-20261204-v2038', '港股 · 03115零散對沖'),
        ('us_bond_holiday_financials', 'us-distinct-screen-20261204-v2039', '美股 · 債市假期金融股'),
        ('us_spym_four_cboe_venues', 'us-spym-cboe-four-venues-20261204-v2040', '美股 · SPYM四場地盤口'),
        ('hk_ccb_loan_quality', 'hk-distinct-screen-20261204-v2041', '港股 · 建行貸款質素'),
        ('us_chf_hedge_fxf', 'us-distinct-screen-20261204-v2042', '美股 · 瑞郎信託避險'),
        ('us_spym_extra_ticket_cost', 'us-spym-extra-ticket-cost-20261204-v2043', '美股 · SPYM額外訂單費'),
        ('hk_03110_exdate_exit', 'hk-distinct-screen-20261204-v2044', '港股 · 03110除淨退出'),
        ('us_dia_price_weighted', 'us-distinct-screen-20261204-v2045', '美股 · 道指價格加權'),
        ('us_short_credit_annual_pdf', 'us-short-credit-annual-pdf-20261204-v2046', '美股 · 短債分派年度原件'),
        ('us_dia_cash_repair_replay', 'us-dia-distribution-repair-20261204-v2047', '美股 · DIA分派補證及費後復算'),
        ('hk_low_correlation_two_etfs', 'hk-distinct-screen-20261204-v2048', '港股 · 低相關ETF配置'),
        ('us_short_credit_issuer_arrival', 'us-short-credit-issuer-arrival-20261204-v2049', '美股 · 短債發行人資料到達'),
        ('hk_two_lot_accumulation', 'hk-distinct-screen-20261204-v2050', '港股 · 03110攢兩手費用'),
        ('us_vix_dealer_positioning', 'us-distinct-screen-20261204-v2051', '美股 · VIX期貨經紀商倉位'),
        ('hk_03086_reserve_carry', 'hk-03086-reserve-carry-20261204-v2052', '港股 · 03086年初備款成本'),
        ('hk_hstech_limit_fallback', 'hk-distinct-screen-20261204-v2053', '港股 · 恒生科技ETF替代'),
        ('us_industrial_material_equipment', 'us-distinct-screen-20261204-v2054', '美股 · 材料與設備產量'),
        ('us_g17_material_equipment_net', 'us-g17-production-net-20261204-v2056', '美股 · 材料與設備費後復算'),
        ('us_spym_stressed_cash_grid', 'us-spym-stressed-cash-grid-20261204-v2055', '美股 · SPYM現金年率壓力'),
        ('hk_champion_leasing_signal', 'hk-distinct-screen-20261204-v2057', '港股 · 冠君租務訊號'),
        ('us_sector_downside_beta', 'us-distinct-screen-20261204-v2058', '美股 · 下跌敏感度輪動'),
        ('research_export_io_profile', 'research-export-profile-20261204-v2059', '研究 · 看板證據讀取'),
        ('hk_03086_cash_release_early', 'hk-distinct-screen-20261204-v2060', '港股 · 03086提前備款'),
        ('us_two_etf_integer_rebalance', 'us-distinct-screen-20261204-v2061', '美股 · 雙ETF整股再平衡'),
        ('us_spym_disjoint_joint_cost', 'us-spym-disjoint-joint-cost-20261204-v2062', '美股 · SPYM不重疊成本壓力'),
        ('hk_gold_silver_confirmation', 'hk-distinct-screen-20261204-v2063', '港股 · 金銀訊號'),
        ('us_etf_split_entry_timing', 'us-distinct-screen-20261204-v2064', '美股 · ETF拆股入場時點'),
        ('hk_03086_cash_release_by_capital', 'hk-03086-advance-size-grid-20261204-v2065', '港股 · 03086三檔備款'),
        ('hk_hti_far_month_open_interest', 'hk-distinct-screen-20261204-v2066', '港股 · 恒科遠月持倉'),
        ('us_schd_sgov_low_equity_weight', 'us-distinct-screen-20261204-v2067', '美股 · SCHD與短債組合'),
        ('us_short_credit_common_entry_path', 'us-short-credit-entry-relative-20261204-v2068', '美股 · 短債入場敏感度'),
        ('hk_a50_price_quantile_shift', 'hk-distinct-screen-20261204-v2069', '港股 · A50價格分位'),
        ('us_hyg_spread_tactical', 'us-distinct-screen-20261204-v2070', '美股 · 高收益債利差'),
        ('hk_03086_same_cash_static_lot', 'hk-03086-carry-matched-lot-20261204-v2071', '港股 · 03086同息靜持對照'),
        ('hk_03067_entry_cost_hurdle', 'hk-distinct-screen-20261204-v2072', '港股 · 恒科入場成本門檻'),
        ('us_usmv_beta_matched_cash', 'us-distinct-screen-20261204-v2073', '美股 · 最低波動與市場敏感度'),
        ('us_spym_cash_income_dependence', 'us-spym-cash-income-dependence-20261204-v2074', '美股 · SPYM現金利息佔比'),
        ('hk_link_scrip_cash_comparison', 'hk-distinct-screen-20261204-v2075', '港股 · 領展實物分派'),
        ('us_small_cap_curve_profitability', 'us-distinct-screen-20261204-v2076', '美股 · 小盤盈利與利率曲線'),
        ('us_sgov_known_revision_gap', 'us-sgov-repeat-revision-guard-20261204-v2077', '美股 · SGOV修訂與原生缺口'),
        ('hk_wh_group_ocf_margin', 'hk-distinct-screen-20261204-v2078', '港股 · 萬洲現金流率'),
        ('us_eafe_hedge_stock_cash', 'us-distinct-screen-20261204-v2079', '美股 · EAFE匯率對沖'),
        ('us_dgro_same_session_early_parts', 'us-dgro-issuer-reuse-boundary-20261204-v2080', '美股 · DGRO同日取證復用'),
        ('hk_macao_ivs_share_mgm', 'hk-distinct-screen-20261204-v2081', '港股 · 澳門個人遊佔比'),
        ('us_mbb_iei_sgov', 'us-distinct-screen-20261204-v2082', '美股 · 按揭債與中期國債'),
        ('us_dgro_dec03_original_source', 'us-dgro-dec03-issuer-progress-20261204-v2083', '美股 · DGRO原生資料進度'),
        ('hk_hibor_mortgage_share', 'hk-distinct-screen-20261204-v2084', '港股 · 拆息按揭份額'),
        ('us_dgro_two_structure_probe', 'us-dgro-structure-only-intake-20261204-v2086', '美股 · DGRO兩端點探測'),
        ('us_qqqe_distribution_archive', 'us-qqqe-issuer-cash-20261204-v2087', '美股 · QQQE發行人分派核對'),
        ('hk_exports_diffusion', 'hk-distinct-screen-20261204-v2088', '港股 · 出口地區廣度'),
        ('us_short_credit_dec03_cash_bridge', 'us-short-credit-dec03-cash-bridge-20261204-v2089', '美股 · 短債第九場條件估值'),
        ('hk_03110_daily_return_runs', 'hk-distinct-screen-20261204-v2090', '港股 · 日收益連續方向'),
        ('us_ijr_completion_sleeve', 'us-distinct-screen-20261204-v2091', '美股 · 小盤補充配置'),
        ('us_short_credit_prefund_frozen_limit', 'us-short-credit-prefund-frozen-limit-20261204-v2092', '美股 · 短債限價預換匯'),
        ('hk_distribution_composition_pit', 'hk-distinct-screen-20261204-v2093', '港股 · 分派組成時點'),
        ('us_spym_wait_for_dip', 'us-distinct-screen-20261204-v2094', '美股 · SPYM回落後買入'),
        ('hk_03195_exit_price_capacity', 'hk-03195-exit-capacity-concession-20261204-v2095', '港股 · 03195退出價量'),
        ('hk_03067_weekend_return_signal', 'hk-distinct-screen-20261204-v2096', '港股 · 恒科周末前收益'),
        ('us_sgov_quarterly_cash_income', 'us-distinct-screen-20261204-v2097', '美股 · 短債季度現金目標'),
        ('us_short_credit_crossyear_readiness', 'us-short-credit-crossyear-readiness-20261204-v2098', '美股 · 短債年末分派門檻'),
        ('hk_a50_inside_outside_days', 'hk-distinct-screen-20261204-v2099', '港股 · A50區間包含'),
        ('us_schd_qqqm_equity_mix', 'us-distinct-screen-20261204-v2100', '美股 · 股息與納指組合'),
        ('us_sgov_quarterly_income_bound', 'us-sgov-quarterly-income-bound-20261204-v2101', '美股 · SGOV季提上限'),
        ('hk_retail_durables_first_release', 'hk-distinct-screen-20261204-v2102', '港股 · 耐用品零售首發'),
        ('paper_resume_dec03', 'paper-resume-dec03-20261205-v2103', '紙面 · 短債第九場正式續記'),
        ('hk_stamp_change_rotation', 'hk-distinct-screen-20261205-v2104', '港股 · 印花稅變動'),
        ('us_overnight_downside_quarters', 'us-distinct-screen-20261205-v2105', '美股 · 隔夜下跌季切換'),
        ('us_dgro_calendar_first', 'us-dgro-calendar-first-20261205-v2106', '紙面 · DGRO日曆先行取證'),
        ('us_short_credit_cash_recovery', 'us-short-credit-cash-recovery-20261205-v2107', '紙面 · 短債現金平價'),
        ('hk_ccb_dividend_entry_clock', 'hk-distinct-screen-20261205-v2108', '港股 · 建行除淨入場'),
        ('us_spy_ex_dividend_avoidance', 'us-distinct-screen-20261205-v2109', '美股 · SPY避除息成本'),
        ('us_vti_bil_forward_exposure', 'us-vti-bil-forward-exposure-20261205-v2110', '紙面 · VTI／BIL整股敞口'),
        ('hk_cash_scheme_court_window', 'hk-distinct-screen-20261205-v2111', '港股 · 現金私有化法院窗口'),
        ('us_gold_treasury_half_year', 'us-distinct-screen-20261205-v2112', '美股 · 黃金短債半年切換'),
        ('us_vti_bil_rebased_integer', 'us-vti-bil-rebased-integer-20261205-v2113', '美股 · VTI／BIL整股壓力重算'),
        ('hk_ccb_efficiency_rotation', 'hk-distinct-screen-20261205-v2114', '港股 · 建行成本收入比'),
        ('us_funding_relative_tail', 'us-distinct-screen-20261205-v2115', '美股 · 融資上尾壓力'),
        ('us_vti_bil_continuous_book', 'us-vti-bil-continuous-book-20261205-v2116', '紙面 · VTI／BIL連續盤取證'),
        ('hk_april_fiscal_boundary', 'hk-distinct-screen-20261205-v2117', '港股 · 四月財年邊界'),
        ('us_heloc_acceleration_rotation', 'us-distinct-screen-20261205-v2118', '美股 · 房屋信用與消費股'),
        ('us_vti_bil_timed_book', 'us-vti-bil-timed-book-20261205-v2119', '紙面 · VTI／BIL固定窗口復驗'),
        ('hk_hkd_deposit_switch', 'hk-distinct-screen-20261205-v2120', '港股 · 港元存款與高息股'),
        ('us_cmt_rolldown_rotation', 'us-distinct-screen-20261205-v2121', '美股 · 國債票息與曲線滾降'),
        ('us_vti_bil_continuous_readiness', 'us-vti-bil-continuous-readiness-20261205-v2122', '紙面 · VTI／BIL新窗口預登記'),
        ('hk_short_register_exits', 'hk-distinct-screen-20261205-v2123', '港股 · 淡倉名單退出廣度'),
        ('us_russell_annual_reconstitution', 'us-distinct-screen-20261205-v2124', '美股 · Russell換樣'),
        ('us_dgro_two_day_cash_diagnostic', 'us-dgro-two-day-cash-diagnostic-20261205-v2125', '紙面 · DGRO兩日現金復算'),
        ('hk_champion_liability_coverage', 'hk-distinct-screen-20261205-v2126', '港股 · 冠君現款覆蓋'),
        ('us_eps_negative_open_gap', 'us-distinct-screen-20261205-v2127', '美股 · 盈利增長與低開'),
        ('hk_03086_dec04_cash', 'hk-03086-dec04-cash-20261205-v2128', '紙面 · 03086十二日現金復算'),
        ('hk_gold_direction_spread_cot', 'hk-distinct-screen-20261205-v2129', '港股 · 黃金方向倉及價差倉'),
        ('us_cash_after_capex_payout', 'us-distinct-screen-20261205-v2130', '美股 · 資本開支後現金餘量'),
        ('recent_candidate_economics', 'recent-candidate-economics-20261205-v2131', '研究 · 19個候選費後淘汰線'),
        ('hk_wh_depreciation_intensity', 'hk-distinct-screen-20261205-v2132', '港股 · 萬洲折舊強度'),
        ('us_floating_credit_pair', 'us-distinct-screen-20261205-v2133', '美股 · 浮息信用配平'),
        ('us_small_budget_spym_comparator', 'us-small-budget-spym-comparator-20261205-v2134', '美股 · 一萬港元寬基對照'),
        ('hk_ipo_stabilizing_ceiling', 'hk-distinct-screen-20261205-v2135', '港股 · 新股穩價成交高位'),
        ('us_vea_efa_composition', 'us-distinct-screen-20261205-v2136', '美股 · 發達市場地域與規模'),
        ('us_sgov_dec03_late_public', 'us-sgov-dec03-late-public-20261205-v2137', '紙面 · SGOV 12月3日公開補件'),
        ('hk_ipo_stabilizing_source_fill', 'hk-distinct-screen-20261205-v2138', '港股 · 穩價事件行情補件'),
        ('us_tips_cpi_source', 'us-distinct-screen-20261205-v2139', '美股 · 通脹保值債原值取證'),
        ('hk_ipo_stabilizing_full', 'hk-ipo-stabilizing-full-20261205-v2141', '港股 · 穩價全樣本'),
        ('us_tips_contract_cpi', 'us-tips-contract-cpi-20261205-v2142', '美股 · 通脹保值債費後實驗'),
        ('us_short_credit_cash_parity', 'us-short-credit-cash-parity-20261205-v2140', '紙面 · 短債追平現金門檻'),
        ('hk_ipo_stabilizing_continuous', 'hk-ipo-stabilizing-continuous-20261205-v2143', '港股 · 穩價連續帳戶'),
        ('us_share_count_net', 'us-distinct-screen-20261205-v2144', '美股 · 實發股數同比變化'),
        ('us_tips_continuous_usd', 'us-tips-continuous-usd-20261205-v2145', '美股 · 通脹保值債保留美元'),
        ('hk_ipo_stabilizing_risk', 'hk-ipo-stabilizing-risk-20261205-v2146', '港股 · 穩價持倉回撤'),
        ('us_pjan_defined_outcome', 'us-distinct-screen-20261205-v2147', '美股 · 年度緩衝基金'),
        ('hk_ipo_stabilizing_risk_tick', 'hk-ipo-stabilizing-risk-tick-20261205-v2149', '港股 · 穩價價格檔位複核'),
        ('hk_ipo_stabilizing_miss_one', 'hk-ipo-stabilizing-miss-one-20261205-v2148', '港股 · 穩價逐筆漏單'),
        ('hk_a50_management_fee_gap', 'hk-distinct-screen-20261205-v2150', '港股 · A50基金管理費差'),
        ('us_pjan_continuous', 'us-pjan-continuous-20261205-v2151', '美股 · 緩衝基金連續持有'),
        ('hk_ipo_stabilizing_intraday_envelope', 'hk-ipo-stabilizing-intraday-envelope-20261205-v2152', '港股 · 穩價盤中估值上界'),
        ('hk_byd_ev_mix', 'hk-distinct-screen-20261205-v2153', '港股 · 比亞迪車型結構'),
        ('us_kmlm_diversification', 'us-distinct-screen-20261205-v2154', '美股 · 管理期貨收益對照'),
        ('hk_03086_december_threshold', 'hk-03086-december-threshold-20261205-v2155', '紙面 · 03086月末條件門檻'),
        ('hk_real_payroll_retail_reit', 'hk-distinct-screen-20261205-v2156', '港股 · 實質薪金與領展'),
        ('us_income_funded_spym', 'us-distinct-screen-20261205-v2157', '美股 · 短票分派累積寬基'),
        ('us_income_funded_spym_flexfee', 'us-income-funded-spym-flexfee-20261205-v2159', '美股 · 分派補倉費用敏感性'),
        ('us_sgov_january_condition', 'us-sgov-january-condition-20261205-v2158', '紙面 · SGOV一月分派條件'),
        ('hk_reit_stamp_duty_event', 'hk-distinct-screen-20261205-v2160', '港股 · 房託印花稅豁免'),
        ('us_commodity_covariance', 'us-distinct-screen-20261205-v2161', '美股 · 商品與股市共振'),
        ('us_income_funded_spym_share_match', 'us-income-funded-spym-share-match-20261205-v2162', '美股 · 分派補倉同股數'),
        ('hk_dual_counter_launch', 'hk-distinct-screen-20261205-v2163', '港股 · 人民幣雙櫃台啟動'),
        ('us_spym_two_stage_quarter', 'us-distinct-screen-20261205-v2164', '美股 · 季內分兩批建倉'),
        ('us_vti_bil_orphan_leg', 'us-vti-bil-orphan-leg-20261205-v2165', '美股 · 股債只成交一腿'),
        ('hk_large_turnover_breadth', 'hk-distinct-screen-20261205-v2166', '港股 · 高成交額股票廣度'),
        ('us_aok_short_bond_comparison', 'us-distinct-screen-20261205-v2167', '美股 · 單基金股債對照'),
        ('us_vti_bil_orphan_hkd_cash', 'us-vti-bil-orphan-hkd-cash-20261205-v2168', '美股 · 單腿對照港元有息現金'),
        ('hk_chats_turnover_relative', 'hk-distinct-screen-20261205-v2169', '港股 · 人民幣與港元清算額'),
        ('us_fdic_failures_financial_stock', 'us-distinct-screen-20261205-v2170', '美股 · 銀行倒閉與金融股'),
        ('us_itot_bil_investability', 'us-itot-bil-investability-20261205-v2171', '美股 · 全市場整股預算'),
        ('hk_central_bank_gold', 'hk-distinct-screen-20261205-v2172', '港股 · 央行買金與黃金ETF'),
        ('us_hurricane_insurer', 'us-distinct-screen-20261205-v2173', '美股 · 颶風季與保險股'),
        ('us_itot_bil_exposure_attribution', 'us-itot-bil-exposure-attribution-20261205-v2174', '美股 · 全市場整股收益拆解'),
        ('hk_tech_connect_inclusion', 'hk-distinct-screen-20261205-v2175', '港股 · 恒生科技ETF納入港股通'),
        ('us_vix_term_treasury_duration', 'us-distinct-screen-20261205-v2176', '美股 · 波動率期限與國債久期'),
        ('hk_03086_january_lot_envelope', 'hk-03086-january-lot-envelope-20261205-v2177', '紙面 · 03086一手預算與趨勢'),
        ('hk_bank_futures_position_hk_dividend', 'hk-distinct-screen-20261205-v2178', '港股 · 銀行期貨持倉與高息ETF'),
        ('us_official_repo_currency_hedge', 'us-distinct-screen-20261205-v2179', '美股 · 官方逆回購與匯率對沖'),
        ('hk_03086_monthly_entry_funnel', 'hk-03086-monthly-entry-funnel-20261205-v2180', '紙面 · 03086歷史入場條件'),
        ('hk_discount_window_reversal_tech', 'hk-distinct-screen-20261205-v2181', '港股 · 貼現窗借款沖回與恒科'),
        ('us_defense_appropriation_xar', 'us-distinct-screen-20261205-v2182', '美股 · 國防撥款與航空航天'),
        ('hk_03110_bank_signal_attribution', 'hk-03110-bank-signal-attribution-20261205-v2183', '港股 · 03110擇時收益拆解'),
        ('hk_hstech_relative_short_sales', 'hk-distinct-screen-20261205-v2184', '港股 · 恒科ETF相對沽空'),
        ('us_temp_employment_small_caps', 'us-distinct-screen-20261205-v2185', '美股 · 派遣用工與小盤配置'),
        ('us_vti_bil_monthly_loss_frequency', 'us-vti-bil-monthly-loss-frequency-20261205-v2186', '美股 · 股債整股虧損月'),
        ('hk_mgm_table_drop_win', 'hk-distinct-screen-20261205-v2187', '港股 · 澳門中場籌碼與贏率'),
        ('us_sector_ohlc_liquidity', 'us-distinct-screen-20261205-v2188', '美股 · 金融股相對價差代理'),
        ('us_vti_bil_annual_edge_concentration', 'us-vti-bil-annual-edge-concentration-20261205-v2189', '美股 · 股債年度收益集中度'),
        ('hk_shipping_composite_vs_spot', 'hk-distinct-screen-20261205-v2190', '港股 · 出口運價與即期運價'),
        ('us_home_prices_lumber_input', 'us-distinct-screen-20261205-v2191', '美股 · 新屋與軟木成本'),
        ('us_vti_bil_quarter_equity_crisis_intraday', 'us-vti-bil-quarter-equity-crisis-intraday-20261205-v2192', '美股 · 四分之一股倉危機風險'),
        ('hk_thermal_hydro_substitution', 'hk-distinct-screen-20261205-v2193', '港股 · 水火發電替代'),
        ('us_factset_eps_revision_vs_seasonal', 'us-distinct-screen-20261205-v2194', '美股 · 盈利預測修訂'),
        ('us_dec04_close_intake', 'us-dec04-close-intake-20261205-v2195', '紙面 · 紐約12月4日收盤取證'),
        ('hk_china_tower_margin_confirmation', 'hk-distinct-screen-20261205-v2196', '港股 · 中國鐵塔經營利潤率'),
        ('us_treasury_refunding_supply_ratio', 'us-distinct-screen-20261205-v2197', '美股 · 再融資長債供給'),
        ('us_vti_bil_ticket_quantity_bounds', 'us-vti-bil-ticket-quantity-bounds-20261205-v2198', '紙面 · 股債整股與賣一邊界'),
        ('hk_hshare_full_circulation_supply', 'hk-distinct-screen-20261205-v2199', '港股 · H股全流通供給'),
        ('us_fda_first_generic_competition', 'us-distinct-screen-20261205-v2200', '美股 · 首仿批准與製藥股'),
        ('us_short_credit_dec04_early_refresh', 'us-short-credit-dec04-early-refresh-20261205-v2201', '紙面 · 短債收盤後11分鐘複查'),
        ('hk_hshare_full_circulation_qualification', 'hk-hshare-full-circulation-qualification-20261205-v2202', '港股 · H股實際可賣日期'),
        ('us_semiconductor_capacity_acceleration', 'us-distinct-screen-20261205-v2203', '美股 · 半導體產能利用率'),
        ('us_vti_bil_dec04_prior_close', 'us-vti-bil-dec04-prior-close-20261205-v2204', '紙面 · VTI／BIL前收封票'),
        ('hk_qtech_camera_mix', 'hk-distinct-screen-20261205-v2205', '港股 · 手機攝像模組升級'),
        ('us_early_close_demand', 'us-distinct-screen-20261205-v2206', '美股 · 半日市後交易需求'),
        ('us_nasdaq_dec04_query_boundary', 'us-nasdaq-dec04-query-boundary-20261205-v2207', '紙面 · Nasdaq日線日期邊界'),
        ('hk_greentown_attributable_sales', 'hk-distinct-screen-20261205-v2208', '港股 · 綠城權益銷售'),
        ('us_fomc_minutes_attention', 'us-distinct-screen-20261205-v2209', '美股 · 聯儲紀要關注重心'),
        ('us_vti_bil_nasdaq_precheck', 'us-vti-bil-nasdaq-precheck-20261205-v2210', '紙面 · 股債缺件預檢'),
        ('hk_pousheng_net_sales', 'hk-distinct-screen-20261205-v2211', '港股 · 寶勝淨銷售加速'),
        ('us_retail_margin_prices', 'us-distinct-screen-20261205-v2212', '美股 · 零售進銷價差'),
        ('us_short_credit_advisor_coverage', 'us-short-credit-advisor-coverage-20261205-v2213', '紙面 · 短債發行人覆核'),
        ('hk_a50_futures_settlement_identity', 'hk-distinct-screen-20261205-v2214', '港股 · A50期現結算價'),
        ('us_business_bankruptcy_small_cap', 'us-distinct-screen-20261205-v2215', '美股 · 破產相對增速'),
        ('us_dec04_issuer_close_marks', 'us-dec04-issuer-closing-marks-20261205-v2216', '紙面 · 交易所及發行人收盤日期'),
        ('hk_distinct_v2217', 'hk-distinct-screen-20261205-v2217', '港股 · 滬深300期指交割'),
        ('us_distinct_v2218', 'us-distinct-screen-20261205-v2218', '美股 · 電商份額變化'),
        ('us_vti_bil_block_resampling', 'us-vti-bil-block-resampling-20261205-v2219', '美股 · 股債持有期限與虧損'),
        ('hk_great_wall_production_sales', 'hk-distinct-screen-20261205-v2220', '港股 · 長城汽車產銷差'),
        ('us_spym_cost_recovery_once', 'us-distinct-screen-20261205-v2221', '美股 · 寬基單次回收本金'),
        ('us_short_credit_second_hour', 'us-short-credit-dec04-second-hour-20261205-v2222', '紙面 · 短債收市後缺件'),
        ('hk_mpf_deferred_03115', 'hk-distinct-screen-20261205-v2223', '港股 · 強積金供款順延'),
        ('us_short_credit_joint_timing', 'us-short-credit-joint-source-timing-20261205-v2225', '紙面 · 短債双組件時差'),
        ('us_core_capex_forward_preflight', 'us-core-capex-forward-preflight-20261205-v2226', '紙面 · 資本品因子取證時點'),
        ('us_core_capex_orders_shipments', 'us-distinct-screen-20261205-v2224', '美股 · 核心資本品訂單與出貨'),
        ('hk_electric_heat_warning', 'hk-distinct-screen-20261205-v2228', '港股 · 酷熱警告與港燈'),
        ('us_capex_fee_headroom', 'us-capex-fee-headroom-20261205-v2229', '美股 · 資本品因子費用餘量'),
        ('us_capex_holdout', 'us-core-capex-holdout-20261205-v2227', '美股 · 資本品因子歷史延伸'),
        ('hk_komatsu_china_zoomlion', 'hk-distinct-screen-20261205-v2231', '港股 · 施工機械工時'),
        ('us_capex_signal_fragility', 'us-capex-signal-fragility-20261205-v2232', '美股 · 資本品信號容差'),
        ('us_capex_missing_carry', 'us-core-capex-missing-carry-20261205-v2230', '美股 · 資本品缺數持倉'),
        ('us_hiring_openings', 'us-distinct-screen-20261205-v2233', '美股 · 招聘與職缺'),
        ('hk_offshore_rmb_auction', 'hk-distinct-screen-20261205-v2234', '港股 · 人民幣國債認購'),
        ('us_vti_bil_strict_book', 'us-vti-bil-strict-book-replay-20261205-v2235', '紙面 · 五秒港時取證覆核'),
        ('us_nyfed_lending_unfilled', 'us-distinct-screen-20261205-v2236', '美股 · 紐約聯儲借券需求'),
        ('hk_loaded_port_containers', 'hk-distinct-screen-20261205-v2237', '港股 · 港口重箱佔比'),
        ('us_vti_bil_disagreement_capacity', 'us-vti-bil-close-disagreement-capacity-20261205-v2238', '紙面 · 股債整股與本金餘量'),
        ('hk_dividend_currency_election', 'hk-distinct-screen-20261205-v2239', '港股 · 現金股息幣種選擇'),
        ('us_inflation_term_expectations', 'us-distinct-screen-20261205-v2240', '美股 · 通脹預期差'),
        ('paper_evidence_next', 'paper-evidence-next-20261205-v2241', '紙面 · 原賬本與待補證據'),
        ('hk_business_tendency_breadth', 'hk-distinct-screen-20261205-v2242', '港股 · 經營景氣行業廣度'),
        ('us_passenger_freight', 'us-distinct-screen-20261205-v2243', '美股 · 客運與貨運'),
        ('us_passenger_freight_common_month', 'us-passenger-freight-common-month-20261205-v2245', '美股 · 客貨運共同月份'),
        ('us_short_credit_cash_valuation', 'us-short-credit-dec04-third-hour-20261205-v2244', '紙面 · 短債與兩種現金對照'),
        ('hk_03110_limit_exit_delay', 'hk-distinct-screen-20261205-v2246', '港股 · 03110限價退出'),
        ('us_aapl_service_margin', 'us-distinct-screen-20261205-v2247', '美股 · 蘋果服務毛利'),
        ('recent_screen_attrition', 'recent-screen-attrition-20261205-v2248', '流程 · 近期24條機制各階段結果'),
        ('hk_hstech_trimmed_momentum', 'hk-distinct-screen-20261205-v2249', '港股 · 恆科去掉最大上漲日'),
        ('us_sector_down_volume', 'us-distinct-screen-20261205-v2250', '美股 · 工業與公用下跌量'),
        ('us_vti_bil_relative_recovery', 'us-vti-bil-relative-recovery-20261205-v2251', '歷史 · 股債相對回撤與恢復'),
        ('hk_fomc_hstech_relative', 'hk-distinct-screen-20261205-v2252', '港股 · 議息後恆科相對強勢'),
        ('us_sector_prior_low_reclaim', 'us-distinct-screen-20261205-v2253', '美股 · 收復前低的行業輪動'),
        ('us_sector_reclaim_later_review', 'us-sector-reclaim-later-review-20261205-v2255', '美股 · 行業輪動2026年延伸'),
        ('us_sgov_payable_check', 'us-sgov-dec04-payable-check-20261205-v2254', '紙面 · SGOV分派付款日覆核'),
        ('hk_long_holiday_exit', 'hk-distinct-screen-20261205-v2256', '港股 · 長假前離場'),
        ('us_smallcap_downside_recovery', 'us-distinct-screen-20261205-v2257', '美股 · 小型股下行反應'),
        ('hk_buyback_dec04_timed_mark', 'hk-buyback-dec04-timed-mark-20261205-v2258', '紙面 · 港股回購12月4日收盤'),
        ('hk_a50_sector_gdp_release', 'hk-distinct-screen-20261205-v2259', '港股 · A50與產業GDP初值'),
        ('us_dividend_core_covariance', 'us-distinct-screen-20261205-v2260', '美股 · 納指核心配息股搭配'),
        ('us_smallcap_fixed_cost', 'us-smallcap-cost-frontier-20261205-v2261', '歷史 · 小型股策略費用拆解'),
        ('hk_electric_coal_lng', 'hk-distinct-screen-20261205-v2262', '港股 · 港燈燃料價格'),
        ('us_cash_book_tax_gap', 'us-distinct-screen-20261205-v2263', '美股 · 現金與賬面所得稅'),
        ('us_smallcap_futu_schedule', 'us-smallcap-futu-schedule-20261205-v2264', '歷史 · 小型股公開費率複算'),
        ('hk_wh_liquidity_coverage', 'hk-distinct-screen-20261205-v2265', '港股 · 萬洲短期償債覆蓋'),
        ('us_qqqm_vig_inverse_volatility', 'us-distinct-screen-20261205-v2266', '美股 · 波動率定權後持有'),
        ('us_vti_bil_documented_fee_check', 'us-vti-bil-futu-fee-check-20261205-v2267', '歷史 · 股債公開費率複算'),
        ('hk_boc_provision_coverage', 'hk-distinct-screen-20261205-v2268', '港股 · 中行撥備覆蓋率'),
        ('us_spym_round_price_level', 'us-distinct-screen-20261205-v2269', '美股 · 標普ETF整數關口'),
        ('hk_us_wrapper_public_fee', 'hk-us-sp500-us-fee-sensitivity-20261205-v2270', '歷史 · 標普港美交易費比較'),
        ('hk_csi300_candle_asymmetry', 'hk-distinct-screen-20261205-v2271', '港股 · 滬深300上下影差'),
        ('us_range_cooling_beta_match', 'us-distinct-screen-20261205-v2272', '美股 · 振幅降溫與同貝塔替換'),
        ('hk_us_wrapper_both_public_fees', 'hk-us-sp500-both-fee-sensitivity-20261205-v2273', '歷史 · 標普港美公開費率'),
        ('hk_discount_window_reversal', 'hk-distinct-screen-20261205-v2274', '港股 · 貼現窗實際使用回落'),
        ('us_microsoft_dilution_wedge', 'us-distinct-screen-20261205-v2275', '美股 · 微軟會計稀釋'),
        ('hk_us_wrapper_fx_publication', 'hk-us-sp500-h10-release-asof-20261205-v2276', '歷史 · 標普港美下單前匯率'),
        ('hk_negative_equity_link', 'hk-distinct-screen-20261205-v2277', '港股 · 負資產按揭與領展'),
        ('us_treasury_downside_covariance', 'us-distinct-screen-20261205-v2278', '美股 · 股跌時美債久期切換'),
        ('hk_us_wrapper_cash_hurdle', 'hk-us-sp500-cash-hurdle-20261205-v2279', '歷史 · 標普港美跑贏貨基的股價餘量'),
        ('hk_bank_funding_cost_champion', 'hk-distinct-screen-20261205-v2280', '港股 · 銀行資金成本與冠君'),
        ('us_weekend_gap_rotation', 'us-distinct-screen-20261205-v2281', '美股 · 週末跳空與股指輪換'),
        ('hk_gaoteng_paper_baseline', 'hk-gaoteng-paper-baseline-20261205-v2282', '紙面 · 高騰三份額首次估值'),
        ('hk_hsi_volatility_risk_premium', 'hk-distinct-screen-20261205-v2283', '港股 · 恒指波動溢價'),
        ('us_credit_cash_gap', 'us-distinct-screen-20261205-v2284', '美股 · 信用息差與回撤'),
        ('us_short_credit_dec04_morning_followup', 'us-short-credit-dec04-followup-20261205-v2285', '紙面 · 短債12月4日取證進度'),
        ('hk_sox_down_day_support', 'hk-distinct-screen-20261205-v2286', '港股 · 半導體抗跌與恒科'),
        ('us_gulf_refinery_inputs', 'us-distinct-screen-20261205-v2287', '美股 · 灣岸原油加工量'),
        ('hk_vhsi_historical_low_price', 'hk-vhsi-small-lot-carrier-20261205-v2288', '歷史 · 恒指小額整手對照'),
        ('hk_order_export_divergence', 'hk-distinct-screen-20261205-v2290', '港股 · 製造訂單與出口分化'),
        ('us_refinery_2026_holdout', 'us-gulf-refinery-holdout-20261205-v2289', '歷史 · 煉廠候選延伸至2026前三季'),
        ('hk_corporate_direct_financing', 'hk-distinct-screen-20261205-v2291', '港股 · 企業直接融資相對政府融資'),
        ('us_new_home_stage_allocation', 'us-distinct-screen-20261205-v2292', '美股 · 住宅交付階段'),
        ('hk_small_cap_friction_sensitivity', 'hk-low-ticket-friction-counterfactual-20261205-v2293', '歷史 · 小額港股費用與滑點'),
        ('us_new_home_stage_release_clock', 'us-housing-stage-release-clock-20261205-v2294', '歷史 · 住宅交付次季首報時點'),
        ('hk_tech_short_breadth', 'hk-distinct-screen-20261205-v2295', '港股 · 恒科龍頭淡倉廣度'),
        ('us_silver_gold_risk_participation', 'us-distinct-screen-20261205-v2296', '美股 · 金銀條件風險偏好'),
        ('us_new_home_actual_equity_match', 'us-housing-stage-realized-exposure-20261205-v2297', '歷史 · 住宅交付實際股倉對照'),
        ('hk_tech_leverage_volume_cooling', 'hk-distinct-screen-20261205-v2299', '港股 · 恒科槓桿產品成交降溫'),
        ('us_smallcap_profitability_admission', 'us-distinct-screen-20261205-v2300', '美股 · 小盤盈利准入'),
        ('us_new_home_two_timely_quarters', 'us-housing-stage-2026-timely-quarter-20261205-v2298', '歷史 · 住宅交付第二及第三季'),
        ('hk_reit_office_retail_divergence', 'hk-distinct-screen-20261205-v2301', '港股 · 商場與辦公房託分化'),
        ('us_commodity_gold_monthly_breadth', 'us-distinct-screen-20261205-v2302', '美股 · 商品與黃金的相對勝率'),
        ('hk_gaoteng_accumulation_mirrored_cash', 'hk-gaoteng-mirrored-cash-20261205-v2303', '歷史 · 高騰累積與派息提款時點'),
        ('hk_vix_skew_joint_decline', 'hk-distinct-screen-20261205-v2304', '港股 · 美股波動及尾部定價回落'),
        ('us_broad_volume_time_concentration', 'us-distinct-screen-20261205-v2305', '美股 · 寬基成交量時間集中度'),
        ('us_dec04_issuer_close_followup', 'us-dec04-closing-marks-followup-20261205-v2306', '紙面 · 股債收盤憑據續查'),
        ('hk_tsmc_chip_annual_sales', 'hk-distinct-screen-20261205-v2307', '港股 · 台積電營收與中國半導體'),
        ('us_quarterly_sign_runs', 'us-distinct-screen-20261205-v2308', '美股 · 股市漲跌交替頻率'),
        ('recent_weak_market_screen_trace', 'weak-market-screen-survival-20261205-v2309', '流程 · 弱市及後續實證分流'),
        ('hk_shibor_spread_timing', 'hk-distinct-screen-20261205-v2310', '港股 · 內地貨幣市場利差'),
        ('us_airline_travel_recovery', 'us-distinct-screen-20261205-v2311', '美股 · 航空出行需求'),
        ('hk_shared_weak_market_payoff', 'hk-weak-market-shared-exposure-20261205-v2312', '歷史 · 恒科弱市收益重疊'),
        ('hk_jewelry_product_divergence', 'hk-distinct-screen-20261205-v2313', '港股 · 周大福金飾與其他首飾'),
        ('us_staples_cash_dividend_coverage', 'us-distinct-screen-20261205-v2314', '美股 · 消費股現金分紅覆蓋'),
        ('us_dec04_original_evidence', 'us-dec04-original-evidence-20261205-v2315', '紙面 · 12月4日原收盤憑據'),
        ('hk_excavator_export_offset', 'hk-distinct-screen-20261205-v2316', '港股 · 挖掘機出口抵銷內需下滑'),
        ('us_aud_cad_asset_manager_positioning', 'us-distinct-screen-20261205-v2317', '美股 · 澳元與加元資管機構持倉'),
        ('hk_weak_market_calendar_boundary', 'hk-weak-calendar-boundary-20261205-v2318', '流程 · 港股弱市跨年窗口核對'),
        ('hk_cosmetics_relative_retail', 'hk-distinct-screen-20261205-v2319', '港股 · 化妝品零售與莎莎'),
        ('us_finished_primary_capacity_gap', 'us-distinct-screen-20261205-v2320', '美股 · 製成品與原材料產能差'),
        ('us_idiosyncratic_recovery_panel', 'us-idiosyncratic-recovery-panel-20261205-v2321', '美股 · 40股跌後恢復'),
        ('hk_small_cap_alternating_etf_tickets', 'hk-distinct-screen-20261205-v2322', '港股 · 兩隻ETF輪流單票'),
        ('us_consumer_financing_share', 'us-distinct-screen-20261205-v2323', '美股 · 消費融資渠道份額'),
        ('us_historical_cross_section_source', 'us-historical-cross-section-source-20261205-v2325', '美股 · 2022年橫截面來源覆蓋'),
        ('us_dec04_price_first', 'us-dec04-price-first-20261205-v2324', '紙面 · 12月4日行情先行復核'),
        ('hk_budweiser_volume_revenue', 'hk-distinct-screen-20261205-v2326', '港股 · 百威亞太銷量與收入'),
        ('us_deferred_revenue_term_share', 'us-distinct-screen-20261205-v2327', '美股 · 科技企業遞延收入期限'),
        ('us_voo_relative_week_consistency', 'us-voo-relative-week-consistency-20261205-v2328', '美股 · 歷史股池每週相對強勢'),
        ('hk_manufacturing_order_backlog', 'hk-distinct-screen-20261205-v2329', '港股 · 製造業在手與新訂單'),
        ('us_health_benefit_ratio_shift', 'us-distinct-screen-20261205-v2330', '美股 · 醫保實際賠付與保費'),
        ('us_voo_operating_cash_floor', 'us-voo-operating-cash-floor-20261205-v2331', '美股 · 歷史股池兩年經營現金流'),
        ('hk_xiaomi_services_gross_profit_mix', 'hk-distinct-screen-20261205-v2332', '港股 · 小米服務與手機毛利結構'),
        ('us_repo_volume_mix', 'us-distinct-screen-20261205-v2333', '美股 · 回購融資成交結構'),
        ('us_vti_bil_ticket_capacity', 'us-vti-bil-ticket-capacity-20261205-v2334', '紙面 · VTI／BIL已封票價量邊界'),
        ('hk_nonmanufacturing_jobs_sales_prices', 'hk-distinct-screen-20261205-v2335', '港股 · 非製造業用工與售價'),
        ('us_japan_intervention_hedged_equities', 'us-distinct-screen-20261205-v2336', '美股 · 日本匯市干預與股市對沖'),
        ('us_recent_ticket_cost_counterfactual', 'us-recent-ticket-cost-counterfactual-20261205-v2337', '美股 · 固定交易費反事實'),
        ('hk_sino_biopharma_regulatory_event', 'hk-distinct-screen-20261205-v2338', '港股 · 中生製藥批准與臨床公告'),
        ('us_nonfinancial_cp_maturity_mix', 'us-distinct-screen-20261205-v2339', '美股 · 非金融票據期限結構'),
        ('recent_weak_market_economic_triage', 'recent-economic-screen-diagnostics-20261205-v2340', '流程 · 最近十八條經濟性篩選'),
        ('hk_us_consumer_relative_strength', 'hk-distinct-screen-20261205-v2341', '港股 · 美國消費股相對強勢'),
        ('us_warranty_cash_expense_rotation', 'us-distinct-screen-20261205-v2342', '美股 · 工業企業質保支出'),
        ('us_voo_cash_efficiency_improvement', 'us-voo-cash-efficiency-improvement-20261205-v2343', '美股 · 歷史股池現金流效率改善'),
        ('hk_baba_ads_cross_listing', 'hk-distinct-screen-20261205-v2344', '港股 · 阿里兩地相對價'),
        ('us_home_away_food_inflation', 'us-distinct-screen-20261205-v2345', '美股 · 居家與外食通脹差'),
        ('us_cash_efficiency_spgi_sensitivity', 'us-cash-efficiency-spgi-missing-sensitivity-20261205-v2346', '美股 · 現金流因子缺標敏感度'),
        ('us_spgi_2022_label_sources', 'us-spgi-2022-label-sources-20261205-v2347', '美股 · SPGI歷史缺標補證'),
        ('hk_wh_group_hog_carcass_weight', 'hk-distinct-screen-20261205-v2348', '港股 · 萬洲國際與生豬胴體重量'),
        ('us_spr_sale_notice_rotation', 'us-distinct-screen-20261205-v2349', '美股 · 戰略石油儲備招標'),
        ('us_voo_opening_gap_resilience', 'us-voo-opening-gap-resilience-20261205-v2350', '美股 · 歷史股池開盤跳空'),
        ('hk_svfs_ticket_size_reit', 'hk-distinct-screen-20261205-v2351', '港股 · 儲值支付客單與冠君'),
        ('us_fed_foreign_custody_bond_mix', 'us-distinct-screen-20261205-v2352', '美股 · 聯儲外國官方托管債券'),
        ('us_voo_low_vol_whole_share', 'us-voo-low-vol-whole-share-20261205-v2353', '美股 · 低波股票組合整股覆蓋'),
        ('hk_reit_peer_turnover_share', 'hk-distinct-screen-20261205-v2354', '港股 · 房託同業成交份額'),
        ('us_dollar_position_costs', 'us-distinct-screen-20261205-v2355', '美股 · 美元期貨倉位淨額'),
        ('us_voo_fundable_low_vol', 'us-voo-fundable-low-vol-20261205-v2356', '美股 · 四股低波與整股成本'),
        ('hk_us_semis_down_session', 'hk-distinct-screen-20261205-v2357', '港股 · 美國半導體下跌日相對表現'),
        ('us_cboe_tape_lot_mix', 'us-distinct-screen-20261205-v2358', '美股 · 場外平均每筆交易構成'),
        ('hk_gaoteng_real_holding', 'hk-gaoteng-real-holding-20261205-v2359', '港股 · 港元貨基購買力'),
        ('hk_03086_funded_exposure', 'hk-distinct-screen-20261205-v2360', '港股 · 03086實際資金日敞口'),
        ('us_sec_ftd_concentration', 'us-distinct-screen-20261205-v2361', '美股 · 市場未交付金額集中度'),
        ('us_spym_historical_reserve_stress', 'us-spym-historical-reserve-stress-20261205-v2362', '美股 · SPYM小倉與歷史有息現金'),
        ('hk_vix_term_slope_03110', 'hk-distinct-screen-20261205-v2363', '港股 · 波動率期限差與03110'),
        ('us_empire_orders_delivery', 'us-distinct-screen-20261205-v2364', '美股 · 紐約製造新訂單及交貨'),
        ('us_spym_historical_reserve_recovery', 'us-spym-historical-reserve-recovery-20261205-v2365', '美股 · SPYM小倉回撤與修復'),
        ('hk_03195_holding_overlap', 'hk-distinct-screen-20261205-v2366', '港股 · 03195非重疊持有驗證'),
        ('us_bls_job_creation_closure', 'us-distinct-screen-20261205-v2367', '美股 · 開業新增及關閉損失職位'),
        ('us_vti_bil_clock_preflight', 'us-vti-bil-clock-preflight-20261205-v2368', '美股 · 五秒旁證本機時鐘'),
        ('hk_labour_quantities_03110', 'hk-distinct-screen-20261205-v2369', '港股 · 就業與失業人數變化'),
        ('us_company_personal_tax_receipts', 'us-distinct-screen-20261205-v2370', '美股 · 企業與個人實收所得稅'),
        ('hk_gaoteng_deposit_benchmark', 'hk-gaoteng-deposit-benchmark-20261205-v2371', '港股 · 港元貨基與定存報價基準'),
        ('hk_distinct_market_v2372', 'hk-distinct-screen-20261205-v2372', '港股 · 公用事業燃料回收現金'),
        ('us_dot_cancellation_rotation', 'us-distinct-screen-20261205-v2373', '美股 · 航空取消率與股債組合'),
        ('hk_bank_fixed_quote_conditions', 'hk-bank-deposit-quote-conditions-20261205-v2374', '港股 · 萬元定存實際公開報價'),
        ('hk_sunlight_rent_gap', 'hk-distinct-screen-20261205-v2375', '港股 · 陽光房託續租差'),
        ('us_scoos_hedge_funding', 'us-distinct-screen-20261205-v2376', '美股 · 對沖基金借貸條件'),
        ('us_spym_one_year_deposit_hurdle', 'us-spym-one-year-deposit-hurdle-20261205-v2377', '美股 · SPYM一年定存門檻'),
        ('hk_pbc_mlf_change', 'hk-distinct-screen-20261205-v2378', '港股 · 人行MLF季度增量'),
        ('us_spym_variance_ratio', 'us-distinct-screen-20261205-v2379', '美股 · 跌勢持續性與低波輪動'),
        ('us_voo_receivable_intensity', 'us-voo-receivable-intensity-20261205-v2380', '美股 · 應收賬款佔比下降'),
        ('us_dhr_2022_label_sources', 'us-dhr-2022-label-sources-20261205-v2381', '美股 · DHR歷史毛收益補證'),
        ('us_voo_receivable_label_review', 'us-voo-receivable-label-review-20261205-v2382', '美股 · 應收賬款因子補標結論'),
        ('hk_cas_discount_reversal', 'hk-distinct-screen-20261205-v2383', '港股 · 恒科收市競價折價'),
        ('us_month_low_midpoint_reclaim', 'us-distinct-screen-20261205-v2384', '美股 · 寬基月度下破收回'),
        ('us_short_treasury_hkd_cash_paired', 'us-short-treasury-hkd-cash-paired-20261205-v2385', '港美 · 短期美債與港元有息現金'),
        ('us_static_defensive_sector_mix', 'us-distinct-screen-20261205-v2387', '美股 · 必需消費與醫療靜態配置'),
        ('us_sgov_qii_fee_threshold', 'us-sgov-qii-fee-threshold-20261205-v2388', '美股 · SGOV退款及分派費門檻'),
        ('paper_resume_dec04', 'paper-resume-dec04-20261205-v2389', '紙面 · 短債第十場正式續記'),
        ('hk_hktdc_export_value_confirm', 'hk-distinct-screen-20261205-v2386', '港股 · 出口信心與貿易價值'),
        ('us_sgov_quarter_hkd', 'us-sgov-quarter-hkd-20261205-v2390', '港美 · SGOV三個月換匯與現金'),
        ('us_cycle_defensive_concordance', 'us-cycle-defensive-concordance-20261205-v2391', '美股 · 週期行業強弱雙確認'),
        ('hk_a50_tech_relative_gap', 'hk-a50-tech-relative-gap-20261205-v2392', '港股 · 恒科領先後A50追趕'),
        ('us_relative_activity_income_batch', 'us-relative-activity-income-batch-20261205-v2393', '美股 · 成交活躍與分派差批篩'),
        ('hk_03110_price_volume_batch', 'hk-03110-price-volume-batch-20261205-v2394', '港股 · 03110廣度及成交方向'),
        ('us_term_treasury_liquidation', 'us-term-treasury-liquidation-20261205-v2395', '港美 · 到期型國債ETF清盤回款'),
        ('hk_02819_yearly_cash', 'hk-02819-yearly-cash-20261205-v2396', '港股 · 02819港元債券與現金'),
        ('hk_cash_scheme_universe', 'hk-cash-scheme-universe-20261205-v2397', '港股 · 現金私有化要約及失敗風險'),
        ('hk_cash_scheme_headlines', 'hk-cash-scheme-headlines-20261205-v2398', '港股 · 私有化公告覆蓋及失敗'),
        ('hk_cash_scheme_documents', 'hk-cash-scheme-documents-20261205-v2399', '港股 · 現金私有化條款與終局'),
        ('hk_cash_scheme_account_stress', 'hk-cash-scheme-account-stress-20261205-v2400', '港股 · 現金私有化三檔帳戶'),
        ('hk_cash_scheme_concurrency', 'hk-cash-scheme-concurrency-20261205-v2401', '港股 · 私有化重疊回撤與結算'),
        ('us_exus_dividend_growers', 'us-exus-dividend-growers-20261205-v2402', '美股 · 非美股息增長ETF'),
        ('us_exus_dividend_yield_stability', 'us-exus-dividend-yield-stability-20261205-v2403', '美股 · 非美高股息跨期與集中度'),
        ('us_exus_quality', 'us-exus-quality-20261205-v2404', '美股 · 非美行業中性質量'),
        ('us_jpst_carry', 'us-jpst-carry-20261205-v2405', '美股 · JPST超短信貸收益'),
        ('us_avuv_iwn_match', 'us-avuv-iwn-match-20261205-v2406', '美股 · AVUV小盤價值同類對照'),
        ('us_avuv_unified', 'us-avuv-unified-20261205-v2407', '美股 · AVUV三隻基金同帳復算'),
        ('us_xyld_buywrite', 'us-xyld-buywrite-20261205-v2408', '美股 · XYLD備兌期權收益'),
        ('us_nasdaq_rebalance', 'us-nasdaq-rebalance-20261205-v2409', '美股 · 納指ETF日重置賣壓'),
        ('hk_hsi_inclusion', 'hk-hsi-inclusion-20261205-v2410', '港股 · 恒指納入與整手門檻'),
        ('us_treasury_barbell', 'us-treasury-barbell-20261205-v2411', '美股 · 長短端國債靜態配置'),
        ('us_wti_wrapper', 'us-wti-wrapper-20261205-v2412', '美股 · WTI期限配置與開倉資格'),
        ('us_rwl_revenue_weight', 'us-rwl-revenue-weight-20261205-v2413', '美股 · 標普營收加權與集中度'),
        ('us_emxc_fixed_exclusion', 'us-emxc-fixed-exclusion-20261205-v2414', '美股 · EMXC新興市場配置'),
        ('us_emxc_risk_attribution', 'us-emxc-risk-attribution-20261205-v2415', '美股 · EMXC雙源風險與前向規則'),
        ('us_emxc_open_readiness', 'us-emxc-open-readiness-20261205-v2416', '美股 · EMXC首場開盤預檢'),
        ('us_spxt_tech_exclusion', 'us-spxt-tech-exclusion-20261205-v2417', '美股 · SPXT剔除資訊科技'),
        ('hk_capped_cash_tender', 'hk-capped-cash-tender-20261205-v2418', '港股 · 限額現金回購要約'),
        ('hk_capped_cash_tender_entry', 'hk-capped-cash-tender-entry-20261205-v2419', '港股 · 回購要約成交條件'),
        ('hk_capped_cash_tender_cross_year', 'hk-capped-cash-tender-cross-year-20261205-v2420', '港股 · 回購要約跨年復核'),
        ('hk_director_onmarket_disclosure', 'hk-director-onmarket-disclosure-20261206-v2421', '港股 · 董事增持公開時點'),
        ('hk_director_cluster_qualification', 'hk-director-cluster-qualification-20261206-v2422', '港股 · 雙董事場內增持'),
        ('hk_director_within_stock', 'hk-director-within-stock-20261206-v2423', '港股 · 雙董事同股對照'),
        ('us_revenue_guidance_revision', 'us-revenue-guidance-revision-20261206-v2424', '美股 · 年度營收指引修訂'),
        ('us_revenue_guidance_five_session', 'us-revenue-guidance-five-session-20261206-v2425', '美股 · 營收指引五場檢驗'),
        ('us_spac_mandatory_liquidation', 'us-spac-mandatory-liquidation-20261206-v2426', '美股 · SPAC普通股自動清算'),
        ('us_cef_term_liquidation', 'us-cef-term-liquidation-20261206-v2427', '美股 · 封閉式基金到期清算'),
        ('us_cef_approved_liquidation', 'us-cef-approved-liquidation-20261206-v2428', '美股 · 基金獲批清算與尾款'),
        ('us_spinoff_first_regular', 'us-spinoff-first-regular-20261206-v2429', '美股 · 分拆新股首場'),
        ('hk_sfc_concentration_filter', 'hk-sfc-concentration-filter-20261206-v2430', '港股 · 股權集中風險過濾'),
        ('hk_sfc_filter_candidate_replay', 'hk-sfc-filter-candidate-replay-20261206-v2431', '港股 · 集中公告候選回放'),
        ('hk_ipo_cornerstone_unlock', 'hk-ipo-cornerstone-unlock-20261206-v2432', '港股 · IPO基石解禁'),
        ('hk_ipo_cornerstone_holdout', 'hk-ipo-cornerstone-unlock-holdout-20261206-v2433', '港股 · 基石解禁留出檢驗'),
        ('hk_ipo_cornerstone_controls', 'hk-ipo-cornerstone-controls-20261206-v2434', '港股 · 基石解禁同股與交收檢驗'),
        ('us_holder_secondary_pricing', 'us-holder-secondary-pricing-20261206-v2435', '美股 · 大股東舊股承銷出售'),
        ('us_dual_class_calendar_sunset', 'us-dual-class-calendar-sunset-20261206-v2436', '美股 · 雙層投票權到期'),
        ('us_otc_nasdaq_uplisting', 'us-otc-nasdaq-uplisting-20261206-v2437', '美股 · OTC 轉 Nasdaq'),
        ('us_bank_uplisting_earlier', 'us-bank-uplisting-earlier-20261206-v2438', '美股 · 社區銀行轉板歷史復核'),
        ('hk_hshare_sale_clocks', 'hk-hshare-circulation-sale-clocks-20261206-v2439', '港股 · H股全流通首個可賣日'),
        ('us_etf_index_switch', 'us-etf-index-switch-20261206-v2440', '美股 · 普通ETF更換跟蹤指數'),
        ('us_mutual_etf_first_nav', 'us-mutual-etf-first-nav-20261206-v2441', '美股 · 共同基金轉ETF首場折溢價'),
        ('hk_topup_placing_source', 'hk-topup-placing-source-20261206-v2442', '港股 · 先舊後新配售完成'),
        ('hk_topup_placing_price_replay', 'hk-topup-placing-price-replay-20261206-v2443', '港股 · 配售價下方五場回放'),
        ('us_asr_first_disclosure', 'us-asr-first-disclosure-20261206-v2444', '美股 · 已簽加速回購首披露'),
        ('us_asr_account_replay', 'us-asr-account-replay-20261206-v2445', '美股 · 已簽加速回購雙窗回放'),
        ('us_merger_termination_cash', 'us-merger-termination-cash-20261206-v2446', '美股 · 併購終止現金實收'),
        ('us_nasdaq_filing_cure', 'us-nasdaq-filing-cure-20261206-v2447', '美股 · Nasdaq補報恢復合規'),
        ('us_nasdaq_filing_cure_replay', 'us-nasdaq-filing-cure-replay-20261206-v2448', '美股 · Nasdaq補報帳戶回放'),
        ('us_nasdaq_filing_deficiency_cohort', 'us-nasdaq-filing-deficiency-cohort-20261206-v2449', '美股 · Nasdaq逾期與除牌時鐘'),
        ('us_nasdaq_filing_control_pairs', 'us-nasdaq-filing-deficiency-clock-comparison-20261206-v2450', '美股 · Nasdaq逾期配對核驗'),
        ('us_nasdaq_filing_paired_replay', 'us-nasdaq-filing-paired-replay-20261206-v2451', '美股 · Nasdaq恢復合規配對回放'),
        ('us_covenant_waiver', 'us-covenant-waiver-first-disclosure-20261206-v2452', '美股 · 財務契約違約豁免'),
        ('us_going_concern_audit_pairs', 'us-going-concern-prior-audit-pairs-20261206-v2454', '美股 · 持續經營審計配對'),
        ('us_short_muni_tax_yield', 'us-muni-short-yield-tax-bound-20261206-v2455', '美股 · 短期市政債稅差門檻'),
        ('us_treasury_whole_share_replay', 'us-treasury-vbil-vgus-sgov-replay-20261206-v2456', '美股 · 短國債ETF整股稅費回放'),
        ('us_treasury_observed_hkd_cash', 'us-treasury-comparator-hkd-observed-20261206-v2457', '港美 · 短國債歷史港元現金對照'),
        ('hk_reit_completed_disposal', 'hk-reit-completed-disposal-20261206-v2458', '港股 · REIT物業出售完成'),
        ('hk_common_property_disposal', 'hk-property-disposal-completion-common-share-20261206-v2459', '港股 · 普通股物業出售完成'),
        ('us_rd_intensity_cross_section', 'us-rd-intensity-cross-section-20261206-v2460', '美股 · 同行業研發強度'),
        ('us_xsd_soxx_weighting', 'us-xsd-soxx-weighting-20261206-v2461', '美股 · 半導體ETF權重比較'),
        ('us_xsd_soxx_account_replay', 'us-xsd-soxx-account-replay-20261206-v2462', '美股 · 半導體ETF整股帳戶'),
        ('us_implied_correlation_term_pair', 'us-implied-correlation-term-spym-rsp-20261206-v2463', '美股 · 隱含相關期限差'),
        ('hk_03034_quarter_budget_capacity', 'hk-03034-quarter-budget-capacity-20261206-v2464', '港股 · 03034小倉成交容量'),
        ('hk_03191_quarter_budget_capacity', 'hk-03191-quarter-budget-capacity-20261206-v2465', '港股 · 03191新整手成交容量'),
        ('hk_03191_quarter_relative', 'hk-03191-a50-quarter-relative-20261206-v2466', '港股 · 半導體相對A50季度'),
        ('us_eci_wage_short_duration', 'us-eci-wage-short-duration-20261206-v2467', '美股 · 工資增速與短債久期'),
        ('us_g17_information_xlk', 'us-g17-information-xlk-20261206-v2468', '美股 · 資訊設備產出與科技股'),
        ('us_form4_sale_cluster_source', 'us-form4-sale-cluster-20261206-v2469', '美股 · 董事高管賣出簇'),
        ('hk_buyback_cost_anchor', 'hk-buyback-cost-anchor-20261206-v2470', '港股 · 回購成本錨'),
        ('hk_buyback_cost_anchor_history', 'hk-buyback-cost-anchor-extension-20261206-v2471', '港股 · 回購成本費後診斷'),
        ('hk_buyback_september_inputs', 'hk-buyback-september-inputs-20261206-v2472', '港股 · 回購成本第三月驗證'),
        ('us_form4_early_exercise', 'us-form4-early-exercise-20261206-v2473', '美股 · 提前現金行權留股'),
        ('us_cboe_tape_concentration', 'us-cboe-tape-concentration-20261206-v2474', '美股 · 場內成交集中度'),
        ('hk_cbbc_turnover_composition', 'hk-cbbc-turnover-composition-20261206-v2475', '港股 · 牛熊證成交構成'),
        ('us_vxf_sgov_fixed', 'us-vxf-sgov-fixed-20261206-v2476', '美股 · VXF與短債固定配置'),
        ('us_bank_uplisting_2021_24', 'us-bank-uplisting-2021-24-20261206-v2477', '美股 · 社區銀行轉板擴樣'),
        ('us_thrift_second_step', 'us-thrift-second-step-20261206-v2478', '美股 · 儲蓄銀行改制後五場'),
        ('hk_ipo_cornerstone_january', 'hk-ipo-cornerstone-january-20261206-v2479', '港股 · 一月IPO基石解禁'),
        ('hk_03195_september_capacity', 'hk-03195-september-capacity-20261206-v2480', '港股 · 03195九月窗退出容量'),
        ('hk_hscei_tracker_static_mix', 'hk-hscei-tracker-static-mix-20261206-v2481', '港股 · 國企指數與盈富整手'),
        ('hk_hsi_esg_small_lot_static', 'hk-hsi-esg-small-lot-static-20261206-v2482', '港股 · 03136小整手固定配置'),
        ('hk_chinaamc_esg_small_lot_static', 'hk-chinaamc-esg-small-lot-static-20261206-v2483', '港股 · 03403年末退出'),
        ('hk_etf_prior20_liquidity', 'hk-etf-prior20-liquidity-20261206-v2484', '港股 · ETF事前流動性'),
        ('us_sec_earnings_overnight_gap', 'us-sec-earnings-overnight-gap-20261206-v2485', '美股 · 財報隔夜跳空'),
        ('us_finra_short_volume_rebound', 'us-finra-short-volume-rebound-20261206-v2486', '美股 · 場外短售量異常'),
        ('us_vti_finra_quarter_veto', 'us-vti-finra-quarter-veto-20261206-v2487', '美股 · VTI季度入場篩選'),
        ('us_emxc_monthly_concentration', 'us-emxc-monthly-concentration-20261206-v2488', '美股 · EMXC收益集中度'),
        ('us_low_turnover_quarter_screen', 'us-low-turnover-quarter-screen-20261206-v2489', '美股 · 低換手季度穩健性'),
        ('us_vti_bil_breach_exit_delay', 'us-vti-bil-breach-exit-delay-20261206-v2490', '美股 · VTI回撤後退出'),
        ('us_shm_short_municipal', 'us-shm-short-municipal-20261206-v2491', '美股 · 短期市政債'),
        ('us_wip_international_inflation', 'us-wip-international-inflation-20261206-v2492', '美股 · 海外抗通脹國債'),
        ('us_physical_silver_small_wallet', 'us-physical-silver-small-wallet-20261206-v2493', '美股 · 實物白銀整份'),
        ('hk_small_lot_reit_static', 'hk-small-lot-reit-static-20261206-v2494', '港股 · 小整手 REIT'),
        ('hk_small_lot_bond_source', 'hk-small-lot-bond-source-20261206-v2495', '港股 · 小整手債券成交量'),
        ('hk_regional_etf_liquidity', 'hk-regional-etf-liquidity-20261206-v2496', '港股 · 地域 ETF 成交容量'),
        ('hk_us_treasury_duration_source', 'hk-us-treasury-duration-source-20261206-v2497', '港股 · 美債久期成交覆蓋'),
        ('hk_asia_dividend_index_change', 'hk-asia-dividend-index-change-20261206-v2498', '港股 · 亞洲高息換指數'),
        ('hk_03141_ig_source', 'hk-asia-investment-grade-source-20261206-v2500', '港股 · 亞洲投資級債成交覆蓋'),
        ('hk_03145_dividend_reconcile', 'hk-asia-dividend-distributions-20261206-v2499', '港股 · 亞洲高息分派復算'),
        ('hk_03070_casa_quarterly', 'hk-03070-casa-quarterly-20261206-v2501', '港股 · 活期儲蓄與高息股'),
        ('us_midcap_quality_sleeve', 'us-midcap-quality-sleeve-20261206-v2502', '美股 · 同中盤母體品質'),
        ('us_spdr_size_sleeves', 'us-spdr-size-sleeves-20261206-v2503', '美股 · 同發行人規模對照'),
        ('us_etf_settlement_stress_source', 'us-etf-settlement-stress-source-20261206-v2505', '美股 · 交收壓力來源'),
        ('us_sptm_downside_share', 'us-sptm-downside-share-20261206-v2504', '美股 · 下行波動季度開關'),
        ('us_etf_settlement_stress_panel', 'us-etf-settlement-stress-panel-20261206-v2506', '美股 · 交收壓力完整來源'),
        ('us_ism_services_orders', 'us-ism-services-orders-20261206-v2507', '美股 · ISM服務業新訂單'),
        ('us_eia_transport_fuel_demand', 'us-eia-transport-fuel-demand-20261206-v2508', '美股 · EIA運輸燃料需求'),
        ('us_spx_forward_variance_shape', 'us-spx-forward-variance-shape-20261206-v2509', '美股 · SPX遠期隱含方差'),
        ('hk_fps_debit_03070', 'hk-fps-debit-03070-20261206-v2511', '港股 · 轉數快即時扣賬'),
        ('us_spy_down_day_volume', 'us-spy-down-day-volume-20261206-v2510', '美股 · SPY下跌日成交量'),
        ('hk_specie_cash_alternative', 'hk-specie-cash-alternative-20261206-v2512', '港股 · 實物分派現金選擇'),
        ('hk_specie_cash_originals', 'hk-specie-cash-originals-20261206-v2514', '港股 · 實物分派原件復核'),
        ('hk_specie_cash_earlier', 'hk-specie-cash-earlier-20261206-v2515', '港股 · 實物分派早期復核'),
        ('hk_rule26_cash_offer', 'hk-rule26-cash-offer-20261206-v2516', '港股 · 強制現金要約'),
        ('hk_rule26_cash_spreads', 'hk-rule26-cash-spreads-20261206-v2517', '港股 · 現金要約淨價差'),
        ('hk_rule26_source_repair', 'hk-rule26-cash-source-repair-20261206-v2518', '港股 · 現金要約報價補核'),
        ('us_etf_capital_gains_ex_date', 'us-etf-capital-gains-ex-date-20261206-v2519', '美股 · ETF年終資本利得分派'),
        ('us_etf_capital_gains_spread', 'us-etf-capital-gains-spread-20261206-v2520', '美股 · 除息折溢價回放'),
        ('us_etf_capital_gains_cross_date', 'us-etf-capital-gains-cross-date-20261206-v2521', '美股 · 除息折價跨日期'),
        ('us_etf_capital_gains_occ_dates', 'us-etf-capital-gains-occ-dates-20261206-v2522', '美股 · 除息公告與公平價值'),
        ('hk_hsi_final_settlement', 'hk-hsi-final-settlement-etf-20261206-v2523', '港股 · 恒指期貨結算差'),
        ('hk_hsi_final_settlement_replay', 'hk-hsi-final-settlement-replay-20261206-v2524', '港股 · 恒指結算費後回放'),
        ('us_fomc_dissent_duration', 'us-fomc-dissent-duration-20261206-v2525', '美股 · 聯儲表決異議'),
        ('us_iwm_short_interest', 'us-iwm-short-interest-20261206-v2526', '美股 · IWM 空頭持倉'),
        ('us_iwm_short_interest_clock', 'us-iwm-short-interest-clock-20261206-v2527', '美股 · IWM 空頭輪動回放'),
        ('hk_03070_2023_matched', 'hk-03070-2023-matched-20261206-v2528', '港股 · 03070 早期壓力補核'),
        ('us_steo_lng_forecast_revision', 'us-steo-lng-forecast-revision-20261206-v2529', '美股 · LNG 出口預測修訂'),
        ('us_fed_securities_lending_duration', 'us-fed-securities-lending-duration-20261206-v2530', '美股 · 美債借券久期輪動'),
        ('hk_etf_cross_counter_bounds', 'hk-etf-cross-counter-bounds-20261206-v2531', '港股 · ETF 雙櫃台價差'),
        ('us_baby_bond_full_call', 'us-baby-bond-full-call-20261206-v2532', '美股 · 小額債券全額贖回'),
        ('us_baby_bond_cross_issuer', 'us-baby-bond-cross-issuer-20261206-v2533', '美股 · 小額債跨發行人'),
        ('us_tsa_passenger_jets', 'us-tsa-passenger-jets-20261207-v2534', '美股 · TSA 安檢客流'),
        ('us_beef_packer_spread', 'us-beef-packer-spread-tsn-20261207-v2535', '美股 · 牛肉加工價差'),
        ('hk_regional_etf_funded', 'hk-regional-etf-funded-20261207-v2536', '港股 · 地域 ETF 費後回放'),
        ('hk_03010_multiyear_funded', 'hk-03010-multiyear-funded-20261207-v2537', '港股 · 03010 跨年費後回放'),
        ('hk_participant_share', 'hk-participant-share-20261207-v2538', '港股 · 交易所參與者成交份額'),
        ('hk_03191_cash_hurdle', 'hk-03191-cash-hurdle-20261207-v2539', '港股 · 03191 費後門檻'),
        ('hk_03191_post_lot_three_month', 'hk-03191-post-lot-three-month-20261207-v2540', '港股 · 03191 新整手三個月'),
        ('hk_ipo_dec07_preopen_source', 'hk-ipo-dec07-preopen-source-20261207-v2541', '港股 · 12/07 基石解禁資格'),
        ('us_iwm_postholiday_drift', 'us-iwm-postholiday-drift-20261207-v2542', '美股 · IWM 休市後兩場'),
        ('us_rsp_downside_defense', 'us-rsp-downside-defense-20261207-v2543', '美股 · RSP 下跌日防守'),
        ('us_muni_supply_vintage', 'us-muni-supply-vintage-20261207-v2544', '美股 · 市政債發行資料'),
        ('us_vti_bil_2026_fresh_account', 'us-vti-bil-2026-fresh-account-20261207-v2545', '美股 · VTI／BIL 2026 新帳'),
        ('us_vti_bil_2026_futu_fee', 'us-vti-bil-2026-futu-fee-20261207-v2546', '美股 · 2026 新帳公開費率'),
        ('us_vti_bil_2026_hkma_fx', 'us-vti-bil-2026-hkma-fx-20261207-v2547', '美股 · 2026 新帳歷史匯率'),
        ('hk_discounted_scrip_affordability', 'hk-discounted-scrip-affordability-20261207-v2548', '港股 · 折讓以股代息'),
        ('hk_03990_cash_execution_bounds', 'hk-03990-cash-execution-bounds-20261207-v2549', '港股 · 03990 現金替代價界'),
        ('us_vanguard_fee_reduction_bound', 'us-vanguard-fee-reduction-bound-20261207-v2550', '美股 · ETF 降費換倉成本'),
        ('us_pdbc_curve_carry', 'us-pdbc-curve-carry-20261207-v2551', '美股 · 原油曲線與 PDBC'),
        ('us_dia_transport_confirmation', 'us-dia-transport-confirmation-20261207-v2552', '美股 · 道指與運輸同步突破'),
        ('us_sloos_short_bonds', 'us-short-bond-credit-source-20261207-v2553', '美股 · 貸款標準與短債切換'),
        ('us_spyd_cash_yield_switch', 'us-spyd-cash-yield-switch-20261207-v2554', '美股 · 股息與短債收益門檻'),
        ('us_vti_completion_replica', 'us-vti-completion-replica-20261207-v2555', '美股 · 兩檔整股近似全市場'),
        ('us_vtip_bil_2026_fresh', 'us-vtip-vs-bil-2026-fresh-20261207-v2556', '美股 · VTIP 與 BIL 新本金比較'),
        ('hk_odd_lot_normalization', 'hk-odd-lot-normalization-20261207-v2557', '港股 · 碎股轉整手價差'),
        ('hk_odd_lot_event_watch', 'hk-odd-lot-watch-20261207-v2558', '港股 · 縮手碎股觀察準備'),
        ('us_gold_silver_ratio_reversion', 'us-gold-silver-ratio-reversion-20261207-v2559', '美股 · 金銀比低頻輪換'),
        ('us_gold_silver_execution_sensitivity', 'us-gold-silver-execution-sensitivity-20261207-v2560', '美股 · 金銀輪換費率與漏單壓力'),
        ('us_spym_exdiv_tax_friction', 'us-spym-exdiv-tax-friction-20261207-v2561', '美股 · 除息切換成本上界'),
        ('us_small_holder_tender_pilot', 'us-small-holder-tender-pilot-20261207-v2562', '美股 · 不足百股回購優先'),
        ('us_odd_lot_broker_coverage', 'us-odd-lot-broker-coverage-20261207-v2563', '美股 · 碎股回購代辦覆蓋'),
        ('us_vti_bil_horizon_fee', 'us-vti-bil-horizon-fee-20261207-v2564', '美股 · VTI／BIL 持有期公開費率'),
        ('us_dspx_vix_relative_dispersion', 'us-dspx-vix-relative-dispersion-20261207-v2565', '美股 · 預期離散度等權輪動'),
        ('hk_short_eligibility_event_source', 'hk-short-eligibility-event-source-20261207-v2566', '港股 · 可沽空資格變動事件'),
        ('hk_short_eligibility_tradable_inputs', 'hk-short-eligibility-tradable-inputs-20261207-v2567', '港股 · 資格事件的事前流動性'),
        ('hk_short_eligibility_execution_pilot', 'hk-short-eligibility-execution-pilot-20261207-v2568', '港股 · 資格事件的整手成本'),
        ('hk_short_eligibility_share_capital', 'hk-short-eligibility-share-capital-source-20261207-v2569', '港股 · 資格事件的歷史股本'),
        ('hk_short_eligibility_first_matched_pilot', 'hk-short-eligibility-first-matched-pilot-20261207-v2570', '港股 · 資格事件同業回測'),
        ('hk_gem_main_transfer_source', 'hk-gem-main-transfer-source-20261207-v2571', '港股 · GEM 轉主板扣費檢驗'),
        ('hk_phase1_minimum_spread', 'hk-phase1-minimum-spread-source-20261207-v2572', '港股 · 縮窄最小價差'),
        ('us_ism_services_margin_rotation', 'us-ism-services-margin-rotation-20261207-v2573', '美股 · 服務業價格與訂單'),
        ('us_xlp_bil_static_account', 'us-xlp-bil-static-account-20261207-v2574', '美股 · 必需消費與短票固定帳戶'),
        ('hk_long_suspension_resumption', 'hk-long-suspension-resumption-20261207-v2575', '港股 · 長期停牌後復牌'),
        ('hk_long_suspension_accounts', 'hk-long-suspension-accounts-20261207-v2576', '港股 · 長停復牌扣費回放'),
        ('hk_public_works_award_source', 'hk-public-works-award-source-20261207-v2577', '港股 · 公營工程中標'),
        ('hk_public_works_contractor_crosswalk', 'hk-public-works-contractor-crosswalk-20261207-v2578', '港股 · 工程承建商反查'),
        ('hk_housing_awards_clock', 'hk-housing-awards-clock-20261207-v2579', '港股 · 房委會批標月報'),
        ('hk_public_works_source_closeout', 'hk-public-works-source-closeout-20261207-v2580', '港股 · 中標工期核對'),
        ('us_finra_margin_deleveraging', 'us-finra-margin-deleveraging-20261207-v2581', '美股 · 融資收縮'),
        ('us_cp_financial_spread', 'us-cp-financial-spread-20261207-v2582', '美股 · 商票公開利差'),
        ('us_cp_maturity_mix', 'us-cp-maturity-mix-20261207-v2583', '美股 · 商票期限配置'),
        ('us_treasury_strips_duration', 'us-treasury-strips-duration-20261207-v2584', '美股 · 長債拆息持倉'),
        ('hk_director_market_buy', 'hk-director-market-buy-20261207-v2585', '港股 · 董事場內增持'),
        ('hk_director_daily_census', 'hk-director-daily-census-20261207-v2586', '港股 · 董事增持連續清查'),
        ('hk_director_matched_indication', 'hk-director-matched-indication-20261207-v2587', '港股 · 董事增持五日配對'),
        ('hk_director_prior_return_match', 'hk-director-prior-return-match-20261207-v2588', '港股 · 董事增持前勢與公告'),
        ('us_ici_fund_flow_vintage', 'us-ici-fund-flow-vintage-20261207-v2589', '美股 · ICI週度基金流量'),
        ('us_fed_etf_relative_flow', 'us-fed-etf-relative-flow-20261207-v2590', '美股 · 聯儲ETF相對流量'),
        ('us_nyfed_treasury_fails', 'us-nyfed-treasury-fails-20261207-v2591', '美股 · 國債交收失敗原稿'),
        ('us_nyfed_dealer_rate_dispersion', 'us-nyfed-dealer-rate-dispersion-20261207-v2592', '美股 · 交易商利率分歧'),
        ('us_term_treasury_last_window', 'us-term-treasury-last-window-20261207-v2593', '美股 · 到期美債末段清算'),
        ('hk_04286_retail_bond', 'hk-retail-infrastructure-bond-20261207-v2594', '港股 · 基建零售債與貨基'),
        ('hk_public_deposit_comparator', 'hk-public-deposit-comparator-20261207-v2595', '港元 · 小額定存實際門檻'),
        ('us_gold_silver_switch_omission', 'us-gold-silver-switch-omission-20261207-v2596', '美股 · 金銀輪換逐次漏單'),
        ('hk_spread_twenty_boundary', 'hk-minimum-spread-twenty-break-20261207-v2597', '港股 · 20元最小價差分界'),
        ('cross_dec07_paper_recovery', 'dec07-paper-recovery-20261207-v2598', '紙面 · 12月7日收盤及缺證'),
        ('us_vti_bil_qii_edge', 'us-vti-bil-qii-relative-cash-20261207-v2599', '美股 · VTI／BIL分派扣繳差'),
        ('hk_03310_unlock_endpoints', 'hk-03310-unlock-endpoints-20261207-v2600', '港股 · 03310解禁與競價容量'),
        ('hk_unlock_auction_capacity', 'hk-unlock-auction-capacity-20261207-v2601', '港股 · 九宗解禁競價容量'),
        ('us_h8_deposit_mix', 'us-h8-deposit-mix-20261207-v2602', '美股 · 銀行存款結構輪換'),
        ('hk_halfday_settlement_cash', 'hk-halfday-settlement-cash-20261207-v2603', '港股 · 半日交收資金時點'),
        ('us_primary_offer_clock', 'us-primary-offer-clock-20261207-v2604', '美股 · 公司增發定價'),
        ('us_ceg_reactor_load', 'us-ceg-reactor-load-20261208-v2605', '美股 · CEG核電機組負荷'),
        ('us_new_home_completed_inventory', 'us-new-home-completed-inventory-20261208-v2606', '美股 · 已完工新屋庫存'),
        ('hk_bank_receipts_first_release', 'hk-bank-receipts-first-release-20261208-v2607', '港股 · 銀行業務收益初報'),
        ('us_vti_bil_2026_qii_overlay', 'us-vti-bil-2026-qii-overlay-20261208-v2608', '美股 · VTI／BIL 2026 分派扣繳'),
        ('us_vti_bil_hkd_cash_2026', 'us-vti-bil-hkd-cash-2026-20261208-v2609', '港美 · VTI／BIL 對港元貨基'),
        ('us_tic_official_private', 'us-tic-official-private-20261208-v2610', '美股 · TIC外國官私美債交易'),
        ('us_private_power_construction', 'us-private-power-construction-20261208-v2611', '美股 · 私人電力工程支出'),
        ('us_cef_nav_conversion', 'us-cef-nav-conversion-20261208-v2612', '美股 · 封閉式基金轉ETF'),
        ('us_cef_europe_comparator', 'us-cef-europe-comparator-20261208-v2613', '美股 · 基金轉型對同期歐股ETF'),
        ('us_rsp_quarter_reset', 'us-rsp-quarter-reset-20261208-v2614', '美股 · RSP等權季度重置'),
        ('us_rsp_issuer_reset', 'us-rsp-issuer-reset-audit-20261208-v2615', '美股 · RSP原件與換匯敏感度'),
        ('us_pjan_annual_buffer', 'us-pjan-annual-buffer-20261208-v2616', '美股 · PJAN年度緩衝'),
        ('us_aom_aok_duration', 'us-aom-aok-duration-20261208-v2617', '美股 · AOM/AOK配置與短債對照'),
        ('us_spym_bil_small_lot', 'us-spym-bil-small-lot-20261208-v2618', '美股 · SPYM/BIL小資金整股'),
        ('us_spym_bil_hkma_cash', 'us-spym-bil-hkma-cash-20261208-v2619', '美股 · SPYM/BIL歷史匯率與現金'),
        ('us_spym_bil_forward_seal', 'us-spym-bil-forward-seal-20261208-v2620', '美股 · SPYM/BIL前向紙面規則'),
        ('us_spym_bil_monthly_score', 'us-spym-bil-monthly-score-20261208-v2621', '美股 · SPYM/BIL月度穩定性評分'),
        ('us_spym_bil_settlement_score', 'us-spym-bil-settlement-score-20261208-v2622', '美股 · SPYM/BIL月末與交收分離'),
        ('hk_small_lot_equity_cash', 'hk-small-lot-equity-cash-20261208-v2623', '港股 · 小本金整手及開盤價量'),
        ('hk_equity_cash_cas', 'hk-equity-cash-cas-20261208-v2624', '港股 · 股債收市競價容量'),
        ('hk_03110_literal_cash', 'hk-03110-literal-cash-20261208-v2625', '港股 · 03110單腿與現金'),
        ('hk_03110_intraday_sources', 'hk-03110-intraday-sources-20261208-v2626', '港股 · 03110／03053分時來源'),
        ('hk_03110_minute_integrity', 'hk-03110-minute-integrity-20261208-v2627', '港股 · 分鐘成交量對賬'),
        ('us_corporate_tax_calendar_iwm', 'us-corporate-tax-calendar-iwm-20261208-v2628', '美股 · 企業預繳稅與小盤'),
        ('us_shelter_core_gap_iyr', 'us-shelter-core-gap-iyr-20261208-v2629', '美股 · 住房通脹與地產配置'),
        ('us_spym_bil_missing_leg', 'us-spym-bil-missing-leg-20261208-v2630', '美股 · SPYM／BIL永久漏腿'),
        ('us_spym_bil_opening_inventory', 'us-spym-bil-opening-inventory-20261208-v2631', '美股 · SPYM／BIL開倉帳本'),
        ('us_spym_bil_opening_condition', 'us-spym-bil-opening-condition-20261208-v2632', '美股 · SPYM／BIL開盤條件'),
        ('us_spym_bil_rolling_score', 'us-spym-bil-rolling-score-20261208-v2633', '美股 · SPYM／BIL三年窗評分'),
        ('us_spym_bil_qii_rolling', 'us-spym-bil-qii-rolling-20261208-v2634', '美股 · SPYM／BIL分派分類'),
        ('us_spym_bil_first_preopen', 'us-spym-bil-first-preopen-intake-20261208-v2635', '美股 · SPYM／BIL首場盤前取證'),
        ('us_vti_bil_dec01_h10_settlement', 'us-vti-bil-dec01-h10-settlement-20261208-v2636', '美股 · 12月1日交收匯率旁證'),
        ('us_spym_bil_ecb_fx_source', 'us-spym-bil-ecb-fx-source-20261208-v2637', '美股 · ECB匯率資料資格'),
        ('us_spym_bil_native_close', 'us-spym-bil-native-close-20261208-v2638', '美股 · SPYM／BIL正式收盤來源'),
        ('us_ecommerce_retail_rotation', 'us-ecommerce-retail-rotation-20261208-v2639', '美股 · 零售電商增速'),
        ('us_spym_bil_2026_disjoint', 'us-spym-bil-2026-disjoint-20261208-v2640', '美股 · SPYM／BIL 2026歷史檢驗'),
        ('us_fed_lending_fee_duration', 'us-fed-lending-fee-duration-20261208-v2641', '美股 · 中期國債借券費'),
        ('us_spym_bil_2026_cash_hurdle', 'us-spym-bil-2026-cash-hurdle-20261208-v2642', '美股 · SPYM／BIL 港元現金對照'),
        ('us_jpx_foreign_cash_equity', 'us-jpx-foreign-cash-equity-20261208-v2643', '美股 · 日本外資現貨流量'),
        ('hk_nasdaq_four_counter_capacity', 'hk-nasdaq-four-counter-capacity-20261208-v2644', '港股 · 納指ETF四櫃台容量'),
        ('hk_03455_month_timing_bound', 'hk-03455-month-timing-bound-20261208-v2645', '港股 · 03455月度切換上界'),
        ('hk_03455_static_cash_match', 'hk-03455-static-cash-match-20261208-v2646', '港股 · 03455靜持與貨基'),
        ('hk_03455_2025_disjoint_static', 'hk-03455-2025-disjoint-static-20261208-v2647', '港股 · 03455 2025不重疊檢驗'),
        ('us_spym_bil_independent_input_clock', 'us-spym-bil-independent-input-clock-20261208-v2648', '美股 · SPYM／BIL 盤前來源預檢'),
        ('hk_unlock_dec08_late_preopen', 'hk-unlock-dec08-late-preopen-20261208-v2649', '港股 · 01081／01779遲場預檢'),
        ('hk_dec08_auction_dec09_mark', 'hk-unlock-dec08-official-auction-20261210-v2650', '港股 · 遲場競價與回購紙面'),
        ('hk_03086_dec09_cash', 'hk-03086-dec09-cash-20261210-v2651', '港股 · 03086 公開收盤與原帳'),
        ('us_aok_bil_quarter_inversion', 'us-aok-bil-quarter-inversion-20261210-v2652', '美股 · AOK／BIL 季度倒掛'),
        ('us_sector_directional_selling', 'us-sector-directional-selling-20261210-v2653', '美股 · 行業ETF放量賣壓反轉'),
        ('us_emxc_annual_restarts', 'us-emxc-annual-restarts-20261210-v2654', '美股 · EMXC／BIL 逐年新入場'),
        ('us_spym_bil_predecessor_stress', 'us-spym-bil-predecessor-stress-20261210-v2655', '美股 · SPYM前身與BIL壓力'),
        ('hk_income_etf_open_evidence', 'hk-income-etf-open-evidence-20261210-v2656', '港股 · 高股息ETF舊窗與競價'),
        ('hk_a50_fxi_us_residual', 'hk-a50-fxi-us-residual-20261210-v2657', '港股 · 美國時段FXI訊號與A50'),
        ('us_short_credit_dec07_08', 'us-short-credit-dec07-08-observations-20261210-v2658', '美股 · 短債紙面續帳至12月8日'),
        ('us_spym_predecessor_monthly_score', 'us-spym-predecessor-monthly-score-20261210-v2659', '美股 · 前身股債36月穩定性'),
        ('us_emxc_dated_preopen', 'us-emxc-dated-preopen-20261210-v2660', '美股 · EMXC 日期化盤前登記'),
        ('us_emxc_opening_ledger', 'us-emxc-opening-ledger-20261210-v2661', '美股 · EMXC 五場開盤核驗'),
        ('us_emxc_issuer_cash_evidence', 'us-emxc-issuer-cash-evidence-20261210-v2662', '美股 · EMXC 分派與估值'),
        ('us_emxc_paper_risk_exit', 'us-emxc-paper-risk-exit-20261210-v2663', '美股 · EMXC 回撤退出演練'),
        ('us_emxc_clearing_calendar', 'us-emxc-clearing-calendar-20261210-v2664', '美股 · EMXC 清算日曆'),
        ('us_five_year_real_yield_switch', 'us-five-year-real-yield-switch-20261210-v2665', '美股 · 實際利率成長開關'),
        ('us_five_year_real_yield_payoff', 'us-five-year-real-yield-payoff-20261210-v2666', '美股 · 實際利率成長開關毛收益'),
        ('us_cftc_vix_asset_manager', 'us-cftc-vix-asset-manager-20261210-v2667', '美股 · 資管 VIX 部位開關'),
        ('hk_cash_scheme_vote_stage', 'hk-cash-scheme-vote-stage-20261210-v2668', '港股 · 私有化表決後價差'),
        ('hk_cash_scheme_vote_one_tick', 'hk-cash-scheme-vote-one-tick-20261210-v2669', '港股 · 私有化一檔成交壓力'),
        ('hk_cash_scheme_vote_large_budget', 'hk-cash-scheme-vote-large-budget-20261210-v2670', '港股 · 私有化較大本金價差'),
        ('hk_cash_scheme_vote_missing_opens', 'hk-cash-scheme-vote-missing-opens-20261210-v2671', '港股 · 私有化退市股補價'),
        ('us_wti_brazil_india_quarterly', 'us-wti-brazil-india-quarterly-20261210-v2672', '美股 · 油價巴西印度季輪換'),
        ('us_emxc_annual_restart_fx', 'us-emxc-annual-restart-fx-20261210-v2673', '美股 · EMXC 年度港匯复算'),
        ('us_emxc_settlement_fx', 'us-emxc-settlement-fx-20261210-v2674', '美股 · EMXC 交收日港匯'),
        ('us_emxc_distribution_settlement', 'us-emxc-distribution-settlement-20261210-v2675', '美股 · EMXC 分派付款日'),
        ('hk_us_two_mechanism_screen', 'us-breadth-semi-weighting-20261210-v2676', '港美 · 半導體輪換與否決反彈'),
        ('us_gas_oil_energy_tilt', 'us-gas-oil-energy-tilt-20261210-v2677', '美股 · 氣油相對價格輪換'),
        ('us_spym_bil_hkma_cadence', 'us-spym-bil-hkma-cadence-20261210-v2678', '前向 · 港匯發布頻率'),
        ('us_mub_personal_tax_calendar', 'us-mub-personal-tax-calendar-20261210-v2679', '美股 · 報稅後市政債'),
        ('hk_us_lower_turnover_controls', 'us-cwb-lower-equity-control-20261210-v2680', '港美 · 低換手對照'),
        ('us_quarter_vti_later_window', 'us-quarter-vti-bil-later-window-20261210-v2681', '美股 · 四分之一寬基後段'),
        ('us_quarter_vti_2022_stress', 'us-quarter-vti-bil-2022-stress-20261210-v2682', '美股 · 寬基壓力與整股門檻'),
        ('us_quarter_itot_substitution', 'us-quarter-itot-bil-substitution-20261210-v2683', '美股 · ITOT 小額替代'),
        ('us_quarter_schb_substitution', 'us-quarter-schb-bil-substitution-20261210-v2684', '美股 · SCHB 拆股整股'),
        ('us_exact_session_wide_quote', 'us-exact-session-wide-quote-20261210-v2685', '前向 · Nasdaq 日期取證'),
        ('us_schb_bil_close_source', 'us-schb-bil-close-evidence-20261210-v2686', '前向 · SCHB／BIL 收盤證據'),
        ('hk_a50_session_return_spread', 'hk-a50-session-return-spread-20261210-v2688', '港股 · A50 日內與隔夜因子'),
        ('us_dec09_close_source_clock', 'us-schb-bil-budget-clock-20261210-v2687', '前向 · 美股收盤源時鐘'),
        ('us_short_credit_dec09_10_forward', 'us-short-credit-dec09-10-forward-20261212-v2690', '前向 · 美股短債紙面續記'),
        ('hk_03086_dec10_11_cash', 'hk-03086-dec10-11-cash-20261212-v2691', '港股 · 03086公開現金覆核'),
        ('us_short_credit_14_cash', 'us-short-credit-fourteen-session-parity-20261212-v2692', '前向 · 短債與同幣現金比較'),
        ('hk_nasdaq_paired_capacity', 'hk-nasdaq-counter-paired-capacity-20261212-v2693', '港股 · 納指同窗整手對照'),
        ('hk_02834_03455_cost', 'hk-02834-03455-after-cost-20261212-v2695', '港股 · 納指同窗費後對照'),
        ('hk_02834_03455_2025_disjoint', 'hk-02834-03455-disjoint-2025-20261212-v2696', '港股 · 納指非重疊窗費後'),
        ('hk_02834_static_forward', 'hk-02834-static-forward-20261212-v2697', '前向 · 02834首場預登記'),
        ('hk_02834_first_mark', 'hk-02834-forward-valuation-20261212-v2698', '前向 · 02834首日估值預檢'),
        ('hk_02834_monthly_coverage', 'hk-02834-paper-monthly-20261212-v2699', '前向 · 02834月度覆蓋預檢'),
        ('us_seer_latest_hurdle', 'us-seer-tender-dec10-hurdle-20261212-v2700', '美股 · SEER回購盈虧門檻'),
        ('hk_ipo_unlock_paired_window', 'hk-ipo-unlock-paired-prewindow-20261212-v2701', '港股 · 基石解禁同股對照'),
        ('hk_wh_pork_realized_exposure', 'hk-wh-pork-realized-exposure-20261212-v2702', '港股 · 萬洲豬肉價差同股對照'),
        ('us_schb_bil_distribution_clock', 'us-schb-bil-distribution-clock-20261212-v2703', '美股 · SCHB／BIL 首月分派權益'),
        ('hk_02823_five_session_auction', 'hk-02823-five-session-auction-20261212-v2704', '港股 · A50 五場開盤競價容量'),
        ('hk_reit_paid_yield_spread', 'hk-reit-paid-yield-spread-20261212-v2705', '港股 · REIT 兩檔實派收益率差'),
        ('us_faln_same_trigger', 'us-faln-same-trigger-20261212-v2706', '美股 · 降級債 FALN 同觸發比較'),
        ('us_gold_fund_relative_gap', 'us-gold-fund-relative-gap-20261212-v2707', '美股 · GLD／GLDM 同黃金價差'),
        ('us_schb_bil_first_close', 'us-schb-bil-first-close-20261212-v2708', '美股 · SCHB／BIL 首場日終估值'),
        ('us_schb_bil_hkd_fund_clock', 'us-schb-bil-hkd-fund-clock-20261212-v2709', '美股 · SCHB／BIL 港元貨基同起點'),
        ('us_broker_credit_state_change', 'us-broker-credit-state-change-20261212-v2710', '美股 · 保證金總額低換手'),
        ('us_vxf_relative_rebound', 'us-vxf-relative-rebound-20261212-v2711', '美股 · VXF 相對反彈'),
        ('hk_ccb_ah_funded_cash', 'hk-ccb-ah-funded-cash-benchmark-20261212-v2712', '港股 · 建行 A／H 有息現金對照'),
        ('us_emxc_korea_integer_match', 'us-emxc-korea-integer-match-20261212-v2713', '美股 · EMXC 低價韓股同敞口'),
        ('us_emxc_live_open_feed_check', 'us-emxc-live-open-feed-check-20261212-v2714', '美股 · EMXC 盤中開盤來源'),
        ('us_emxc_wide_preopen', 'us-emxc-wide-preopen-20261212-v2715', '美股 · EMXC 精確前收寬查'),
        ('dashboard_hash_streaming', 'dashboard-hash-streaming-20261212-v2716', '研究流程 · 網頁驗簽分塊讀取'),
        ('us_qqq_qqqm_relative_nav', 'us-qqq-qqqm-relative-nav-20261212-v2717', '美股 · QQQ／QQQM 季末折價'),
        ('us_dws_muni_liquidation_compare', 'us-dws-liquidation-muni-comparator-20261212-v2718', '美股 · 市政債清算同窗比較'),
        ('hk_green_bond_maturity', 'hk-retail-green-bond-maturity-20261212-v2719', '港股 · 零售綠債末九十日'),
        ('hk_02834_first_print_robustness', 'hk-02834-first-print-robustness-20261212-v2720', '港股 · 02834 首筆容量'),
        ('hk_02834_rebased_risk', 'hk-02834-2022-rebased-risk-20261212-v2721', '港股 · 02834 歷史回撤壓力'),
        ('us_vix_vti_activity', 'us-vix-vti-2026-activity-20261212-v2722', '美股 · VIX 開關觸發檢驗'),
        ('us_schb_bil_partial_open', 'us-schb-bil-partial-open-20261212-v2723', '前向 · SCHB／BIL 開盤分腿核對'),
        ('us_short_credit_dec10_carry_gap', 'us-short-credit-dec10-carry-gap-20261212-v2724', '前向 · 短債第14場成本歸因'),
        ('us_schb_bil_2020_crisis', 'us-schb-bil-2020-crisis-20261212-v2725', '美股 · SCHB／BIL 2020壓力'),
        ('us_emxc_flkr_q2_concentration', 'us-emxc-flkr-q2-concentration-20261212-v2726', '美股 · EMXC第二季收益集中度'),
        ('us_emxc_symmetric_preopen', 'us-emxc-symmetric-preopen-20261212-v2727', '美股 · EMXC與台韓對照同時鎖量'),
        ('us_emxc_2025_country_match', 'us-emxc-2025-country-match-20261212-v2728', '美股 · EMXC 2025台韓對照'),
        ('us_copper_crowding_copx', 'us-copper-crowding-copx-20261212-v2729', '美股 · 銅期貨倉位反向擇時'),
        ('hk_reit_floating_debt', 'hk-reit-floating-debt-20261212-v2730', '港股 · REIT浮息傳導'),
        ('hk_chervon_confirmed_cash_distribution', 'hk-chervon-confirmed-cash-distribution-20261212-v2731', '港股 · 泉峰特息確認後的成本'),
        ('hk_confirmed_special_dividend_cohort', 'hk-confirmed-special-dividend-cohort-20261212-v2732', '港股 · 特息獲批跨公司復算'),
        ('us_dec11_paper_receipts', 'us-dec11-paper-receipts-20261212-v2733', '美股 · 12月11日收盤取證'),
        ('us_gold_silver_later_regime', 'us-gold-silver-later-regime-20261212-v2734', '美股 · 金銀輪換後續歷史'),
        ('us_fed_mbs_runoff_quarter', 'us-fed-mbs-runoff-quarter-20261212-v2735', '美股 · 聯儲自持抵押債季輪換'),
    )
    for key, folder, title in avuv_evidence_updates:
        gate_name = 'WEBSITE-GATE-v2.json' if key == 'hk_director_market_buy' else 'WEBSITE-GATE-v1.json'
        gate=MINING/folder/gate_name
        if gate.exists():
            result=read(gate)
            if key=='hk_gaoteng_paper_baseline':
                baseline=MINING/'hk-gaoteng-paper-cash-benchmark-20261204-v1832'
                audit=read(gate.parent/'RESULT-v1.json')
                assert (result['orders'],result['new_forward'],result['paper_baselines'],result['income_observations'])==(0,True,1,0)
                assert result['entry_date']==audit['entry_date']=='2026-12-04'
                assert (audit['orders'],audit['new_forward'],audit['paper_baselines'],audit['income_observations'])==(0,True,1,0)
                assert (audit['monthly_return_hkd'],audit['actual_cash_hkd'])==(None,None)
                assert digest(baseline/'ENTRY-v1.json')==audit['entry_sha256']
                assert digest(baseline/'INTENT-v1.json')==audit['intent_sha256']
            elif key=='us_short_credit_dec07_08':
                audit=read(gate.parent/'RESULT-v1.json')
                assert (result['orders'],result['new_forward'],audit['observed_sessions'],
                        audit['model_fills_total'])==(0,True,12,8)
                assert [row['day'] for row in audit['rows']]==['2026-12-07','2026-12-08']
                assert all(row['new_fills']==0 for row in audit['rows'])
                assert all(digest(ROOT/file)==expected for file,expected in result['official_event_pins'].items())
            elif key=='paper_resume_dec04':
                audit=read(gate.parent/'RESULT-v1.json')
                assert (result['orders'],result['new_forward'],result['observations'],
                        result['session'],result['new_fills'])==(0,True,10,'2026-12-04',0)
                assert all(audit[field]==result[field] for field in
                           ('orders','new_forward','observations','session','new_fills','official_event_pins'))
                assert all(digest(ROOT/file)==expected for file,expected in result['official_event_pins'].items())
            elif key=='paper_resume_dec03':
                assert (result['orders'],result['new_forward'],result['observations'],
                        result['session'],result['new_fills'])==(0,True,9,'2026-12-03',0)
                assert all(digest(ROOT/file)==expected for file,expected in result['official_event_pins'].items())
            elif key=='us_short_credit_nov30_paper':
                assert (result['orders'],result['new_forward'],result['observations'],
                        result['session'],result['new_fills'])==(0,True,6,'2026-11-30',0)
                assert all(digest(ROOT/file)==expected for file,expected in result['official_event_pins'].items())
            elif key=='us_dgro_first_observation':
                assert (result['orders'],result['new_forward'],result['observations'],
                        result['session'],result['new_fills'])==(0,True,1,'2026-12-01',0)
                assert all(digest(ROOT/file)==expected for file,expected in result['official_event_pins'].items())
            elif key=='hk_us_dec03_observed_evidence':
                assert (result['orders'],result['new_forward'],result['hk_capacity_records'],
                        result['short_credit_observations'],result['new_fills'])==(0,True,2,8,0)
                assert all(digest(ROOT/file)==expected for file,expected in result['official_event_pins'].items())
            elif key=='hk_us_dec02_paper_close_receipts':
                assert (result['orders'],result['new_forward'],result['hk_evidence_writes'],
                        result['short_credit_observations'])==(0,True,3,7)
                assert all(digest(ROOT/file)==expected for file,expected in result['official_event_pins'].items())
            elif key in {'us_short_credit_dec03_intake', 'us_short_credit_dec03_morning', 'us_short_credit_dec03_after1100'}:
                audit = read(gate.parent/'RESULT-v1.json')
                assert (result['orders'], audit['orders'], audit['new_fills'], audit['date']) == (0,0,0,'2026-12-03')
                assert result['new_forward'] == audit['new_forward']
                assert audit['original_observations'] == (9 if result['new_forward'] else 8)
                if result['new_forward']:
                    assert all(digest(ROOT/file)==expected for file,expected in audit['event_pins']['files'].items())
            elif key in {'us_dec04_original_evidence', 'us_dec04_price_first'}:
                audit = read(gate.parent/'RESULT-v1.json')
                assert (result['orders'], audit['orders'], audit['date']) == (0, 0, '2026-12-04')
                assert result['new_forward'] == audit['new_forward'] == bool(audit['observations_added'])
                assert audit['short_credit']['observations'] == 9 + audit['observations_added']
                assert all(digest(ROOT/row['path']) == row['sha256'] for row in audit['pins'])
            elif key == 'us_short_credit_dec09_10_forward':
                audit = read(gate.parent/'RESULT-v1.json')
                observed = audit['observations']
                assert (result['orders'], result['new_forward']) == (0, True)
                assert [(row['session'], row['observation']) for row in observed] == [('2026-12-09', 13), ('2026-12-10', 14)]
                assert all(digest(ROOT/file) == expected for row in observed for file, expected in row['sources'].items())
                assert all(digest(ROOT/file) == expected for file, expected in audit['schb_registration'].items())
            else:
                assert (result['orders'],result['new_forward'])==(0,False)
            assert all(digest(gate.parent/file)==expected for file,expected in result['pins'].items())
            extra_sources[key]=gate
            current_work['owners'].insert(0,dict(name=title,status='snapshot',task=result['site_summary']))
            if key == 'hk_03195_dec03_registration':
                receipt = read(gate.parent/'RESULT-v1.json')
                ticket = MINING/'hk-03195-opening-shadow-20261201-v1296/live/tickets/2026-12-03/PLAN.json'
                opened, cutoff = receipt['observation_window']
                assert digest(ticket) == receipt['plan_sha256'] and receipt['orders'] == receipt['fills'] == 0
                assert datetime.fromisoformat(receipt['cutoff']) <= datetime.fromisoformat(opened) < datetime.fromisoformat(cutoff)
                window = dict(id='hk-03195-dec03-close', title='03195 开盘竞价证据',
                              **{'from': opened, 'until': cutoff},
                              detail='盘前纸面条件已封存。盘后比对港交所日报和腾讯行情，再核当日普通竞价价格和数量。')
                current_work['capture_windows'] = sorted([*current_work.get('capture_windows', []), window],
                                                         key=lambda row: row['from'])
                extra_sources['hk_03195_dec03_ticket'] = ticket
            elif key == 'hk_02834_static_forward':
                ticket = gate.parent / 'INTENT-v1.json'
                receipt = read(gate.parent / 'COMPLETION-v1.json')
                intent = read(ticket)['reference']
                assert receipt['intent_sha256'] == digest(ticket)
                opened, cutoff = result['capture_window']
                assert datetime.fromisoformat(receipt['sealed']) < datetime.fromisoformat(intent['cutoff']) < datetime.fromisoformat(opened) < datetime.fromisoformat(cutoff)
                window = dict(id='hk-02834-dec14-close', title='02834 首笔连续成交取证',
                              **{'from': opened, 'until': cutoff},
                              detail='盘前纸面意向已封存，盘后核首笔普通连续成交价格、份数和公司公告。')
                current_work['capture_windows'] = sorted([*current_work.get('capture_windows', []), window],
                                                         key=lambda row: row['from'])
                extra_sources['hk_02834_static_intent'] = ticket
            elif key == 'us_dec04_price_first' and set(audit['pair']['after'].values()) == {'SEALED'}:
                registration = MINING/'us-vti-bil-continuous-readiness-20261205-v2122/REGISTRATION-v1.json'
                hkt = timezone(timedelta(hours=8))
                opened = datetime.fromisoformat(read(registration)['capture_et']).astimezone(hkt)
                window = dict(id='us-vti-bil-dec07-book', title='VTI／BIL · 连续盘盘口旁证',
                              **{'from': opened.isoformat(), 'until': (opened+timedelta(seconds=5)).isoformat()},
                              detail='两张双源前收票已封。按 BZX、EDGX 的冻结顺序核验公开买卖盘，盘口旁证不计策略收益。')
                current_work['capture_windows'] = sorted([*current_work.get('capture_windows', []), window],
                                                         key=lambda row: row['from'])
    payload=dict(schema_version=1,updated_at=now,market_data_through=paper['verified_data_through'],
      activity=dict(status=args.activity,active_at_snapshot=activity_active,focus={'small-nasdaq':'03034 · 1万港币账户','sp500':'03195 · 1万港币账户','hsi-hold':'02800 · 3万港币账户','gold':'黄金 ETF · 来源与小资金预检','ipo':'IPO · 09941前向资料核对','validation':'已有正额候选 · 收益稳定性','cash':'03152 · 现金管理的扣费底线','us-vti':'VTI · 美股普通ETF价格诊断','paper':'03086 · 固定候选纸面跟踪','mining':'港美持续研究 · 总目标运行中'}[args.focus],
                    text=activity_text,
                    snapshot_only=True,fresh_for_minutes=15),
      stages=[dict(name=n,status=s,detail=d) for n,s,d in zip(stage_names,stage_status,stage_details)],
      cards=cards,registry=registry,ipo_observation=ipo_observation,default_evidence_view='paper' if args.focus in ['paper','mining'] else 'history',
      factor_research=factor_research,next_factor_progress=next_factor,current_work=current_work,evidence_updates=evidence_updates,portfolio_research=portfolio,tip_history=tip_history,tip_continuation=tip_continuation,sgov_history={k:v for k,v in sgov.items() if k!='card'} if sgov else None,sgov_paper=new_paper,diversified_paper=diversified,
      paper=dict(checked_at=paper['checked_at_hkt'],activation_utc=paper['activation_utc'],first_forward_session=paper['first_forward_session'],
                 account_count=len(paper['summaries']),closed_rounds=paper['summaries']['monthly-only-base']['closed_rounds'],
                 open_quantity=paper['summaries']['monthly-only-base']['open_quantity'],
                 last_observation=paper['summaries']['monthly-only-base'].get('last_session'),source_quote_through=paper['verified_data_through'],
                 journal_events=paper['journal_events'],recorded_intents=paper['recorded_intents'],
                 modeled_change_hkd=paper['summaries']['monthly-only-base']['total_marked_change_hkd'],orders_sent=0,
                 primary_account='monthly-only-base',accounts=[dict(id=k,nav_hkd=v['marked_nav_hkd'],change_hkd=v['total_marked_change_hkd'],closed_rounds=v['closed_rounds'],quantity=v['open_quantity']) for k,v in paper['summaries'].items()],
                 note='四组独立纸面假设，每组初始3万港币。历史收益不计入前向账本。'),
      research_note='不同资金、期间与规则的结果不能相加。新因子IC、历史净账户与真实日期纸面分别列示。模型回撤不是未来亏损上限；历史正额不证明稳定副业收入。',
      baseline=dict(monthly_base_net_hkd=11644.34,passive_base_net_hkd=24201.91,monthly_base_risk_pct=12.49025137086156,
                    passive_base_risk_pct=19.548568745437528,independent_alpha_confirmed=False,
                    pressure_passive_note='压力参考首次未买到后保持现金，主市场暴露无法估计。'),
      factor_archive=dict(count=len(archive['factors']) if archive else 0,source_date='2026-11-03',
                          note=f"其中500条为30种基础表达式的模板组合，不是538个有效因子。旧US缓存发现拆股阶跃，相关旧条目未获本轮资格认证；原IC和原结论保留。与已验收的{factor_research['unique_new_signals']}个信号分开计数。"),
      source_hashes={**{k:digest(TEAM/v) for k,v in source_paths.items()},**{k:digest(v) for k,v in extra_sources.items()}})
    payload['filing_event']=filing_event
    payload['form4']=form4
    payload['merger']=merger
    payload['merger_execution_control']=merger_execution_control
    payload['merger_cost_control']=merger_cost_control
    payload['merger_review']=merger_review
    payload['merger_stress']=merger_stress
    payload['ief_account']=ief_result
    payload['southbound']=southbound
    payload['nov18_cost_attribution']=november18_attribution() if diversified['activated'] else []
    OUT.mkdir(exist_ok=True,parents=True);(OUT/'assets').mkdir(exist_ok=True)
    if tip_account_review:render_tip_history_chart(tip_account_review)
    if tip_B_account_review:render_tip_continuation_chart(tip_B_account_review)
    with (OUT/'progress.json').open('w',encoding='utf-8',newline='\n') as f:json.dump(payload,f,ensure_ascii=False,indent=2,allow_nan=False);f.write('\n')
    shutil.copyfile(ROOT/'reports/hk-nasdaq-baseline-attribution-owner-20261116-v103/baseline-nav-close-drawdown-v1.png',OUT/'assets/nav-risk.png')
    if later_review.exists():shutil.copyfile(ROOT/'reports/hk-sp500-later-validation-owner-20261117-v106c/C-ONLY-NAV-DRAWDOWN-v2.png',OUT/'assets/sp500-later-risk.png')
    if gold_review.exists():shutil.copyfile(TEAM/'v111-review/C-ONLY-NAV-RISK-v1.png',OUT/'assets/gold-later-risk.png')
    if income_review.exists():shutil.copyfile(ROOT/'reports/hk-nasdaq-income-distribution-owner-20261117-v115/income-distribution-underwater-v1.png',OUT/'assets/nasdaq-income-water.png')
    if dependence_review.exists():shutil.copyfile(ROOT/'reports/hk-ipo-allotment-dependence-owner-20261117-v114/ALLOTMENT-DEPENDENCE-v1.png',OUT/'assets/ipo-dependence.png')
    if cash_review.exists():shutil.copyfile(TEAM/'v120-review/CASH-COST-AND-CAPITAL-v1.png',OUT/'assets/cash-cost-capital.png')
    if us_vti_review.exists():shutil.copyfile(TEAM/'v123-review/VTI-PRICE-NAV-RISK-v1.png',OUT/'assets/vti-price-risk.png')
    if sgov:shutil.copyfile(MINING/'sgov-review/SGOV-history-v1.png',OUT/'assets/sgov-history.png')
    print(json.dumps(dict(updated_at=now,records=len(registry),focus=args.focus,latest_status=current_work['research_batch_status'] if args.focus=='mining' else current['status'],new_signals=factor_research['unique_new_signals'],
                         sgov_paper_activated=new_paper['activated'],diversified_paper_activated=diversified['activated'],paper_closed_rounds=payload['paper']['closed_rounds'],orders_sent=0),ensure_ascii=False))

if __name__=='__main__':main()
