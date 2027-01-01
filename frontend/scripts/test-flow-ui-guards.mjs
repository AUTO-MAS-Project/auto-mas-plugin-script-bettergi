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
  const firstSection = flows.indexOf('<!-- 3.1 体力作战', dailyStart)
  assert.ok(dailyStart >= 0 && preview > dailyStart && preview < firstSection)
})

test('四流程按固定顺序渲染，两段自由流程复用同一个卡片组件且各自传独立配置键', () => {
  const flows = source('FlowSettings.vue')
  const before = flows.indexOf('<!-- ② 自由流程（日常前）')
  const daily = flows.indexOf('<!-- ③ 日常流程 -->')
  const after = flows.indexOf('<!-- ④ 自由流程（日常后）')
  const activity = flows.indexOf('<!-- ① 活动流程 -->')
  assert.ok(activity >= 0 && activity < before && before < daily && daily < after)
  assert.match(flows.slice(before, daily), /<FreeFlowCard[\s\S]*?flow-key="freeBefore"[\s\S]*?:index="2"/)
  assert.match(flows.slice(daily, after), /<span class="bgi-flow-index">3<\/span>/)
  assert.match(flows.slice(after), /<FreeFlowCard[\s\S]*?flow-key="free"[\s\S]*?:index="4"/)
  // 原自由流程卡片已抽出复用；组件内左右分栏仍是左侧队列 + 右侧 ProjectEditor。
  const card = source('FreeFlowCard.vue')
  assert.match(card, /<FlowQueuePane[\s\S]*?mode="free"[\s\S]*?:flow-key="flowKey"/)
  assert.match(card, /<GroupProjects[\s\S]*?:row="selectedFreeRow"/)
  assert.match(card, /draft\[props\.flowKey\]\.enabled = value/)
  // 适配器按流程键读写 freeBefore / free 各自的 items，不再写死旧 free。
  const adapter = source('useFlowLegacyQueue.ts')
  assert.match(adapter, /options\.freeKey \?\? 'free'/)
  assert.match(adapter, /draft\[freeKey\]\.items/)
  // 日常前新增/复制/新建配置组都写入稳定独立实例键（写入 item.step，供后端读写与执行共用）。
  assert.match(adapter, /allocateFreeBeforeInstanceKey/)
  assert.ok([...adapter.matchAll(/step:\s*newFreeItemStep\(/g)].length >= 3)
  // 只允许读取旧 free 的实例键做避让；写入必须走当前流程键。
  assert.ok(!/draft\.free\.items\s*(?:=|\.push|\.splice)/.test(adapter))
  assert.ok(!adapter.includes('flows.value?.free.items'))
  // 队列面板把流程键传给适配器，并用各自流程名生成移除确认文案。
  const pane = source('FlowQueuePane.vue')
  assert.match(pane, /freeKey: props\.flowKey \?\? 'free'/)
  assert.match(pane, /bettergiFlowFreeBefore/)
})

test('六语种都有日常前/日常后自由流程名称，旧自由流程改名为日常后', () => {
  for (const locale of FLOW_LOCALES) {
    const table = flowLocale(locale)
    const before = table[`${flowEditorPrefix}bettergiFlowFreeBefore`]
    const after = table[`${flowEditorPrefix}bettergiFlowFree`]
    assert.ok(before && after, locale)
    assert.notEqual(before, after, locale)
    assert.ok(table[`${flowEditorPrefix}bettergiFlowFreeBeforeEnabled`], locale)
    assert.ok(table[`${flowEditorPrefix}bettergiFlowFreeEnabled`], locale)
  }
  const zh = flowLocale('zh-CN')
  assert.equal(zh[`${flowEditorPrefix}bettergiFlowFreeBefore`], '自由流程（日常前）')
  assert.equal(zh[`${flowEditorPrefix}bettergiFlowFree`], '自由流程（日常后）')
})

test('运行日只由自由流程的自定义配置组传入，并位于配置组项目标签页', () => {
  const editor = source('ProjectEditor.vue')
  const card = source('FreeFlowCard.vue')
  const wrapper = source('GroupProjects.vue')
  const projectsTab = editor.indexOf('key="projects"')
  const weekdayPanel = editor.indexOf('class="bgi-free-weekdays"')
  const toolbar = editor.indexOf('class="bgi-project-toolbar"')
  assert.ok(projectsTab >= 0 && weekdayPanel > projectsTab && weekdayPanel < toolbar)
  assert.match(editor, /v-if="weekdays" class="bgi-free-weekdays"/)
  assert.match(editor, /<a-checkbox-group[\s\S]*?:value="weekdays"[\s\S]*?:disabled="disabled"/)
  // 空数组也是合法值，change 不能以 truthy 判断；全不选仍会规范化并通知父级。
  assert.match(editor, /if \(Array\.isArray\(values\)\) emit\('update:weekdays', normalizeRunWeekdays\(values\)\)/)
  assert.match(card, /isFreeGroupKind\(item\.kind\) \? freeRunWeekdays\(item\) : undefined/)
  assert.match(card, /:weekdays="weekdaysForItem\(selectedFree\)"/)
  assert.match(card, /:weekdays="weekdaysForItem\(item\)"[\s\S]*?@update:weekdays=/)
  assert.match(card, /target\.runWeekdays = normalizeRunWeekdays\(days\)/)
  assert.match(wrapper, /:weekdays="weekdays"[\s\S]*?@update:weekdays="emit\('update:weekdays', \$event\)"/)
  for (const name of ['FlowSettings.vue', 'UserPanel.vue', 'GroupSettings.vue']) {
    assert.ok(!source(name).includes('update:weekdays'), name)
  }
})

test('队伍放大不移动 Vue 节点，保持同一表格实例', () => {
  const team = source('TeamSettings.vue')
  assert.ok(!team.includes('<Teleport'))
  assert.ok(!team.includes('teamZoomBody'))
  assert.match(team, /class="bgi-team-zoom-host"/)
  assert.match(team, /\.bgi-team-zoom-host\.is-zoomed\s*\{[\s\S]*position:\s*fixed/)
  assert.match(team, /class="bgi-team-zoom-button"[\s\S]*?teamZoomOpen = true/)
  // 右侧控件组整体靠右，窄屏开关紧邻放大按钮；放大按钮不再单独吃掉左边空隙。
  assert.match(team, /\.bgi-team-toolbar-right\s*\{[\s\S]*margin-left:\s*auto;/)
  assert.match(team, /\.bgi-team-zoom-button\s*\{\s*margin-left:\s*0;/)
})

test('队伍工具栏按添加队伍、高级策略管理、打开策略目录排列，管理入口复用高级策略弹窗', () => {
  const team = source('TeamSettings.vue')
  const start = team.indexOf('class="bgi-team-toolbar">')
  const left = team.slice(start, team.indexOf('class="bgi-team-toolbar-right"', start))
  const add = left.indexOf("t('bettergiTeamAdd')")
  const manage = left.indexOf("t('bettergiTeamAdvancedManagement')")
  const open = left.indexOf("t('bettergiTeamOpenStrategyDir')")
  assert.ok(add >= 0 && add < manage && manage < open)
  assert.match(
    left.slice(add, open),
    /@click="openAdvancedStrategy\(DEFAULT_ROW\)"[\s\S]*?bettergiTeamAdvancedManagement/
  )
  assert.equal(flowLocale('zh-CN')[`${flowEditorPrefix}bettergiTeamAdvancedManagement`], '高级策略管理')
  for (const locale of FLOW_LOCALES) {
    assert.ok(flowLocale(locale)[`${flowEditorPrefix}bettergiTeamAdvancedManagement`], locale)
  }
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

test('流程设置已删除四流程长提示，六语种只保留固定窄屏开关文案', () => {
  const flows = source('FlowSettings.vue')
  assert.ok(!flows.includes('bettergiFlowSettingsNotice'))
  assert.match(flows, /<a-switch[\s\S]*?bettergiFlowNarrowMode[\s\S]*?@change="setNarrowMode"/)
  for (const locale of FLOW_LOCALES) {
    const table = flowLocale(locale)
    assert.ok(!(`${flowEditorPrefix}bettergiFlowSettingsNotice` in table), locale)
    assert.ok(!(`${flowEditorPrefix}bettergiFlowSettingsNoticeDesc` in table), locale)
    assert.ok(table[`${flowEditorPrefix}bettergiFlowNarrowMode`], locale)
  }
  assert.equal(
    flowLocale('zh-CN')[`${flowEditorPrefix}bettergiFlowNarrowMode`],
    '窄屏模式'
  )
})

test('窄屏开关由浏览器偏好驱动，三份队列各自使用受控内联详情', () => {
  const flows = source('FlowSettings.vue')
  const card = source('FreeFlowCard.vue')
  const pane = source('FlowQueuePane.vue')
  const list = source('DragonQueueList.vue')
  const preference = source('useNarrowMode.ts')
  assert.match(flows, /useNarrowModePreference\(\)/)
  assert.equal((flows.match(/:narrow="narrowMode"/g) || []).length, 2)
  assert.match(flows, /mode="stamina"[\s\S]*?:inline-mode="narrowMode"/)
  assert.match(card, /:inline-mode="narrow"/)
  assert.match(flows, /v-if="!narrowMode" class="bgi-legacy-detail-pane"/)
  assert.match(card, /v-if="!narrow" class="bgi-legacy-detail-pane"/)
  assert.match(pane, /const expandedUid = ref<number \| null>\(null\)/)
  assert.match(pane, /expandedUid\.value === row\.uid \? null : row\.uid/)
  assert.match(list, /emit\('toggleRow', row\)/)
  assert.match(list, /@start="beginDrag"[\s\S]*?@end="endDrag"/)
  assert.match(list, /prefers-reduced-motion: reduce/)
  assert.match(preference, /globalThis\.localStorage/)
  assert.ok(!preference.includes('matchMedia'))
  assert.ok(!preference.includes('innerWidth'))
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

test('队伍窄屏模式使用独立开关并与放大按钮相邻，删除统一确认', () => {
  const team = source('TeamSettings.vue')
  assert.match(team, /useTeamNarrowModePreference\(\)/)
  assert.match(
    team,
    /<div class="bgi-team-toolbar-right">[\s\S]*?bgi-team-narrow-setting[\s\S]*?bettergiTeamNarrowMode[\s\S]*?bgi-team-zoom-button/
  )
  assert.match(team, /@click="requestDelete\(at\)"/)
  assert.match(team, /@contextmenu\.prevent="onCardContextMenu\(at\)"/)
  assert.match(team, /editor\.panel\.confirm\(\{[\s\S]*?bettergiTeamDeleteConfirm/)
  // 添加与编辑共用唯一弹窗，不保留窄屏专用弹窗或样式分支。
  assert.equal((team.match(/<a-modal\b/g) || []).length, 1)
  assert.match(team, /:width="920"/)
  assert.ok(!team.includes('bgi-team-edit-modal'))
  assert.ok(!team.includes('is-narrow'))
  // 左上 2/3 的拖拽区包含队名，拖动开始有独立状态，收尾不误开编辑弹窗。
  assert.match(team, /\.bgi-team-card-drag-area\s*\{[\s\S]*?flex:\s*0 0 66\.666%;/)
  // 右侧控件组始终吸到卡片最右；拖拽区保持 2/3 宽度，不把按钮挤在中间。
  assert.match(team, /\.bgi-team-card-controls\s*\{[\s\S]*?margin-left:\s*auto;/)
  assert.match(team, /@start="beginCardDrag"[\s\S]*?@end="onDragEnd"/)
  // 宽屏通用队伍行补上编辑与复制入口，仍无删除按钮。
  assert.match(team, /class="bgi-team-actions" role="cell">[\s\S]*?@click="edit\(DEFAULT_ROW\)"[\s\S]*?@click="duplicateTeam\(DEFAULT_ROW\)"[\s\S]*?bgi-team-default-lock/)
  for (const locale of FLOW_LOCALES) {
    const table = flowLocale(locale)
    for (const key of [
      'bettergiTeamNarrowMode',
      'bettergiTeamGeneralName',
      'bettergiTeamMoreActions',
      'bettergiTeamCardHint',
      'bettergiTeamEditGeneralTitle',
      'bettergiTeamDeleteTitle',
    ]) {
      assert.ok(table[`${flowEditorPrefix}${key}`], `${locale}:${key}`)
    }
    assert.match(table[`${flowEditorPrefix}bettergiTeamDeleteConfirm`], /\{name\}/, locale)
  }
  assert.equal(flowLocale('zh-CN')[`${flowEditorPrefix}bettergiTeamNarrowMode`], '窄屏模式')
})
