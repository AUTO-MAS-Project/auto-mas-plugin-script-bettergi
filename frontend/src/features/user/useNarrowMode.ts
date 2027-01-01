import { ref, watch } from 'vue'

/** 浏览器本地偏好；只在明确开启时写入，首次访问（无记录）默认关闭。 */
export const NARROW_MODE_STORAGE_KEY = 'bettergi-adapter.narrow-screen-mode'
/** 队伍卡片是独立开关，不与流程/体力列表共用状态。 */
export const TEAM_NARROW_MODE_STORAGE_KEY = 'bettergi-adapter.narrow-team-mode'

export type NarrowModeStorage = Pick<Storage, 'getItem' | 'setItem' | 'removeItem'>

function browserStorage(): NarrowModeStorage | null {
  try {
    return typeof globalThis.localStorage === 'undefined' ? null : globalThis.localStorage
  } catch {
    // 部分嵌入式页面禁用存储访问；此时仍允许在当前页面会话内切换。
    return null
  }
}

export function readNarrowMode(
  storage: NarrowModeStorage | null = browserStorage(),
  key = NARROW_MODE_STORAGE_KEY
): boolean {
  try {
    return storage?.getItem(key) === '1'
  } catch {
    return false
  }
}

export function writeNarrowMode(
  enabled: boolean,
  storage: NarrowModeStorage | null = browserStorage(),
  key = NARROW_MODE_STORAGE_KEY
): void {
  try {
    if (enabled) storage?.setItem(key, '1')
    else storage?.removeItem(key)
  } catch {
    // 写入失败只影响下次进入时的记忆，不阻断当前会话的模式切换。
  }
}

function useStoredFlag(
  key: string,
  storage: NarrowModeStorage | null = browserStorage()
) {
  const enabled = ref(readNarrowMode(storage, key))
  watch(enabled, value => writeNarrowMode(value, storage, key))
  return enabled
}

export function useNarrowModePreference(
  storage: NarrowModeStorage | null = browserStorage()
) {
  return useStoredFlag(NARROW_MODE_STORAGE_KEY, storage)
}

export function useTeamNarrowModePreference(
  storage: NarrowModeStorage | null = browserStorage()
) {
  return useStoredFlag(TEAM_NARROW_MODE_STORAGE_KEY, storage)
}
