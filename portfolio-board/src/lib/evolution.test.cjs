const {test}=require('node:test')
const assert=require('node:assert/strict')
const fs=require('node:fs')
const path=require('node:path')
const Module=require('node:module')
const ts=require('typescript')
require.extensions['.ts'] = (mod, file) => mod._compile(ts.transpileModule(fs.readFileSync(file, 'utf8'), {
  compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS },
}).outputText, file)
const filename=path.resolve(__dirname,'evolution.ts')
const mod=new Module(filename,module)
mod.filename=filename
mod._compile(ts.transpileModule(fs.readFileSync(filename,'utf8'),{
  compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.CommonJS},
}).outputText,filename)
delete require.extensions['.ts']
const { isEvolution, progress, pct, day, roots }=mod.exports

const hash='a'.repeat(64), stamp='2026-10-02T15:20:00+00:00', now='2026-12-01T00:00:00+00:00'
const study={at:stamp,status:'updated'}
const empty=()=>({stage:'settle',valid:35,total:40,through:20261130,session:20261130,cycles:[],decisions:[],missing:{},results:{},checks:[]})
const seed=()=>({schema:1,source:'c'.repeat(24),definition:hash,scan_at:stamp,tracking_at:stamp,generated_at:now,mode:'scan',
  studies:{lab:study,research:study,long_research:study},audit:[],markets:{HK:empty(),US:empty()}})
function filled(){
  const r=seed(), b=r.markets.US
  const codes=Array.from({length:40},(_,i)=>'US.T'+i)
  const d={id:hash,at:stamp,cycle:hash,source:r.source,session:20261001,entry:20261005,exit:20261012,pick:'lower_tail',
    selected:codes.slice(1,11),control:codes.slice(0,10),original:[],changed:true}
  b.cycles=[{id:hash,pick:d.pick,at:stamp,generation:1,start:20260901,end:20260928,session:20261001,independent:4,
    inputs:Array.from({length:20},(_,i)=>'US_'+(20260901+i)),
    candidates:roots.map((key,i)=>({key,changed:20,ic:.1,delta:4-i,similarity:.24,blockers:[]}))}]
  const net=+((1.02*.9985/1.0015-1)*100).toFixed(6)
  b.decisions=[d]
  b.results[hash]={net,control:net,original:0,index:1,pool:net,stress:(1.02*.997/1.003-1)*100,index_prices:[100,101],
    fills:Object.fromEntries(codes.map(c=>[c,{status:'matured',entry_price:100,exit_price:102,return_pct:net}])),
    returns:Object.fromEntries(codes.map(c=>[c,net]))}
  return r
}
test('waiting means no evidence, never a manufactured 0% win',()=>{
  const r=seed()
  assert.equal(isEvolution(r),true)
  assert.equal(progress(r.markets.US).net,null)
  assert.equal(progress(r.markets.HK).target,20)
  assert.equal(day(20270104),'2027-01-04')
  assert.equal(pct(null),'待结算')
  assert.equal(pct(-0.000001),'0.00%')
})
test('verifies all 40 fees, unusual dates, approved symbols and chosen rule',()=>{
  assert.ok(isEvolution(filled()))
  for(const edit of [
    b=>b.results[hash].returns['US.T39']=34,
    b=>b.results[hash].fills['US.T39'].exit_price=98,
    b=>b.results[hash].stress=b.results[hash].net,
    b=>b.cycles[0].pick='resilience',
    b=>b.cycles[0].candidates[0].blockers=['weak_rank'],
    b=>b.cycles[0].inputs[0]=b.cycles[0].inputs[1],
    b=>b.decisions[0].selected[0]='HK.00005',
    b=>b.decisions[0].entry=20260231,
    b=>b.decisions.push({...b.decisions[0],id:'b'.repeat(64)}),
    b=>b.decisions[0].changed=false,
    b=>b.stage='__proto__',
    b=>b.missing[hash]=['US.T3'],
    b=>b.checks.push({n:20,verdict:'review'}),
  ]){
    const obj=filled()
    edit(obj.markets.US)
    assert.equal(isEvolution(obj),false,String(edit))
  }
  assert.equal(isEvolution(undefined),false)
})
test('one unpriced stock suppresses the mean without freeing its calendar slot',()=>{
  const r=filled(),b=r.markets.US
  assert.equal(progress(b).ready,1)
  b.decisions.push({...b.decisions[0],id:'b'.repeat(64),entry:20261012,exit:20261019,session:20261009,at:'2026-10-09T21:00:00+00:00'})
  b.missing[b.decisions[1].id]=['US.T5']
  assert.ok(isEvolution(r))
  assert.equal(progress(b).net,null)
  assert.equal(progress(b).gaps,1)
  assert.equal(progress(b).due,2)
  assert.equal(progress(b).complete,1)
})
test('first review counts the reserved prefix, never the easiest 20 results',()=>{
  const b=empty()
  b.decisions=Array.from({length:24},(_,i)=>({id:String(i),exit:20261030,changed:true}))
  b.results=Object.fromEntries(b.decisions.slice(1).map(d=>[d.id,{}]))
  assert.equal(progress(b).ready,19)
  assert.equal(progress(b).target,20)
  b.checks=[{n:20,verdict:'observe'}]
  assert.equal(progress(b).target,40)
  b.checks=[{n:20,verdict:'review'}]
  assert.equal(progress(b).target,undefined)
})
test('production snapshot, when present, passes the same reader as the UI',()=>{
  const p=process.env.EVOLUTION_SNAPSHOT || path.resolve(__dirname,'../../public/data/evolution.json')
  if(fs.existsSync(p)) assert.ok(isEvolution(JSON.parse(fs.readFileSync(p,'utf8'))))
})


