/** Mount the real queue pane against a small adapter host to exercise its disclosure contract. */
import { createApp, h, ref } from 'vue'
import Antd from 'ant-design-vue'
import FlowQueuePane from '../../src/features/user/FlowQueuePane.vue'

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
      { uid: 1, kind: 'scriptgroup', name: 'before-a', displayName: 'before-a', enabled: true },
      { uid: 2, kind: 'js', name: 'before-b', displayName: 'before-b', enabled: true },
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
      { uid: 3, kind: 'scriptgroup', name: 'after-a', displayName: 'after-a', enabled: true },
      { uid: 4, kind: 'keymouse', name: 'after-b', displayName: 'after-b', enabled: true },
    ],
  },
})

const inlineMode = ref(true)
const selected = {
  stamina: ref<string | number | null>(null),
  freeBefore: ref<string | number | null>(null),
  free: ref<string | number | null>(null),
}
const saves: unknown[] = []
const revision = ref(0)
const t = (key: string) => key
const editor = {
  disabled: ref(false),
  values: ref({ info: { mode: 'independent' }, one_dragon: {} }),
  t,
  panel: {
    target: { scriptId: 'script', userId: 'user' },
    configRevision: revision,
    notify: () => undefined,
    confirm: async () => ({ confirmed: true }),
  },
  get: async () => ({ data: {} }),
  post: async (...args: unknown[]) => {
    saves.push(args)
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
}
const update = async (mutator: (draft: typeof flows.value) => void) => {
  const next = JSON.parse(JSON.stringify(flows.value)) as typeof flows.value
  mutator(next)
  flows.value = next
}
const common = {
  editor: editor as never,
  catalogs: catalogs as never,
  t,
  update,
  inlineMode: inlineMode as never,
  instanceName: (item: { type: string }) => item.type,
}

const app = createApp({
  render: () =>
    h('div', [
      ...(
        [
          ['stamina', { mode: 'stamina' }],
          ['freeBefore', { mode: 'free', flowKey: 'freeBefore' }],
          ['free', { mode: 'free', flowKey: 'free' }],
        ] as const
      ).map(([id, config]) =>
        h('section', { 'data-pane': id }, [
          h(
            FlowQueuePane,
            {
              ...common,
              ...config,
              flows: flows.value,
              inlineMode: inlineMode.value,
              modelValue: selected[id].value,
              'onUpdate:modelValue': (value: string | number | null) => {
                selected[id].value = value
              },
            },
            {
              'row-detail': ({ row }: { row: { uid: number; displayName?: string } }) =>
                h(
                  'div',
                  { class: 'probe-detail', 'data-uid': String(row.uid) },
                  `detail:${row.displayName}`
                ),
            }
          ),
        ])
      ),
    ]),
})
app.use(Antd)
app.mount('#app')
Object.assign(window, { inlineMode, selected, saves })
