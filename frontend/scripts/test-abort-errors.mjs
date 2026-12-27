import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

import { isAbortError, useOperationStatus } from '../src/shared/operations.ts'

test('识别宿主面板请求被中止的各类形态', () => {
  assert.equal(isAbortError(new DOMException('signal is aborted without reason', 'AbortError')), true)
  assert.equal(isAbortError(new Error('signal is aborted without reason')), true)
  assert.equal(isAbortError({ name: 'AbortError', message: '' }), true)
  assert.equal(isAbortError({ name: 'CanceledError', message: 'canceled' }), true)
  assert.equal(isAbortError({ code: 'ERR_CANCELED', message: 'canceled' }), true)
  assert.equal(isAbortError(new DOMException('The operation was aborted.', 'AbortError')), true)
})

test('真实错误仍然报告', () => {
  assert.equal(isAbortError(new Error('网络断开')), false)
  assert.equal(isAbortError(new DOMException('超时', 'TimeoutError')), false)
  assert.equal(isAbortError(null), false)
  assert.equal(isAbortError('signal is aborted without reason'), false)
})

test('useOperationStatus.report 忽略中止，不弹错误通知', () => {
  const notices = []
  const panel = {
    locked: { value: false },
    busy: { value: false },
    notify: (severity, message) => notices.push([severity, message]),
  }
  const { error, report } = useOperationStatus(panel)
  report(new DOMException('signal is aborted without reason', 'AbortError'))
  assert.deepEqual(notices, [])
  assert.equal(error.value, '')

  report(new Error('真实失败'))
  assert.deepEqual(notices, [['error', '真实失败']])
  assert.equal(error.value, '真实失败')
})

test('会显示行内错误的位置都过滤了中止错误', () => {
  for (const file of [
    'features/user/FlowSettings.vue',
    'features/user/GameClient.vue',
    'features/user/ProjectEditor.vue',
    'features/user/UserPanel.vue',
    'features/user/useGroupSettings.ts',
    'shared/autosaveDraft.ts',
  ]) {
    const source = readFileSync(new URL(`../src/${file}`, import.meta.url), 'utf8')
    assert.match(source, /\bisAbortError\b/, file)
  }
})
