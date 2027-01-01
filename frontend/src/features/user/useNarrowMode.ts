import { ref, watch } from 'vue'

/** 浏览器本地偏好；只在明确开启时写入，首次访问（无记录）默认关闭。 */
export const NARROW_MODE_STORAGE_KEY = 'bettergi-adapter.narrow-screen-mode'

export type NarrowModeStorage = Pick<Storage, 'getItem' | 'setItem' | 'removeItem'>

function browserStorage(): NarrowModeStorage | null {
  try {
    return typeof globalThis.localStorage === 'undefined' ? null : globalThis.localStorage
  } catch {
    // 部分嵌入式页面禁用存储访问；此时仍允许在当前页面会话内切换。
    return null
  }
}

export function readNarrowMode(storage: NarrowModeStorage | null = browserStorage()): boolean {
  try {
    return storage?.getItem(NARROW_MODE_STORAGE_KEY) === '1'
  } catch {
    return false
  }
}

export function writeNarrowMode(
  enabled: boolean,
  storage: NarrowModeStorage | null = browserStorage()
): void {
  try {
    if (enabled) storage?.setItem(NARROW_MODE_STORAGE_KEY, '1')
    else storage?.removeItem(NARROW_MODE_STORAGE_KEY)
  } catch {
    // 写入失败只影响下次进入时的记忆，不阻断当前会话的模式切换。
  }
}

export function useNarrowModePreference(
  storage: NarrowModeStorage | null = browserStorage()
) {
  const enabled = ref(readNarrowMode(storage))
  watch(enabled, value => writeNarrowMode(value, storage))
  return enabled
}
