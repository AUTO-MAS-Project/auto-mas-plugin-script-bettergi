import assert from 'node:assert/strict'
import test from 'node:test'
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
      entry: path('./fixtures/narrow-settings.ts'),
      name: 'NarrowSettingsTest',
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
  const deadline = Date.now() + 4000
  let value
  while (!(value = read())) {
    if (Date.now() >= deadline) assert.fail('Timed out waiting for ' + description)
    await new Promise(resolve => setTimeout(resolve, 16))
  }
  return value
}

test('真实流程设置：默认关闭、本地记住、隐藏固定右栏且三份队列内联展开', async () => {
  const window = new Window({
    url: 'http://localhost/',
    settings: {
      enableJavaScriptEvaluation: true,
      suppressInsecureJavaScriptEnvironmentWarning: true,
    },
  })
  window.localStorage.clear()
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
    const detail = args.map(arg => String(arg?.stack ?? arg)).join(' ')
    if (!/Cannot read properties of undefined \(reading ['"](?:&|\[class\^=)/.test(detail)) {
      errors.push(detail)
    }
  }
  const q = selector => window.document.querySelector(selector)
  const qa = selector => [...window.document.querySelectorAll(selector)]
  const cards = () => qa('.bgi-flow-card')
  const card = name =>
    cards().find(node => node.querySelector('.bgi-flow-name')?.textContent.trim() === name)
  const rows = name => [...card(name).querySelectorAll('.group-row')]
  const inline = name => [...card(name).querySelectorAll('.bgi-inline-detail-pane')]
  const switchButton = () => q('.bgi-flow-narrow-setting .ant-switch')
  try {
    window.eval(bundle)
    await until(() => cards().length === 4, 'four real flow cards')
    assert.equal(q('.bgi-flow-narrow-label').textContent.trim(), '窄屏模式')
    assert.equal(switchButton().getAttribute('aria-checked'), 'false')
    assert.ok(!window.document.body.textContent.includes('四流程按固定顺序执行'))
    assert.ok(!window.document.body.textContent.includes('四流程后端已接入'))
    // 默认宽屏：三份队列各自保留固定右侧设置区，没有内联详情。
    assert.equal(cards().length, 4)
    assert.equal(qa('.bgi-legacy-detail-pane').length, 3)
    assert.equal(qa('.bgi-inline-detail-pane').length, 0)

    switchButton().click()
    await until(() => switchButton().getAttribute('aria-checked') === 'true', 'switch on')
    assert.equal(window.localStorage.getItem('bettergi-adapter.narrow-screen-mode'), '1')
    assert.equal(qa('.bgi-legacy-detail-pane').length, 0)
    assert.equal(qa('.bgi-legacy-split.is-narrow').length, 3)
    assert.equal(qa('.bgi-inline-detail-pane').length, 0)

    const beforeName = '自由流程（日常前）'
    const dailyName = '日常流程'
    const afterName = '自由流程（日常后）'
    rows(beforeName)[0].click()
    await until(() => inline(beforeName).length === 1, 'before first inline settings')
    assert.equal(
      inline(beforeName)[0].closest('.group-row-item'),
      rows(beforeName)[0].closest('.group-row-item')
    )

    // 展开日常外层卡片后，其体力作战可独立展开。
    card(dailyName).querySelector('.bgi-flow-toggle').click()
    rows(dailyName)[0].click()
    await until(() => inline(dailyName).length === 1, 'stamina inline settings')
    assert.equal(inline(dailyName)[0].querySelector('.bgi-flow-group-settings').closest('.group-row-item'), rows(dailyName)[0].closest('.group-row-item'))

    rows(afterName)[0].click()
    await until(() => inline(afterName).length === 1, 'after inline settings')
    assert.equal(inline(beforeName).length, 1)
    assert.equal(inline(dailyName).length, 1)

    // 日常前 A→B：只切换本队列，另外两份保持原展开项。
    rows(beforeName)[1].click()
    await until(() => {
      const open = inline(beforeName)
      const selected = card(beforeName).querySelector('.group-row-selected')
      return (
        open.length === 1 &&
        selected?.textContent.includes('before-b') &&
        open[0].closest('.group-row-item') === selected.closest('.group-row-item')
      )
    }, 'before B replaces A')
    assert.equal(inline(dailyName).length, 1)
    assert.equal(inline(afterName).length, 1)

    // 再点当前项收回；关闭开关恢复默认宽屏并移除本地记忆。
    rows(beforeName)[1].click()
    await until(() => inline(beforeName).length === 0, 'before B collapses')
    assert.equal(inline(dailyName).length, 1)
    switchButton().click()
    await until(() => switchButton().getAttribute('aria-checked') === 'false', 'switch off')
    assert.equal(window.localStorage.getItem('bettergi-adapter.narrow-screen-mode'), null)
    assert.equal(qa('.bgi-legacy-detail-pane').length, 3)
    await until(() => qa('.bgi-inline-detail-pane').length === 0, 'inline details cleared')

    // 再次开启回到窄屏；宽屏已有选中上下文在窄屏内联恢复。
    switchButton().click()
    await until(() => switchButton().getAttribute('aria-checked') === 'true', 'switch on again')
    assert.equal(window.localStorage.getItem('bettergi-adapter.narrow-screen-mode'), '1')
    await until(
      () =>
        inline(beforeName).length === 1 &&
        inline(dailyName).length === 1 &&
        inline(afterName).length === 1,
      'selected context restored'
    )
    assert.deepEqual(errors, [])
  } finally {
    await window.happyDOM.close()
  }
})
