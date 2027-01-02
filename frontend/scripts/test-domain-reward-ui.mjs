import assert from 'node:assert/strict'
import { test } from 'node:test'
import { fileURLToPath } from 'node:url'
import { build } from 'vite'
import vue from '@vitejs/plugin-vue'
import { Window } from 'happy-dom'

const path = relative => fileURLToPath(new URL(relative, import.meta.url))
const aliases = Object.fromEntries(
  ['host', 'ui', 'blocks', 'controls'].map(name => [
    '@auto-mas/' + name,
    path('../preview/stubs/' + name + '.ts'),
  ])
)
const result = await build({
  configFile: false,
  root: path('../'),
  plugins: [vue()],
  resolve: { alias: aliases },
  define: { 'process.env.NODE_ENV': JSON.stringify('production') },
  build: {
    lib: {
      entry: path('./fixtures/domain-reward-inherit.ts'),
      name: 'DomainRewardInheritTest',
      formats: ['iife'],
    },
    write: false,
    minify: false,
    modulePreload: false,
    reportCompressedSize: false,
  },
  logLevel: 'error',
})
const bundle = (Array.isArray(result) ? result[0] : result).output.find(
  item => item.type === 'chunk'
).code

async function until(read, description) {
  const deadline = Date.now() + 5000
  let value
  while (!(value = read())) {
    if (Date.now() >= deadline) assert.fail('Timed out waiting for ' + description)
    await new Promise(resolve => setTimeout(resolve, 16))
  }
  return value
}

test('真实周表下拉：继承默认行→明确默认0→恢复继承，保存重开回显一致', async () => {
  const window = new Window({
    url: 'http://localhost/',
    settings: { enableJavaScriptEvaluation: true },
  })
  window.document.body.innerHTML = '<div id="app"></div>'
  window.matchMedia = () => ({
    matches: false,
    addListener() {},
    removeListener() {},
    addEventListener() {},
    removeEventListener() {},
  })
  const errors = []
  window.console.error = (...args) => {
    const detail = args.map(String).join(' ')
    if (!/Cannot read properties of undefined \(reading ['"](?:&|\[class\^=)/.test(detail)) {
      errors.push(detail)
    }
  }
  const qa = selector => [...window.document.querySelectorAll(selector)]
  try {
    window.eval(bundle)
    const tab = await until(
      () => qa('.ant-tabs-tab-btn').find(item => item.textContent.trim() === 'Weekly domains'),
      'weekly domains tab'
    )
    tab.click()
    // 每日与每周两张表都常驻 DOM；周表有默认行 + 七行，按行数取真实的每周表。
    const rows = () => qa('.bettergi-weekly-table')
      .map(table => [...table.querySelectorAll('tbody tr')].filter(row => row.querySelector('select')))
      .find(list => list.length >= 8) ?? []
    await until(
      () => rows().some(row => row.querySelector('select')?.value === ''),
      'weekly reward selects'
    )
    const defaultSelect = await until(() => rows()[0]?.querySelector('select'), 'default row reward')
    const mondaySelect = await until(() => rows()[1]?.querySelector('select'), 'Monday row reward')

    const options = select => [...select.options].map(option => [option.value, option.textContent.trim()])
    // 默认行与每日行没有“继承默认行”语义。
    assert.deepEqual(options(defaultSelect), [
      ['0', 'Default'],
      ['「慈爱」的哲学', 'Philosophies of Charity'],
      ['「坚忍」的哲学', 'Philosophies of Fortitude'],
      ['「荣光」的哲学', 'Philosophies of Glory'],
    ])
    assert.equal(defaultSelect.value, '「荣光」的哲学')
    // 周一行留空回显为继承，和明确“不指定奖励”的 0 是两个选项。
    assert.equal(mondaySelect.value, '')
    assert.deepEqual(options(mondaySelect).slice(0, 2), [
      ['', 'Inherit from default row'],
      ['0', 'Default (no specific reward)'],
    ])
    assert.deepEqual(window.domainState().MondaySelectedValue, '')
    assert.deepEqual(window.domainState().MondaySelectedReward, '')

    mondaySelect.value = '0'
    mondaySelect.dispatchEvent(new window.Event('change', { bubbles: true }))
    await until(() => window.writes.length === 1, 'explicit default save')
    assert.deepEqual(JSON.parse(JSON.stringify(window.writes[0])), {
      key: 'MondaySelectedValue',
      value: '0',
      related: { MondaySelectedReward: '' },
    })
    assert.equal(window.domainState().MondaySelectedValue, '0')
    window.reopenDomain()
    await until(() => rows()[1]?.querySelector('select')?.value === '0', 'explicit default reopen')

    const reopened = rows()[1].querySelector('select')
    reopened.value = ''
    reopened.dispatchEvent(new window.Event('change', { bubbles: true }))
    await until(() => window.writes.length === 2, 'inherit save')
    assert.deepEqual(JSON.parse(JSON.stringify(window.writes[1])), {
      key: 'MondaySelectedValue',
      value: '',
      related: { MondaySelectedReward: '' },
    })
    assert.equal(window.domainState().MondaySelectedValue, '')
    window.reopenDomain()
    await until(() => rows()[1]?.querySelector('select')?.value === '', 'inherit reopen')
    assert.equal(rows()[1].querySelector('select').selectedOptions[0].textContent.trim(), 'Inherit from default row')
    assert.deepEqual(errors, [])
  } finally {
    await window.happyDOM.close()
  }
})
