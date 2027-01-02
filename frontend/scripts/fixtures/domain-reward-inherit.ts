/** Mount the real automatic-domain pane to exercise the weekly reward dropdown. */
import { createApp, defineComponent, h, ref } from 'vue'
import Antd from 'ant-design-vue'
import GroupSettingsPane from '../../src/features/user/GroupSettingsPane.vue'
import { translate } from '../../src/shared/operations'
import messages from '../../../src/bettergi_adapter/i18n/en-US.json'

const SERE = '荒坠的圣迹'
const REWARDS = ['「慈爱」的哲学', '「坚忍」的哲学', '「荣光」的哲学']
const NEEDS_CONFIRM = '__mas_reward_needs_confirm__'
const catalog = messages as Record<string, string>
const initial = {
  WeeklyDomainEnabled: true,
  DomainName: SERE,
  SundayEverySelectedValue: '0',
  SundayEverySelectedReward: '',
  SundayWeeklySelectedValue: '3',
  SundayWeeklySelectedReward: REWARDS[2],
  // 旧周表：当天秘境留空并继承默认行；旧奖励有歧义，等待重新确认。
  MondayDomainName: '',
  MondaySelectedValue: '0',
  MondaySelectedReward: NEEDS_CONFIRM,
}
const store = ref<{ dragon: Record<string, unknown> }>({ dragon: { ...initial } })
const saved: Record<string, unknown> = { ...initial }
const writes: unknown[] = []
const original = { ...initial }
const panel = {
  locale: ref('en-US'),
  configRevision: ref(1),
  t: (key: string) => catalog['plugins.bettergi_adapter.' + key] ?? key,
}
const t = (key: string) => translate(panel as never, key)
const editor = {
  panel,
  values: ref({ one_dragon: {} }),
  t,
  isShared: ref(false),
  reloadContext: async () => {},
  runOperation: async (run: () => void) => run(),
  get: async () => ({}),
  report: console.error,
  post: async () => ({}),
}
const settings = {
  store,
  loading: ref(false),
  loadError: ref(''),
  read: async () => {},
  update: (field: { key: string }, value: unknown, related: Record<string, unknown> = {}) => {
    writes.push({ key: field.key, value, related })
    Object.assign(saved, { [field.key]: value, ...related })
    store.value = {
      dragon: { ...store.value.dragon, [field.key]: value, ...related },
    }
  },
}
const domains = [{
  name: SERE,
  region: '至冬',
  category: 'MasteryDomain',
  rewards: REWARDS,
}]
const host = document.querySelector('#app')!
host.className = 'mas-plugin-root'
host.innerHTML = '<div class="mas-plugin-content"></div><div data-mas-popup-host class="mas-plugin-popup-host"></div>'
const common = {
  editor: editor as never,
  t,
  strategies: [],
  domains,
  bosses: [],
  disabled: false,
}
const app = createApp({
  render: () => h(GroupSettingsPane, {
    ...common,
    group: '自动秘境',
    instance: '自动秘境',
    settings: settings as never,
  }),
})
app.use(Antd)
app.component('ASelect', defineComponent({
  props: ['options', 'value', 'disabled'],
  emits: ['change'],
  setup(props, { emit }) {
    return () => h('select', {
      value: props.value,
      disabled: props.disabled,
      onChange: (event: Event) => emit('change', (event.target as HTMLSelectElement).value),
    }, (props.options ?? []).map((option: { value: string; label: string }) =>
      h('option', { value: option.value, selected: option.value === props.value }, option.label)))
  },
}))
app.mount(host.querySelector('.mas-plugin-content')!)
Object.assign(window, {
  writes,
  domainState: () => ({ ...store.value.dragon }),
  reopenDomain: () => {
    store.value = { dragon: { ...saved } }
  },
  resetDomain: () => {
    writes.length = 0
    for (const key of Object.keys(saved)) delete saved[key]
    Object.assign(saved, original)
    store.value = { dragon: { ...original } }
  },
})
