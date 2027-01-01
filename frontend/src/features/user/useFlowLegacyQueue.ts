import { computed, ref, watch, type Ref } from 'vue'
import type { UserActions } from './userActions'
import type { Catalogs } from './useCatalogs'
import type { Identity } from './useDragonQueue'
import {
  COMBAT_TYPES,
  allocateFreeBeforeInstanceKey,
  freeInstanceName,
  isFreeEligibleName,
  type FreeFlowConfigKey,
  type FlowsConfig,
  type FreeItem,
  type StaminaItem,
} from '../../shared/flows'
import {
  ONE_DRAGON_GROUPS,
  nextBlankCustomGroupName,
  type Entry,
  type Kind,
} from '../../shared/queue'

export type FlowQueueMode = 'stamina' | 'free'

/**
 * 让旧 DragonQueueList 原样服务新流程列表的适配器。
 *
 * 不读写已废弃的 one_dragon.queue：行数据只映射到 daily.staminaOrder /
 * freeBefore.items（日常前）/ free.items（日常后），所有操作经 FlowSettings 的
 * 串行 writeFlows 落库。返回值供给旧左栏与旧弹窗，因而不复制一套外观，
 * 也不会与旧队列形成第二个真相源。
 */
export function useFlowLegacyQueue(options: {
  mode: FlowQueueMode
  /** 仅 mode=free 使用：写入哪一段自由流程，默认沿用原 free（日常后）。 */
  freeKey?: FreeFlowConfigKey
  flows: Ref<FlowsConfig | null>
  editor: UserActions
  catalogs: Catalogs
  t: (key: string, params?: Record<string, string | number>) => string
  update: (mutator: (draft: FlowsConfig) => void) => Promise<void>
  instanceName: (item: StaminaItem) => string
}) {
  const { mode, flows, editor, catalogs, t } = options
  const freeKey: FreeFlowConfigKey = options.freeKey ?? 'free'
  const editable = computed(() => editor.values.value.info?.mode !== 'native')
  const selectedUid = ref<number>()

  function numericUid(value: string | number): number {
    const numeric = Number(value)
    if (Number.isFinite(numeric) && numeric !== 0) return Math.abs(Math.trunc(numeric))
    let hash = 2166136261
    for (const char of String(value)) {
      hash ^= char.charCodeAt(0)
      hash = Math.imul(hash, 16777619)
    }
    return (hash >>> 0) || 1
  }

  function freeRowKey(item: FreeItem, index: number): number {
    return item.uid != null && Number.isFinite(Number(item.uid))
      ? Math.abs(Number(item.uid))
      : 900000 + index
  }

  function staminaItems(): StaminaItem[] {
    return flows.value?.daily.staminaOrder ?? []
  }

  function freeItems(): FreeItem[] {
    return flows.value?.[freeKey]?.items ?? []
  }

  /** 日常前新条目分配稳定独立实例键；旧 free（日常后）保持既有基名/uid 规则。 */
  function newFreeItemStep(draft: FlowsConfig, name: string, uid: number): string | undefined {
    if (freeKey !== 'freeBefore') return undefined
    return allocateFreeBeforeInstanceKey(
      draft.freeBefore.items,
      draft.free.items,
      name,
      uid,
    )
  }

  function staminaSource(row: Entry): StaminaItem | undefined {
    return staminaItems().find(item => item.uid === row.planUid)
  }

  function freeSource(row: Entry): FreeItem | undefined {
    return freeItems().find((item, index) => freeRowKey(item, index) === row.uid)
  }

  const rows = computed<Entry[]>(() => {
    if (!flows.value) return []
    if (mode === 'stamina') {
      return staminaItems().map(item => ({
        uid: numericUid(item.uid),
        kind: 'builtin' as Kind,
        name: item.type,
        displayName: item.displayName,
        suffix: item.suffix,
        enabled: item.enabled,
        planUid: item.uid,
      }))
    }
    return freeItems().map((item, index) => ({
      uid: freeRowKey(item, index),
      kind: item.kind as Kind,
      name: item.name,
      displayName: item.displayName,
      suffix: item.suffix,
      enabled: item.enabled !== false,
      step: item.step,
      planUid: item.planUid,
    }))
  })

  const selected = computed(() => rows.value.find(row => row.uid === selectedUid.value) ?? null)
  watch(rows, next => {
    if (selectedUid.value != null && !next.some(row => row.uid === selectedUid.value)) {
      selectedUid.value = undefined
    }
  })

  function prefixLabel(row: Entry): string {
    if (row.kind === 'builtin') return t('bettergiGroupPrefixDefault')
    if (row.kind === 'pathing') return t('bettergiGroupKindPathing')
    if (row.kind === 'scriptgroup') return t('bettergiGroupKindScriptGroup')
    if (row.kind === 'keymouse') return t('bettergiGroupKindKeyMouse')
    return t('bettergiGroupKindCustom')
  }

  function label(row: Entry): string {
    const key = ONE_DRAGON_GROUPS.find(group => group.value === row.name)?.labelKey ?? ''
    const fallback = key ? t(key) : catalogs.displayName(row.kind, row.name)
    const base = row.displayName || fallback || row.name
    return row.suffix ? `${base}-${row.suffix}` : base
  }

  function enabled(row: Entry): boolean {
    if (mode === 'stamina') return staminaSource(row)?.enabled !== false
    return freeSource(row)?.enabled !== false
  }

  function inDragon(item: Identity): boolean {
    return rows.value.some(row => row.kind === item.kind && row.name === item.key)
  }

  function groupName(row: Entry): string {
    if (mode === 'stamina') {
      const item = staminaSource(row)
      return item ? options.instanceName(item) : row.name
    }
    const item = freeSource(row)
    return item ? freeInstanceName(item, freeItems()) : row.name
  }

  function newFlowUid(): string {
    const uuid = globalThis.crypto?.randomUUID?.()
    return uuid ? uuid.replaceAll('-', '') : `${Date.now().toString(16)}${Math.random().toString(16).slice(2, 14)}`
  }

  function setEnabled(targets: Entry[], next: boolean) {
    if (!editable.value || !targets.length) return
    const uids = new Set(targets.map(row => row.uid))
    void editor.runOperation(async () => {
      await options.update(draft => {
        if (mode === 'stamina') {
          for (const item of draft.daily.staminaOrder) {
            if (uids.has(numericUid(item.uid))) item.enabled = next
          }
        } else {
          draft[freeKey].items.forEach((item, index) => {
            if (uids.has(freeRowKey(item, index))) item.enabled = next
          })
        }
      })
    })
  }

  function toggle(row: Entry) {
    setEnabled([row], !enabled(row))
  }

  function add(item: Identity) {
    if (!editable.value) return
    void editor.runOperation(async () => {
      if (mode === 'stamina') {
        if (item.kind !== 'builtin' || !COMBAT_TYPES.includes(item.key as StaminaItem['type'])) {
          editor.panel.notify('warning', t('bettergiFlowStaminaOnlyCombat'))
          return
        }
        const uid = newFlowUid()
        await options.update(draft => {
          draft.daily.staminaOrder.push({ uid, type: item.key as StaminaItem['type'], enabled: true })
        })
        const added = rows.value.find(row => row.planUid === uid)
        if (added) selectedUid.value = added.uid
        return
      }
      if (item.kind === 'builtin' || !isFreeEligibleName(item.key)) {
        editor.panel.notify('warning', t('bettergiFlowFreeInvalidCandidate'))
        return
      }
      let uid = 0
      await options.update(draft => {
        const items = draft[freeKey].items
        uid = Math.max(0, ...items.map(entry => Number(entry.uid || 0))) + 1
        items.push({
          uid,
          kind: item.kind as FreeItem['kind'],
          name: item.key,
          enabled: true,
          step: newFreeItemStep(draft, item.key, uid),
        })
      })
      const added = rows.value.find(row => row.uid === uid)
      if (added) selectedUid.value = added.uid
    })
  }

  function duplicate(row: Entry, suffix?: string) {
    if (!editable.value) return
    void editor.runOperation(async () => {
      let selected = 0
      await options.update(draft => {
        if (mode === 'stamina') {
          const source = staminaSource(row)
          if (!source) return
          const uid = newFlowUid()
          draft.daily.staminaOrder.push({
            uid,
            type: source.type,
            enabled: source.enabled,
            displayName: source.displayName,
            suffix: suffix ?? source.suffix,
          })
          selected = numericUid(uid)
          return
        }
        const items = draft[freeKey].items
        const index = items.findIndex((item, i) => freeRowKey(item, i) === row.uid)
        if (index < 0) return
        const source = items[index]
        const uid = Math.max(0, ...items.map(entry => Number(entry.uid || 0))) + 1
        items.push({
          ...source,
          uid,
          suffix: suffix ?? source.suffix,
          planUid: undefined,
          step: newFreeItemStep(draft, source.name, uid),
          enabled: source.enabled !== false,
        })
        selected = uid
      })
      const added = rows.value.find(entry => entry.uid === selected)
      if (added) selectedUid.value = added.uid
    })
  }

  async function createBlankCustomGroup() {
    if (!editable.value) return
    if (mode === 'stamina') {
      editor.panel.notify('warning', t('bettergiFlowStaminaNoCustomGroup'))
      return
    }
    await editor.runOperation(async () => {
      const taken = [
        ...rows.value.flatMap(row => [row.name, label(row)]),
        ...catalogs.scriptGroups.value.map(item => item.value),
        ...catalogs.jsScripts.value.map(item => item.value),
        ...catalogs.keyMouseScripts.value.map(item => item.value),
      ]
      const desired = nextBlankCustomGroupName(taken)
      const result = await editor.post<{ data?: { name?: string } }>('script-group/create-blank', {
        name: desired,
      })
      const name = String(result.data?.name ?? '').trim()
      if (!name) throw new Error(t('bettergiNewCustomGroupFailed'))
      let uid = 0
      await options.update(draft => {
        const items = draft[freeKey].items
        uid = Math.max(0, ...items.map(entry => Number(entry.uid || 0))) + 1
        items.push({
          uid,
          kind: 'scriptgroup',
          name,
          enabled: true,
          step: newFreeItemStep(draft, name, uid),
        })
      })
      const added = rows.value.find(row => row.uid === uid)
      if (added) selectedUid.value = added.uid
    })
  }

  function remove(row: Entry) {
    if (!editable.value) return
    void editor.runOperation(async () => {
      await options.update(draft => {
        if (mode === 'stamina') {
          draft.daily.staminaOrder = draft.daily.staminaOrder.filter(item => item.uid !== row.planUid)
        } else {
          draft[freeKey].items = draft[freeKey].items.filter((item, index) => freeRowKey(item, index) !== row.uid)
        }
      })
      if (selectedUid.value === row.uid) selectedUid.value = undefined
    })
  }

  function removeMany(targets: Entry[]) {
    if (!editable.value || !targets.length) return
    const gone = new Set(targets.map(row => row.uid))
    void editor.runOperation(async () => {
      await options.update(draft => {
        if (mode === 'stamina') {
          draft.daily.staminaOrder = draft.daily.staminaOrder.filter(item => !gone.has(numericUid(item.uid)))
        } else {
          draft[freeKey].items = draft[freeKey].items.filter((item, index) => !gone.has(freeRowKey(item, index)))
        }
      })
      if (selectedUid.value != null && gone.has(selectedUid.value)) selectedUid.value = undefined
    })
  }

  function clear() {
    if (!editable.value) return
    void editor.runOperation(async () => {
      await options.update(draft => {
        if (mode === 'stamina') draft.daily.staminaOrder = []
        else draft[freeKey].items = []
      })
      selectedUid.value = undefined
    })
  }

  function reorder(next: Entry[]) {
    if (!editable.value || editor.disabled.value) return
    if (next.length !== rows.value.length) return
    void editor.runOperation(async () => {
      await options.update(draft => {
        if (mode === 'stamina') {
          const byUid = new Map(draft.daily.staminaOrder.map(item => [numericUid(item.uid), item]))
          const ordered = next.map(row => byUid.get(row.uid)).filter((item): item is StaminaItem => Boolean(item))
          if (ordered.length === draft.daily.staminaOrder.length) draft.daily.staminaOrder = ordered
        } else {
          const items = draft[freeKey].items
          const byUid = new Map(items.map((item, index) => [freeRowKey(item, index), item]))
          const ordered = next.map(row => byUid.get(row.uid)).filter((item): item is FreeItem => Boolean(item))
          if (ordered.length === items.length) draft[freeKey].items = ordered
        }
      })
    })
  }

  function rename(row: Entry, names: { displayName: string; suffix: string }) {
    if (!editable.value) return
    const displayName = names.displayName.trim()
    const suffix = names.suffix.trim()
    if ((row.displayName ?? '') === displayName && (row.suffix ?? '') === suffix) return
    void editor.runOperation(async () => {
      await options.update(draft => {
        if (mode === 'stamina') {
          const item = draft.daily.staminaOrder.find(entry => entry.uid === row.planUid)
          if (!item) return
          item.displayName = displayName || undefined
          item.suffix = suffix || undefined
        } else {
          const item = draft[freeKey].items.find((entry, index) => freeRowKey(entry, index) === row.uid)
          if (!item) return
          item.displayName = displayName || undefined
          item.suffix = suffix || undefined
        }
      })
    })
  }

  return {
    editable,
    rows,
    selected,
    selectedUid,
    label,
    prefixLabel,
    enabled,
    inDragon,
    groupName,
    toggle,
    setEnabled,
    add,
    createBlankCustomGroup,
    duplicate,
    remove,
    removeMany,
    clear,
    reorder,
    rename,
  }
}
