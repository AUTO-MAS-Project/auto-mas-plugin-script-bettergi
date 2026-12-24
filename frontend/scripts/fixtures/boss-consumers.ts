/** Mount the real SFCs against only the documented panel/settings boundaries. */
import { createApp, defineComponent, h, ref } from 'vue'
import Antd from 'ant-design-vue'
import GroupSettingsPane from '../../src/features/user/GroupSettingsPane.vue'
import TeamSettings from '../../src/features/user/TeamSettings.vue'
import { translate } from '../../src/shared/operations'
import messages from '../../../src/bettergi_adapter/i18n/en-US.json'

const catalog = messages as Record<string, string>
const config = ref({
  one_dragon: {
    if_use_teams: true,
    teams: JSON.stringify([{
      name: 'Team 1', strategy: '', advancedStrategy: '默认高级策略', note: '', enabled: true,
      scenes: { domain: [], leyline: [], boss: [
        { region: '自制地区', boss: '自制首领' },
        { region: '蒙德', boss: '急冻树' },
        { region: '自制地区', boss: '自制首领' },
      ] },
    }]),
  },
})
const writes: unknown[] = []
const panel = {
  locale: ref('en-US'),
  configRevision: ref(1),
  t: (key: string) => catalog['plugins.bettergi_adapter.' + key] ?? key,
  saveConfig: async (changes: unknown) => { writes.push(changes); return { ok: true } },
}
const t = (key: string) => translate(panel as never, key)
const editor = {
  panel, values: config, t, isShared: ref(false),
  reloadContext: async () => {},
  runOperation: async (run: () => void) => run(),
  get: async () => ({}),
  report: console.error,
  post: async () => ({}),
}
const store = ref({ dragon: { AutoBossName: '' } })
const settings = {
  store, loading: ref(false), loadError: ref(''),
  read: async () => {},
  update: (field: { key: string }, value: string) => {
    writes.push({ key: field.key, value })
    store.value.dragon[field.key as 'AutoBossName'] = value
  },
}
const bosses = [{ name: '急冻树', region: '蒙德' }, { name: '自制首领', region: '自制地区' }]
const scene = new URLSearchParams(location.search).get('scene')
const host = document.querySelector('#app')!
host.className = 'mas-plugin-root'
host.innerHTML = '<div class="mas-plugin-content"></div><div data-mas-popup-host class="mas-plugin-popup-host"></div>'
const common = { editor: editor as never, t, strategies: [], domains: [], bosses, disabled: false }
const app = createApp({
  render: () => scene === 'boss'
    ? h(GroupSettingsPane, { ...common, group: '自动首领讨伐', instance: '自动首领讨伐', settings: settings as never })
    : h(TeamSettings, common),
})
app.use(Antd)
// The native select shim makes Ant's public options/change contract observable without
// virtual scrolling or browser geometry. The real panel still renders and handles events.
app.component('ASelect', defineComponent({
  props: ['options', 'value', 'disabled'],
  emits: ['change'],
  setup(props, { emit }) {
    return () => h('select', {
      value: props.value, disabled: props.disabled,
      onChange: (event: Event) => emit('change', (event.target as HTMLSelectElement).value),
    }, (props.options ?? []).map((option: { value: string; label: string }) =>
      h('option', { value: option.value, selected: option.value === props.value }, option.label)))
  },
}))
app.mount(host.querySelector('.mas-plugin-content')!)
Object.assign(window, { writes })
