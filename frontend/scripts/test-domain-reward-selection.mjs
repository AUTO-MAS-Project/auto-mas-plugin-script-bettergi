import assert from 'node:assert/strict'
import { test } from 'node:test'
import {
  REWARD_NEEDS_CONFIRM,
  rewardSelectionUpdate,
} from '../src/shared/domainRewardSelection.ts'

const ordered = ['「慈爱」的哲学', '「坚忍」的哲学', '「荣光」的哲学']

test('奖励下拉明确选择默认时写回序号 0 和空名称，清除旧选择与待确认状态', () => {
  assert.deepEqual(rewardSelectionUpdate('0', ordered), { ordinal: '0', name: '' })
  assert.deepEqual(rewardSelectionUpdate('', ordered), { ordinal: '0', name: '' })
})

test('支持继承的周表行区分继承默认行与明确不指定奖励', () => {
  assert.deepEqual(rewardSelectionUpdate('', ordered, true), { ordinal: '', name: '' })
  assert.deepEqual(rewardSelectionUpdate('0', ordered, true), { ordinal: '0', name: '' })
  assert.deepEqual(rewardSelectionUpdate('「慈爱」的哲学', ordered, true), {
    ordinal: '1',
    name: '「慈爱」的哲学',
  })
  assert.equal(rewardSelectionUpdate(REWARD_NEEDS_CONFIRM, ordered, true), null)
})

test('奖励下拉按规范名称在 BGI 顺序中的位置派生序号，非法占位不落库', () => {
  assert.deepEqual(rewardSelectionUpdate('「慈爱」的哲学', ordered), {
    ordinal: '1',
    name: '「慈爱」的哲学',
  })
  assert.deepEqual(rewardSelectionUpdate('「坚忍」的哲学', ordered), {
    ordinal: '2',
    name: '「坚忍」的哲学',
  })
  assert.equal(rewardSelectionUpdate(REWARD_NEEDS_CONFIRM, ordered), null)
  assert.equal(rewardSelectionUpdate('不在目录中的奖励', ordered), null)
})
