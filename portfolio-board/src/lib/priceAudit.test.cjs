const {test}=require('node:test')
const assert=require('node:assert/strict')
const fs=require('node:fs')
const ts=require('typescript')
const {join}=require('node:path')
const Module=require('node:module')
const filename=join(__dirname,'priceAudit.ts')
const testModule=new Module(filename,module)
const js=ts.transpileModule(fs.readFileSync(join(__dirname,'priceAudit.ts'),'utf8'),{
  compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.CommonJS},
}).outputText
testModule._compile(js,filename)
const {validPrice}=testModule.exports

const trade=()=>{
  const net=102/99*.9985/1.0015
  return {entry_price:100,exit_price:102/.99,return_pct:+((net-1)*100).toFixed(6),status:'matured',
    price_evidence:{source:'yahoo_chart',symbol:'HK.00001',provider_symbol:'0001.HK',currency:'HKD',
      original_entry_price:100,raw_entry_price:100,raw_exit_price:102,adjusted_entry:99,adjusted_exit:102,
      entry_date:20261005,exit_date:20261012,dividends:[{date:20261012,amount:1,previous_close:100}],
      basis:'cash_adjusted_to_entry',series_hash:'b'.repeat(64)}}
}
const valid=h=>validPrice(h,'HK.00001',20261005,20261012,15)

test('recomputes equivalent exit, including ex-dividend on exit but excluding entry day',()=>{
  assert.equal(valid(trade()),true)
  const changes=[
    p=>p.original_entry_price=99,p=>p.raw_exit_price=103,p=>p.adjusted_exit=103,
    p=>p.adjusted_entry=100,p=>p.series_hash='bad',p=>p.currency='USD',
    p=>p.provider_symbol='00001.HK',p=>p.basis='raw_open_pair',p=>p.source='estimate',
    p=>p.dividends[0].date=20261005,p=>p.dividends[0].date=20261013,p=>p.dividends[0].amount=2,
    p=>p.dividends.push(p.dividends[0]),p=>p.dividends[0].previous_close=98,
  ]
  for(const f of changes){
    const h=trade()
    f(h.price_evidence)
    assert.equal(valid(h),false,String(f))
  }
  assert.equal(valid({...trade(),exit_price:102}),false)
  assert.equal(valid({...trade(),status:'pending'}),false)
  assert.equal(valid({...trade(),return_pct:3}),false)
  assert.equal(validPrice(trade(),'HK.00001',20261005,20261012,30),false)
})

test('matches a raw opening pair with no cash, keeps unsupported proofs out',()=>{
  const h=trade()
  Object.assign(h.price_evidence,{basis:'raw_open_pair',adjusted_entry:100,dividends:[]})
  h.exit_price=102
  h.return_pct=(102/100*.9985/1.0015-1)*100
  assert.equal(valid(h),true)
  h.price_evidence={symbol:'US.HZN',basis:'single_adjusted_series',original_entry_price:100}
  assert.equal(valid(h),false)
  assert.equal(validPrice(h,'US.BKH',20261005,20261012,15),false)
  assert.equal(validPrice(h,'US.BKH',20261005,20261012,15,true),true)
})


test('an exchange-qualified secondary series is restricted to official US no-dividend tracking',()=>{
  const h=trade(), check=(code='US.TST',official=true)=>validPrice(h,code,20261005,20261012,15,official)
  h.exit_price=102
  h.return_pct=(1.02*.9985/1.0015-1)*100
  Object.assign(h.price_evidence,{source:'tencent_us_daily',symbol:'US.TST',provider_symbol:'TST.N',
    basis:'raw_open_pair',adjusted_entry:100,dividends:[],currency:'USD'})
  assert.ok(check())
  assert.ok(!check('US.TST',false))
  h.price_evidence.provider_symbol='TST.OQ'
  assert.ok(check())
  for (const sym of ['TST','TST.PK','TST.A','BAD.N']) {
    h.price_evidence.provider_symbol=sym
    assert.ok(!check())
  }
  h.price_evidence.provider_symbol='TST.N'
  h.price_evidence.basis='cash_adjusted_to_entry'
  assert.ok(!check())
})
