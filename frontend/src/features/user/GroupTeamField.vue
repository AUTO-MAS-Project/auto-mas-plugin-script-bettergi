<script setup lang="ts">
import { computed, ref } from 'vue'
import type { Option } from '../../shared/api'
import type { UserActions } from './userActions'
import SettingsPicker from './SettingsPicker.vue'
import StrategyPickerModal from './StrategyPickerModal.vue'

/**
 * 自定义组的地图追踪选队入口。队伍属于行走/切队配置，只在这里渲染一次；
 * AutoFight 页不再复制第二份编辑控件。
 */
const props = defineProps<{
  editor: UserActions
  t: (key: string) => string
  mode: string
  teamName: string
  disabled?: boolean
}>()

const emit = defineEmits<{ update: [mode: string, teamName: string] }>()

const TEAM_NATIVE = '__bettergi_team_native__'
const TEAM_INHERIT = '__bettergi_team_inherit__'
const TEAM_KEEP = '__bettergi_team_keep__'
const teamField = {
  key: 'teamSelection',
  label: '选择战斗队伍',
  type: 'text' as const,
  help: '路径追踪项目在路线开始前由原生执行器切队；JS 是否使用取决于脚本是否走默认路径追踪或战斗入口。关闭本组行走配置时，以下组级覆盖全部休眠。',
}
const teamOpen = ref(false)

const configuredTeams = computed(() => {
  const raw = props.editor.values.value.one_dragon?.teams
  try {
    const list = typeof raw === 'string' ? JSON.parse(raw) : raw
    if (!Array.isArray(list)) return []
    return list
      .filter(
        item =>
          item && typeof item.name === 'string' && item.name && item.enabled !== false
      )
      .map(item => ({
        name: String(item.name),
        strategy: String(item.strategy ?? ''),
      }))
  } catch {
    return []
  }
})

const teamLabel = computed(() => {
  if (props.mode === 'fixed') return props.teamName || '指定队伍'
  if (props.mode === 'inherit') return '跟随通用战斗队伍'
  if (props.mode === 'keep') return '不切换（保持当前队伍）'
  return '未设置（沿用原生默认）'
})

const teamCurrent = computed(() => {
  if (props.mode === 'fixed') return props.teamName
  if (props.mode === 'inherit') return TEAM_INHERIT
  if (props.mode === 'keep') return TEAM_KEEP
  return TEAM_NATIVE
})

const teamOptions = computed<Option[]>(() => [
  { value: TEAM_NATIVE, label: '未设置（沿用原生默认）' },
  { value: TEAM_INHERIT, label: '跟随通用战斗队伍' },
  { value: TEAM_KEEP, label: '不切换（保持当前队伍）' },
  ...configuredTeams.value.map(team => ({
    value: team.name,
    label: team.name,
  })),
])

function openTeamPicker() {
  if (!props.disabled) teamOpen.value = true
}

function chooseTeam(value: string) {
  teamOpen.value = false
  if (value === TEAM_INHERIT) emit('update', 'inherit', '')
  else if (value === TEAM_KEEP) emit('update', 'keep', '')
  else if (value === TEAM_NATIVE) emit('update', 'native', '')
  else emit('update', 'fixed', value)
}
</script>

<template>
  <SettingsPicker
    :editor="editor"
    :field="teamField"
    :value="teamLabel"
    :disabled="disabled"
    @pick="openTeamPicker"
    @clear="emit('update', 'inherit', '')"
  />
  <StrategyPickerModal
    v-model:open="teamOpen"
    :t="t"
    :title="t('选择战斗队伍')"
    :options="teamOptions"
    :current="teamCurrent"
    @select="chooseTeam"
  />
</template>
