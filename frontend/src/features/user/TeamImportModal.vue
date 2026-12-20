<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { Option } from '../../shared/api'
import type { UserActions } from './userActions'
import {
  DEFAULT_ADVANCED_STRATEGY_NAME,
  effectiveAdvancedStrategyName,
  normalizeAdvancedStrategies,
} from '../../shared/advancedStrategies'
import { defaultTeamName, defaultTeamStrategy } from '../../shared/teamDefaults'
import type { ImportedTeamSelection } from '../../shared/taskAdvancedStrategies'

/**
 * 「从队伍配置导入」的只读队伍表：选中一行并确认后，由调用方把
 * 队伍名称、战斗策略、高级策略写进当前战斗任务的三个字段。
 */
const props = defineProps<{
  editor: UserActions
  t: (key: string) => string
  open: boolean
  strategies: Option[]
}>()

const emit = defineEmits<{
  'update:open': [value: boolean]
  select: [payload: ImportedTeamSelection]
}>()

type ImportTeamRow = ImportedTeamSelection & {
  key: string
  displayName: string
  displayStrategy: string
  note: string
}

const selectedKey = ref('')
const oneDragon = computed(() => props.editor.values.value.OneDragon ?? {})

function rawTeamRecords(): Record<string, unknown>[] {
  const raw = oneDragon.value.Teams
  try {
    const parsed = typeof raw === 'string' ? JSON.parse(raw) : raw
    return Array.isArray(parsed)
      ? parsed.filter(
          (item): item is Record<string, unknown> =>
            !!item && typeof item === 'object' && !Array.isArray(item)
        )
      : []
  } catch {
    return []
  }
}

const rows = computed<ImportTeamRow[]>(() => {
  const od = oneDragon.value
  const custom = rawTeamRecords()
  const profiles = normalizeAdvancedStrategies(
    od.AdvancedStrategies,
    custom.map(item => item.advancedStrategy)
  )
  const defaultName = defaultTeamName(od.PartyName)
  const defaultStrategy = defaultTeamStrategy(od.AutoBossStrategyName, props.strategies)
  const result: ImportTeamRow[] = [
    {
      key: 'default',
      name: defaultName,
      displayName: defaultName,
      strategy: defaultStrategy,
      displayStrategy: defaultStrategy || props.t('defaultValue'),
      advancedStrategy: DEFAULT_ADVANCED_STRATEGY_NAME,
      note: '',
    },
  ]
  custom.forEach((item, index) => {
    const name = String(item.name ?? '').trim()
    if (!name) return
    const strategy = String(item.strategy ?? '')
    const advanced = effectiveAdvancedStrategyName(item.advancedStrategy, profiles)
    result.push({
      key: `custom:${index}`,
      name,
      displayName: name,
      strategy,
      displayStrategy: strategy || props.t('defaultValue'),
      advancedStrategy: advanced,
      note: String(item.note ?? ''),
    })
  })
  return result
})

const selectedRow = computed(() => rows.value.find(row => row.key === selectedKey.value))
const columns = computed(() => [
  { key: 'pick', title: '', width: 44 },
  { key: 'name', title: props.t('bettergiTeamNameColumn'), width: 150 },
  { key: 'strategy', title: props.t('bettergiTeamStrategyColumn'), width: 190 },
  { key: 'advanced', title: props.t('bettergiTeamAdvancedStrategyColumn'), width: 150 },
  { key: 'note', title: props.t('bettergiTeamNoteColumn') },
])

watch(
  () => props.open,
  open => {
    if (open) selectedKey.value = ''
  }
)

function confirm() {
  const row = selectedRow.value
  if (!row) return
  emit('select', {
    name: row.name,
    strategy: row.strategy,
    advancedStrategy: row.advancedStrategy,
  })
  emit('update:open', false)
}

function rowProps(record: { key?: string }) {
  return {
    onClick: () => {
      selectedKey.value = String(record.key ?? '')
    },
  }
}

function rowClassName(record: { key?: string }): string {
  return record.key === selectedKey.value ? 'bgi-team-import-row-selected' : ''
}
</script>

<template>
  <a-modal
    :open="props.open"
    :title="t('bettergiTeamImportFromConfig')"
    :width="800"
    :ok-text="t('bettergiTeamImportConfirm')"
    :cancel-text="t('cancel')"
    :ok-button-props="{ disabled: !selectedRow }"
    @ok="confirm"
    @cancel="emit('update:open', false)"
  >
    <a-alert
      class="bgi-team-import-tip"
      type="info"
      show-icon
      :message="t('bettergiTeamImportTip')"
    />
    <a-table
      class="bgi-team-import-table"
      size="small"
      :columns="columns"
      :data-source="rows"
      :pagination="false"
      row-key="key"
      :scroll="{ x: 680 }"
      :locale="{ emptyText: t('bettergiTeamImportEmpty') }"
      :custom-row="rowProps"
      :row-class-name="rowClassName"
    >
      <template #bodyCell="{ column, record }">
        <template v-if="column.key === 'pick'">
          <a-radio :checked="selectedKey === record.key" />
        </template>
        <span v-else-if="column.key === 'name'" class="bgi-team-import-name">
          {{ record.displayName || '—' }}
        </span>
        <span v-else-if="column.key === 'strategy'">{{ record.displayStrategy }}</span>
        <span v-else-if="column.key === 'advanced'">{{ record.advancedStrategy }}</span>
        <span v-else class="bgi-team-import-note">{{ record.note || '—' }}</span>
      </template>
    </a-table>
  </a-modal>
</template>

<style scoped>
.bgi-team-import-tip {
  margin-bottom: 12px;
}

.bgi-team-import-name {
  font-weight: 600;
}

.bgi-team-import-note {
  color: var(--ant-color-text-tertiary, rgba(0, 0, 0, 0.45));
}

.bgi-team-import-table :deep(.ant-table-row) {
  cursor: pointer;
}

.bgi-team-import-table :deep(.bgi-team-import-row-selected > td) {
  background: var(--ant-color-primary-bg, #e6f4ff);
}
</style>
