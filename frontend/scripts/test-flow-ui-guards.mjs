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
