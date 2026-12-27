import { computed, ref } from 'vue'
import type { PluginPanelChange, PluginPanelContext, PluginPanelSaveResult, PluginPanelValue } from '@auto-mas/host'

export type Value = PluginPanelValue | Value[] | { [key: string]: Value }

export function configChanges(group: string, fields: Record<string, Value>): PluginPanelChange[] {
  // 宿主可接收 JSON 配置值（例如 groups）。CUT SDK 暂时只声明标量。
  return Object.entries(fields).map(([field, value]) => ({ group, field, value })) as PluginPanelChange[]
}

export function assertSaved(panel: PluginPanelContext, result: PluginPanelSaveResult) {
  if (!result.ok) throw new Error(result.message || translate(panel, 'bettergiSaveFailed'))
}

export function translate(panel: PluginPanelContext, key: string, params?: Record<string, string | number>) {
  void panel.locale.value
  for (const full of [`panel.editor.${key}`, `panel.editor.setting.${key}`]) {
    const translated = panel.t(full, params)
    if (translated && translated !== full) return translated
  }
  return key
}

/**
 * 宿主插件面板的请求共用面板生命周期 AbortController：切换账号/页面、UI 刷新重建时，
 * 在途 fetch 会以 DOMException（`signal is aborted without reason`）或中止类错误结束。
 * 这是正常的取消，不是用户操作失败，不应弹红色错误提示或留在行内错误里。
 */
export function isAbortError(cause: unknown): boolean {
  if (!cause || typeof cause !== 'object') return false
  const record = cause as { name?: unknown; message?: unknown; code?: unknown }
  const name = String(record.name ?? '')
  if (name === 'AbortError' || name === 'CanceledError' || name === 'CancelledError') return true
  if (String(record.code ?? '') === 'ERR_CANCELED') return true
  return /signal is aborted without reason|operation was aborted|user aborted a request/i.test(
    String(record.message ?? '')
  )
}

export function useOperationStatus(panel: PluginPanelContext) {
  const pending = ref(0)
  const error = ref('')
  const disabled = computed(() => panel.locked.value || panel.busy.value || pending.value > 0)

  function report(cause: unknown) {
    if (isAbortError(cause)) return
    error.value = cause instanceof Error ? cause.message : String(cause)
    panel.notify('error', error.value)
  }

  async function runOperation(operation: () => Promise<void>) {
    pending.value++
    error.value = ''
    try {
      await operation()
    } catch (cause) {
      report(cause)
    } finally {
      pending.value--
    }
  }

  return { disabled, error, report, runOperation }
}
