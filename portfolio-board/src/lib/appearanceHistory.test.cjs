const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const crypto = require('node:crypto')
const ts = require('typescript')
require.extensions['.ts'] = (mod, filename) => mod._compile(ts.transpileModule(fs.readFileSync(filename, 'utf8'), {
  compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS },
}).outputText, filename)
const {appearanceSummary, earlierRows, pageOf} = require('./appearanceHistory.ts')
const code = 'HK.02318'
const encode = data => new TextEncoder().encode(JSON.stringify(data)).buffer
const seal = data => crypto.createHash('sha256').update(new Uint8Array(encode(data))).digest('hex')
function fixture(n=113) {
  const archives = Array.from({length:Math.ceil(n/2)},(_,i) =>
    ({id:String(i), provenance:i?'prospective':'historical_import', generated_at:new Date(i*1000).toISOString()}))
  const all = Array.from({length:n},(_,i) => {
    const a = archives[Math.floor(i/2)]
    return {snapshot_id:a.id, provenance:a.provenance,generated_at:a.generated_at, strategy_name:i%2?'b':'a',
      original_market_rank:null,selection_market_rank:i+1,factor_score:null}
  })
  const body={version:1,code,rows:all.slice(0,-100)}
  const index={total:n, scans:archives.length, imported:2, sha256:seal(body)}
  const recent=all.slice(-100)
  const data={archives,appearances:{[code]:recent},
    history_refresh:{appearance_index:{version:1,limit:100,older:n>100?{[code]:index}:{}}}}
  return {data,index,archives,all,body,recent}
}

test('candidate pagination across 100 uses complete chronological rows once, newest first', async () => {
  for (const n of [1,25,26,99,100,101,104,113,124,125,126,231,2190]) {
    const f=fixture(n)
    const s=appearanceSummary(f.data,code)
    assert.equal(s.scans,f.archives.length)
    assert.equal(s.imported,Math.min(n,2))
    assert.equal(s.total,n)
    assert.equal(s.limited,false)
    assert.equal(!!s.earlier,n>100)
    const old = s.earlier && await earlierRows(encode(f.body),code,s.earlier,f.recent,f.archives)
    const rows = []
    for (let page=1;page<=Math.ceil(n/25);page++) {
      const v=pageOf(s.recent,old,s.total,page)
      assert.equal(v.older,page>4)
      assert.equal(v.start,rows.length)
      assert.equal(v.rows.length,Math.min(25,n-v.start))
      rows.push(...v.rows)
      assert.equal(v.end,rows.length)
    }
    assert.deepEqual(rows,[...f.all].reverse())
  }
})
test('an old report capped at 100 is never claimed as a complete count', () => {
  const f=fixture()
  f.data.history_refresh={}
  const s=appearanceSummary(f.data,code)
  assert.ok(s.limited)
  assert.equal(s.earlier,null)
  assert.equal(pageOf(s.recent,null,s.total,6).current,4)
  assert.equal(pageOf([],null,0,0).rows.length,0)
})
test('broken earlier indexes degrade locally to a limited list', () => {
  for (const patch of [{total:99},{scans:50},{scans:2},{imported:21},{total:'200'},{sha256:'xyz'}, {scans:1.2}]) {
    const f=fixture()
    Object.assign(f.index,patch)
    const s=appearanceSummary(f.data,code)
    assert.ok(s.invalid && s.limited)
    assert.equal(s.earlier,null)
    assert.equal(s.total,100)
  }
})
test('reject another ticker, stale bytes and mismatched or reordered frozen scans',async () => {
  const f=fixture()
  const check = (body,index=f.index) => earlierRows(encode(body),code,index,f.recent,f.archives)
  await assert.rejects(check({...f.body,rows:[]}),/不一致/)
  for(const mutate of [b=>{b.code='HK.00002'},b=>b.rows.reverse(),b=>b.rows.pop(),
    b=>{b.rows[1].generated_at='2026-01-01'},b=>{b.rows[1].factor_score='0'},
    b=>{b.rows[2].provenance='historical_import'},b=>{b.rows[2].extra='NO'}]){
    const changed=structuredClone(f.body)
    mutate(changed)
    await assert.rejects(check(changed,{...f.index,sha256:seal(changed)}))
  }
  await assert.rejects(check(f.body,{...f.index,scans:56}))
  await assert.rejects(check(f.body,{...f.index,imported:1}))
})