test('attribution is in percentage points and may exceed 100 percent of the net improvement',()=>{
  const r=filled(), cycle=r.markets.US.cycles[0]
  cycle.diagnostic={delta:4,code:'US.T1',contribution:6,share:1.5,without:-2,worst:-4.45,
                    remaining:14,entry:20260902,exit:20260909}
  assert.equal(isEvolution(r), true)
  for (const patch of [{share:.5},{code:'HK.00005'},{without:2},{entry:20260915},{remaining:20},{worst:NaN}]) {
    const bad = structuredClone(r)
    Object.assign(bad.markets.US.cycles[0].diagnostic,patch)
    assert.equal(isEvolution(bad),false)
  }
})


function withMining(){
  const r=filled(), b=r.markets.US, d=b.decisions[0]
  const key='e'.repeat(64), id='f'.repeat(64)
  const spec={op:'solo',terms:[{days:8,name:'money_flow'}]}
  const c={key,spec,ic:.04,changed:14,delta:.6,similarity:.35,blockers:[]}
  const cycle=b.cycles[0]
  const round={id,decision:d.id,session:d.session,at:d.at,generation:1,inputs:cycle.inputs,
     start:cycle.start,end:cycle.end,source:hash,feedback:null,parent:null,candidates:[c],pick:key}
  b.mining={definition:hash,rounds:[round],trials:[
    {id:'3'.repeat(64),at:stamp,round:id,decision:d.id,entry:d.entry,exit:d.exit,selected:d.selected.slice(),changed:true},
  ]}
  b.mining_status='locked'
  return r
}
test('the alternative experiment checks its own formula, dates, real stocks and identity',()=>{
  const {formulaLabel,formulaResult}=mod.exports, item=withMining()
  const b=item.markets.US, lab=b.mining
  assert.ok(isEvolution(item))
  assert.equal(formulaLabel(lab.rounds[0].candidates[0].spec),'放量收高 8日')
  assert.ok(Math.abs(formulaResult(lab.trials[0],b.results[hash]).vs_control)<1e-7)
  for (const edit of [
    l=>l.rounds[0].candidates[0].spec.terms[0].days=6,
    l=>l.rounds[0].candidates[0].spec.terms[0].name='constructor',
    l=>l.rounds[0].candidates[0].spec.op='mean',
    l=>l.rounds[0].candidates[0].spec.execute='unknown',
    l=>l.rounds[0].candidates[0].delta=.049,
    l=>l.rounds[0].candidates[0].blockers.push('duplicate'),
    l=>l.rounds[0].candidates[0].similarity=.85,
    l=>l.rounds[0].candidates[0].changed=9,
    l=>l.unresolved=null,
    l=>l.unresolved=[{id:hash,decision:hash,round:l.rounds[0].id,at:stamp}],
    l=>l.rounds[0].basis=[],
    l=>l.rounds[0].parent=hash,
    l=>l.rounds[0].pick=null,
    l=>l.trials[0].changed=false,
    l=>l.trials[0].at='2026-10-01T17:00:00Z',
    l=>l.trials[0].selected[2]='US.ZZZ',
    l=>l.trials.push(l.trials[0]),
    l=>l.trials[0].entry=20260802,
    l=>l.trials[0].decision='9'.repeat(64),
  ]){
    const r=withMining()
    edit(r.markets.US.mining)
    assert.equal(isEvolution(r),false,String(edit))
  }
})
test('formula inheritance requires four paid windows and includes the doubled fees',()=>{
  const {formulaReview,formulaResult}=mod.exports
  const book=withMining().markets.US
  const windows=Array.from({length:4},(_,i)=>({...book.mining.trials[0],decision:String(i)}))
  const results=Object.fromEntries(windows.map(t=>[t.decision,structuredClone(book.results[hash])]))
  const controls=windows.map(t=>({...book.decisions[0],id:t.decision}))
  Object.values(results).forEach(x=>x.control=0)
  assert.equal(formulaReview(windows,results,controls).keep,true)
  const cash=structuredClone(results)
  for(const r of Object.values(cash)){
    r.control=r.index=-1
    for (const c of windows[0].selected) {
      r.fills[c]={status:'no_trade',return_pct:0}
      r.returns[c]=0
    }
  }
  assert.equal(formulaReview(windows,cash,controls).executed,0)
  assert.equal(formulaReview(windows,cash,controls).keep,false)
  const v=formulaResult(windows[0],results['0'])
  assert.ok(v.vs_index>v.stress_index)
  Object.values(results).forEach(x=>x.index=x.net-.01)
  assert.equal(formulaReview(windows,results,controls).keep,false)
  assert.equal(formulaReview(windows.slice(0,3),results,controls),null)
  delete results['0']
  assert.equal(formulaReview(windows,results,controls),null)
})


test('earliest reuse date is optional for older pages and must follow a real exit',()=>{
  const r=filled()
  r.markets.US.train_after=20261019
  r.replay_hash=hash
  assert.ok(isEvolution(r))
  r.replay_hash='missing'
  assert.ok(!isEvolution(r))
  delete r.replay_hash
  r.markets.US.train_after=20261012
  assert.ok(!isEvolution(r))
  delete r.markets.US.train_after
  r.markets.HK.train_after=20261019
  assert.ok(!isEvolution(r))
})
