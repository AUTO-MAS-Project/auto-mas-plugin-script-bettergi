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
      entry: path('./fixtures/narrow-mode.ts'),
      name: 'NarrowModeTest',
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

test('三份真实队列各自单选展开，再次点击收回，子控件不误触', async () => {
  const window = new Window({
    url: 'http://localhost/',
    settings: {
      enableJavaScriptEvaluation: true,
      suppressInsecureJavaScriptEnvironmentWarning: true,
    },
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
  const pane = id => window.document.querySelector(`[data-pane="${id}"]`)
  const rows = id => [...pane(id).querySelectorAll('.group-row')]
  const row = (id, label) => rows(id).find(item => item.textContent.includes(label))
  const details = id => [...pane(id).querySelectorAll('.probe-detail')]
  try {
    window.eval(bundle)
    await until(() => rows('stamina').length === 2, 'stamina rows')
    assert.equal(rows('freeBefore').length, 2)
    assert.equal(rows('free').length, 2)
    assert.equal(pane('stamina').querySelectorAll('.group-row-disclosure').length, 2)

    // A 展开，详情就在 A 自己的卡片包裹内，而不是队列末尾。
    row('stamina', 'stamina-a').click()
    await until(() => details('stamina').length === 1, 'A detail')
    assert.ok(row('stamina', 'stamina-a').querySelector('.group-row-disclosure').classList.contains('is-open'))
    assert.equal(row('stamina', 'stamina-a').getAttribute('aria-expanded'), 'true')
    assert.equal(
      row('stamina', 'stamina-a').closest('.group-row-item').querySelector('.probe-detail')
        .textContent,
      'detail:stamina-a'
    )

    // 点 B：A 收回、B 打开，展开项唯一。
    row('stamina', 'stamina-b').click()
    await until(
      () =>
        details('stamina').length === 1 && details('stamina')[0].textContent === 'detail:stamina-b',
      'B replaces A'
    )
    assert.ok(!row('stamina', 'stamina-a').querySelector('.group-row-disclosure').classList.contains('is-open'))
    assert.ok(row('stamina', 'stamina-b').querySelector('.group-row-disclosure').classList.contains('is-open'))
    assert.equal(row('stamina', 'stamina-b').closest('.group-row-item').querySelector('.probe-detail').textContent, 'detail:stamina-b')

    // 再点 B 向上收回；选中身份可以保留，但详情不再显示。
    row('stamina', 'stamina-b').click()
    await until(() => details('stamina').length === 0, 'B collapses')
    assert.notEqual(window.selected.stamina.value, null)

    // Ctrl 多选和启停开关都不是普通单击，不改变当前展开项。
    row('stamina', 'stamina-a').click()
    await until(() => details('stamina').length === 1, 'A reopened')
    row('stamina', 'stamina-b').dispatchEvent(
      new window.MouseEvent('click', { bubbles: true, ctrlKey: true })
    )
    assert.equal(details('stamina').length, 1)
    assert.equal(details('stamina')[0].textContent, 'detail:stamina-a')
    row('stamina', 'stamina-b').querySelector('.group-row-capsule').click()
    await until(
      () => row('stamina', 'stamina-b').querySelector('.group-row-capsule').getAttribute('aria-checked') === 'false',
      'B toggled independently'
    )
    assert.equal(details('stamina').length, 1)
    assert.equal(details('stamina')[0].textContent, 'detail:stamina-a')

    // 三份队列互不串选：每份各开一项，再在中间队列切换也只影响它自己。
    row('freeBefore', 'before-a').click()
    row('free', 'after-a').click()
    await until(
      () => details('freeBefore').length === 1 && details('free').length === 1 && details('stamina').length === 1,
      'three independent details'
    )
    row('freeBefore', 'before-b').click()
    await until(
      () => details('freeBefore').length === 1 && details('freeBefore')[0].textContent === 'detail:before-b',
      'before-b replaces before-a'
    )
    assert.equal(details('stamina')[0].textContent, 'detail:stamina-a')
    assert.equal(details('free')[0].textContent, 'detail:after-a')

    // 关闭开关清除全部内联详情；重新开启只恢复宽屏已选中的上下文。
    window.inlineMode.value = false
    await until(() => details('stamina').length + details('freeBefore').length + details('free').length === 0, 'all details cleared')
    assert.equal(window.document.querySelectorAll('.probe-detail').length, 0)
    assert.equal(window.document.querySelectorAll('.group-row-disclosure').length, 0)
    window.inlineMode.value = true
    await until(
      () =>
        details('stamina').some(item => item.textContent === 'detail:stamina-a') &&
        details('freeBefore').some(item => item.textContent === 'detail:before-b') &&
        details('free').some(item => item.textContent === 'detail:after-a'),
      'selection context restored on re-enable'
    )
    assert.deepEqual(errors, [])
  } finally {
    await window.happyDOM.close()
  }
})
