<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { Boss, Domain, Option } from '../../shared/api'
import type { DragonSettingSection } from '../../shared/groupSettingsSchema'
import { builtinGroupSettingSections } from '../../shared/autofightSchema'
import { usePopupContainer } from '../../shared/popup'
import type { UserActions } from './userActions'
import { useGroupSettings } from './useGroupSettings'
import GroupSettings from './GroupSettings.vue'

/**
 * 任务参数面板的放大宿主。
 *
 * 内联与放大弹窗共用 wrapper 持有的同一份 useGroupSettings 草稿/保存链，
 * 切换放大不会新建第二份状态，也不会丢掉尚未落库的编辑。
 */
const props = defineProps<{
  editor: UserActions
  group: string
  instance: string
  strategies: Option[]
  domains: Domain[]
  bosses: Boss[]
  disabled: boolean
  t: (key: string) => string
  omitSections?: string[]
}>()

const pluginPopupContainer = usePopupContainer()
const zoomOpen = ref(false)
const t = props.t
const sections = computed<DragonSettingSection[]>(() => {
  const all = builtinGroupSettingSections(props.group)
  const omitted = new Set(props.omitSections || [])
  return omitted.size ? all.filter(section => !omitted.has(section.title)) : all
})
const settings = useGroupSettings(props.editor, {
  group: () => props.group,
  instance: () => props.instance,
  sections: () => sections.value,
})
const paneDisabled = computed(() => props.disabled || settings.leaving.value)
const title = computed(() =>
  props.group && props.group !== props.instance
    ? `${t('bettergiGroupSettingsZoom')} · ${props.instance}`
    : t('bettergiGroupSettingsZoom')
)

watch(
  () => [
    props.group,
    props.instance,
    props.editor.panel.target.scriptId,
    props.editor.panel.target.userId,
    props.editor.panel.configRevision.value,
  ],
  () => void settings.read(),
  { immediate: true }
)
</script>

<template>
  <div class="bgi-flow-group-settings">
    <GroupSettings
      v-if="!zoomOpen"
      :editor="editor"
      :group="group"
      :instance="instance"
      :strategies="strategies"
      :domains="domains"
      :bosses="bosses"
      :disabled="paneDisabled"
      :t="t"
      :omit-sections="omitSections"
      :settings="settings"
      @zoom="zoomOpen = true"
    />
    <a-modal
      :get-container="pluginPopupContainer"
      v-model:open="zoomOpen"
      :footer="null"
      :width="980"
      :z-index="1050"
      :title="title"
      wrap-class-name="bgi-flow-group-zoom-modal"
    >
      <GroupSettings
        v-if="zoomOpen"
        embedded
        :editor="editor"
        :group="group"
        :instance="instance"
        :strategies="strategies"
        :domains="domains"
        :bosses="bosses"
        :disabled="paneDisabled"
        :t="t"
        :omit-sections="omitSections"
        :settings="settings"
      />
    </a-modal>
  </div>
</template>
