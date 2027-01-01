import assert from 'node:assert/strict'
import test from 'node:test'
import { nextTick } from 'vue'

import {
  NARROW_MODE_STORAGE_KEY,
  TEAM_NARROW_MODE_STORAGE_KEY,
  readNarrowMode,
  useNarrowModePreference,
  useTeamNarrowModePreference,
  writeNarrowMode,
} from '../src/features/user/useNarrowMode.ts'

function memoryStorage(initial = {}) {
  const data = new Map(Object.entries(initial))
  return {
    data,
    has(key) {
      return data.has(key)
    },
    getItem(key) {
      return data.has(key) ? data.get(key) : null
    },
    setItem(key, value) {
      data.set(key, String(value))
    },
    removeItem(key) {
      data.delete(key)
    },
  }
}

test('没有本地记录时默认关闭，只接受明确开启标记', () => {
  assert.equal(readNarrowMode(memoryStorage()), false)
  assert.equal(readNarrowMode(memoryStorage({ [NARROW_MODE_STORAGE_KEY]: '0' })), false)
  assert.equal(readNarrowMode(memoryStorage({ [NARROW_MODE_STORAGE_KEY]: 'true' })), false)
  assert.equal(readNarrowMode(memoryStorage({ [NARROW_MODE_STORAGE_KEY]: '1' })), true)
})

test('开启写入本地，关闭移除记录，重进仍能读回', () => {
  const storage = memoryStorage()
  writeNarrowMode(true, storage)
  assert.equal(storage.getItem(NARROW_MODE_STORAGE_KEY), '1')
  assert.equal(readNarrowMode(storage), true)
  writeNarrowMode(false, storage)
  assert.equal(storage.has(NARROW_MODE_STORAGE_KEY), false)
  assert.equal(readNarrowMode(storage), false)
})

test('存储不可访问时不阻断当前会话切换', async () => {
  const blocked = {
    getItem() {
      throw new Error('blocked')
    },
    setItem() {
      throw new Error('blocked')
    },
    removeItem() {
      throw new Error('blocked')
    },
  }
  assert.equal(readNarrowMode(blocked), false)
  assert.doesNotThrow(() => writeNarrowMode(true, blocked))
  const enabled = useNarrowModePreference(blocked)
  enabled.value = true
  await nextTick()
  assert.equal(enabled.value, true)
  enabled.value = false
  await nextTick()
  assert.equal(enabled.value, false)
})

test('页面内开关状态写入同一份本地偏好', async () => {
  const storage = memoryStorage()
  const enabled = useNarrowModePreference(storage)
  assert.equal(enabled.value, false)
  enabled.value = true
  await nextTick()
  assert.equal(storage.getItem(NARROW_MODE_STORAGE_KEY), '1')
  enabled.value = false
  await nextTick()
  assert.equal(storage.getItem(NARROW_MODE_STORAGE_KEY), null)
})

test('队伍卡片使用独立键，开合不改变流程列表的偏好', async () => {
  assert.notEqual(TEAM_NARROW_MODE_STORAGE_KEY, NARROW_MODE_STORAGE_KEY)
  const storage = memoryStorage()
  const flowMode = useNarrowModePreference(storage)
  const teamMode = useTeamNarrowModePreference(storage)
  assert.equal(flowMode.value, false)
  assert.equal(teamMode.value, false)
  teamMode.value = true
  await nextTick()
  assert.equal(storage.getItem(TEAM_NARROW_MODE_STORAGE_KEY), '1')
  assert.equal(storage.getItem(NARROW_MODE_STORAGE_KEY), null)
  assert.equal(flowMode.value, false)
  assert.equal(readNarrowMode(storage, TEAM_NARROW_MODE_STORAGE_KEY), true)
  const reopenedFlow = useNarrowModePreference(storage)
  const reopenedTeam = useTeamNarrowModePreference(storage)
  assert.equal(reopenedFlow.value, false)
  assert.equal(reopenedTeam.value, true)
})
