import assert from 'node:assert/strict'
import { test } from 'node:test'
import { fileURLToPath } from 'node:url'
import { build } from 'vite'
import vue from '@vitejs/plugin-vue'
import { Window } from 'happy-dom'

const path = relative => fileURLToPath(new URL(relative, import.meta.url))
const aliases = Object.fromEntries(
  ['host', 'ui', 'blocks', 'controls'].map(name => ['@auto-mas/' + name, path('../preview/stubs/' + name + '.ts')])
)
const result = await build({
  configFile: false,
  root: path('../'),
  plugins: [vue()],
  resolve: { alias: aliases },
  define: { 'process.env.NODE_ENV': JSON.stringify('production') },
  build: {
    lib: { entry: path('./fixtures/boss-consumers.ts'), name: 'BossConsumerTest', formats: ['iife'] },
    write: false,
    minify: false,
    modulePreload: false,
    reportCompressedSize: false,
  },
  logLevel: 'error',
})
const bundle = (Array.isArray(result) ? result[0] : result).output.find(item => item.type === 'chunk').code
async function until(read, description) {
  const deadline = Date.now() + 4000
  let value
  while (!(value = read())) {
    if (Date.now() >= deadline) assert.fail('Timed out waiting for ' + description)
    await new Promise(resolve => setTimeout(resolve, 16))
  }
  return value
}

async function mount(scene, callback) {
  const window = new Window({
    url: 'http://localhost/?scene=' + scene,
    // Execute solely the checked-out fixture and locally built bundle.
    settings: { enableJavaScriptEvaluation: true },
  })
  window.document.body.innerHTML = '<div id="app"></div>'
  const errors = []
  window.console.error = (...args) => {
    // Antd's CSS-in-JS style injection requires a complete browser CSSOM. That is
    // outside this DOM contract test; do not suppress other runtime exceptions.
    const detail = args.map(String).join(' ')
    if (!/Cannot read properties of undefined \(reading ['"](?:&|\[class\^=)/.test(detail)) errors.push(detail)
  }
  window.matchMedia = () => ({
    matches: false, addListener() {}, removeListener() {}, addEventListener() {}, removeEventListener() {},
  })
  const qa = selector => [...window.document.querySelectorAll(selector)]
  const q = selector => window.document.querySelector(selector)
  const clickText = async (selector, label) => {
    const element = await until(() => qa(selector).find(item => item.textContent.trim() === label), label)
    element.click()
  }
  const change = (select, value) => {
    assert.ok(select)
    assert.ok([...select.options].some(option => option.value === value))
    select.value = value
    select.dispatchEvent(new window.Event('change', { bubbles: true }))
  }
  try {
    window.eval(bundle)
    await callback({ window, qa, q, clickText, change })
    assert.deepEqual(errors, [])
  } finally {
    await window.happyDOM.close()
  }
}

test('boss popup displays English labels but writes native and custom boss names', async () => {
  await mount('boss', async ({ window, qa, clickText }) => {
    const fieldButton = () => qa('.ant-form-item')
      .find(el => el.querySelector('label')?.textContent.trim() === 'Select a boss')
      ?.querySelector('.bgi-picker-hit')
    ;(await until(fieldButton, 'boss picker field')).click()
    await clickText('.bgi-picker-item', 'Mondstadt')
    await clickText('.bgi-picker-item', 'Cryo Regisvine – Mondstadt')
    await until(() => window.writes.length, 'boss field update')
    assert.deepEqual(JSON.parse(JSON.stringify(window.writes)), [{ key: 'AutoBossName', value: '急冻树' }])
    ;(await until(fieldButton, 'boss picker field')).click()
    await clickText('.bgi-picker-item', '自制地区')
    await clickText('.bgi-picker-item', '自制首领-自制地区')
    await until(() => window.writes.length === 2, 'custom boss field update')
    assert.deepEqual(JSON.parse(JSON.stringify(window.writes)), [
      { key: 'AutoBossName', value: '急冻树' },
      { key: 'AutoBossName', value: '自制首领' },
    ])
  })
})

test('team boss condition displays the same labels and saves changed native values', async () => {
  await mount('team', async ({ window, q, qa, clickText, change }) => {
    await until(() => q('.bgi-team-scene-tag'), 'saved team scene tags')
    const tags = qa('.bgi-team-scene-tag').map(item => item.textContent.trim())
    assert.ok(tags.includes('Cryo Regisvine – Mondstadt'))
    assert.ok(tags.includes('自制首领-自制地区'))
    // 通用队伍现在也有自己的编辑/复制按钮；此处要打开的是首支自定义队伍。
    q('.bgi-team-row:not(.bgi-team-row--default) .bgi-team-actions button').click()
    await clickText('.ant-tabs-tab-btn', 'Auto Boss')
    const selectWith = (value, label, current) => qa('select').find(select =>
      select.value === current && [...select.options].some(option => option.value === value && option.textContent === label))
    // Change the first condition from a custom region to Mondstadt, then from empty to Cryo Regisvine.
    change(await until(() => selectWith('蒙德', 'Mondstadt', '自制地区'), 'region options'), '蒙德')
    change(await until(() => selectWith('急冻树', 'Cryo Regisvine – Mondstadt', ''), 'boss options'), '急冻树')
    q('.ant-modal-footer .ant-btn-primary').click()
    await until(() => window.writes.length, 'team save')
    assert.equal(window.writes.length, 1)
    const saved = window.writes[0].find(item => item.group === 'one_dragon' && item.field === 'teams')
    assert.deepEqual(JSON.parse(saved.value)[0].scenes.boss, [
      { region: '蒙德', boss: '急冻树' },
      { region: '蒙德', boss: '急冻树' },
      { region: '自制地区', boss: '自制首领' },
    ])
  })
})
