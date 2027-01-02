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

test('真实周表下拉：继承秘境下旧奖励可重选，继承与0可往返且不写死当天秘境', async () => {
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
    await until(() => rows().length >= 8, 'weekly reward selects')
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
    // 周一行秘境留空但继承默认行的荒坠；奖励控件必须启用并按实际生效秘境给出候选。
    assert.equal(window.domainState().MondayDomainName, '')
    assert.equal(mondaySelect.disabled, false)
    assert.equal(mondaySelect.value, '__mas_reward_needs_confirm__')
    assert.deepEqual(options(mondaySelect), [
      ['', 'Inherit from default row'],
      ['0', 'Default (no specific reward)'],
      ['__mas_reward_needs_confirm__', 'Please select the reward again'],
      ['「慈爱」的哲学', 'Philosophies of Charity'],
      ['「坚忍」的哲学', 'Philosophies of Fortitude'],
      ['「荣光」的哲学', 'Philosophies of Glory'],
    ])
    assert.equal(window.domainState().MondaySelectedValue, '0')
    assert.equal(window.domainState().MondaySelectedReward, '__mas_reward_needs_confirm__')

    // 重新选择具体奖励：只写当天的奖励字段，不把继承的 MondayDomainName 改成显式值。
    mondaySelect.value = '「坚忍」的哲学'
    mondaySelect.dispatchEvent(new window.Event('change', { bubbles: true }))
    await until(() => window.writes.length === 1, 'reselect reward save')
    assert.deepEqual(JSON.parse(JSON.stringify(window.writes[0])), {
      key: 'MondaySelectedValue',
      value: '2',
      related: { MondaySelectedReward: '「坚忍」的哲学' },
    })
    assert.equal(window.domainState().MondaySelectedValue, '2')
    assert.equal(window.domainState().MondaySelectedReward, '「坚忍」的哲学')
    assert.equal(window.domainState().MondayDomainName, '')
    window.reopenDomain()
    await until(() => rows()[1]?.querySelector('select')?.value === '「坚忍」的哲学', 'reselect reopen')
    assert.equal(rows()[1].querySelector('select').selectedOptions[0].textContent.trim(), 'Philosophies of Fortitude')
    assert.equal(window.domainState().MondayDomainName, '')

    // 明确选择“不指定奖励”保存为 0，而不是空串。
    const explicit = rows()[1].querySelector('select')
    explicit.value = '0'
    explicit.dispatchEvent(new window.Event('change', { bubbles: true }))
    await until(() => window.writes.length === 2, 'explicit default save')
    assert.deepEqual(JSON.parse(JSON.stringify(window.writes[1])), {
      key: 'MondaySelectedValue',
      value: '0',
      related: { MondaySelectedReward: '' },
    })
    assert.equal(window.domainState().MondayDomainName, '')
    window.reopenDomain()
    await until(() => rows()[1]?.querySelector('select')?.value === '0', 'explicit default reopen')
    assert.equal(rows()[1].querySelector('select').selectedOptions[0].textContent.trim(), 'Default (no specific reward)')

    // 恢复“继承默认行”保存为空串，重开后回显仍是继承，且当天秘境始终没有被写死。
    const inherit = rows()[1].querySelector('select')
    inherit.value = ''
    inherit.dispatchEvent(new window.Event('change', { bubbles: true }))
    await until(() => window.writes.length === 3, 'inherit save')
    assert.deepEqual(JSON.parse(JSON.stringify(window.writes[2])), {
      key: 'MondaySelectedValue',
      value: '',
      related: { MondaySelectedReward: '' },
    })
    assert.equal(window.domainState().MondaySelectedValue, '')
    assert.equal(window.domainState().MondayDomainName, '')
    window.reopenDomain()
    await until(() => rows()[1]?.querySelector('select')?.value === '', 'inherit reopen')
    assert.equal(rows()[1].querySelector('select').selectedOptions[0].textContent.trim(), 'Inherit from default row')

    const pause = () => new Promise(resolve => setTimeout(resolve, 50))
    const openMondayPicker = async () => {
      // 同一行先有策略选择器，取最后一个才是秘境选择器。
      const hits = [...rows()[1].querySelectorAll('.bgi-picker-hit')]
      const trigger = hits[hits.length - 1]
      trigger.click()
      await until(
        () => qa('.bgi-picker-item').some(item => item.textContent.includes('Relics of the Fallen Grace')),
        'Monday domain picker choices'
      )
    }
    const confirmPicker = () => window.document.querySelector('.ant-modal-footer .ant-btn-primary').click()

    // 弹窗动作一：旧奖励待确认时只打开弹窗、不碰奖励直接确定，不保存也不清标记。
    window.resetDomain()
    await until(() => rows()[1]?.querySelector('select')?.value === '__mas_reward_needs_confirm__', 'reset pending reward')
    await openMondayPicker()
    const activePickerLabels = () => qa('.bgi-picker-item.active').map(item => item.textContent.trim())
    assert.ok(activePickerLabels().includes('Please select the reward again'))
    assert.equal(activePickerLabels().includes('Default (no specific reward)'), false)
    assert.equal(activePickerLabels().includes('Inherit from default row'), false)
    confirmPicker()
    await pause()
    assert.equal(window.writes.length, 0)
    assert.equal(window.domainState().MondayDomainName, '')
    assert.equal(window.domainState().MondaySelectedValue, '0')
    assert.equal(window.domainState().MondaySelectedReward, '__mas_reward_needs_confirm__')

    // 弹窗动作二：主动点选与继承值同名的秘境也要固定；没碰奖励则保留待确认状态。
    await openMondayPicker()
    const sameDomain = qa('.bgi-picker-item').find(item => item.textContent.includes('Relics of the Fallen Grace'))
    sameDomain.click()
    confirmPicker()
    await until(() => window.writes.length === 1, 'pin same inherited domain')
    assert.deepEqual(JSON.parse(JSON.stringify(window.writes[0])), {
      key: 'MondayDomainName',
      value: '荒坠的圣迹',
      related: {},
    })
    assert.equal(window.domainState().MondayDomainName, '荒坠的圣迹')
    assert.equal(window.domainState().MondaySelectedValue, '0')
    assert.equal(window.domainState().MondaySelectedReward, '__mas_reward_needs_confirm__')
    assert.deepEqual(errors, [])
  } finally {
    await window.happyDOM.close()
  }
})
