/** Mount the real FlowSettings host with lightweight API fakes for the narrow-mode switch contract. */
import { createApp, h, ref } from 'vue'
import Antd from 'ant-design-vue'
import FlowSettings from '../../src/features/user/FlowSettings.vue'
import messages from '../../../src/bettergi_adapter/i18n/zh-CN.json'

const catalog = messages as Record<string, string>
const t = (key: string) => catalog[`plugins.bettergi_adapter.panel.editor.${key}`] ?? key
const flows = ref({
  version: 2,
  activity: {
    enabled: false,
    tasks: {
      leyline_overflow: { enabled: false, stepUid: 'activity-leyline' },
      material_overflow: { enabled: false, stepUid: 'activity-material' },
      stygian_outbreak: { enabled: false, stepUid: 'activity-stygian' },
    },
  },
  freeBefore: {
    enabled: true,
    items: [
      { uid: 1, kind: 'scriptgroup', name: 'before-a', displayName: 'before-a', enabled: true, step: 'before-a' },
      { uid: 2, kind: 'scriptgroup', name: 'before-b', displayName: 'before-b', enabled: true, step: 'before-b' },
    ],
  },
  daily: {
    enabled: true,
    staminaOrder: [
      { uid: 'stamina-a', type: '自动秘境', displayName: 'stamina-a', enabled: true },
      { uid: 'stamina-b', type: '自动地脉花', displayName: 'stamina-b', enabled: true },
    ],
    resin: { enabled: true, beforeStaminaEnabled: false },
    rewards: { mail: true, serenitea: false, daily: true },
  },
  free: {
    enabled: true,
    items: [
      { uid: 3, kind: 'scriptgroup', name: 'after-a', displayName: 'after-a', enabled: true, step: 'after-a' },
      { uid: 4, kind: 'scriptgroup', name: 'after-b', displayName: 'after-b', enabled: true, step: 'after-b' },
    ],
  },
})
const revision = ref(0)
const clone = <T>(value: T): T => JSON.parse(JSON.stringify(value)) as T
const editor = {
  disabled: ref(false),
  values: ref({ info: { mode: 'independent' }, one_dragon: { plan: '[]' } }),
  t,
  panel: {
    target: { scriptId: 'script', userId: 'user' },
    configRevision: revision,
    notify: () => undefined,
    confirm: async () => ({ confirmed: true }),
  },
  get: async (path: string) => {
    if (path === 'flows') return { data: { flows: clone(flows.value), plan: '[]' } }
    if (path === 'script-group/detail') return { data: { projects: [] } }
    if (path === 'script-readme') return { data: '' }
    return { data: {} }
  },
  post: async (path: string, payload?: unknown) => {
    revision.value += 1
    if (path === 'flows') {
      const incoming = (payload as { flows?: typeof flows.value } | undefined)?.flows
      if (incoming) flows.value = clone(incoming)
      return { data: { flows: clone(flows.value), plan: '[]' } }
    }
    return { data: {} }
  },
  report: console.error,
  runOperation: async (run: () => Promise<void>) => {
    await run()
  },
}
const catalogs = {
  displayName: (_kind: string, name: string) => name,
  scriptGroups: ref([]),
  jsScripts: ref([]),
  keyMouseScripts: ref([]),
  pathingTreeData: ref([]),
}

const app = createApp({
  render: () =>
    h(FlowSettings, {
      editor: editor as never,
      catalogs: catalogs as never,
      strategies: [],
      domains: [],
      bosses: [],
    }),
})
app.use(Antd)
app.mount('#app')
Object.assign(window, { flows, revision })
