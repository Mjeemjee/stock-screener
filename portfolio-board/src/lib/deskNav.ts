export function dividendMarket(strategy: string) {
  return strategy === 'value_dividend_hk' ? 'HK' : strategy === 'value_dividend_us' ? 'US' : null
}

/** Apply only to a deliberate picker change. An incompatible deep link must stay visible. */
export function evidenceChoice(strategy: string, patch: Record<string, string>) {
  const explicit = dividendMarket(patch.strategy || '')
  if (explicit) return { ...patch, market: explicit }
  if (dividendMarket(strategy) && (patch.market === 'HK' || patch.market === 'US')) {
    return { ...patch, strategy: 'value_dividend_' + patch.market.toLowerCase() }
  }
  return patch
}

/** Keep navigation contextual without copying arbitrary data URLs, tickers or private search text. */
export function workspaceRoute(to: string, pathname: string, search: string, evidence?: URLSearchParams) {
  if (to === pathname) return to + search
  const params = new URLSearchParams()
  const inLab = pathname === '/lab' || pathname.startsWith('/lab/')
  const market = evidence?.get('market') || (inLab ? new URLSearchParams(search).get('market') : null)
  if (market === 'US' || market === 'HK') params.set('market', market)
  if (to === '/tracking' || to === '/validation') {
    if (evidence) {
      for (const field of ['horizon', 'strategy', 'version']) {
        const value = evidence.get(field)
        if (value) params.set(field, value)
      }
      // Tracking opens the 20-day window. Carry that same window into direct validation.
      if (pathname === '/' && to === '/validation' && !params.has('horizon')) params.set('horizon', '20')
    }
  } else if (to !== '/lab' && !to.startsWith('/lab/')) {
    return to
  }
  return params.size ? to + '?' + params.toString() : to
}
