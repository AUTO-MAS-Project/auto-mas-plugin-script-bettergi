import { ref, type Ref } from 'vue'
import { isAbortError, type Value } from './operations.ts'

export type DraftSettings = Record<string, Value>

export type DraftSnapshot<Raw> = {
  values: DraftSettings
  /** 服务端读取时绑定的归属（Default 或账号 UUID），保存必须带回。 */
  owner: string
  raw: Raw
}

export type DraftSaveRequest = {
  name: string
  sourceName: string
  settings: DraftSettings
  owner: string
}

type Options<Raw> = {
  delay?: number
  disabled: () => boolean
  active?: () => boolean
  name: () => string
  sourceName?: () => string
  load: (name: string, sourceName: string) => Promise<DraftSnapshot<Raw>>
  save: (request: DraftSaveRequest) => Promise<DraftSnapshot<Raw>>
  report: (cause: unknown) => void
  onLoaded?: (snapshot: DraftSnapshot<Raw>) => void
  onSaved?: (snapshot: DraftSnapshot<Raw>) => void
}

/**
 * 自定义组防抖草稿队列。
 *
 * - 自动保存、切页、切来源/切行/离页共用同一条串行冲刷链；在途保存后的新编辑也会继续落库。
 * - 只有 `flush` 真正确认成功才清 pending；重读前必须先冲刷，不能用旧响应或空数据盖草稿。
 * - 每次保存携带读取时服务端返回的 `owner`；即使两个 owner 内容相同，也不能错投。
 * - `flush` 不受 `disabled` 影响：切换期间 UI 会临时禁用编辑，但已有草稿仍须按旧上下文写完。
 */
export function useAutosaveDraft<Raw>(options: Options<Raw>) {
  const delay = options.delay ?? 500
  const data = ref<DraftSettings>({}) as Ref<DraftSettings>
  const loading = ref(false)
  const saving = ref(false)
  const loaded = ref(false)
  const loadError = ref('')

  let revision = 0
  let savedRevision = 0
  let loadVersion = 0
  let timer: ReturnType<typeof setTimeout> | undefined
  let pending: DraftSettings = {}
  let owner = ''
  let inFlight: Promise<boolean> | null = null

  function clearTimer() {
    if (timer) {
      clearTimeout(timer)
      timer = undefined
    }
  }

  function schedule() {
    clearTimer()
    if (options.disabled()) return
    timer = setTimeout(() => {
      timer = undefined
      void flush()
    }, delay)
  }

  function startSave(): Promise<boolean> {
    clearTimer()
    if (inFlight) return inFlight
    if (!loaded.value || revision <= savedRevision) return Promise.resolve(true)
    const sending = revision
    const snapshot = { ...pending }
    const sendingName = options.name()
    const sendingSourceName = options.sourceName?.() ?? ''
    const sendingOwner = owner
    saving.value = true
    const task = (async () => {
      let ok = false
      try {
        const result = await options.save({
          name: sendingName,
          sourceName: sendingSourceName,
          settings: snapshot,
          owner: sendingOwner,
        })
        if (!result.owner || result.owner !== sendingOwner) {
          throw new Error('配置归属已变化，请重新加载后再保存')
        }
        savedRevision = Math.max(savedRevision, sending)
        owner = result.owner
        if (revision === sending) {
          pending = {}
          data.value = { ...result.values }
        } else {
          // 保存期间的新编辑继续留在 pending，不能被本次响应覆盖或丢弃。
          for (const key of Object.keys(snapshot)) {
            if (key in pending && Object.is(pending[key], snapshot[key])) {
              delete pending[key]
            }
          }
          data.value = { ...result.values, ...pending }
        }
        options.onSaved?.(result)
        ok = true
      } catch (cause) {
        if (!isAbortError(cause)) options.report(cause)
      } finally {
        inFlight = null
        saving.value = false
        if (ok && revision > savedRevision && (options.active?.() ?? true)) schedule()
      }
      return ok
    })()
    inFlight = task
    return task
  }

  /**
   * 串行冲到没有未保存编辑。等待在途请求，再继续保存保存期间新增的修改。
   * 失败保留 pending/revision，调用方（切页、来源守卫）必须停在原上下文。
   */
  async function flush(): Promise<boolean> {
    clearTimer()
    for (;;) {
      if (inFlight) {
        if (!(await inFlight)) return false
        continue
      }
      if (!loaded.value || revision <= savedRevision) return true
      if (!(await startSave())) return false
    }
  }

  /** 重读前先确认旧草稿已按旧归属保存；失败时不重读、不清草稿。 */
  async function load(): Promise<boolean> {
    clearTimer()
    if (inFlight || revision > savedRevision) {
      if (!(await flush())) return false
    }
    const version = ++loadVersion
    const wantedName = options.name()
    const wantedSourceName = options.sourceName?.() ?? ''
    loading.value = true
    loadError.value = ''
    loaded.value = false
    pending = {}
    revision = 0
    savedRevision = 0
    owner = ''
    try {
      const result = await options.load(wantedName, wantedSourceName)
      if (version !== loadVersion) return false
      data.value = { ...result.values }
      owner = result.owner
      loaded.value = true
      options.onLoaded?.(result)
      return true
    } catch (cause) {
      if (version === loadVersion && !isAbortError(cause)) {
        loadError.value = String(cause)
        options.report(cause)
      }
      return false
    } finally {
      if (version === loadVersion) loading.value = false
    }
  }

  function update(key: string, value: Value) {
    if (options.disabled()) return
    data.value = { ...data.value, [key]: value }
    pending[key] = value
    revision++
    schedule()
  }

  /** 允许编辑后调用：先冲刷旧草稿成功，再按当前 props 重读。 */
  async function activate(): Promise<boolean> {
    return load()
  }

  /** 离开当前页签：立即冲刷已有草稿，不等待防抖窗口。 */
  function deactivate(): Promise<boolean> {
    clearTimer()
    if (inFlight || revision > savedRevision) return flush()
    return Promise.resolve(true)
  }

  /** 用户明确放弃后才调用；已发出的请求由守卫先等结算，不在此撤销。 */
  function discard() {
    clearTimer()
    pending = {}
    revision = savedRevision
  }

  return {
    data,
    loading,
    saving,
    loaded,
    loadError,
    update,
    flush,
    activate,
    deactivate,
    discard,
  }
}
