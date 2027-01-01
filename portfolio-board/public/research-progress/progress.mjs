export const money = value => typeof value === 'number' && Number.isFinite(value)
  ? `${value > 0 ? '+' : ''}${new Intl.NumberFormat('zh-HK', { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(value)}` : '待验收'
export const freshness = (updatedAt, minutes = 15, now = Date.now()) => {
  const stamp = Date.parse(updatedAt), age = now - stamp
  if (!Number.isFinite(stamp) || age < -60000) return 'unknown'
  return age <= minutes * 60000 ? 'fresh' : 'stale'
}
export function captureWindowState(from, until, now = Date.now()) {
  if (now < Date.parse(from)) return '待开窗'
  return now < Date.parse(until) ? '时段开放' : '时段已结束'
}
export const exactMoney = value => {
  if (typeof value !== 'string' || !/^-?(?:0|[1-9]\d*)\.\d{2}$/.test(value)) return '—'
  const [whole, fraction] = value.split('.')
  return `${whole.replace(/\B(?=(\d{3})+(?!\d))/g, ',')}.${fraction}`
}
export function validateTipHistory(h, cards) {
  const card = cards.find(c => c.id === 'us-tip-history-A')
  const fail = () => { throw new Error('TIP仅展示root已接受的五年条件历史，金额或证据边界无效。') }
  if (h === undefined) { if (card) fail(); return h }
  if (!h || h.new_factor_trials !== 0 || h.new_horizon_trials !== 0 || h.new_paper_T0 !== false || h.B_computed !== false) fail()
  if (h.status === 'awaiting_root_account_acceptance') {
    if (card || h.chart !== null || h.primary_net_W_hkd !== null || !Array.isArray(h.cases) || h.cases.length) fail()
    return h
  }
  if (h.status !== 'accepted_conditional_A' || h.claim_level !== 'CONDITIONAL_HISTORICAL_MODEL' ||
      h.actual_income_certified !== false || h.stable_profitability_proven !== false || h.nav_points !== 1258 ||
      h.source_amount_scenarios !== 2 || h.related_scenarios !== 12 || h.chart !== 'assets/tip-history-A-v1.png' ||
      !Number.isFinite(Date.parse(h.accepted_at_utc)) || !/^[0-9a-f]{64}$/.test(h.receipt_sha256) ||
      !Array.isArray(h.cases) || h.cases.length !== 6 || new Set(h.cases.map(c => `${c.capital_hkd}-${c.cost}`)).size !== 6 ||
      !Array.isArray(h.yearly_B_changes) || h.yearly_B_changes.map(y => y.period).join() !== '2015,2016,2017,2018,2019' ||
      h.primary_capital_hkd !== 30000 || h.primary_cost !== 'pressure' || !card) fail()
  const cents = v => {
    if (typeof v !== 'string' || !/^-?(?:0|[1-9]\d*)\.\d{2}$/.test(v)) fail()
    return BigInt(v.replace('.', ''))
  }
  for (const c of h.cases) {
    if (![10000, 20000, 30000].includes(c.capital_hkd) || !['base', 'pressure'].includes(c.cost) ||
        !Number.isFinite(c.risk_pct) || c.risk_pct < 0 || c.months !== 60 || c.years !== 5 ||
        !Number.isSafeInteger(c.quantity) || c.quantity < 0 ||
        !Number.isSafeInteger(c.negative_months) || c.negative_months < 0 || c.negative_months > 60 ||
        !Number.isSafeInteger(c.negative_years) || c.negative_years < 0 || c.negative_years > 5) fail()
    const capital = BigInt(c.capital_hkd) * 100n
    if (cents(c.B_hkd) - cents(c.W_hkd) !== cents(c.K_hkd) || cents(c.W_hkd) - capital !== cents(c.net_W_hkd) ||
        cents(c.B_hkd) - capital !== cents(c.net_B_hkd)) fail()
    cents(c.net_distributions_usd)
  }
  const primary = h.cases.find(c => c.capital_hkd === 30000 && c.cost === 'pressure')
  for (const [key, field] of [['primary_net_W_hkd', 'net_W_hkd'], ['primary_B_hkd', 'B_hkd'], ['primary_W_hkd', 'W_hkd'], ['primary_K_hkd', 'K_hkd']]) {
    if (h[key] !== primary[field]) fail()
  }
  const best = h.yearly_B_changes.map(y => cents(y.B_change_hkd)).reduce((a, b) => a > b ? a : b)
  if (cents(h.concentration_without_best_year_W_hkd) !== cents(primary.net_W_hkd) - best ||
      h.concentration_formula !== '全期净W − 最佳年度B账面增量') fail()
  for (const row of card.results) {
    const c = h.cases.find(c => c.capital_hkd === 30000 && c.cost === row.cost)
    if (!c || row.net_hkd !== Number(c.net_W_hkd) || row.risk_pct !== c.risk_pct || row.cagr_pct !== null) fail()
  }
  return h
}
export function validateTipContinuation(h, cards) {
  const card = cards.find(c => c.id === 'us-tip-history-B')
  const fail = () => { throw new Error('TIP B必须由root接受，独立后段与固定失败结论不能改作盈利证明。') }
  if (h === undefined) { if (card) fail(); return h }
  if (!h || h.new_factor_trials !== 0 || h.new_horizon_trials !== 0 || h.new_paper_T0 !== false) fail()
  if (h.status === 'awaiting_root_account_acceptance') {
    if (card || h.chart !== null || h.primary_net_W_hkd !== null || !Array.isArray(h.cases) || h.cases.length) fail()
    return h
  }
  if (h.status !== 'accepted_rejected_B' || h.claim_level !== 'CONDITIONAL_HISTORICAL_MODEL' ||
      h.primary_original_screen_met !== false || h.actual_income_certified !== false || h.stable_profitability_proven !== false ||
      h.independent_initial_capital !== true || h.combined_with_A !== false || h.nav_points !== 1258 ||
      h.source_amount_scenarios !== 2 || h.related_scenarios !== 12 || h.chart !== 'assets/tip-history-B-v1.png' ||
      !Number.isFinite(Date.parse(h.accepted_at_utc)) || !/^[0-9a-f]{64}$/.test(h.receipt_sha256) ||
      !Array.isArray(h.cases) || h.cases.length !== 6 || new Set(h.cases.map(c => `${c.capital_hkd}-${c.cost}`)).size !== 6 ||
      !Array.isArray(h.yearly_B_changes) || h.yearly_B_changes.map(y => y.period).join() !== '2020,2021,2022,2023,2024' ||
      h.primary_capital_hkd !== 30000 || h.primary_cost !== 'pressure' || !card || card.status !== 'closed') fail()
  const cents = v => {
    if (typeof v !== 'string' || !/^-?(?:0|[1-9]\d*)\.\d{2}$/.test(v)) fail()
    return BigInt(v.replace('.', ''))
  }
  for (const c of h.cases) {
    if (![10000, 20000, 30000].includes(c.capital_hkd) || !['base', 'pressure'].includes(c.cost) ||
        !Number.isFinite(c.risk_pct) || c.risk_pct < 0 || c.months !== 60 || c.years !== 5 ||
        !Number.isSafeInteger(c.quantity) || c.quantity < 0 ||
        !Number.isSafeInteger(c.negative_months) || c.negative_months < 0 || c.negative_months > 60 ||
        !Number.isSafeInteger(c.negative_years) || c.negative_years < 0 || c.negative_years > 5) fail()
    const capital = BigInt(c.capital_hkd) * 100n
    if (cents(c.B_hkd) - cents(c.W_hkd) !== cents(c.K_hkd) || cents(c.W_hkd) - capital !== cents(c.net_W_hkd) ||
        cents(c.B_hkd) - capital !== cents(c.net_B_hkd)) fail()
    cents(c.net_distributions_usd)
  }
  for (const y of h.yearly_B_changes) cents(y.B_change_hkd)
  const primary = h.cases.find(c => c.capital_hkd === 30000 && c.cost === 'pressure')
  for (const [key, field] of [['primary_net_W_hkd', 'net_W_hkd'], ['primary_B_hkd', 'B_hkd'], ['primary_W_hkd', 'W_hkd'], ['primary_K_hkd', 'K_hkd']]) {
    if (h[key] !== primary[field]) fail()
  }
  for (const row of card.results) {
    const c = h.cases.find(c => c.capital_hkd === 30000 && c.cost === row.cost)
    if (!c || row.net_hkd !== Number(c.net_W_hkd) || row.risk_pct !== c.risk_pct || row.cagr_pct !== null) fail()
  }
  return h
}
export function validateDiversifiedPaper(p) {
  const date = v => v === null || typeof v === 'string' && Number.isFinite(Date.parse(v))
  const amount = v => v === null || typeof v === 'string' && /^-?(?:0|[1-9]\d*)\.\d{2}$/.test(v)
  const count = v => Number.isSafeInteger(v) && v >= 0
  const expected = new Set([20000, 30000].flatMap(c => ['base', 'pressure'].flatMap(k => ['annual', 'once'].map(r => `HKD${c}_${k}_${r}`))))
  if (!p || typeof p.activated !== 'boolean' || p.actual_orders !== 0 || !['status', 'status_label', 'note'].every(k => typeof p[k] === 'string' && p[k]) ||
      !Array.isArray(p.arms) || p.arms.length !== 8 || new Set(p.arms.map(a => a.id)).size !== 8 ||
      !['activation_utc', 'first_session', 'last_observation', 'source_through'].every(k => date(p[k])) || !p.intent ||
      !date(p.intent.date) || !date(p.intent.completed_utc) || ![null, true, false].includes(p.intent.timely)) throw new Error('组合纸面事实不完整，停止展示。')
  for (const a of p.arms) {
    if (!expected.has(a.id) || a.id !== `HKD${a.capital_hkd}_${a.cost}_${a.policy}` ||
        !['nav_hkd', 'net_hkd', 'settled_cash_usd'].every(k => amount(a[k])) || !a.shares ||
        Object.keys(a.shares).sort().join('|') !== 'US.GLD|US.SGOV|US.VTI' || !Object.values(a.shares).every(q => q === null || count(q))) throw new Error('组合必须保留8个相关情景与精确金额，不从净值反推持仓。')
    if (p.activated ? !['ACTIVE', 'MISSED', 'UNKNOWN'].includes(a.status) || a.status === 'UNKNOWN' && [a.nav_hkd, a.net_hkd].some(v => v !== null)
      : a.status !== 'NOT_ACTIVATED' || [a.nav_hkd, a.net_hkd, a.settled_cash_usd, ...Object.values(a.shares)].some(v => v !== null)) throw new Error('未激活或未知状态不能出现完整收益。')
  }
  if (p.activated) {
    if (![p.observations, p.security_trades].every(count) || [p.activation_utc, p.first_session, p.source_through].some(v => v === null) || p.observations > 0 && p.last_observation === null) throw new Error('已激活组合必须有实际起点和接续事实。')
  } else if ([p.activation_utc, p.first_session, p.last_observation, p.source_through, p.observations, p.security_trades, ...Object.values(p.intent)].some(v => v !== null)) throw new Error('未激活组合不能伪造T0、观察或交易数。')
  return p
}
export function validateSnapshot(value) {
  if (!value || value.schema_version !== 1 || !Array.isArray(value.cards) || !Array.isArray(value.registry) ||
      !Array.isArray(value.stages) || value.stages.length !== 6 || !value.activity || !value.paper || !Array.isArray(value.paper.accounts)) {
    throw new Error('研究快照格式不完整，请稍后刷新。')
  }
  if (['done', 'waiting'].includes(value.activity.status) && value.activity.active_at_snapshot) throw new Error('已交付或等待阶段不能显示进行中动画。')
  if (value.filing_event) {
    const {sources, result, event_tests: tests} = value.filing_event
    const e = value.filing_event.expansion
    if (e && (!result || e.planned !== 48 || e.priced !== 48 || !Number.isSafeInteger(e.positive) || e.positive < 0 || e.positive > e.priced ||
        ![e.positive_peer_bp, e.other_peer_bp, e.leave_best_peer_bp, e.cost50?.filtered_bp, e.cost50?.unconditional_bp, e.cost50?.increment_bp].every(Number.isFinite) ||
        !Array.isArray(e.years) || e.years.map(y=>y.year).join(',') !== '2016,2017,2018' ||
        !e.years.every(y => y.priced === 16 && [y.filtered_bp,y.unconditional_bp,y.increment_bp].every(Number.isFinite)))) {
      throw new Error('财报扩样数据不完整。')
    }
    if (sources.length !== 8 || !sources.every(s => /^https:\/\/www\.sec\.gov\/Archives\//.test(s.official_index)) ||
        tests !== Number(Boolean(result)) || result && (result.rows.length !== 8 || result.cells !== 8 || result.issuers !== 4 ||
        result.horizon_sessions !== 20 || result.net_account_hkd !== null || result.real_orders !== 0)) {
      throw new Error('财报事件来源或验收数据不完整。')
    }
  }
  if (value.current_work?.goal_status === 'ACTIVE') {
    if (value.current_work.stable_profitability_proven !== false || !['delivered', 'pending'].includes(value.current_work.candidate_milestone_status)) throw new Error('持续研究目标与候选里程碑必须分列。')
    if (value.stages.every(s => s.status === 'done')) throw new Error('总目标运行中，不能把全部证据阶段显示为完成。')
    if (value.activity.active_at_snapshot && !value.stages.some(s => s.status === 'active')) throw new Error('活动动画必须对应同步时的实际工作节点。')
  }
  for (const card of value.cards) {
    if (typeof card.name !== 'string' || !Number.isFinite(card.capital_hkd) || card.capital_hkd <= 0 || !Array.isArray(card.results) || card.results.length !== 2) throw new Error('账户口径缺失，暂不展示收益。')
    if (new Set(card.results.map(r => r.cost)).size !== 2) throw new Error('两档成本需要分别列示。')
    for (const row of card.results) {
      if (!['base', 'pressure'].includes(row.cost) || ![row.net_hkd, row.risk_pct, row.cagr_pct].every(v => v === null || typeof v === 'number' && Number.isFinite(v))) throw new Error('收益字段无效，暂不展示数字。')
      const optional = [row.closed_net_hkd, row.open_contribution_hkd]
      if (!optional.every(v => v === undefined || v === null || typeof v === 'number' && Number.isFinite(v)) ||
          row.open_quantity !== undefined && row.open_quantity !== null && (!Number.isSafeInteger(row.open_quantity) || row.open_quantity < 0)) throw new Error('持仓拆分字段无效，暂不展示数字。')
      if (['pending', 'unknown'].includes(card.status) && [row.net_hkd, row.risk_pct, row.cagr_pct, ...optional, row.open_quantity].some(v => v !== undefined && v !== null)) throw new Error('待验收或不可评估记录不能展示收益结论。')
    }
  }
  validateTipHistory(value.tip_history, value.cards)
  validateTipContinuation(value.tip_continuation, value.cards)
  if (value.next_factor_progress) {
    const p = value.next_factor_progress
    if (p.id !== 'v204' || !['preparing', 'preparation_snapshot', 'running_unaccepted', 'incomplete_unaccepted', 'author_complete_pending_review', 'independent_review_pending_root', 'root_accepted'].includes(p.state) ||
        typeof p.active_at_snapshot !== 'boolean' || typeof p.author_result_complete !== 'boolean' ||
        typeof p.independent_review_accepted !== 'boolean' || typeof p.root_accepted !== 'boolean' ||
        p.new_account_runs !== 0 || p.new_paper_T0 !== false || !p.task ||
        (!p.root_accepted && (p.accepted_signal_increment !== 0 || p.accepted_horizon_increment !== 0)) ||
        (p.root_accepted && (!p.independent_review_accepted || p.accepted_signal_increment !== 1 || p.accepted_horizon_increment !== 2))) throw new Error('下一因子进度和已验收结果必须分开计数。')
  }
  if (value.sgov_paper?.valuation_current === false) {
    const p = value.sgov_paper
    if (!p.activated || p.status !== 'review_required' || !p.latest_attempt || p.accounts.length !== 4 ||
        p.accounts.some(a => a.status !== 'UNKNOWN' || a.nav_hkd !== null || a.change_hkd !== null || a.quantity !== null ||
          !a.last_successful || !Number.isFinite(a.last_successful.nav_hkd) || !Number.isFinite(a.last_successful.change_hkd) ||
          !Number.isSafeInteger(a.last_successful.quantity) || a.last_successful.quantity < 0 ||
          !Number.isFinite(Date.parse(a.last_successful.observation)))) throw new Error('本次SGOV估值失败，最近成功旧值必须与当前未知状态分开。')
  }
  if (value.ipo_observation) {
    const o=value.ipo_observation
    if (!Number.isSafeInteger(o.count) || o.count<=0 || ![o.up_count,o.broken_count,o.flat_count,o.one_member_max_up_count].every(n=>Number.isSafeInteger(n)&&n>=0&&n<=o.count) ||
        o.up_count+o.broken_count+o.flat_count!==o.count || o.one_member_max_up_count<o.up_count || o.one_member_max_up_count>Math.min(o.count,o.up_count+1) || !Number.isFinite(o.median_pct) || o.median_pct < -100 ||
        !Number.isFinite(Date.parse(o.observed_at_hkt)) || o.observed_proxy_only!==true || o.not_an_account_win_rate!==true || o.paper_decision_registered!==false) throw new Error('IPO样本观察口径不完整，暂不展示指标。')
  }
  if (value.factor_research) {
    const f = value.factor_research
    if (!Number.isSafeInteger(f.unique_new_signals) || f.unique_new_signals <= 0 || !Number.isSafeInteger(f.planned_horizon_trials) || f.new_net_account_candidates !== 0 ||
        !Array.isArray(f.items) || f.items.length !== f.unique_new_signals || new Set(f.items.map(i => i.id)).size !== f.unique_new_signals ||
        f.items.reduce((n, i) => n + new Set(i.horizons ?? []).size, 0) !== f.planned_horizon_trials) throw new Error('新因子与预定期限计数不完整。')
    for (const item of f.items) {
      if (!['clue', 'rejected', 'source_blocked'].includes(item.status) || !Array.isArray(item.diagnostics) || !item.diagnostics.length ||
          item.account_net_hkd !== null || item.account_max_drawdown_pct !== null) throw new Error('新信号尚无已验净账户，不能展示账户收益。')
      for (const d of item.diagnostics) {
        if (!item.horizons.includes(d.horizon) || ![d.rank_ic, d.hac_t, d.p_value, d.top_excess_bp].every(Number.isFinite) ||
            Math.abs(d.rank_ic) > 1 || d.p_value < 0 || d.p_value > 1) throw new Error('因子诊断单位或期限无效。')
      }
    }
  }
  if (value.evidence_updates) {
    const q = value.evidence_updates.sgov_qii, f = value.evidence_updates.forward_evaluation
    if (q?.status !== 'accepted_issuer_classification_only' || !Number.isSafeInteger(q.source_events) || q.source_events <= 0 ||
        !Array.isArray(q.annual) || !q.annual.length || new Set(q.annual.map(r => r.year)).size !== q.annual.length ||
        q.annual.some(r => !Number.isSafeInteger(r.year) || !Number.isFinite(Number(r.weighted_qii_percent)) || Number(r.weighted_qii_percent) < 0 || Number(r.weighted_qii_percent) > 100 ||
          !/^https:\/\/www\.(blackrock|ishares)\.com\/.+\.pdf$/.test(r.source_url)) ||
        q.classification_is_personal_tax_rate !== false || q.actual_broker_withholding_refunds_fees_known !== false || q.existing_model_amounts_changed !== false) throw new Error('QII仅为发行人分类，不能改称个人税率或改写旧模型金额。')
    if (f?.status !== 'accepted_descriptive_only' || f.claim_level !== 'DESCRIPTIVE_ONLY' || !Number.isFinite(Date.parse(f.actual_freeze_utc)) ||
        !Number.isFinite(Date.parse(f.durable_completion_utc)) || f.formal_statistical_stability_method_frozen !== false || f.existing_arms_reported !== 8 ||
        f.new_paper_t0 !== false || f.stable_profitability_proven !== false || f.automatic_goal_completion !== false ||
        f.original_t0s?.hk03086 !== value.paper.activation_utc || f.original_t0s?.us_sgov !== value.sgov_paper?.activation_utc) throw new Error('描述性月报接受与原纸面T0、正式稳定性统计必须分别显示。')
    const wrapper = value.evidence_updates.hk_usd_cash_wrapper
    if (wrapper && (wrapper.status !== 'accepted_dated_kfs_current_metadata_only' || wrapper.ticker !== 'HK.03196' ||
        wrapper.distribution_currency !== 'USD' || wrapper.regular_distribution_guaranteed !== false ||
        wrapper.distribution_2025_certified !== false || wrapper.executable_depth_certified !== false ||
        wrapper.existing_model_amounts_changed !== false || wrapper.new_paper_t0 !== false ||
        [wrapper.new_factor_trials, wrapper.new_horizon_trials, wrapper.new_account_return_trials].some(n => n !== 0) ||
        !/^https:\/\/www\.bosera\.com\.hk\/api\/infobase\/downloadattfile\.do\?attachmentId=[A-Za-z0-9]+$/.test(wrapper.source_url))) throw new Error('03196当前来源补证不能升级为全年分派、成交或盈利证明。')
    const activity = value.evidence_updates.hk_usd_activity
    if (activity && (activity.status !== 'accepted_fixed_date_execution_prescreen_not_passed' || activity.ticker !== 'HK.03196' ||
        activity.year !== 2024 || activity.year_sessions !== 246 || activity.positive_volume_sessions !== 21 || activity.zero_volume_sessions !== 225 ||
        activity.fixed_entry_volume !== 0 || activity.fixed_exit_volume !== 0 || activity.net_profit_hkd !== null ||
        activity.fixed_entry_date !== '2024-01-02' || activity.fixed_exit_date !== '2024-12-31' ||
        [activity.new_factor_trials,activity.new_horizon_trials,activity.new_account_return_trials].some(n => n !== 0) ||
        [activity.new_paper_t0,activity.opening_depth_certified,activity.whole_fund_invalid,activity.distribution_2025_certified,activity.existing_model_amounts_changed].some(v => v !== false))) throw new Error('03196执行预筛不能变成成交、利润或全基金无效的结论。')
  }
  if (value.portfolio_research) {
    const p = value.portfolio_research
    if (p.status === 'implementation_pending_review') {
      if ([p.net_hkd, p.risk_pct, p.chart].some(v => v !== null)) throw new Error('组合账户尚未验收，不能展示收益或曲线。')
    } else if (['accepted_conditional_A_only', 'accepted_conditional_AB_C_pending', 'accepted_conditional_ABC'].includes(p.status)) {
      if (![p.net_hkd, p.risk_pct].every(Number.isFinite) || p.chart !== 'assets/portfolio-A-v2.png' ||
          p.actual_income_certified !== false || p.stable_profitability_proven !== false || p.new_paper_t0 !== null || p.B_C_computed !== (p.C_accepted === true) ||
          !Array.isArray(p.cases) || p.cases.length !== 6 || new Set(p.cases.map(c => `${c.capital_hkd}-${c.cost}`)).size !== 6 ||
          !Array.isArray(p.nav_series) || p.nav_series.length !== 756) throw new Error('A段条件账户、曲线或未完成边界不完整。')
      for (const c of p.cases) if (![10000, 20000, 30000].includes(c.capital_hkd) || !['base', 'pressure'].includes(c.cost) ||
          ![c.net_hkd, c.risk_pct].every(Number.isFinite) || c.months !== 36 || !Number.isSafeInteger(c.negative_months) || c.negative_months < 0 || c.negative_months > 36) throw new Error('A段本金/成本记录不完整。')
      for (const [i, point] of p.nav_series.entries()) if (!Number.isFinite(Date.parse(point.date)) || !Number.isFinite(point.nav_hkd) || point.nav_hkd <= 0 ||
          i > 0 && point.date <= p.nav_series[i - 1].date) throw new Error('A段历史净值点无效。')
      if (['accepted_conditional_AB_C_pending', 'accepted_conditional_ABC'].includes(p.status)) {
        const cAccepted = p.status === 'accepted_conditional_ABC'
        if (p.B_accepted !== true || p.C_accepted !== cAccepted || !Array.isArray(p.B_cases) || p.B_cases.length !== 6 ||
            new Set(p.B_cases.map(c => `${c.capital_hkd}-${c.cost}`)).size !== 6 || !Array.isArray(p.segment_rows) || p.segment_rows.length !== 3 ||
            p.segment_rows.map(s => s.stage).join('') !== 'ABC') throw new Error('A/B独立账户与C待核状态不完整。')
        for (const c of p.B_cases) if (![10000, 20000, 30000].includes(c.capital_hkd) || !['base', 'pressure'].includes(c.cost) ||
            ![c.net_hkd, c.risk_pct].every(Number.isFinite) || c.months !== 24 || !Number.isSafeInteger(c.negative_months) || c.negative_months < 0 || c.negative_months > 24) throw new Error('B段本金/成本记录不完整。')
        const c = p.segment_rows[2]
        if (!cAccepted && (c.status !== 'awaiting_root_review' || [c.base_net_hkd, c.net_hkd, c.risk_pct, c.negative_months, c.months].some(v => v !== null))) throw new Error('C段待根验收，不能预填结果。')
        if (cAccepted) {
          if (!Array.isArray(p.C_cases) || p.C_cases.length !== 6 || new Set(p.C_cases.map(c => `${c.capital_hkd}-${c.cost}`)).size !== 6 ||
              !Array.isArray(p.capital_cost_rows) || p.capital_cost_rows.length !== 18 || new Set(p.capital_cost_rows.map(c => `${c.stage}-${c.capital_hkd}-${c.cost}`)).size !== 18 || p.C_A_prefix_verified !== true) throw new Error('C连续账户与18行资本成本证据不完整。')
          for (const item of p.C_cases) if (![10000, 20000, 30000].includes(item.capital_hkd) || !['base', 'pressure'].includes(item.cost) ||
              ![item.net_hkd, item.risk_pct].every(Number.isFinite) || item.months !== 60 || !Number.isSafeInteger(item.negative_months) || item.negative_months < 0 || item.negative_months > 60) throw new Error('C段本金/成本记录不完整。')
        }
        for (const [i, segment] of p.segment_rows.entries()) {
          if (i === 2 && !cAccepted) continue
          const cases = [p.cases, p.B_cases, p.C_cases][i]
          const base = cases.find(c => c.capital_hkd === 30000 && c.cost === 'base'), pressure = cases.find(c => c.capital_hkd === 30000 && c.cost === 'pressure')
          if (segment.status !== 'accepted_conditional' || segment.capital_hkd !== 30000 || segment.base_net_hkd !== base.net_hkd || segment.net_hkd !== pressure.net_hkd ||
              segment.risk_pct !== pressure.risk_pct || segment.negative_months !== pressure.negative_months || segment.months !== pressure.months) throw new Error('分段摘要必须匹配各自独立核算记录，不能相加或拼接。')
        }
      }
    } else throw new Error('组合研究验收状态未知。')
  }
  if (value.sgov_history) {
    const h = value.sgov_history
    if (JSON.stringify(h.approved_capital_hkd) !== '[20000,30000]' || JSON.stringify(h.excluded_capital_hkd) !== '[10000]' ||
        !Array.isArray(h.cases) || h.cases.length !== 18 || new Set(h.cases.map(c => `${c.stage}-${c.capital_hkd}-${c.cost}`)).size !== 18) throw new Error('SGOV历史本金与情景不完整。')
    for (const c of h.cases) {
      if (!['A', 'B', 'C'].includes(c.stage) || ![10000, 20000, 30000].includes(c.capital_hkd) ||
          !['base', 'pressure'].includes(c.cost) || ![c.net_hkd, c.risk_pct].every(Number.isFinite) || c.risk_pct < 0) throw new Error('SGOV历史条件账户无效。')
    }
  }
  if (value.sgov_paper) {
    const p = value.sgov_paper
    if (typeof p.activated !== 'boolean' || p.orders_sent !== 0 || !Array.isArray(p.accounts)) throw new Error('SGOV纸面状态不完整。')
    if (!p.activated && (p.accounts.length || p.activation_utc !== null || p.first_session !== null)) throw new Error('SGOV未激活时不能出现起点或前向收益。')
    if (p.activated) {
      if (!Number.isFinite(Date.parse(p.source_quote_through)) || !Number.isFinite(Date.parse(p.checked_at))) throw new Error('SGOV纸面源日期或核对时间无效。')
      if (!Number.isFinite(Date.parse(p.activation_utc)) || !Number.isFinite(Date.parse(p.first_session)) || p.accounts.length !== 4 ||
          new Set(p.accounts.map(a => `${a.capital_hkd}-${a.cost}`)).size !== 4) throw new Error('SGOV纸面必须保留四个独立本金成本账户。')
      for (const a of p.accounts) {
        if (![20000, 30000].includes(a.capital_hkd) || !['base', 'pressure'].includes(a.cost) ||
            ![a.nav_hkd, a.change_hkd].every(v => v === null || Number.isFinite(v)) ||
            !(Number.isSafeInteger(a.quantity) && a.quantity >= 0 || p.valuation_current === false && a.status === 'UNKNOWN' && a.quantity === null) ||
            !Number.isSafeInteger(a.observations) || a.observations < 0 ||
            a.status !== 'ACTIVE' && [a.nav_hkd, a.change_hkd].some(v => v !== null)) throw new Error('SGOV纸面资金或未知状态的收益无效。')
      }
    }
  }
  if (value.diversified_paper !== undefined) {
    validateDiversifiedPaper(value.diversified_paper)
    if (value.diversified_paper.TEST_ONLY && value.TEST_ONLY !== true) throw new Error('模拟组合必须显式标记TEST_ONLY。')
  }
  if (value.evidence_updates?.hk_cash_2024) {
    const cash = value.evidence_updates.hk_cash_2024
    if (cash.status !== 'accepted_2024_nil_ordinary_addendum_only' || cash.full_window_upgraded !== false ||
        cash.existing_model_amounts_changed !== false || cash.new_strategy_trials !== 0) throw new Error('03152局部来源补强不能升级全期资格或收益。')
  }
  return value
}

// Amounts in the comparison are taken from each case, never from a paper ledger.
export function caseMeasures(card) {
  const read = (cost, key) => {
    const value = card.results.find(result => result.cost === cost)?.[key]
    return card.status !== 'unknown' && Number.isFinite(value) ? value : null
  }
  const base = read('base', 'net_hkd')
  const pressure = read('pressure', 'net_hkd')
  return {
    base, pressure,
    difference: base === null || pressure === null ? null : (Math.round(pressure * 100) - Math.round(base * 100)) / 100,
    drawdown: read('pressure', 'risk_pct'), annualized: read('pressure', 'cagr_pct')
  }
}

if (typeof document !== 'undefined') {
  const find = id => document.getElementById(id)
  const element = (tag, value, className) => {
    const node = document.createElement(tag)
    if (value !== undefined) node.textContent = String(value)
    if (className) node.className = className
    return node
  }
  const dateText = value => {
    const date = new Date(value)
    if (!Number.isFinite(date.getTime())) return '时间未知'
    return new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Hong_Kong', year: 'numeric', month: 'long', day: 'numeric', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).format(date)
  }
  const recordPageSize = 18
  let snapshot = null, failed = false, inflight = false, selectedEvidenceView = null, recordLimit = recordPageSize
  let lastSnapshotText = null
  let strategyStatus = 'all'
  let selectedStrategy = null
  let factorStatus = 'all'
  const factorGroups = {clue: '统计线索', source_blocked: '数据受限', rejected: '已筛退'}
  const libraryInputs = ['strategy-market', 'strategy-type', 'strategy-capital', 'strategy-search']
  const libraryKey = 'strategy-desk:' + location.pathname
  const ledgerCase = {'#paper-sgov': 'us-sgov-carry', '#paper-03086': 'nasdaq-monthly'}
  let requestedCase = new URL(location.href).searchParams.get('case') ?? ledgerCase[location.hash] ?? null
  let explicitCaseReturn = false
  let invalidCaseLink = false
  let lastDeskUrl = location.href
  function caseUrl(id) {
    const url = new URL(location.href)
    if (id) url.searchParams.set('case', id)
    else url.searchParams.delete('case')
    return url
  }
  function resetLibraryFilters() {
    strategyStatus = 'all'
    for (const id of libraryInputs) find(id).value = id === 'strategy-search' ? '' : 'all'
  }
  function rememberLibrary() {
    const inputs = Object.fromEntries(libraryInputs.map(id => [id, find(id).value]))
    try {
      sessionStorage.setItem(libraryKey, JSON.stringify({inputs, status: strategyStatus, selected: selectedStrategy}))
    } catch { /* The desk also works when browser storage is unavailable. */ }
  }
  const strategyGroups = [
    ['paper', '纸面记录', '按实际日期记录的模拟账户'],
    ['review', '历史复核', '已有历史结果，仍需核对资金、费用或后续表现'],
    ['unknown', '待补数据', '关键行情、资金或成交条件尚待核实'],
    ['closed', '已筛退', '固定规则未通过原有筛选条件']
  ]
  const strategyTypes = { trend: '趋势择时', cash: '现金管理', hold: '买入持有', other: '其他策略' }
  try {
    const saved = JSON.parse(sessionStorage.getItem(libraryKey) ?? 'null')
    if (saved) {
      for (const id of libraryInputs) {
        if (typeof saved.inputs?.[id] !== 'string') continue
        const input = find(id)
        if (!input.options || [...input.options].some(option => option.value === saved.inputs[id])) input.value = saved.inputs[id]
      }
      if (strategyGroups.some(([id]) => id === saved.status)) strategyStatus = saved.status
      if (typeof saved.selected === 'string') selectedStrategy = saved.selected
    }
  } catch { /* Ignore an unavailable or out-of-date saved view. */ }
  const strategyMetadata = {
    'us-tip-history-B': ['us', 'hold'], 'us-tip-history-A': ['us', 'hold'],
    'us-flot-history': ['us', 'cash'], 'us-sgov-carry': ['us', 'cash'],
    'us-gld-monthly': ['us', 'trend'], 'us-vti-cash-2025': ['us', 'trend'], 'us-vti': ['us', 'trend'],
    'cash-03152': ['hk', 'cash'], 'gold-feasibility': ['hk', 'trend'], 'hsi-02800-longhold': ['hk', 'trend'],
    'nasdaq-03034': ['hk', 'trend'], 'nasdaq-monthly': ['hk', 'trend'], 'sp500-03195': ['hk', 'trend'],
    'dividend-03110': ['hk', 'trend']
  }
  function selectEvidenceView(key) {
    selectedEvidenceView = key
    for (const tab of ['history', 'paper']) { find(`${tab}-view`).hidden = tab !== key; find(`${tab}-tab`).setAttribute('aria-pressed', String(tab === key)) }
  }
  function updateFreshness() {
    if (!snapshot) return
    const now = Date.now()
    for (const status of find('capture-windows').querySelectorAll('[data-from]')) {
      const text = captureWindowState(status.dataset.from, status.dataset.until, now)
      status.textContent = text
      status.classList.toggle('capture-open', text === '时段开放')
    }
    renderNextCapture(snapshot.current_work?.capture_windows ?? [], now)
    const state = freshness(snapshot.updated_at, snapshot.activity.fresh_for_minutes)
    if (failed) return
    const notice = state === 'unknown' ? '封存时间待核对' : '历史研究已封存，不参与当前选股'
    if (find('notice').textContent !== notice) find('notice').textContent = notice
    find('activity-tag').textContent = '已封存'
  }
  function renderNextCapture(windows, now) {
    const strip = find('next-capture')
    const next = windows.map(window => ({ ...window, start: Date.parse(window.from), end: Date.parse(window.until) }))
      .filter(window => Number.isFinite(window.start) && window.start < window.end && window.end > now)
      .sort((a, b) => a.start - b.start || a.end - b.end)[0]
    strip.hidden = !next
    if (!next) return
    const opened = next.start <= now
    const remaining = Math.ceil(((opened ? next.end : next.start) - now) / 60000)
    const hours = Math.floor(remaining / 60)
    const duration = hours ? `${hours} 小时 ${remaining % 60} 分` : `${remaining} 分`
    strip.classList.toggle('next-capture-open', opened)
    find('next-capture-title').textContent = next.title
    find('next-capture-time').textContent = `${dateText(next.from)} 至 ${dateText(next.until)}`
    find('next-capture-state').textContent = opened ? '时段开放' : '待开窗'
    find('next-capture-countdown').textContent = `距${opened ? '截止' : '开放'} ${duration}`
    const elapsed = find('next-capture-elapsed')
    elapsed.hidden = !opened
    elapsed.value = opened ? 100 * (now - next.start) / (next.end - next.start) : 0
  }
  function renderCaptureCalendar(windows = []) {
    find('capture-calendar').hidden = !windows.length
    const list = find('capture-windows')
    list.replaceChildren()
    const format = value => value.slice(5, 16).replace('T', ' ') + (value.slice(17, 19) === '00' ? '' : value.slice(16, 19))
    for (const window of windows) {
      const item = element('li')
      const when = element('time', `${format(window.from)} 至 ${format(window.until)} 前`)
      when.dateTime = window.from
      const status = element('span')
      status.dataset.from = window.from
      status.dataset.until = window.until
      item.append(when, element('strong', window.title), status, element('p', window.detail))
      list.append(item)
    }
  }
  function renderWork(data) {
    const work = data.current_work
    renderCaptureCalendar(work?.capture_windows)
    find('goal-summary').hidden = !work?.goal_status
    find('goal-status').textContent = work?.goal_label ?? ''
    find('goal-milestone').textContent = work?.milestone_label ?? ''
    find('goal-evidence').textContent = work?.evidence_label ?? ''
    const owners = work?.owners ?? []
    const first = find('work-owners'), more = find('work-more')
    first.replaceChildren()
    more.replaceChildren()
    for (const [index, owner] of owners.entries()) {
      const item = element('li')
      item.append(element('strong', owner.name), element('p', owner.task))
      const list = index < 4 ? first : more
      list.append(item)
    }
    find('work-archive').hidden = owners.length <= 4 && !work?.note
    find('work-more-count').textContent = String(owners.length)
    find('work-note').hidden = !work?.note
    find('work-note').textContent = data.current_work?.note ?? ''
  }
  function renderMergerStress(stress) {
    find('merger-failure').hidden = !stress
    if (!stress) return
    const rows = find('merger-failure-rows')
    rows.replaceChildren()
    for (const result of stress.tier_hkd) {
      const row = element('tr')
      row.append(element('th', `${result.capital / 10000} 万`))
      row.firstChild.scope = 'row'
      for (const loss of result.scenario_losses) row.append(element('td', money(Number(loss))))
      rows.append(row)
    }
    const fullLoss = Math.abs(Number(stress.primary_full_pct)).toFixed(2)
    find('merger-failure-summary').textContent = `按两家发布方显示的开盘价估算，三万港币全仓在 PACB 终止公告后退出亏 ${fullLoss}%。如果每笔成功净赚最初本金的 1%，需要 ${stress.enough_1pct_wins} 笔填平。这里使用固定汇率，其他费用、滑点与实盘成交待核。`
    const timing = stress.double_slot_timing
    const note = find('merger-cash-timing')
    note.hidden = !timing?.length
    if (timing?.length) {
      const starts = timing.map(row => row.provisional_admissions).join('、')
      note.textContent = `以交割日收盘为起点，额外等待 0、2、5 个完整交易日后再用资金。按固定候选顺序排两个半仓，分别有 ${starts} 个候选排入。这是排程结果，实际成交和到账仍待核。`
    }
  }
  function renderMerger(data) {
    const source = data.merger
    find('merger-source').hidden = !source
    if (!source) return
    const review = data.merger_review
    const closeout = review?.closeout
    const proxyStatus = review
      ? `${review.proxy_document_classifications_total} 份均已按议案、条款或计划日期分类。补审 ${review.proxy_residual_reviewed} 份未发现新候选。原有 ${source.proxy_vote_candidates} 个候选有批准结果。`
      : `已分类 ${source.proxy_classified} 份，识别 ${source.proxy_vote_candidates} 个有批准结果的固定现金候选。还有 ${source.proxy_open} 份待分类。`
    find('merger-proxy').textContent = `以 2019 年第一季度公开投票结果为试点。代理申报目录覆盖 2018 年第四季度 ${source.q4_proxy} 份、2019 年第一季度 ${source.q1_proxy} 份，共 ${source.proxy_roster} 份，${source.proxy_available} 份原件可读。${proxyStatus}`
    const voteStatus = closeout
      ? `补查的 ${review.remaining_vote_documents_retrieved} 份均已逐件核对，新增合格事件 0。结论覆盖本轮列出的申报。`
      : review
      ? `补查的 ${review.remaining_vote_documents_retrieved} 份均已提取投票段落，其中 ${review.remaining_vote_documents_classified} 份已逐件核对，${review.remaining_vote_only_routed} 份仍待确认。`
      : `合并后还有 ${source.vote_unreviewed_accessions} 个待逐件人工核查。`
    find('merger-vote').textContent = `投票关键词筛查命中 merger ${source.vote_merger_docs} 件文档、acquisition ${source.vote_acquisition_docs} 件文档。合并去重后有 ${source.vote_union_docs} 件文档，分属 ${source.vote_union_accessions} 个 SEC 申报编号。两组共同命中 ${source.vote_overlap_accessions} 个申报编号。${voteStatus}`
    const controls = find('merger-controls')
    const civitas = data.merger_execution_control
    controls.replaceChildren()
    for (const detail of [
      '完成｜Red Hat、Imperva、athenahealth。',
      '批准后失败｜PacBio 于 2019 年 1 月 24 日获股东批准，2020 年 1 月 2 日宣布终止。',
      '同日终局｜MINDBODY 在同一份 SEC 申报中披露投票结果和收购完成，尚未证实投票结果曾更早公开。',
      closeout
        ? `候选报价｜PacBio 的两个退出日期由两个网站核对，开盘日线分别为 ${closeout.pacb_exit_quote_observations.map(row => `${row.date} 的 ${row.open_usd} 美元`).join('、')}。IDTI 次日开盘的 ${closeout.idti_open_display_usd} 美元来自一个报价来源。两者均缺逐笔成交证据。`
        : '待核行情｜RHT 的候选开盘报价仍需核对证券身份，终交易日成交量仍需核对。PacBio 的候选入场及终止行情目前各有一个报价来源。ROG 属于样本窗外。'
    ]) {
      const item = document.createElement('li')
      item.textContent = detail
      controls.append(item)
    }
    if (civitas) {
      const item = document.createElement('li')
      item.textContent = `次日无开盘｜Civitas Solutions（${civitas.symbol}）于 ${civitas.public_shareholder_approval_date} 公布批准结果。纽交所确认股票在 ${civitas.next_scheduled_open} 开盘前已停牌，该信号无法按次日开盘入场。`
      controls.append(item)
    }
    const cost = data.merger_cost_control
    const feeExample = find('merger-cost-control')
    feeExample.hidden = !cost
    if (cost) {
      const limits = cost.tiers.map(row => Number(row.upper_bound_hkd).toFixed(2)).join('、')
      feeExample.textContent = `17 个已完成案例均核到普通股退市申报。${cost.substantive_exchange_exhibits} 份交易所附件附有事件说明，另 ${cost.placeholder_exhibits} 份附件只有文件标识。Imperva 作为单笔成本示例，次日开盘 ${cost.entry_usd} 美元，对价 ${cost.cash_payoff_usd} 美元。按标准买入最低收费 ${cost.fee_floor_usd} 美元，1 万、2 万、3 万港币三档的净额上限分别为 ${limits} 港币。这里假设没有滑点、换汇差价或其他收费。`
      if (review) {
        feeExample.textContent += `四个短窗口案例的 ${review.fee_floor_capital_scenarios} 个本金情景中，${review.negative_fee_floor_scenarios} 个连标准佣金与平台费都无法覆盖，其余 ${review.near_zero_positive_fee_floor_scenarios} 个的上限不足 1 港币。这里的费用与价格均为示例假设。`
      }
    }
    renderMergerStress(data.merger_stress)
    find('merger-result').textContent = `两条路径合并确认 ${source.firm_vote_cash_candidates} 个有批准结果的固定现金候选，其中 ${source.completed_candidates} 个完成、${source.terminated_candidates} 个终止。样本覆盖和可执行行情仍待核查，组合回测 ${source.return_tests} 次。`
    const links = find('merger-links')
    links.replaceChildren()
    const references = [['SEC 申报目录',source.links.index], ['PacBio 批准申报',source.links.approved_pacb],
      ['PacBio 终止申报',source.links.terminated_pacb], ['MINDBODY 投票及完成申报',source.links.mindbody]]
    if (civitas) references.push(['CIVI 纽交所停牌申报',civitas.proof_exchange_source])
    if (cost) references.push(['Imperva 完成公告',cost.offer_link], ['Imperva 日线',cost.quote_link], ['富途标准收费',cost.fee_link])
    if (closeout) references.push(['PacBio FTC 案卷',closeout.pacb_ftc_case], ['IDTI Nasdaq 停牌公告',closeout.idti_exchange_notice])
    if (data.merger_stress) references.push(['历史 T+2 交收规则',data.merger_stress.settlement_source])
    for (const [label, url] of references) {
      if (links.childNodes.length) links.append(' · ')
      const link = document.createElement('a')
      link.href = url
      link.textContent = label
      links.append(link)
    }
    links.hidden = !links.childNodes.length
  }

  function renderSouthboundStudy(study) {
    find('southbound-study').hidden = !study
    if (!study) return
    const total = study.batches.reduce((count, batch) => count + batch.hsc_entrants, 0)
    const simultaneous = study.batches.reduce((count, batch) => count + batch.connect_additions, 0)
    find('southbound-verdict').textContent = `沪深现存公告档案支持这两笔为上市后首次调入。两期恒生综指共纳入 ${total} 只新股，其中 ${simultaneous} 只同日获港股通调入。已核准匹配对照 ${study.qualified_pairs} 对，收益检验 ${study.return_tests} 次。`
    const rows = find('southbound-rows')
    rows.replaceChildren()
    for (const sample of study.samples) {
      const row = element('tr')
      const name = element('th', `${sample.code.slice(3)} · ${sample.date}`)
      name.scope = 'row'
      row.append(name)
      for (const tier of sample.pressure) {
        const label = tier.lots ? `${tier.lots} 手 · ${Number(tier.hurdle_pct).toFixed(2)}%` : '不足 1 手'
        row.append(element('td', label))
      }
      rows.append(row)
    }
    const march = study.march_controls
    find('southbound-march-controls').hidden = !march
    if (!march) return
    find('southbound-march-summary').textContent = `${march.initial_candidates} 只的沪深资格在生效前后均相同，其中 ${march.both_routes_buy_unchanged} 只两地都可买，${march.both_routes_not_buy_unchanged} 只两地都不可买。上市龄筛后剩 ${march.age_pass} 只，成交额在目标的 0.5 至 2 倍之间的剩 ${march.turnover_pass} 只。`
    const closeout = study.control_closeout
    if (closeout) {
      find('southbound-march-next').textContent = '恒指公司历史记录显示，剩余 4 只均不符当时的行业或指数市值分组。唯一行业及分组相同的 09927，成交额为目标的 2.25 倍。'
      const september = find('southbound-september-closeout')
      const ratio = Number(closeout.september_ratio).toFixed(4)
      september.textContent = `9 月唯一同组对照 03288，按富途日线成交额中位数为目标的 ${ratio} 倍，超过 ${closeout.september_limit} 倍上限。两批均未进入收益检验。`
      september.hidden = false
    }
    const controlRows = find('southbound-march-rows')
    controlRows.replaceChildren()
    for (const control of march.turnover.controls) {
      const row = element('tr')
      const label = element('th', control.code)
      label.scope = 'row'
      const ratio = control.ratio_to_target === null ? '待核' : `${Number(control.ratio_to_target).toFixed(2)} 倍`
      const gate = {PASS: '通过', FAIL: '超出范围'}[control.turnover_gate] ?? '待核'
      row.append(label, element('td', ratio), element('td', gate))
      controlRows.append(row)
    }
  }

  function renderIefStudy(study) {
    find('ief-study').hidden = !study
    if (!study) return
    find('ief-verdict').textContent = `从 ${study.period[0]} 至 ${study.period[1]}，预定降息后次日开盘买入，持有 20 个开盘间隔。样本得到 ${study.matched_pairs} 对降息与维持利率窗口，覆盖 ${study.cycles} 个降息周期。${study.scenario_count} 个行情、费用和税率情景的平均匹配差额均为负。`
    const rows = find('ief-rows')
    rows.replaceChildren()
    for (const values of study.base_and_pressure) {
      const row = element('tr')
      const label = element('th', `${values.capital / 10000} 万`)
      label.scope = 'row'
      row.append(label, element('td', money(Number(values.base_net))), element('td', money(Number(values.pressure_net))),
        element('td', `${Number(values.pressure_drawdown_pct).toFixed(2)}%`), element('td', money(Number(values.pressure_matched_average))))
      rows.append(row)
    }
    const links = find('ief-links')
    links.replaceChildren()
    for (const [label, url] of [['联储决议与生效利率', study.fed_source], ['iShares 发行人分派', study.issuer_source]]) {
      const link = element('a', label)
      link.href = url
      if (links.childNodes.length) links.append(' · ')
      links.append(link)
    }
  }
  function renderForm4(data) {
    const source = data.form4
    find('form4-source').hidden = !source
    if (!source) return
    find('form4-metrics').replaceChildren()
    find('form4-sample').textContent = `2018 年第二季度核对 ${source.issuers} 家公司的 ${source.filings} 份披露，包括 ${source.forms_4} 份 Form 4 和 ${source.amendments} 份 Form 4/A 更正。`
    for (const [label, value] of [
      ['P 买入交易行', source.purchases_coded],
      ['S 卖出交易行', source.sales_coded],
      ['买入场所未知', source.unknown_buy_venue],
      ['明确公开市场买入', source.explicit_public_market_purchase_rows],
      ['收益检验次数', source.actual_return_tests],
    ]) {
      const item = document.createElement('div')
      const name = document.createElement('dt')
      const count = document.createElement('dd')
      name.textContent = label
      count.textContent = value
      item.append(name, count)
      find('form4-metrics').append(item)
    }
    for (const [id, value] of [
      ['form4-dataset', source.evidence_url],
      ['form4-example', source.buy_example_url],
      ['form4-timing', source.timing_url],
    ]) {
      const url = new URL(value)
      if (url.protocol === 'https:' && ['www.sec.gov', 'investors.abbvie.com'].includes(url.hostname)) find(id).href = url.href
    }
    const annual = source.annual
    find('form4-annual').hidden = !annual
    const audit = annual?.attachment_audit
    const final = annual?.final_review
    find('form4-final').hidden = !final
    find('form4-annual-audit').hidden = !audit
    if (final) {
      find('form4-final-reviewed').textContent = `全年候选共 ${final.candidate_filings} 份披露、${final.candidate_rows} 条交易行。已核原件 ${final.original_filings_reviewed} 份、${final.rows_reviewed} 条，其中 ${final.automatic_dividend_reinvestment_rows} 条为自动股息再投资、${final.prearranged_plan_purchase_rows} 条为预设计划买入、${final.direction_conflict_rows} 条存在买卖方向矛盾，另有 ${final.other_paid_acquisition_rows} 条付价买入的场所未确认。`
      find('form4-final-unresolved').textContent = `另有 ${final.missing_original_filings} 份披露、${final.missing_original_rows} 条交易行未能取得可核查原件，交易场所仍待确认。`
      find('form4-final-result').textContent = `已核原件中，能确认属于严格公开市场买入的交易行有 ${final.explicit_public_market_rows} 条。本样本证据不足，收益检验 ${final.actual_return_tests} 次，研究转向下一条机制。`
    }
    if (annual) {
      const filings = annual.filings.toLocaleString('en-US')
      find('form4-annual-coverage').textContent = `固定样本的 ${annual.issuers} 家公司共 ${filings} 份披露。筛得 ${annual.structure_rows} 条符合预设买入结构的交易行，涉及 ${annual.structure_filings} 份披露和 ${annual.structure_issuer_days} 个发行人披露日。`
      find('form4-annual-review').textContent = `其中 ${annual.dividend_reinvestment_hints} 条有股息再投资线索。批量数据脚注明示公开市场的交易行有 ${annual.explicit_public_market_footnotes} 条。` + (final ? '' : `交易场所仍在逐份核对原件，已做收益检验 ${annual.actual_return_tests} 次。`)
    }
    if (audit) {
      find('form4-annual-audit').textContent = `首批按特征选取 ${audit.original_filings_reviewed} 份原件核查 ${audit.rows_reviewed} 条交易行，证实公开市场买入 ${audit.explicit_public_market_rows} 条。抽查涉及 ${audit.automatic_dividend_reinvestment_rows} 条自动股息再投资、${audit.prearranged_plan_purchase_rows} 条预设计划买入、${audit.direction_conflict_rows} 条买卖方向矛盾，以及 ${audit.other_paid_acquisition_rows} 条可证付价买入但原件未披露场所。抽查结果仅适用于这批原件。`
    }
  }

  function renderFiling(data) {
    const events = data.filing_event
    find('filing-event').hidden = !events
    if (!events) return
    const r = events.result
    const amount = x => Number.isFinite(x) ? (x > 0 ? '+' : '') + x.toFixed(2) : '—'
    find('filing-stage').textContent = r ? '20日历史小样本' : '八份公告已核实'
    find('filing-summary').textContent = r
      ? `4家公司、2个报季，共${r.cells}次公告。每股盈利同比增加时买入，${r.completed_entries}次有可比结果，其中${r.wins_gross_excess}次跑赢同日股票池。`
      : '已核对4家公司在2015和2019年的8次盈利披露，20日收益诊断待验收。'
    find('filing-timing').textContent = r?.source_note_zh ?? '8-K收件日后的下一交易日开盘为入场参照。'
    find('filing-metrics').replaceChildren()
    find('filing-metrics').hidden = !r
    if (r) {
      for (const [title, value] of [['股票减同池 · 毛差', r.mean_excess_pct], ['扣往返0.20%后', r.mean_excess_after_20bp_pct], ['扣往返0.50%后', r.mean_excess_after_50bp_pct], ['全部公告的毛差',r.unfiltered_event_mean_excess_pct]]) {
        const pair = element('div')
        pair.append(element('dt', title), element('dd', amount(value) + ' 个百分点'))
        find('filing-metrics').append(pair)
      }
    }
    find('filing-verdict').textContent = r?.verdict_zh ?? ''
    const eq = events.equal_opportunity
    find('filing-equal').textContent = r && eq
      ? `对八次机会各分配相同金额，跳过时现金收益按零计，每笔扣往返0.50%费用。只买盈利增长的公告，平均收益为${amount(eq.buy_positive_equal_opportunity_pct)}%；每次公告都买为${amount(eq.buy_all_equal_opportunity_pct)}%。筛选少赚了${Math.abs(eq.filter_minus_unfiltered_pp).toFixed(2)}个百分点。此处按事件分别核算，资金重叠及换汇尚未建模。` : ''
    find('filing-rows').replaceChildren()
    for (const s of events.sources) {
      const result = r?.rows.find(v => v.issuer === s.issuer && Number(v.year) === Number(s.year))
      const tr = element('tr'), td = element('td'), a = element('a', s.issuer + ' · ' + s.year)
      a.href = s.official_index; a.target = '_blank'; a.rel = 'noopener'; td.append(a); tr.append(td)
      const pct = v => Number.isFinite(v) ? amount(v) + '%' : '—'
      for (const value of [amount(Number(s.eps_change)), result ? result.buy ? '买入' : '不买 · 对照' : '待验收',
        result?.entry ?? '—',result?.exit ?? '—',pct(result?.stock_gross_pct),pct(result?.pool_gross_pct),amount(result?.excess_pct)]) {
        tr.append(element('td', value))
      }
      find('filing-rows').append(tr)
    }
    find('filing-next').textContent = r ? '预定扩样覆盖同四家公司2016—2018年的48个财季，先核对当时可得的公告，再与全部公告比较。当前结果只计一次事件检验；现金账户净利和回撤尚未计算。' : ''
    const x = events.expansion
    find('filing-expansion').hidden = !x
    if (x) {
      const pct = b => amount(b / 100) + '%'
      const pp = b => amount(b / 100) + ' 个百分点'
      find('filing-stage').textContent = '首批 8 次 · 扩样 48 次'
      find('filing-expanded-summary').textContent = `同四家公司又核实了 ${x.priced} 份季度公告，其中 ${x.positive} 份盈利同比增长。每个机会分配相同金额、每次买入扣往返 0.50%，持有 20 个交易日。`
      const metrics = find('filing-expanded-metrics')
      metrics.replaceChildren()
      for (const [title,val] of [['只买盈利增长',pct(x.cost50.filtered_bp)],['每次公告都买',pct(x.cost50.unconditional_bp)],['筛选增加的收益',pp(x.cost50.increment_bp)]]) {
        const pair=element('div'); pair.append(element('dt',title),element('dd',val));metrics.append(pair)
      }
      find('filing-expanded-compare').textContent = `增长组相对同日股票池的毛差为 ${pp(x.positive_peer_bp)}，其余公告为 ${pp(x.other_peer_bp)}。扣往返 0.50% 后，增长组相对股票池为 ${pp(x.positive_peer_bp - 50)}；去掉表现最好的一次则为 ${pp(x.leave_best_peer_bp - 50)}。但跳过其他公告会持有现金；在全部机会中，过滤后${x.cost50.increment_bp<0?'少赚':'多赚'} ${Math.abs(x.cost50.increment_bp / 100).toFixed(2)} 个百分点。`
      const rows=find('filing-expanded-rows');rows.replaceChildren()
      for (const y of x.years) {
        const row=element('tr')
        for(const t of [String(y.year),y.positive+' / '+y.priced,pct(y.filtered_bp),pct(y.unconditional_bp),pp(y.increment_bp)]) row.append(element('td',t))
        rows.append(row)
      }
      find('filing-expanded-limits').textContent=`四家公司都在后来的股票样本中，不能代表全部美股。不同公告的持有期最多同时有 ${x.overlap} 笔；这里没有按有限现金、整数股与换汇重建资金流水，不是账户收益。首批 8 次与这 48 次分开列示。`
      find('filing-next').textContent='新增48个财季与首批八次公告均来自训练期历史，不能据此认定稳定盈利。'
    }
  }

  const stageOf = row => ['训练', '验证', '已见后段'].find(stage => row.split.includes(stage)) ?? row.split
  function syncFactorDisclosure() {
    const list = find('factor-list')
    const allOpen = !list.querySelector('details:not([open])')
    const button = find('factor-expand')
    button.hidden = !list.querySelector('details')
    button.textContent = allOpen ? '收起全部明细' : '展开全部明细'
  }
  function renderFactors(data) {
    const research = data.factor_research
    find('factor-section').hidden = !research
    if (!research) return
    find('factor-summary').textContent = research.note + ' 1万至3万港币账户净利与回撤均待验证。'
    const counts = new Map()
    for (const factor of research.items) counts.set(factor.status, (counts.get(factor.status) ?? 0) + 1)
    const overview = find('factor-overview')
    if (!overview.children.length) {
      for (const [id, label] of Object.entries({net: '净账户候选', ...factorGroups})) {
        const item = element(id === 'net' ? 'div' : 'button')
        item.dataset.group = id
        if (id !== 'net') {
          item.type = 'button'
          item.setAttribute('aria-controls', 'factor-list')
        }
        item.append(element('span', label), element('strong'))
        overview.append(item)
      }
    }
    for (const item of overview.children) {
      const id = item.dataset.group
      item.lastElementChild.textContent = id === 'net' ? research.new_net_account_candidates : counts.get(id) ?? 0
      if (id !== 'net') item.setAttribute('aria-pressed', String(factorStatus === id))
    }
    find('factor-limits').textContent = research.limitations
    find('archive-link').textContent = `查看旧目录 ${data.factor_archive.count} 条 · ${data.factor_archive.source_date}`
    const list = find('factor-list')
    const open = new Set([...list.querySelectorAll('details[open]')].map(node => node.dataset.factor))
    const term = find('factor-search').value.toLowerCase().trim()
    const stage = find('factor-stage').value
    const matchesStage = row => stage === 'all' || stageOf(row) === stage
    // One zero-centred scale across the whole batch, stable under filtering.
    const allValues = research.items.flatMap(factor => factor.diagnostics.map(row => Math.abs(row.rank_ic)))
    const extent = Math.max(.01, Math.ceil(Math.max(0, ...allValues) * 100) / 100)
    const items = research.items.filter(factor => (factorStatus === 'all' || factor.status === factorStatus) &&
      (stage === 'all' || factor.diagnostics.some(matchesStage)) &&
      [factor.name, factor.conclusion, factor.formula, factor.status_label, factorGroups[factor.status] ?? ''].some(text => text.toLowerCase().includes(term)))
    find('factor-count').textContent = `${factorGroups[factorStatus] ?? '全部因子'} · ${items.length} / ${research.items.length} 项 · RankIC 刻度 ±${extent.toFixed(2)}`
    find('factor-reset').hidden = factorStatus === 'all' && !term && stage === 'all'
    list.replaceChildren()
    if (!items.length) list.append(element('p', '没有匹配的因子。试试其他标的、指标或结论。', 'empty-state'))
    for (const factor of items) {
      const article = element('details', undefined, 'factor-study')
      article.dataset.factor = factor.id
      article.open = open.has(factor.id)
      const summary = element('summary')
      const head = element('div', undefined, 'factor-name')
      head.append(element('h3', factor.name), element('span', factor.status_label, factor.status))
      const marks = element('div', undefined, 'factor-marks')
      for (const diagnostic of factor.diagnostics.filter(matchesStage)) {
        const line = element('div', undefined, 'factor-mark')
        const track = element('span', undefined, 'ic-axis')
        track.setAttribute('aria-hidden', 'true')
        const bar = element('i', undefined, diagnostic.rank_ic < 0 ? 'ic-left' : 'ic-right')
        bar.style.width = Math.min(50, Math.abs(diagnostic.rank_ic) * 50 / extent) + '%'
        track.append(bar)
        const key = element('span', diagnostic.horizon + '日 ' + stageOf(diagnostic))
        key.append(element('span', ' RankIC ', 'sr-only'))
        line.append(key, track, element('span', (diagnostic.rank_ic > 0 ? '+' : '') + diagnostic.rank_ic.toFixed(5)))
        line.title = diagnostic.split + ' · ' + diagnostic.period
        marks.append(line)
      }
      summary.append(head, marks, element('p', factor.conclusion, 'factor-conclusion'), element('span', '明细', 'factor-detail-label'))
      article.append(summary, element('code', factor.formula, 'factor-formula'))
      const diagnostics = element('div', undefined, 'diagnostics')
      for (const row of factor.diagnostics) {
        const group = element('div', undefined, 'diagnostic'), period = element('div', undefined, 'diagnostic-period')
        period.append(element('strong', `${row.horizon}日 · ${row.split}`), element('span', row.period))
        if (row.measure === 'gross_rights') period.append(element('span', `前组−同池 ${row.top_excess_bp > 0 ? '+' : ''}${row.top_excess_bp.toFixed(2)} bp/期（毛权益）`))
        const stats = element('dl')
        for (const [name, value] of [['RankIC', row.rank_ic.toFixed(5)], ['HAC t', row.hac_t.toFixed(3)], [row.p_label, row.p_value.toFixed(5)]]) {
          const item = element('div'); item.append(element('dt', name), element('dd', value)); stats.append(item)
        }
        group.append(period, stats); diagnostics.append(group)
      }
      article.append(diagnostics, element('p', factor.limitation, 'caption'), element('p', factor.next, 'next'))
      list.append(article)
    }
    syncFactorDisclosure()
  }
  function renderEvidenceUpdates(data) {
    const updates = data.evidence_updates
    find('evidence-updates').hidden = !updates
    if (!updates) return
    const q = updates.sgov_qii, f = updates.forward_evaluation
    find('qii-summary').textContent = `${q.ticker} · ${q.source_events}笔发行人QII分类已核。`
    find('qii-years').replaceChildren()
    for (const [i, r] of q.annual.entries()) {
      if (i) find('qii-years').append(document.createTextNode('；'))
      const link = element('a', `${r.year}：${Number(r.weighted_qii_percent) === 100 ? '100' : Number(r.weighted_qii_percent).toFixed(4)}%`)
      link.href = r.source_url; link.target = '_blank'; link.rel = 'noopener'; link.title = `${r.year}年发行人QII原表PDF`
      find('qii-years').append(link)
    }
    find('qii-years').append(document.createTextNode('。'))
    find('qii-note').textContent = q.note
    find('qii-limits').textContent = q.limitation
    find('forward-accepted').textContent = `描述性协议接受：${f.accepted_at_hkt} HKT；保留两套原T0和${f.existing_arms_reported}臂。`
    find('forward-note').textContent = f.note
    find('forward-limits').textContent = f.limitation
    find('forward-method-badge').textContent = f.layered_measurement ? '正式统计推断未启用' : '稳定性统计方法未冻结'
    const cash = updates.hk_cash_2024
    find('hk-cash-update').hidden = !cash
    if (cash) {
      find('hk-cash-summary').textContent = cash.summary
      find('hk-cash-limits').textContent = cash.limitation
      find('hk-cash-accepted').textContent = `局部来源接受：${dateText(cash.accepted_at_utc)} HKT；原收益、空值和试验计数不变。`
    }
    const wrapper = updates.hk_usd_cash_wrapper
    find('hk-usd-cash-update').hidden = !wrapper
    if (wrapper) {
      find('hk-usd-cash-summary').textContent = wrapper.summary
      find('hk-usd-cash-note').textContent = wrapper.note
      find('hk-usd-cash-limits').textContent = wrapper.limitation
      find('hk-usd-cash-source').href = wrapper.source_url
    }
    const activity = updates.hk_usd_activity
    find('hk-usd-activity-update').hidden = !activity
    if (activity) {
      find('hk-usd-activity-summary').textContent = activity.summary
      const label = `全年246个会话：有成交记录21天（深色），零成交记录225天（浅色）。这是日线成交记录，不是开盘可成交深度。`
      find('hk-usd-activity-meter').setAttribute('aria-label',label)
      find('hk-usd-activity-positive').style.width = `${activity.positive_volume_sessions/activity.year_sessions*100}%`
      find('hk-usd-activity-count').textContent = label
      find('hk-usd-activity-limits').textContent = activity.limitation
    }
  }
  function renderPortfolio(data) {
    const research = data.portfolio_research
    find('portfolio-progress').hidden = !research
    if (!research) return
    find('portfolio-title').textContent = research.name
    find('portfolio-badge').textContent = research.status_label ?? 'A段待独立验收'
    find('portfolio-summary').textContent = `${research.period}。${research.summary}`
    find('portfolio-status').textContent = research.progress
    find('portfolio-limits').textContent = research.limitations
    find('portfolio-fee-boundary').textContent = research.fee_boundary ?? ''
    find('portfolio-comparison').textContent = research.comparison ?? ''
    find('portfolio-payment').textContent = research.payment_sensitivity ?? ''
    find('portfolio-separation-note').textContent = research.separation_note ?? ''
    find('portfolio-segment-table').hidden = !research.segment_rows
    find('portfolio-segment-rows').replaceChildren()
    for (const segment of research.segment_rows ?? []) {
      const row = element('tr'), pending = segment.status === 'awaiting_root_review'
      for (const value of [`${segment.stage} · ${segment.period}`, money(segment.base_net_hkd), money(segment.net_hkd),
        pending ? '待核' : `${segment.risk_pct.toFixed(4)}%`, pending ? '待核' : `${segment.negative_months}/${segment.months}`]) row.append(element('td', value))
      find('portfolio-segment-rows').append(row)
    }
    find('portfolio-curve-note').textContent = research.curve_note
    find('portfolio-chart-link').hidden = !research.chart
    if (research.chart) { find('portfolio-chart-link').href = research.chart; find('portfolio-chart').src = research.chart }
    find('portfolio-table').hidden = !research.cases
    find('portfolio-capital-details').hidden = !research.cases
    find('portfolio-capital-label').textContent = `查看${research.C_cases ? 'A/B/C' : research.B_cases ? 'A/B' : 'A'}各本金的基础/压力情景`
    find('portfolio-rows').replaceChildren()
    const groups = research.cases ? [['A', research.cases], ...(research.B_cases ? [['B', research.B_cases]] : []), ...(research.C_cases ? [['C', research.C_cases]] : [])] : []
    for (const [stage, cases] of groups) for (const capital of [10000, 20000, 30000]) {
      const base = cases.find(c => c.capital_hkd === capital && c.cost === 'base')
      const pressure = cases.find(c => c.capital_hkd === capital && c.cost === 'pressure'), row = element('tr')
      for (const value of [stage, capital.toLocaleString('zh-HK'), money(base.net_hkd), money(pressure.net_hkd), `${pressure.risk_pct.toFixed(4)}%`, `${pressure.negative_months}/${pressure.months}`]) row.append(element('td', value))
      find('portfolio-rows').append(row)
    }
  }
  function renderSgovHistory(data) {
    const history = data.sgov_history
    find('sgov-history').hidden = !history
    if (!history) return
    find('sgov-history-note').textContent = `${history.rule ?? ''} ${history.note} ${history.comparison}`
    find('sgov-history-limits').textContent = history.limitations
    find('sgov-history-rows').replaceChildren()
    for (const stage of ['A', 'B', 'C']) for (const capital of [10000, 20000, 30000]) {
      const select = cost => history.cases.find(c => c.stage === stage && c.capital_hkd === capital && c.cost === cost)
      const base = select('base'), pressure = select('pressure'), row = element('tr')
      for (const value of [`${stage} · ${base.start.slice(0, 4)}—${base.end.slice(0, 4)}`, capital.toLocaleString('zh-HK'),
        money(base.net_hkd), money(pressure.net_hkd), `${pressure.risk_pct.toFixed(2)}%`, history.approved_capital_hkd.includes(capital) ? '可续条件纸面' : '不采用此本金']) row.append(element('td', value))
      find('sgov-history-rows').append(row)
    }
  }
  function renderTipHistory(data) {
    const h = data.tip_history, accepted = h?.status === 'accepted_conditional_A'
    const hasB = data.tip_continuation?.status === 'accepted_rejected_B'
    find('tip-history').hidden = !accepted
    if (!accepted) { find('tip-history-chart').removeAttribute('src'); return }
    find('tip-history-note').textContent = h.note
    find('tip-history-limits').textContent = h.limitations
    find('tip-history-badge').textContent = hasB ? 'A段原条件历史记录' : 'A段条件历史 · 后段未检验'
    find('tip-history-source').textContent = (hasB ? 'A原验收时的说明（B最新独立结论见上方）：' : '') + h.source_note
    find('tip-history-concentration').textContent = `${h.concentration_formula} = ${exactMoney(h.concentration_without_best_year_W_hkd)} 港币。仅为固定算术诊断，不是删掉2019后的完整回测。${hasB ? 'A原值保留；B后段已有独立检验，见上方' : h.B_status}。`
    find('tip-history-chart').src = h.chart
    find('tip-history-link').href = h.chart
    find('tip-history-rows').replaceChildren()
    for (const capital of [10000, 20000, 30000]) {
      const base = h.cases.find(c => c.capital_hkd === capital && c.cost === 'base')
      const pressure = h.cases.find(c => c.capital_hkd === capital && c.cost === 'pressure')
      const tr = element('tr')
      for (const text of [new Intl.NumberFormat('zh-HK').format(capital), exactMoney(base.net_W_hkd), exactMoney(pressure.net_W_hkd),
        `${pressure.risk_pct.toFixed(2)}%`, `${pressure.negative_years}／5`, `${pressure.negative_months}／60`, exactMoney(pressure.net_distributions_usd)]) {
        tr.append(element('td', text))
      }
      find('tip-history-rows').append(tr)
    }
  }
  function renderTipContinuation(data) {
    const h = data.tip_continuation, accepted = h?.status === 'accepted_rejected_B'
    find('tip-continuation').hidden = !accepted
    if (!accepted) { find('tip-continuation-chart').removeAttribute('src'); return }
    for (const [id, text] of [['conclusion', h.conclusion], ['note', h.note], ['limits', h.limitations], ['source', h.source_note]]) {
      find(`tip-continuation-${id}`).textContent = text
    }
    find('tip-continuation-chart').src = h.chart
    find('tip-continuation-link').href = h.chart
    find('tip-continuation-rows').replaceChildren()
    for (const capital of [10000, 20000, 30000]) {
      const base = h.cases.find(c => c.capital_hkd === capital && c.cost === 'base')
      const pressure = h.cases.find(c => c.capital_hkd === capital && c.cost === 'pressure'), tr = element('tr')
      for (const text of [new Intl.NumberFormat('zh-HK').format(capital), exactMoney(base.net_W_hkd), exactMoney(pressure.net_W_hkd),
        `${pressure.risk_pct.toFixed(2)}%`, `${pressure.negative_years}／5`, `${pressure.negative_months}／60`, exactMoney(pressure.net_distributions_usd)]) {
        tr.append(element('td', text))
      }
      find('tip-continuation-rows').append(tr)
    }
  }
  const principal = card => 'HK$' + card.capital_hkd.toLocaleString('zh-HK')
  const periodKey = card => card.period.match(/\d{4}-\d{2}-\d{2}/g)?.join('/') ?? card.period
  const originalTip = card => card.id === 'us-tip-history-A' && snapshot.tip_continuation?.status === 'accepted_rejected_B'
  const caseLabel = card => {
    if (originalTip(card)) return 'A 段已验收，B 段未通过'
    if (card.id === 'us-sgov-carry' && snapshot.sgov_paper?.activated) {
      return snapshot.sgov_paper.valuation_current === false ? '纸面估值待补' : '已有纸面记录'
    }
    return card.status_label
  }
  let comparePeerId = null
  const comparison = find('compare-dialog')
  const peerSelect = find('compare-peer')
  function renderComparison() {
    const left = snapshot.cards.find(card => card.id === selectedStrategy)
    const right = snapshot.cards.find(card => card.id === peerSelect.value)
    if (!left || !right || left === right) { comparison.close(); return }
    comparePeerId = right.id
    const mismatch = []
    if (left.capital_hkd !== right.capital_hkd) mismatch.push('本金')
    if (periodKey(left) !== periodKey(right)) mismatch.push('期间')
    find('compare-limit').textContent = mismatch.length
      ? '两个案例的' + mismatch.join('和') + '不同。净额仅供核对，不能据此排名或相加。'
      : '本金与期间一致。交易规则、成交假设和费用仍须分别核对。'
    find('compare-limit').classList.toggle('mismatch', mismatch.length > 0)
    const table = element('table', undefined, 'compare-table')
    const headers = table.createTHead().insertRow()
    for (const name of ['历史口径', left.name, right.name]) {
      const header = element('th', name)
      header.scope = 'col'
      headers.append(header)
    }
    const body = table.createTBody()
    const cases = [left, right].map(card => ({ card, ...caseMeasures(card) }))
    const amount = value => value === null ? '无法评估' : money(value)
    const percent = value => value === null ? '未提供' : value.toFixed(2) + '%'
    const rows = [
      ['归档结论', ({card}) => caseLabel(card)],
      ['历史期间', ({card}) => card.period],
      ['初始本金', ({card}) => principal(card), 'number'],
      ['基础净额 · HK$', item => amount(item.base), 'amount'],
      ['历史压力净额 · HK$', item => amount(item.pressure), 'amount primary'],
      ['压力减基础 · HK$', item => amount(item.difference), 'amount'],
      ['压力报价回撤代理', item => percent(item.drawdown), 'number'],
      ['压力历史复合年化', item => percent(item.annualized), 'number', cases.some(item => item.annualized !== null)],
      ['核算依据', ({card}) => card.basis]
    ]
    for (const [label, display, className, visible] of rows) {
      if (visible === false) continue
      const row = body.insertRow()
      const key = element('th', label)
      key.scope = 'row'
      row.append(key)
      for (const item of cases) {
        const cell = element('td', display(item), className)
        if (className?.startsWith('amount')) {
          if (cell.textContent.startsWith('+')) cell.classList.add('positive')
          if (cell.textContent.startsWith('-')) cell.classList.add('negative')
        }
        row.append(cell)
      }
    }
    find('compare-result').replaceChildren(table)
  }
  function openComparison(card) {
    const options = snapshot.cards.filter(peer => peer.id !== card.id)
    if (!options.length) return
    // Prefer like-for-like dates and funding. Never choose a peer by its return.
    const rank = peer => 4 * (periodKey(peer) === periodKey(card)) +
      2 * (peer.capital_hkd === card.capital_hkd) + (strategyMetadata[peer.id]?.[1] === strategyMetadata[card.id]?.[1])
    options.sort((a, b) => rank(b) - rank(a))
    peerSelect.replaceChildren()
    for (const peer of options) peerSelect.add(new Option(peer.name, peer.id))
    if (options.some(peer => peer.id === comparePeerId)) peerSelect.value = comparePeerId
    renderComparison()
    comparison.showModal()
    comparison.querySelector('.compare-body').scrollTop = 0
  }
  peerSelect.addEventListener('change', renderComparison)
  find('compare-close').addEventListener('click', () => comparison.close())
  comparison.addEventListener('click', event => {
    if (event.target !== comparison) return
    const rect = comparison.getBoundingClientRect()
    if (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom) comparison.close()
  })
  function caseActions(card) {
    const actions = element('div', undefined, 'case-actions')
    const compare = element('button', '对比案例')
    compare.id = 'compare-open'
    compare.type = 'button'
    compare.setAttribute('aria-haspopup', 'dialog')
    compare.setAttribute('aria-controls', 'compare-dialog')
    compare.hidden = snapshot.cards.length < 2
    compare.addEventListener('click', () => openComparison(card))
    const share = element('button', '复制链接')
    share.type = 'button'
    const status = element('span', undefined, 'copy-status')
    status.setAttribute('role', 'status')
    const fallback = element('input')
    fallback.readOnly = true
    fallback.hidden = true
    fallback.setAttribute('aria-label', '手动复制案例链接')
    let resetShare
    share.addEventListener('click', async () => {
      const url = new URL(location.href)
      url.search = new URLSearchParams({case: card.id}).toString()
      url.hash = 'case-detail'
      clearTimeout(resetShare)
      try {
        await navigator.clipboard.writeText(url.href)
        fallback.hidden = true
        status.textContent = '链接已复制'
        resetShare = setTimeout(() => { status.textContent = '' }, 2400)
      } catch {
        status.textContent = '请手动复制'
        fallback.value = url.href
        fallback.hidden = false
        fallback.focus()
        fallback.select()
      }
    })
    actions.append(compare, share, status, fallback)
    return actions
  }
  function renderCards(data) {
    const root = find('cards')
    if (requestedCase !== null) {
      if (data.cards.some(card => card.id === requestedCase)) {
        if (selectedStrategy !== requestedCase) resetLibraryFilters()
        selectedStrategy = requestedCase
      } else {
        invalidCaseLink = true
        const url = caseUrl(null)
        url.hash = 'results-section'
        history.replaceState(null, '', url)
        lastDeskUrl = location.href
      }
      requestedCase = null
    }
    const previousSelection = selectedStrategy
    const focusedId = root.contains(document.activeElement) ? document.activeElement.dataset.strategy : null
    const scrollTop = root.scrollTop
    root.replaceChildren()
    const currentMarket = find('strategy-market').value, currentType = find('strategy-type').value
    const capitalSelect = find('strategy-capital')
    for (const option of capitalSelect.options) {
      option.hidden = option.value !== 'all' && !data.cards.some(card => String(card.capital_hkd) === option.value)
      if (option.hidden && option.selected) capitalSelect.value = 'all'
    }
    const term = find('strategy-search').value.trim().toLowerCase()
    const filterCount = [currentMarket, currentType, capitalSelect.value].filter(value => value !== 'all').length
    find('strategy-filter-toggle').textContent = filterCount ? `筛选条件 (${filterCount})` : '筛选条件'
    const filtered = data.cards.map(card => {
      const [market, type] = strategyMetadata[card.id] ?? [null, 'other']
      const status = card.id === 'us-sgov-carry' && data.sgov_paper?.activated ? 'paper'
        : strategyGroups.some(([id]) => id === card.status) ? card.status : 'review'
      return {card, market, type, status}
    }).filter(({card, market, type}) =>
      (currentMarket === 'all' || market === currentMarket) &&
      (currentType === 'all' || type === currentType) &&
      (capitalSelect.value === 'all' || String(card.capital_hkd) === capitalSelect.value) &&
      [card.name, card.conclusion, caseLabel(card), strategyTypes[type]].some(text => text.toLowerCase().includes(term)))
    const buttonBar = find('strategy-status')
    if (!buttonBar.children.length) {
      for (const [id, label] of [['all', '全部'], ...strategyGroups]) {
        const button = element('button', undefined, 'strategy-chip')
        button.type = 'button'
        button.dataset.status = id
        button.append(element('span', label), element('small', 0))
        buttonBar.append(button)
      }
    }
    for (const button of buttonBar.children) {
      const id = button.dataset.status
      button.setAttribute('aria-pressed', String(id === strategyStatus))
      button.lastElementChild.textContent = id === 'all' ? filtered.length : filtered.filter(entry => entry.status === id).length
    }
    const displayed = filtered.filter(entry => strategyStatus === 'all' || entry.status === strategyStatus)
    find('strategy-count').textContent = `${invalidCaseLink ? '链接中的策略未收录。' : ''}显示 ${displayed.length} / ${data.cards.length} 个案例`
    const detail = find('case-detail')
    detail.replaceChildren()
    detail.hidden = !displayed.length
    if (!displayed.length) {
      selectedStrategy = null
      if (new URL(location.href).searchParams.has('case')) {
        history.replaceState(history.state, '', caseUrl(null))
        lastDeskUrl = location.href
      }
      rememberLibrary()
      find('results-section').classList.remove('mobile-reading')
      root.append(element('p', '没有匹配的案例。试试其他条件，或重置筛选。', 'empty-state'))
      const reset = element('button', '清除所有筛选', 'empty-reset')
      reset.type = 'button'
      reset.addEventListener('click', () => { find('strategy-reset').click(); find('strategy-search').focus() })
      root.append(reset)
      return
    }

    function showEvidence({card, market, type, status}) {
      selectedStrategy = card.id
      rememberLibrary()
      for (const button of root.querySelectorAll('button[data-strategy]')) {
        button.setAttribute('aria-pressed', String(button.dataset.strategy === selectedStrategy))
      }
      const article = element('article', undefined, 'study')
      const head = element('div', undefined, 'study-head')
      const originalA = originalTip(card)
      const awaitingValuation = card.id === 'us-sgov-carry' && status === 'paper' && data.sgov_paper.valuation_current === false
      head.append(element('h3', card.name), caseActions(card))
      const tags = element('p', undefined, 'strategy-tags')
      tags.append(element('span', caseLabel(card), `case-state ${awaitingValuation ? 'unknown' : status}`),
        element('span', market === 'hk' ? '港股上市' : market === 'us' ? '美股上市' : '市场待分类'),
        element('span', strategyTypes[type]), element('span', '本金 ' + principal(card)))
      const back = element('button', '返回策略列表', 'back-to-cases')
      back.type = 'button'
      back.addEventListener('click', () => {
        if (location.hash === '#case-detail' && history.state?.deskFromList) history.back()
        else if (location.hash === '#case-detail') location.hash = 'results-section'
        else returnToSelection()
      })
      const sectionTitle = element('h4', '历史净额对照', 'detail-heading')
      sectionTitle.append(element('small', '港币'))
      const comparison = element('div', undefined, 'cost-comparison')
      comparison.append(sectionTitle)
      const amounts = card.results.map(result => result.net_hkd).filter(Number.isFinite)
      const low = Math.min(0, ...amounts), high = Math.max(0, ...amounts)
      const extent = high - low
      article.append(back, head, tags)
      let ledgerId, paperStatus
      if (card.id === 'nasdaq-monthly') {
        ledgerId = 'paper-03086'
        paperStatus = `最近观察 ${data.paper.last_observation ?? '待补'} · 已闭合 ${data.paper.closed_rounds ?? '待补'} 轮`
      } else if (card.id === 'us-sgov-carry' && data.sgov_paper?.activated) {
        ledgerId = 'paper-sgov'
        const observed = data.sgov_paper.accounts.map(account => account.last_observation).filter(Boolean).sort().at(-1)
        paperStatus = `${data.sgov_paper.valuation_current === false ? '本次估值未知' : '已启用纸面跟踪'} · 最近记录 ${observed ?? '待补'}`
      }
      const symbol = card.name.split(' · ')[0]
      if (ledgerId) {
        const strip = element('div', undefined, awaitingValuation ? 'case-forward awaiting' : 'case-forward')
        const info = element('div')
        info.append(element('strong', '纸面记录'), element('span', paperStatus))
        const link = element('a', `查看 ${symbol} 账本`)
        link.href = '#' + ledgerId
        strip.append(info, link)
        article.append(strip)
      }
      article.append(element('p', `历史期间 · ${card.period}`, 'basis'), comparison)
      for (const result of card.results) {
        const row = element('div', undefined, 'result-row'), detail = element('div')
        row.append(element('span', result.cost === 'base' ? '基础' : '压力', 'cost-label'))
        const tone = card.status === 'unknown' || !result.net_hkd ? '' : result.net_hkd > 0 ? 'positive' : 'negative'
        detail.append(element('span', card.status === 'unknown' ? '无法评估' : money(result.net_hkd), `money ${tone}`))
        if (result.risk_pct !== null) detail.append(element('span', `报价回撤代理 ${result.risk_pct.toFixed(2)}%`, 'risk'))
        if (result.cagr_pct !== null) detail.append(element('span', `历史日历复合年化 ${result.cagr_pct.toFixed(2)}%`, 'risk'))
        if (typeof result.closed_net_hkd === 'number') detail.append(element('span', `已闭合 ${money(result.closed_net_hkd)}`, 'risk'))
        if (typeof result.open_contribution_hkd === 'number') detail.append(element('span', `开放贡献 ${money(result.open_contribution_hkd)} · ${result.open_quantity}份`, 'risk'))
        if (card.status !== 'unknown' && Number.isFinite(result.net_hkd) && extent) {
          const track = element('div', undefined, 'net-track')
          track.setAttribute('aria-hidden', 'true')
          const bar = element('i', undefined, tone)
          track.style.setProperty('--zero', `${-low / extent * 100}%`)
          bar.style.width = `${Math.abs(result.net_hkd) / extent * 100}%`
          track.append(bar)
          row.append(detail, track)
        } else {
          row.append(detail)
        }
        comparison.append(row)
      }
      const { difference } = caseMeasures(card)
      if (difference !== null) {
        const amount = new Intl.NumberFormat('zh-HK', {minimumFractionDigits: 2, maximumFractionDigits: 2}).format(Math.abs(difference))
        const note = difference === 0 ? '两种成本下净额相同' : `压力情景净额比基础情景${difference < 0 ? '少' : '多'} ${amount} 港币`
        comparison.append(element('p', note, 'cost-difference'))
      }
      article.append(element('p', card.basis, 'basis assumptions'),
        element('h4', '研究结论', 'detail-heading'), element('p', card.conclusion))
      const next = element('details', undefined, 'case-next')
      next.append(element('summary', '查看归档时的后续计划'), element('p', originalA ? `原验收时记录：${card.next} B 段检验见历史账户曲线。` : card.next))
      article.append(next)
      detail.replaceChildren(article)
    }
    const ordered = []
    const marketLabel = {hk: '港股', us: '美股'}
    for (const [id, groupLabel] of strategyGroups) {
      const items = displayed.filter(entry => entry.status === id)
      if (!items.length) continue
      root.append(element('h4', id === 'paper' ? groupLabel + ' · 金额为历史测算，纸面结果见账本' : groupLabel, 'case-group-label'))
      for (const item of items) {
        ordered.push(item)
        const {card, market, type} = item
        const button = element('button', undefined, 'case-row')
        button.type = 'button'
        button.dataset.strategy = card.id
        button.setAttribute('aria-controls', 'case-detail')
        const [symbol, ...words] = card.name.split(' · ')
        const identity = element('span', undefined, 'case-identity')
        identity.append(element('b', symbol), element('span', words.join(' · ')))
        const pressure = card.results.find(result => result.cost === 'pressure')?.net_hkd
        const known = card.status !== 'unknown' && Number.isFinite(pressure)
        const tone = !known || pressure === 0 ? '' : pressure > 0 ? 'positive' : 'negative'
        button.append(identity, element('span', known ? money(pressure) : '待补', 'case-amount ' + tone),
          element('small', `${marketLabel[market] ?? '市场待分类'} · ${strategyTypes[type]}`))
        button.addEventListener('click', () => {
          invalidCaseLink = false
          showEvidence(item)
          const url = caseUrl(card.id)
          if (matchMedia('(max-width: 760px)').matches) {
            url.hash = 'case-detail'
            if (location.href !== url.href) history.pushState({deskFromList: true}, '', url)
            followLocation()
          } else {
            url.hash = 'case-detail'
            history.replaceState(history.state, '', url)
            lastDeskUrl = location.href
            find('results-section').classList.add('mobile-reading')
            detail.focus({preventScroll: true})
          }
        })
        root.append(button)
      }
    }
    showEvidence(ordered.find(entry => entry.card.id === selectedStrategy) ?? ordered[0])
    const address = new URL(location.href)
    if (address.searchParams.has('case') && address.searchParams.get('case') !== selectedStrategy) {
      history.replaceState(history.state, '', caseUrl(selectedStrategy))
      lastDeskUrl = location.href
    }
    if (focusedId || ordered.some(entry => entry.card.id === previousSelection)) root.scrollTop = scrollTop
    if (focusedId) root.querySelector(`[data-strategy="${CSS.escape(focusedId)}"]`)?.focus({preventScroll: true})
  }
  function renderRecords() {
    if (!snapshot) return
    const term = find('search').value.trim().toLowerCase(), scope = find('scope').value
    const records = snapshot.registry.filter(row => (scope === 'all' || scope === row.category) && `${row.version} ${row.name} ${row.conclusion} ${row.id} ${row.definition ?? ''} ${row.qualification ?? ''}`.toLowerCase().includes(term))
    find('record-count').textContent = `显示 ${Math.min(recordLimit, records.length)} / ${records.length} 条`
    find('more-records').hidden = records.length <= recordLimit
    const list = find('record-list')
    const open = new Set([...list.querySelectorAll('details[open]')].map(node => node.dataset.record))
    list.replaceChildren()
    if (!records.length) list.append(element('p', '没有匹配的记录。试试其他标的或版本。', 'empty-state'))
    for (const row of records.slice(0, recordLimit)) {
      const detail = element('details', undefined, 'record'), summary = element('summary')
      detail.dataset.record = row.id
      detail.open = open.has(row.id)
      summary.append(element('span', row.version, 'version'), element('span', row.name, 'name'))
      detail.append(summary, element('p', row.conclusion))
      if (row.diagnostic) detail.append(element('p', `旧快照指标：${row.diagnostic}`, 'source'))
      if (row.period) detail.append(element('p', row.period, 'source'))
      if (row.qualification) detail.append(element('p', row.qualification, 'source-warning'))
      if (row.definition) detail.append(element('pre', row.definition, 'record-formula'))
      detail.append(element('p', `${row.source} · ${row.source_date}`, 'source'))
      list.append(detail)
    }
  }
  function renderPaper(data) {
    const names = { 'monthly-only-base': '月度复核 · 基础', 'monthly-only-pressure': '月度复核 · 压力', 'three-month-base': '三月退出 · 基础', 'three-month-pressure': '三月退出 · 压力' }
    const hk = data.paper, intent = hk.recorded_intents?.at(-1)
    const observation = hk.last_observation ? `最近实际观察 ${hk.last_observation}；源日线核对至 ${hk.source_quote_through}。` : ''
    const intentNote = intent ? `最近登记意向 ${intent.date} · ${intent.eligible ? '已及时' : '未及时'}；${hk.recorded_intents.some(i => i.date > hk.last_observation) ? '后续登记以原记录为准' : '未见后续会话预登记，不倒填'}。` : ''
    find('paper-note').textContent = `${hk.note} 起点：${dateText(hk.activation_utc)} HKT；${observation}${intentNote}状态核对：${dateText(hk.checked_at)} HKT。研究系统下单数 ${hk.orders_sent}。`
    find('paper-rows').replaceChildren()
    for (const account of data.paper.accounts) {
      const row = element('tr')
      for (const value of [names[account.id] ?? account.id, money(account.nav_hkd).replace(/^\+/, ''), money(account.change_hkd), account.quantity, account.closed_rounds]) row.append(element('td', value))
      find('paper-rows').append(row)
    }
    const sgov = data.sgov_paper
    find('sgov-paper-note').textContent = sgov ? sgov.activated
      ? `${sgov.note} 起点：${dateText(sgov.activation_utc)} HKT；首个可观察会话 ${sgov.first_session}、最近实际观察 ${sgov.accounts.map(a => a.last_observation).filter(Boolean).sort().at(-1) ?? '尚无'}、源日线核对至 ${sgov.source_quote_through}（均为纽约交易日）。状态核对 ${dateText(sgov.checked_at)} HKT。系统下单数 ${sgov.orders_sent}。`
      : sgov.note : 'SGOV纸面状态尚未随此快照提供。'
    find('sgov-paper-table').hidden = !sgov?.activated
    find('sgov-last-success-header').hidden = sgov?.valuation_current !== false
    find('sgov-paper-rows').replaceChildren()
    for (const account of sgov?.accounts ?? []) {
      const row = element('tr'), unknown = account.status !== 'ACTIVE'
      for (const value of [`${account.capital_hkd.toLocaleString('zh-HK')} · ${account.cost === 'base' ? '基础' : '压力'}`,
        unknown ? '本次未知' : money(account.nav_hkd).replace(/^\+/, ''), unknown ? '本次未知' : money(account.change_hkd), account.quantity ?? '未知', account.observations]) row.append(element('td', value))
      if (sgov.valuation_current === false) {
        const old = account.last_successful
        row.append(element('td', `${old.observation}：${money(old.nav_hkd).replace(/^\+/, '')}／${money(old.change_hkd)}；${old.quantity}份（旧值）`))
      }
      find('sgov-paper-rows').append(row)
    }
    renderDiversifiedPaper(data)
  }
  function renderDiversifiedPaper(data) {
    const p = data.diversified_paper
    find('diversified-paper').hidden = !p
    find('ledger-combo-link').hidden = !p
    if (!p) return
    const shown = v => v === null ? '—' : String(v)
    const time = v => v === null ? '—' : `${dateText(v)} HKT`
    find('diversified-paper-status').textContent = p.status_label
    find('diversified-paper-status').className = `badge ${p.activated ? 'paper' : 'review'}`
    find('diversified-paper-note').textContent = `${p.TEST_ONLY ? 'TEST_ONLY · 模拟渲染，非实际接续。 ' : ''}${p.note}`
    find('diversified-paper-note').classList.toggle('test-only', p.TEST_ONLY === true)
    find('diversified-origin').textContent = time(p.activation_utc)
    find('diversified-source').textContent = p.activated ? `${p.first_session} / ${p.source_through}` : '— / —'
    find('diversified-observation').textContent = p.activated ? `${p.observations}会话；最近 ${shown(p.last_observation)}` : '—'
    const intentStatus = p.intent.timely === true ? '已及时固化' : p.intent.timely === false ? '未及时' : '尚无'
    find('diversified-intent').textContent = p.activated ? `${shown(p.intent.date)} · ${intentStatus}；${time(p.intent.completed_utc)}` : '—'
    find('diversified-orders').textContent = `实际订单 ${p.actual_orders}；纸面证券成交 ${shown(p.security_trades)}。`
    const costs = data.nov18_cost_attribution ?? []
    find('nov18-cost').hidden = !costs.length
    find('nov18-rows').replaceChildren()
    for (const c of costs) {
      const tr = element('tr')
      for (const val of [c.capital + ' · ' + c.cost, c.fx, c.move, c.slip, c.fee, c.net]) tr.append(element('td',val))
      find('nov18-rows').append(tr)
    }
    find('diversified-paper-rows').replaceChildren()
    for (const arm of p.arms) {
      const row = element('tr'), unknown = arm.status === 'UNKNOWN'
      const name = `${arm.capital_hkd.toLocaleString('zh-HK')} · ${arm.cost === 'base' ? '基础' : '压力'} · ${arm.policy === 'annual' ? '年度再平衡' : '一次持有'}`
      const state = { ACTIVE: '接续中', MISSED: '已漏首单', UNKNOWN: '未知 · 旧前缀', NOT_ACTIVATED: '未激活' }[arm.status]
      const values = [name, unknown ? '无法完整评估' : exactMoney(arm.nav_hkd), unknown ? '无法完整评估' : exactMoney(arm.net_hkd),
        exactMoney(arm.settled_cash_usd), ...['US.SGOV', 'US.VTI', 'US.GLD'].map(t => shown(arm.shares[t])), state]
      for (const [index, value] of values.entries()) row.append(element('td', value, index === 2 && arm.net_hkd?.startsWith('-') ? 'negative-amount' : undefined))
      row.dataset.arm = arm.id
      find('diversified-paper-rows').append(row)
    }
  }
  function render(data) {
    snapshot = data
    find('updated').textContent = `快照 · ${dateText(data.updated_at)} HKT`
    find('activity-text').textContent = data.activity.focus + '。' + data.activity.text
    const latest = data.current_work?.owners?.[0]
    find('focus-title').textContent = data.stages.find(stage => stage.status === 'active')?.name ?? '已记录的研究阶段'
    find('activity-summary').textContent = latest?.name ? `最后一次同步 · ${latest.name}` : '研究阶段以归档记录为准。'
    const evidence = data.current_work?.stable_profitability_proven
    find('profit-proof').textContent = evidence === true ? '稳定盈利已证实' : evidence === false ? '稳定盈利尚未证实' : '盈利证据待同步'
    find('overview-signals').textContent = data.factor_research?.unique_new_signals ?? '—'
    find('overview-cards').textContent = data.cards.length
    find('overview-rounds').textContent = data.paper.closed_rounds ?? '—'
    find('overview-observation').textContent = data.paper.last_observation ?? '—'
    const observation=data.activity.focus.startsWith('IPO') ? data.ipo_observation : null
    find('ipo-observation').hidden=!observation
    if (observation) {
      find('ipo-median').textContent=`${observation.median_pct.toFixed(2)}%`
      find('ipo-up').textContent=`${observation.up_count}/${observation.count}`
      find('ipo-broken').textContent=`${observation.broken_count}/${observation.count}`
      find('ipo-observation-note').textContent=`观测于 ${dateText(observation.observed_at_hkt)} HKT。当前资料内的10只，不是账户胜率或中签率。03275成员仍未证；增加这一项最多${observation.one_member_max_up_count}/10上涨，仍未满足严格多数。正式申购决定尚未登记。`
    }
    find('stages').replaceChildren()
    const names = { done: '已完成', active: '同步时进行中', pending: '尚未开始', not_opened: '按规则未打开', unknown: '资料不足' }
    for (const stage of data.stages) {
      const item = element('li', stage.name, `stage ${stage.status}`)
      item.append(element('small', stage.name === '持续前向样本' && stage.status === 'pending'
        ? '待积累样本' : names[stage.status] ?? stage.status))
      item.title = stage.detail ?? ''
      find('stages').append(item)
    }
    renderWork(data); renderSouthboundStudy(data.southbound); renderMerger(data); renderIefStudy(data.ief_account); renderForm4(data); renderFiling(data); renderPortfolio(data); renderFactors(data); renderEvidenceUpdates(data); renderSgovHistory(data); renderTipHistory(data); renderTipContinuation(data); renderCards(data); renderPaper(data); renderRecords()
    if (selectedEvidenceView === null) selectEvidenceView(data.default_evidence_view === 'paper' ? 'paper' : 'history')
    find('research-note').textContent = data.research_note
    find('baseline-note').textContent = `同为3万初始资金，基础成本月度版历史标记 ${money(data.baseline.monthly_base_net_hkd)} 港元，报价回撤约 ${data.baseline.monthly_base_risk_pct.toFixed(2)}%；被动参考 ${money(data.baseline.passive_base_net_hkd)} 港元、约 ${data.baseline.passive_base_risk_pct.toFixed(2)}%。未证明稳定独立超额收益。`
    find('factor-note').textContent = `早期因子目录有 ${data.factor_archive.count} 条记录，快照日期 ${data.factor_archive.source_date}。${data.factor_archive.note}`
    for (const id of ['activity', 'results-section', 'evidence-section', 'records']) find(id).hidden = false
    updateFreshness()
  }
  async function refresh() {
    if (inflight) return
    inflight = true; find('refresh').disabled = true
    try {
      const response = await fetch(new URL(`progress.json?t=${Date.now()}`, import.meta.url), { cache: 'no-store' })
      if (!response.ok) throw new Error(`快照读取失败（${response.status}），请点击刷新重试。`)
      const body = await response.text()
      if (body === lastSnapshotText) {
        failed = false
        updateFreshness()
        return
      }
      const data = validateSnapshot(JSON.parse(body))
      const firstRender = snapshot === null
      failed = false; render(data); lastSnapshotText = body
      if (firstRender) requestAnimationFrame(() => {
        landOnSection()
        try {
          if (sessionStorage.getItem(libraryKey + '/return') && location.hash === '#results-section') returnToSelection()
          sessionStorage.removeItem(libraryKey + '/return')
        } catch { /* Opening from a file can disable storage. */ }
      })
    } catch (error) {
      failed = true; document.body.classList.remove('is-active'); find('notice').classList.remove('fresh')
      find('notice').textContent = `${error instanceof Error ? error.message : '读取失败，请刷新重试。'}${snapshot ? ' 保留上次同步内容。' : ''}`
    } finally { inflight = false; find('refresh').disabled = false }
  }
  find('refresh').addEventListener('click', refresh)
  const ledgerIds = ['#paper-sgov', '#paper-03086', '#diversified-paper']
  const sectionLinks = [...document.querySelectorAll('.masthead nav a')]
  function selectSheet(target) {
    const sheet = target?.closest('#main > section[id], #reports')
    const selected = sheet?.id === 'reports' ? 'records' : sheet?.id ?? 'results-section'
    for (const link of sectionLinks) {
      const section = find(link.hash.slice(1))
      const active = section.id === selected
      section.classList.toggle('inactive-sheet', !active)
      if (active) {
        link.setAttribute('aria-current', 'location')
        find('page-title').textContent = link.textContent
        document.title = link.textContent + ' · 港美股选股台'
      } else link.removeAttribute('aria-current')
    }
    find('reports').classList.toggle('inactive-sheet', selected !== 'records')
    if (target === find('records')) find('reports').open = false
    find('factor-note').hidden = !['records', 'factor-section'].includes(selected)
    if (target?.closest('#history-view')) selectEvidenceView('history')
    if (target?.closest('#paper-view')) selectEvidenceView('paper')
    for (let parent = target?.closest('details'); parent; parent = parent.parentElement.closest('details')) parent.open = true
    return sheet
  }
  function revealSelectedRow(row) {
    if (matchMedia('(max-width: 760px)').matches) {
      row.scrollIntoView({block: 'center', behavior: 'instant'})
      return
    }
    const list = find('cards')
    if (!list.contains(row)) return
    const item = row.getBoundingClientRect(), viewport = list.getBoundingClientRect()
    if (item.top < viewport.top + 26 || item.bottom > viewport.bottom) list.scrollTop += item.top - viewport.top - 26
    if (viewport.top < 0 || viewport.top > innerHeight) window.scrollTo({top: 0, behavior: 'instant'})
  }
  function returnToSelection() {
    find('results-section').classList.remove('mobile-reading')
    const row = find('cards').querySelector('[aria-pressed="true"]') ?? find('strategy-search')
    row.focus({preventScroll: true})
    revealSelectedRow(row)
  }
  function landOnSection(previousHash = '') {
    if (!snapshot) return
    const hash = location.hash
    const detail = hash === '#case-detail' && selectedStrategy !== null
    const target = hash === '#case-detail' && !detail ? find('results-section') : find(hash.slice(1))
    const sheet = selectSheet(target)
    const backToRow = detail && ledgerIds.includes(previousHash) && !explicitCaseReturn && !matchMedia('(max-width: 760px)').matches
    explicitCaseReturn = false
    find('results-section').classList.toggle('mobile-reading', detail)
    if (ledgerIds.includes(hash)) selectEvidenceView('paper')
    if (hash === '#capture-calendar') find('capture-calendar').open = true
    if (backToRow || ((!hash || hash === '#results-section') && (previousHash === '#case-detail' || ledgerIds.includes(previousHash) || previousHash === '#evidence-section'))) {
      returnToSelection()
      return
    }
    if (detail || ledgerIds.includes(hash)) {
      target.tabIndex = -1
      target.focus({preventScroll: true})
    }
    if (!target || target === sheet || detail || target === find('main')) {
      window.scrollTo({top: 0, behavior: 'instant'})
      if (detail && !matchMedia('(max-width: 760px)').matches) {
        const row = find('cards').querySelector('[aria-pressed="true"]')
        if (row) revealSelectedRow(row)
      }
    } else target.scrollIntoView({block: 'start', behavior: 'instant'})
  }
  function followLocation() {
    if (location.href === lastDeskUrl) return
    const previousHash = new URL(lastDeskUrl).hash
    const url = new URL(location.href)
    lastDeskUrl = url.href
    const id = url.searchParams.get('case')
    if (snapshot && url.hash === '#case-detail' && id && id !== selectedStrategy) {
      requestedCase = id
      renderCards(snapshot)
    }
    // Native fragment traversal may focus its target after popstate.
    requestAnimationFrame(() => {
      if (location.href === url.href) landOnSection(previousHash)
    })
  }
  window.addEventListener('popstate', followLocation)
  window.addEventListener('hashchange', followLocation)
  document.addEventListener('click', event => {
    if (event.target.closest('a[href="../"]')) {
      try { sessionStorage.setItem(libraryKey + '/return', '1') } catch { /* Storage is optional. */ }
    }
    const link = event.target.closest('a[href^="#"]')
    if (!link) return
    explicitCaseReturn = link.classList.contains('ledger-return')
    if (ledgerIds.includes(link.hash)) selectEvidenceView('paper')
    if (link.hash === location.hash) requestAnimationFrame(() => landOnSection())
  })
  find('strategy-filter-toggle').addEventListener('click', event => {
    const button = event.currentTarget
    button.setAttribute('aria-expanded', String(button.getAttribute('aria-expanded') !== 'true'))
  })
  selectSheet(find(location.hash.slice(1)))
  if (typeof ResizeObserver !== 'undefined') {
    const observer = new ResizeObserver(entries => {
      for (const { target } of entries) {
        if (!target.clientWidth) continue
        const scrollable = target.scrollWidth > target.clientWidth + 1
        target.classList.toggle('wide-table', scrollable)
        const firstCell = target.querySelector('tr > :first-child')
        target.classList.toggle('pin-first', scrollable && firstCell?.offsetWidth <= target.clientWidth * .58)
        target.tabIndex = scrollable ? 0 : -1
      }
    })
    for (const table of document.querySelectorAll('.table-wrap')) observer.observe(table)
  }
  find('results-section').addEventListener('keydown', event => {
    if (event.altKey || event.metaKey || event.ctrlKey || event.shiftKey || !['ArrowUp','ArrowDown'].includes(event.key)) return
    if (matchMedia('(max-width: 760px)').matches || !event.target.matches('button[data-strategy], #case-detail')) return
    const rows = [...find('cards').querySelectorAll('[data-strategy]')]
    const current = rows.findIndex(row => row.dataset.strategy === (event.target.dataset.strategy ?? selectedStrategy))
    const next = rows[current + (event.key === 'ArrowDown' ? 1 : -1)]
    event.preventDefault()
    if (!next) return
    next.click()
    next.focus({preventScroll: true})
    revealSelectedRow(next)
  })
  const resetRecords = () => { recordLimit = recordPageSize; renderRecords() }
  find('search').addEventListener('input', resetRecords)
  find('scope').addEventListener('change', resetRecords)
  find('more-records').addEventListener('click', () => { recordLimit += recordPageSize; renderRecords() })
  find('factor-search').addEventListener('input', () => { if (snapshot) renderFactors(snapshot) })
  find('factor-stage').addEventListener('change', () => { if (snapshot) renderFactors(snapshot) })
  find('factor-list').addEventListener('toggle', syncFactorDisclosure, true)
  find('factor-expand').addEventListener('click', () => {
    const expand = !!find('factor-list').querySelector('details:not([open])')
    for (const item of find('factor-list').querySelectorAll('details')) item.open = expand
    syncFactorDisclosure()
  })
  find('factor-overview').addEventListener('click', event => {
    const group = event.target.closest('button')?.dataset.group
    if (!snapshot || !group) return
    factorStatus = factorStatus === group ? 'all' : group
    renderFactors(snapshot)
  })
  find('factor-reset').addEventListener('click', () => {
    factorStatus = 'all'
    find('factor-stage').value = 'all'
    find('factor-search').value = ''
    renderFactors(snapshot)
    find('factor-search').focus()
  })
  find('archive-link').addEventListener('click', () => { find('scope').value = 'factor-archive'; find('search').value = ''; resetRecords() })
  find('jump-paper').addEventListener('click', () => selectEvidenceView('paper'))
  find('jump-capture').addEventListener('click', () => { find('capture-calendar').open = true })
  find('strategy-paper-link').addEventListener('click', () => selectEvidenceView('paper'))
  const refreshStrategies = () => { invalidCaseLink = false; if (snapshot) renderCards(snapshot) }
  for (const id of ['strategy-market', 'strategy-type', 'strategy-capital']) find(id).addEventListener('change', refreshStrategies)
  find('strategy-search').addEventListener('input', refreshStrategies)
  find('strategy-status').addEventListener('click', event => {
    const button = event.target.closest('button[data-status]')
    if (!button) return
    strategyStatus = button.dataset.status
    refreshStrategies()
  })
  find('strategy-reset').addEventListener('click', () => {
    resetLibraryFilters()
    refreshStrategies()
  })
  for (const key of ['history', 'paper']) find(`${key}-tab`).addEventListener('click', () => selectEvidenceView(key))
  // Recalculate window labels when revisiting the archive instead of polling it.
  document.addEventListener('visibilitychange', () => { if (!document.hidden) updateFreshness() })
  refresh()
}
