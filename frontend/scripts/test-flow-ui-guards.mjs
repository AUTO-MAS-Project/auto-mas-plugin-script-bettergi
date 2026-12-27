import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

const source = name => readFileSync(new URL(`../src/features/user/${name}`, import.meta.url), 'utf8')

test('流程卡片开关不把 Ant Switch 的 checked 值当原生事件调用 stopPropagation', () => {
  const flows = source('FlowSettings.vue')
  assert.ok(!flows.includes('@click.stop'))
})

test('四个流程提示已移除且实际顺序位于日常流程正文首行', () => {
  const flows = source('FlowSettings.vue')
  for (const key of [
    'bettergiFlowStaminaHint',
    'bettergiFlowResinTaskHint',
    'bettergiFlowDailyRewardsHint',
    'bettergiFlowFreeHint',
  ]) {
    assert.ok(!flows.includes(`t('${key}')`), key)
  }
  const dailyStart = flows.indexOf('id="bgi-flow-daily"')
  const preview = flows.indexOf('class="bgi-daily-preview"')
  const firstSection = flows.indexOf('<!-- 2.1 体力作战', dailyStart)
  assert.ok(dailyStart >= 0 && preview > dailyStart && preview < firstSection)
})

test('队伍放大不移动 Vue 节点，保持同一表格实例', () => {
  const team = source('TeamSettings.vue')
  assert.ok(!team.includes('<Teleport'))
  assert.ok(!team.includes('teamZoomBody'))
  assert.match(team, /class="bgi-team-zoom-host"/)
  assert.match(team, /\.bgi-team-zoom-host\.is-zoomed\s*\{[\s\S]*position:\s*fixed/)
  assert.match(team, /class="bgi-team-zoom-button"[\s\S]*?teamZoomOpen = true/)
  assert.match(team, /\.bgi-team-zoom-button\s*\{\s*margin-left:\s*auto;/)
})

test('任务放大按钮与标签页同行并位于标签栏最右，不再占独立一行', () => {
  const pane = source('GroupSettingsPane.vue')
  assert.ok(!pane.includes('bettergi-settings-bar'))
  assert.match(pane, /<template #rightExtra>[\s\S]*?emit\('zoom'\)[\s\S]*?<\/template>/)
})

const FLOW_LOCALES = ['de-DE', 'en-US', 'ja-JP', 'sv-SE', 'zh-CN', 'zh-TW']
const flowEditorPrefix = 'plugins.bettergi_adapter.panel.editor.'
const flowLocale = locale =>
  JSON.parse(
    readFileSync(
      new URL(`../../src/bettergi_adapter/i18n/${locale}.json`, import.meta.url),
      'utf8'
    )
  )

test('流程设置提示不再指向已移除的旧队列入口', () => {
  for (const locale of FLOW_LOCALES) {
    const desc = flowLocale(locale)[`${flowEditorPrefix}bettergiFlowSettingsNoticeDesc`]
    assert.ok(desc, locale)
    assert.doesNotMatch(desc, /旧队列|舊佇列|legacy queue|alte Warteschlange|旧キュー|gamla kön/i, locale)
  }
})

test('日文体力作战不再使用「兵力」', () => {
  const ja = flowLocale('ja-JP')
  const flowValues = Object.entries(ja)
    .filter(([key]) => key.includes('.bettergiFlow'))
    .map(([, value]) => String(value))
  assert.ok(flowValues.some(value => value.includes('体力作戦')))
  assert.ok(flowValues.every(value => !value.includes('兵力')))
})

test('流程队列的移除提示使用当前流程名称而不是一条龙', () => {
  const pane = source('FlowQueuePane.vue')
  assert.match(pane, /bettergiFlowRemoveTitle/)
  assert.match(pane, /bettergiFlowRemoveContent/)
  assert.match(pane, /bettergiFlowMultiRemoveTitle/)
  assert.match(pane, /bettergiFlowMultiRemoveContent/)
  assert.ok(!pane.includes("t('bettergiRemoveFromDragonTitle')"))
  assert.ok(!pane.includes("t('bettergiRemoveFromDragonContent')"))
  assert.ok(!pane.includes("t('bettergiMultiRemoveContent')"))
  const list = source('DragonQueueList.vue')
  assert.match(list, /removeLabel \|\| t\('bettergiRemoveFromDragonTitle'\)/)
  for (const locale of FLOW_LOCALES) {
    const table = flowLocale(locale)
    for (const key of [
      'bettergiFlowRemoveTitle',
      'bettergiFlowRemoveContent',
      'bettergiFlowMultiRemoveTitle',
      'bettergiFlowMultiRemoveContent',
    ]) {
      assert.match(table[`${flowEditorPrefix}${key}`], /\{flow\}/, `${locale}:${key}`)
    }
  }
})
