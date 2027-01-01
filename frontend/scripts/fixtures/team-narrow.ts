/** Mount the real TeamSettings component for card-mode interaction checks. */
import { createApp, h, ref } from 'vue'
import Antd from 'ant-design-vue'
import TeamSettings from '../../src/features/user/TeamSettings.vue'
import messages from '../../../src/bettergi_adapter/i18n/zh-CN.json'

const catalog = messages as Record<string, string>
const t = (key: string, params?: Record<string, string | number>) => {
  const text = catalog[`plugins.bettergi_adapter.panel.editor.${key}`] ?? key
  if (!params) return text
  return Object.entries(params).reduce(
    (value, [name, replacement]) => value.replaceAll(`{${name}}`, String(replacement)),
    text
  )
}

const teams = [
  {
    name: '那维莱特速刷队',
    strategy: '钟离-那维莱特-万叶-希诺宁',
    advancedStrategy: '默认高级策略',
    note: '周本优先，队伍不齐时手动处理。这是一段较长的备注，用来检查卡片最多展示两行。',
    enabled: true,
    scenes: {
      domain: [
        { region: '璃月', domain: '无妄引咎密宫' },
        { region: '璃月', domain: '华池岩岫' },
        { region: '枫丹', domain: '罪祸的终末' },
      ],
      leyline: [
        { country: '蒙德', type: '启示之花' },
        { country: '璃月', type: '藏金之花' },
      ],
      boss: [
        { region: '璃月', boss: '纯水精灵' },
        { region: '璃月', boss: '无相之岩' },
        { region: '蒙德', boss: '急冻树' },
      ],
    },
  },
  {
    name: '已停用的地脉队',
    strategy: '',
    advancedStrategy: '默认高级策略',
    note: '',
    enabled: false,
    scenes: {
      domain: [],
      leyline: [{ country: '蒙德', type: '启示之花' }],
      boss: [],
    },
  },
]

const config = ref<Record<string, any>>({
  one_dragon: {
    if_use_teams: true,
    party_name: '通用主队',
    auto_boss_strategy_name: '',
    teams: JSON.stringify(teams),
    advanced_strategies: '[]',
    default_advanced_strategy: '默认高级策略',
  },
})
const saves: unknown[] = []
const confirmCalls: unknown[] = []
let confirmAnswer = true
const revision = ref(1)
const editor = {
  panel: {
    target: { scriptId: 'script', userId: 'user' },
    configRevision: revision,
    locale: ref('zh-CN'),
    t,
    confirm: async (options: unknown) => {
      confirmCalls.push(JSON.parse(JSON.stringify(options)))
      return { confirmed: confirmAnswer }
    },
    saveConfig: async (changes: Array<{ group: string; field: string; value: unknown }>) => {
      saves.push(JSON.parse(JSON.stringify(changes)))
      const next = JSON.parse(JSON.stringify(config.value)) as typeof config.value
      for (const change of changes) next[change.group][change.field] = change.value
      config.value = next
      revision.value += 1
      return { ok: true }
    },
    notify: () => undefined,
  },
  values: config,
  t,
  isShared: ref(false),
  reloadContext: async () => undefined,
  get: async () => ({ data: { strategies: [] } }),
  post: async () => ({ data: {} }),
  report: console.error,
  runOperation: async (run: () => Promise<void>) => {
    await run()
  },
}

const strategies = [
  { value: '根据队伍自动选择', label: '根据队伍自动选择' },
  { value: '钟离-那维莱特-万叶-希诺宁', label: '钟离-那维莱特-万叶-希诺宁' },
]
const domains = [
  { name: '无妄引咎密宫', region: '璃月', rewards: [] },
  { name: '华池岩岫', region: '璃月', rewards: [] },
  { name: '罪祸的终末', region: '枫丹', rewards: [] },
]
const bosses = [
  { name: '纯水精灵', region: '璃月' },
  { name: '无相之岩', region: '璃月' },
  { name: '急冻树', region: '蒙德' },
]

const host = document.querySelector('#app') as HTMLElement
host.className = 'mas-plugin-root'
host.dataset.pluginId = 'bettergi_adapter'
host.innerHTML =
  '<div class="mas-plugin-content"></div><div data-mas-popup-host class="mas-plugin-popup-host"></div>'
const app = createApp({
  render: () =>
    h(TeamSettings, {
      editor: editor as never,
      strategies,
      domains,
      bosses,
      disabled: false,
      t,
      openTarget: () => undefined,
    }),
})
app.use(Antd)
app.mount(host.querySelector('.mas-plugin-content') as HTMLElement)

Object.assign(window, {
  teamTest: {
    config,
    saves,
    confirmCalls,
    setConfirm(value: boolean) {
      confirmAnswer = value
    },
    currentTeams() {
      return JSON.parse(String(config.value.one_dragon.teams || '[]'))
    },
  },
})
