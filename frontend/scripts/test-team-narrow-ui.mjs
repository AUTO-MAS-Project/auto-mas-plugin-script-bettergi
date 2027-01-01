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
      entry: path('./fixtures/team-narrow.ts'),
      name: 'TeamNarrowTest',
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

async function until(read, description, timeout = 4000) {
  const deadline = Date.now() + timeout
  let value
  while (!(value = read())) {
    if (Date.now() >= deadline) assert.fail('Timed out waiting for ' + description)
    await new Promise(resolve => setTimeout(resolve, 16))
  }
  return value
}

test('队伍卡片独立开关、只读信息、更多操作、通用编辑与统一删除确认', async () => {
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
  const cards = () => qa('.bgi-team-card')
  const generalCard = () => q('.bgi-team-card--default')
  const customCard = name =>
    cards().find(
      card =>
        !card.classList.contains('bgi-team-card--default') &&
        card.querySelector('.bgi-team-card-name')?.textContent.trim() === name
    )
  const teamSwitch = () => q('.bgi-team-narrow-setting .ant-switch')
  const visibleModal = () =>
    qa('.ant-modal-wrap').find(wrap => window.getComputedStyle(wrap).display !== 'none')
  const api = () => window.teamTest
  const savedChange = () => api().saves.at(-1)
  const plain = value => JSON.parse(JSON.stringify(value))

  try {
    window.eval(bundle)
    await until(() => qa('.bgi-team-row').length === 3, 'wide table with default and two teams')
    assert.equal(q('.bgi-team-narrow-setting').textContent.trim(), '窄屏模式')
    assert.equal(teamSwitch().getAttribute('aria-checked'), 'false')
    assert.equal(qa('.bgi-team-card').length, 0)
    assert.ok(
      q('.bgi-team-toolbar-right').lastElementChild.classList.contains('bgi-team-zoom-button'),
      'zoom stays at the far right'
    )
    assert.equal(
      q('.bgi-team-narrow-setting').nextElementSibling.classList.contains('bgi-team-zoom-button'),
      true,
      'team narrow switch is immediately left of zoom'
    )
    const toolbarButtons = () =>
      [...q('.bgi-team-toolbar').children].filter(button => button.tagName === 'BUTTON')
    const toolbarLabels = () =>
      toolbarButtons().map(button => button.textContent.replace(/\s/g, ''))
    assert.deepEqual(toolbarLabels(), ['添加队伍', '高级策略管理', '打开策略目录'])

    // 工具栏的管理入口打开同一个高级策略弹窗，不绑定具体队伍。
    toolbarButtons()[1].click()
    const advancedModal = await until(() => visibleModal(), 'advanced strategy modal opens from toolbar')
    assert.equal(advancedModal.querySelector('.ant-modal-title').textContent.trim(), '高级策略')
    assert.ok(advancedModal.querySelector('.bgi-adv-create'))
    const advancedCancel = [...advancedModal.querySelectorAll('.ant-modal-footer button')].find(button =>
      button.textContent.replace(/\s/g, '').includes('取消')
    )
    advancedCancel.click()
    await until(() => !visibleModal(), 'advanced strategy modal closes')

    // 独立本地偏好；开启后手动模式只切队伍配置，不写流程列表的键。
    teamSwitch().click()
    await until(() => teamSwitch().getAttribute('aria-checked') === 'true', 'team switch on')
    assert.equal(window.localStorage.getItem('bettergi-adapter.narrow-team-mode'), '1')
    assert.equal(window.localStorage.getItem('bettergi-adapter.narrow-screen-mode'), null)
    assert.equal(qa('.bgi-team-table').length, 0)
    assert.equal(cards().length, 3)

    // 添加队伍仍打开原有 920px 弹窗，不生成窄屏专用版本。
    q('.bgi-team-toolbar > .ant-btn-primary').click()
    const addModal = await until(() => visibleModal(), 'add team opens shared modal in narrow mode')
    assert.equal(addModal.querySelector('.ant-modal-title').textContent.trim(), '添加队伍')
    assert.equal(addModal.querySelector('.ant-modal').style.width, '920px')
    assert.ok(!addModal.classList.contains('bgi-team-edit-modal--narrow'))
    assert.equal(addModal.querySelectorAll('.bgi-condition-row.is-narrow').length, 0)
    const addCancel = [...addModal.querySelectorAll('.ant-modal-footer button')].find(button =>
      button.textContent.replace(/\s/g, '').includes('取消')
    )
    addCancel.click()
    await until(() => !visibleModal(), 'add team modal closes')

    // 卡片展示名称、启用状态、策略、高级策略、备注和两行六个真实场景标签。
    const first = customCard('那维莱特速刷队')
    assert.ok(first)
    assert.ok(first.textContent.includes('钟离-那维莱特-万叶-希诺宁'))
    assert.ok(first.textContent.includes('默认高级策略'))
    assert.ok(first.textContent.includes('队伍不齐时手动处理'))
    assert.equal(first.querySelectorAll('input,select,textarea,[contenteditable="true"]').length, 0)
    assert.equal(first.querySelector('.bgi-team-card-value').textContent.trim(), '钟离-那维莱特-万叶-希诺宁')
    const firstTags = [...first.querySelectorAll('.bgi-team-card-tags .bgi-team-scene-tag')]
    assert.equal(firstTags.length, 6, 'six actual scene tags fit in three columns and two rows')
    assert.ok(firstTags.every(tag => !tag.textContent.trim().startsWith('+')))
    assert.match(firstTags[0].getAttribute('title'), /无妄引咎密宫/)
    const overflow = first.querySelector('.bgi-team-card-overflow')
    assert.equal(overflow.textContent.trim(), '+2')
    assert.ok(overflow.getAttribute('title').includes('无相之岩'))
    assert.ok(overflow.getAttribute('title').includes('急冻树'))
    assert.ok(first.querySelector('.bgi-team-card-name').closest('.bgi-team-card-drag-area'))
    assert.equal(generalCard().querySelector('.bgi-team-card-name').closest('.bgi-team-drag'), null)

    const inactive = customCard('已停用的地脉队')
    assert.ok(inactive.classList.contains('is-inactive'))
    assert.equal(inactive.querySelector('.bgi-team-card-note'), null)
    assert.equal(inactive.querySelector('.ant-switch').getAttribute('aria-checked'), 'false')

    // 卡片内启停是独立快捷控件：直接落库，不抢占正文点击去打开弹窗。
    first.querySelector('.ant-switch').click()
    await until(() => api().currentTeams()[0].enabled === false, 'card switch disables team')
    assert.equal(visibleModal(), undefined)
    customCard('那维莱特速刷队').querySelector('.ant-switch').click()
    await until(() => api().currentTeams()[0].enabled === true, 'card switch re-enables team')
    assert.equal(visibleModal(), undefined)

    // 左上 2/3 的拖拽区同时包含队名；未拖动时单击队名仍然打开原有编辑弹窗。
    customCard('那维莱特速刷队').querySelector('.bgi-team-card-name').click()
    const editModal = await until(() => visibleModal(), 'edit modal opens from card body')
    assert.equal(editModal.querySelector('.ant-modal-title').textContent.trim(), '编辑队伍')
    assert.equal(editModal.querySelector('.ant-modal').style.width, '920px')
    assert.ok(!editModal.classList.contains('bgi-team-edit-modal--narrow'))
    assert.equal(editModal.querySelectorAll('.bgi-condition-row.is-narrow').length, 0)
    const editValues = [...editModal.querySelectorAll('input')].map(input => input.value)
    assert.ok(editValues.includes('那维莱特速刷队'))
    assert.ok(editValues.includes('钟离-那维莱特-万叶-希诺宁'))
    assert.ok(editModal.querySelector('.ant-tabs'), 'custom team keeps scene tabs')
    const cancel = [...editModal.querySelectorAll('.ant-modal-footer button')].find(button =>
      button.textContent.replace(/\s/g, '').includes('取消')
    )
    cancel.click()
    await until(() => !visibleModal(), 'edit modal closes')

    // 右键正文删除先确认；取消不落库，确认后才写 teams。
    const savesBeforeDelete = api().saves.length
    api().setConfirm(false)
    const context = new window.MouseEvent('contextmenu', { bubbles: true, cancelable: true })
    inactive.dispatchEvent(context)
    assert.equal(context.defaultPrevented, true)
    await until(() => api().confirmCalls.length === 1, 'delete confirmation requested')
    assert.equal(api().confirmCalls[0].title, '删除队伍')
    assert.ok(api().confirmCalls[0].message.includes('已停用的地脉队'))
    assert.equal(api().confirmCalls[0].danger, true)
    assert.equal(api().currentTeams().length, 2)
    assert.equal(api().saves.length, savesBeforeDelete)

    api().setConfirm(true)
    inactive.dispatchEvent(
      new window.MouseEvent('contextmenu', { bubbles: true, cancelable: true })
    )
    await until(() => api().currentTeams().length === 1, 'confirmed right-click delete persists')
    assert.ok(!api().currentTeams().some(team => team.name === '已停用的地脉队'))
    assert.equal(savedChange()[0].group, 'one_dragon')
    assert.equal(savedChange()[0].field, 'teams')
    assert.equal(cards().length, 2)

    // 通用兜底卡片不可删，但可从更多菜单复制成独立自定义队伍。
    const confirmCount = api().confirmCalls.length
    generalCard().dispatchEvent(
      new window.MouseEvent('contextmenu', { bubbles: true, cancelable: true })
    )
    await new Promise(resolve => setTimeout(resolve, 30))
    assert.equal(api().confirmCalls.length, confirmCount)

    generalCard().querySelector('.bgi-team-card-more').click()
    const menuItems = await until(() => {
      const items = qa('.ant-dropdown-menu-item')
      return items.length ? items : null
    }, 'general card more menu')
    assert.deepEqual(menuItems.map(item => item.textContent.trim()), ['复制'])
    menuItems[0].click()
    await until(() => api().currentTeams().length === 2, 'general team copied')
    const copied = api().currentTeams().at(-1)
    assert.equal(copied.name, '通用主队 - 副本')
    assert.equal(copied.strategy, '根据队伍自动选择')
    assert.equal(copied.advancedStrategy, '默认高级策略')
    assert.equal(copied.note, '')
    assert.equal(copied.enabled, true)
    assert.deepEqual(plain(copied.scenes), { domain: [], leyline: [], boss: [] })
    assert.ok(customCard('通用主队 - 副本'))

    // 通用卡片可点击编辑：只回写它拥有的顶部字段，高级策略锁定、无场景编辑区。
    generalCard().click()
    const generalModal = await until(() => visibleModal(), 'general edit modal')
    assert.equal(generalModal.querySelector('.ant-modal-title').textContent.trim(), '编辑通用队伍')
    const generalInputs = [...generalModal.querySelectorAll('input')]
    assert.equal(generalInputs[0].value, '通用主队')
    assert.ok(generalInputs.some(input => input.value === '根据队伍自动选择'))
    assert.equal(generalModal.querySelector('.ant-tabs'), null)
    assert.ok(generalModal.querySelector('.ant-select-disabled'))
    const generalNameInput = generalInputs[0]
    generalNameInput.value = '通用新主队'
    generalNameInput.dispatchEvent(new window.Event('input', { bubbles: true }))
    const teamsBeforeGeneralSave = api().config.value.one_dragon.teams
    generalModal.querySelector('.ant-modal-footer .ant-btn-primary').click()
    await until(
      () => api().config.value.one_dragon.party_name === '通用新主队',
      'general team name saved through top-level field'
    )
    assert.deepEqual(plain(savedChange()), [
      { group: 'one_dragon', field: 'party_name', value: '通用新主队' },
    ])
    assert.equal(api().config.value.one_dragon.teams, teamsBeforeGeneralSave)
    await until(() => !visibleModal(), 'general edit modal closes')
    assert.ok(generalCard().textContent.includes('通用新主队'))

    // 通用队伍的策略也在同一弹窗选择，只回写 auto_boss_strategy_name。
    generalCard().click()
    const strategyEditModal = await until(() => visibleModal(), 'general team reopened')
    strategyEditModal.querySelector('.bgi-picker-hit').click()
    const strategyChoice = await until(
      () =>
        qa('.bgi-picker-item').find(item =>
          item.textContent.includes('钟离-那维莱特-万叶-希诺宁')
        ),
      'strategy picker for general team'
    )
    strategyChoice.click()
    await until(
      () =>
        [...strategyEditModal.querySelectorAll('input')].some(
          input => input.value === '钟离-那维莱特-万叶-希诺宁'
        ),
      'general strategy draft updated'
    )
    strategyEditModal.querySelector('.ant-modal-footer .ant-btn-primary').click()
    await until(
      () =>
        api().config.value.one_dragon.auto_boss_strategy_name ===
        '钟离-那维莱特-万叶-希诺宁',
      'general strategy saved through top-level field'
    )
    assert.deepEqual(plain(savedChange()), [
      {
        group: 'one_dragon',
        field: 'auto_boss_strategy_name',
        value: '钟离-那维莱特-万叶-希诺宁',
      },
    ])
    assert.equal(api().config.value.one_dragon.teams, teamsBeforeGeneralSave)
    await until(() => !visibleModal(), 'strategy edit modal closes')
    assert.ok(generalCard().textContent.includes('钟离-那维莱特-万叶-希诺宁'))

    // 关闭独立开关恢复宽屏表格，并清除本偏好记录。
    teamSwitch().click()
    await until(() => teamSwitch().getAttribute('aria-checked') === 'false', 'team switch off')
    assert.equal(q('.bgi-team-table') !== null, true)
    assert.equal(qa('.bgi-team-card').length, 0)
    assert.equal(window.localStorage.getItem('bettergi-adapter.narrow-team-mode'), null)
    assert.equal(qa('.bgi-team-row').length, 3)

    // 现有宽屏表格的删除按钮同样必须确认，取消不保存。
    const copiedRow = () =>
      qa('.bgi-team-row').find(row => row.textContent.includes('通用主队 - 副本'))
    const tableDeleteButton = () =>
      [...copiedRow().querySelectorAll('.bgi-team-actions button')].at(-1)
    api().setConfirm(false)
    const beforeTableConfirm = api().confirmCalls.length
    tableDeleteButton().click()
    await until(
      () => api().confirmCalls.length === beforeTableConfirm + 1,
      'wide table delete asks for confirmation'
    )
    assert.equal(api().currentTeams().length, 2)
    api().setConfirm(true)
    tableDeleteButton().click()
    await until(() => api().currentTeams().length === 1, 'confirmed wide table delete persists')
    assert.ok(!api().currentTeams().some(team => team.name === '通用主队 - 副本'))
    assert.equal(savedChange()[0].field, 'teams')

    // 宽屏表格的通用队伍行同样提供编辑与复制；仍不提供删除。
    const generalRow = () => q('.bgi-team-row--default')
    const generalActions = () => [...generalRow().querySelectorAll('.bgi-team-actions button')]
    assert.equal(generalActions().length, 2)
    assert.equal(generalActions()[0].getAttribute('aria-label'), '编辑通用队伍')
    assert.equal(generalActions()[1].getAttribute('aria-label'), '复制')
    generalActions()[0].click()
    const wideGeneralModal = await until(() => visibleModal(), 'wide general row edit opens modal')
    assert.equal(wideGeneralModal.querySelector('.ant-modal-title').textContent.trim(), '编辑通用队伍')
    assert.equal(wideGeneralModal.querySelector('.ant-modal').style.width, '920px')
    const wideCancel = [...wideGeneralModal.querySelectorAll('.ant-modal-footer button')].find(
      button => button.textContent.replace(/\s/g, '').includes('取消')
    )
    wideCancel.click()
    await until(() => !visibleModal(), 'wide general edit closes')

    generalActions()[1].click()
    await until(() => api().currentTeams().length === 2, 'wide general row copies team')
    const wideCopy = plain(api().currentTeams().at(-1))
    assert.equal(wideCopy.name, '通用新主队 - 副本')
    assert.equal(wideCopy.strategy, '钟离-那维莱特-万叶-希诺宁')
    assert.equal(wideCopy.advancedStrategy, '默认高级策略')
    assert.deepEqual(wideCopy.scenes, { domain: [], leyline: [], boss: [] })
    assert.equal(generalActions().length, 2)
    assert.deepEqual(errors, [])
  } finally {
    await window.happyDOM.close()
  }
})
