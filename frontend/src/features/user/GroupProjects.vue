<script setup lang="ts">
/**
 * 配置组项目编辑面板（对齐 v5.10.0-beta.1 `BettergiGroupProjectEditor.vue` +
 * `BettergiGroupProjectBody.vue`）。实现见 `ProjectEditor.vue`；本文件保留历史文件名并转发属性。
 */
import ProjectEditor from './ProjectEditor.vue'
import type { UserActions } from './userActions'
import type { Entry } from '../../shared/queue'
import type { Catalogs } from './useCatalogs'
import type { RunWeekday } from '../../shared/flows'

defineProps<{
  editor: UserActions
  row: Entry
  name: string
  catalogs: Catalogs
  disabled: boolean
  t: (key: string) => string
  /** 仅自由流程自定义配置组传入；undefined 表示不显示运行日设置。 */
  weekdays?: RunWeekday[]
}>()

const emit = defineEmits<{
  'update:weekdays': [value: RunWeekday[]]
}>()
</script>

<template>
  <ProjectEditor
    :editor="editor"
    :row="row"
    :name="name"
    :catalogs="catalogs"
    :disabled="disabled"
    :t="t"
    :weekdays="weekdays"
    @update:weekdays="emit('update:weekdays', $event)"
  />
</template>
