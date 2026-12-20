import assert from 'node:assert/strict'
import test from 'node:test'

import { nextBlankCustomGroupName } from '../src/shared/queue.ts'

test('新建自定义配置组默认名称与递增后缀', () => {
  assert.equal(nextBlankCustomGroupName([]), '新建配置组')
  assert.equal(nextBlankCustomGroupName(['其他组']), '新建配置组')
  assert.equal(nextBlankCustomGroupName(['新建配置组']), '新建配置组1')
  assert.equal(
    nextBlankCustomGroupName(['新建配置组', '新建配置组1', '新建配置组2']),
    '新建配置组3'
  )
  assert.equal(
    nextBlankCustomGroupName([' 新建配置组 ', '新建配置组1', '新建配置组3']),
    '新建配置组2'
  )
  assert.equal(nextBlankCustomGroupName([''], '新建配置组'), '新建配置组')
})
