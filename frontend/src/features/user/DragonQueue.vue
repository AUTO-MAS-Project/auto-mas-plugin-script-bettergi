<script setup lang="ts">
/**
 * 一条龙队列列表（对齐 v5.10.0-beta.1 `BettergiDragonQueueList.vue`）。
 * 实现见 `DragonQueueList.vue`；本文件保留历史文件名并转发表单属性与事件。
 */
import DragonQueueList from './DragonQueueList.vue'
import type { Entry } from '../../shared/queue'
import type { DragonQueue } from './useDragonQueue'

defineProps<{
  queue: DragonQueue
  disabled: boolean
  t: (key: string) => string
  addLabel?: string
  createBlankLabel?: string
  clearLabel?: string
  clearConfirmTitle?: string
  showCreateBlank?: boolean
  addChoices?: { value: string; label: string }[]
}>()

const emit = defineEmits<{
  add: []
  duplicate: [row: Entry]
  rename: [row: Entry]
  copy: [row: Entry]
  remove: [row: Entry]
  removeMany: [rows: Entry[]]
  addChoice: [value: string]
}>()
</script>

<template>
  <DragonQueueList
    :queue="queue"
    :disabled="disabled"
    :t="t"
    :add-label="addLabel"
    :create-blank-label="createBlankLabel"
    :clear-label="clearLabel"
    :clear-confirm-title="clearConfirmTitle"
    :show-create-blank="showCreateBlank"
    :add-choices="addChoices"
    @add="emit('add')"
    @duplicate="emit('duplicate', $event)"
    @rename="emit('rename', $event)"
    @copy="emit('copy', $event)"
    @remove="emit('remove', $event)"
    @remove-many="emit('removeMany', $event)"
    @add-choice="emit('addChoice', $event)"
  />
</template>
