const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const ts = require('typescript')

// 每次加载都提供独立的浏览器环境，连同模块初始化一起验证。
const { outputText } = ts.transpileModule(fs.readFileSync(require.resolve('./dataSource.ts'), 'utf8'), {
  compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS },
})
function load(window) {
  const api = {}
  new Function('exports', 'window', outputText)(api, window)
  return api
}
const key = 'pb.dataBase'
function setup(initial, search = '') {
  const values = new Map(initial === undefined ? [] : [[key, initial]])
  const storage = {
    getItem: k => values.get(k) ?? null,
    setItem: (k, v) => values.set(k, v),
    removeItem: k => values.delete(k),
  }
  return { ...load({ location: { search }, localStorage: storage }), storage }
}
const { sanitizeDataBase, applyDataOverride } = load()

for (const [raw, expected] of [
  ['local', 'local'],
  [' ./data/// ', './data'],
  ['./snapshots/hk/', './snapshots/hk'],
  ['http://192.168.1.10:8080/data///', 'http://192.168.1.10:8080/data'],
  ['https://example.org/', 'https://example.org'],
  ['HTTPS://EXAMPLE.ORG/board/', 'https://example.org/board'],
  ['http://[::1]:8000/data', 'http://[::1]:8000/data'],
]) {
  test('sanitizeDataBase accepts ' + raw, () => {
    assert.equal(sanitizeDataBase(raw), expected)
    assert.equal(sanitizeDataBase(expected), expected)
  })
}

for (const raw of [
  '', '   ', 'javascript:void(0)', 'data:text/plain,abc', 'file:///tmp/data', 'VBScript:msgbox(1)',
  'ftp://example.org/data', '//example.org', '/data', 'data', '../data', './sub/../data',
  './%2e%2e/data', './a\\b', './a\nb', './data\r', './data\0', './data%0A', './/example.org',
  'https://@example.org',
  'https://user:pass@example.org', 'http://user@example.org', 'https://', 'http:///missing-host',
  'http://bad host', 'https://example.org:65536', 'https://[invalid', 'https://example.org/%zz',
]) {
  test('rejects without writing ' + JSON.stringify(raw), () => {
    assert.equal(sanitizeDataBase(raw), null)
    const writes = []
    applyDataOverride('?data=' + encodeURIComponent(raw), {
      setItem: (...args) => writes.push(args), removeItem: k => writes.push(k),
    })
    assert.deepEqual(writes, [])
  })
}

test('non-string inputs are never coerced into a base', () => {
  for (const raw of [undefined, null, 0, {}, ['local']]) assert.equal(sanitizeDataBase(raw), null)
})

test('module initialization persists a decoded override and joins paths', () => {
  const api = setup(undefined, '?other=1&data=https%3A%2F%2Fexample.org%2Fdata%2F')
  assert.equal(api.storage.getItem(key), 'https://example.org/data')
  assert.equal(api.dataUrl('///history/us.json'), 'https://example.org/data/history/us.json')
  assert.equal(api.usingExternalData(), true)
})

test('missing or invalid override leaves a previously saved source intact', () => {
  const api = setup('./archive/', '?other=local')
  applyDataOverride('?data=javascript%3Avoid(0)', api.storage)
  assert.equal(api.currentDataBase(), './archive')
  assert.equal(api.usingExternalData(), true)
})

test('?data=local removes a previous override at startup', () => {
  const api = setup('https://example.org', '?data=local')
  assert.equal(api.storage.getItem(key), null)
  assert.equal(api.dataUrl('history/us.json'), './data/history/us.json')
  assert.equal(api.usingExternalData(), false)
})

test('resetDataBase only clears the data source', () => {
  const api = setup('./archive')
  api.storage.setItem('draft', 'keep')
  api.resetDataBase()
  assert.equal(api.storage.getItem(key), null)
  assert.equal(api.storage.getItem('draft'), 'keep')
  assert.equal(api.currentDataBase(), './data')
})

test('legacy corrupt values and the local sentinel fall back on every read', () => {
  const api = setup('https://example.org')
  for (const bad of ['javascript:alert(1)', '//other', './..', 'local', '', 'http://user@host']) {
    api.storage.setItem(key, bad)
    assert.equal(api.currentDataBase(), './data')
    assert.equal(api.usingExternalData(), false)
  }
})

test('normalized bundled directory never activates the external banner', () => {
  assert.equal(setup('./data///').usingExternalData(), false)
})

test('relative root stays valid across persistence', () => {
  assert.equal(setup(undefined, '?data=./').dataUrl('/file.json'), './file.json')
})

test('resource paths precede the query and fragment of a URL base', () => {
  const api = setup('https://example.org/data/?v=2#part')
  assert.equal(api.dataUrl('/file.json'), 'https://example.org/data/file.json?v=2#part')
})

test('storage access blocked by browser falls back without throwing', () => {
  const api = load({ location: { search: '?data=./archive' }, get localStorage() { throw Error('blocked') } })
  assert.equal(api.dataUrl('file.json'), './data/file.json')
  assert.doesNotThrow(api.resetDataBase)
})

test('failed writes do not prevent module initialization or reset', () => {
  const denied = () => { throw Error('denied') }
  const storage = { getItem: () => null, setItem: denied, removeItem: denied }
  const api = load({ location: { search: '?data=./archive' }, localStorage: storage })
  assert.doesNotThrow(() => api.applyDataOverride('?data=local', storage))
  assert.equal(api.usingExternalData(), false)
})
