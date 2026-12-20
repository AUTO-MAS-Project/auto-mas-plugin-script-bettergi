import assert from 'node:assert/strict'
import test from 'node:test'

import {
  assignedTaskAdvancedStrategy,
  customTaskAdvancedKey,
  domainTaskAdvancedKey,
  leylineTaskAdvancedKey,
  normalizeTaskAdvancedAssignments,
  parseTaskAdvancedStrategies,
  withoutTaskAdvancedAssignments,
  withTaskAdvancedAssignment,
} from '../src/shared/taskAdvancedStrategies.ts'
import {
  DEFAULT_ADVANCED_STRATEGY_NAME,
  normalizeAdvancedStrategies,
} from '../src/shared/advancedStrategies.ts'

const profiles = normalizeAdvancedStrategies(
  JSON.stringify([
    { name: '默认高级策略', settings: { general: { swimmingEnabled: true } } },
    { name: '速刷秘境', settings: { general: { lockLostWaitTime: 0.8 } } },
    { name: '高难首领', settings: { boss: { AutoBossReviveRetryCount: 5 } } },
  ])
)

test('任务高级策略映射解析容错', () => {
  assert.deepEqual(parseTaskAdvancedStrategies(undefined), {})
  assert.deepEqual(parseTaskAdvancedStrategies(''), {})
  assert.deepEqual(parseTaskAdvancedStrategies('not json'), {})
  assert.deepEqual(parseTaskAdvancedStrategies('[]'), {})
  assert.deepEqual(parseTaskAdvancedStrategies({ a: 1, b: '  ', c: ' 速刷秘境 ' }), { c: '速刷秘境' })
})

test('任务队伍栏键按作用域和行唯一且默认/每日归并', () => {
  assert.equal(domainTaskAdvancedKey('daily'), 'domain:default')
  assert.equal(domainTaskAdvancedKey('default'), 'domain:default')
  assert.equal(domainTaskAdvancedKey('Monday'), 'domain:Monday')
  assert.equal(leylineTaskAdvancedKey('daily-leyline', 'daily'), 'leyline:daily')
  assert.equal(leylineTaskAdvancedKey('weekly-field-table', 'default'), 'leyline:default')
  assert.equal(leylineTaskAdvancedKey('weekly-field-table', 'Tuesday'), 'leyline:Tuesday')
  assert.equal(customTaskAdvancedKey('主队路径组'), 'custom:主队路径组')
  assert.equal(customTaskAdvancedKey('主队路径组') !== leylineTaskAdvancedKey('weekly-field-table', 'Monday'), true)
})

test('显式选择可写入、覆盖、清除并保留其他任务', () => {
  let raw = withTaskAdvancedAssignment('{}', 'domain:Monday', '速刷秘境')
  raw = withTaskAdvancedAssignment(raw, 'boss:default', '高难首领')
  assert.deepEqual(parseTaskAdvancedStrategies(raw), {
    'domain:Monday': '速刷秘境',
    'boss:default': '高难首领',
  })
  raw = withTaskAdvancedAssignment(raw, 'domain:Monday', '默认高级策略')
  assert.equal(parseTaskAdvancedStrategies(raw)['domain:Monday'], '默认高级策略')
  assert.equal(parseTaskAdvancedStrategies(raw)['boss:default'], '高难首领')
  raw = withTaskAdvancedAssignment(raw, 'domain:Monday', '')
  assert.equal('domain:Monday' in parseTaskAdvancedStrategies(raw), false)
  assert.equal(parseTaskAdvancedStrategies(raw)['boss:default'], '高难首领')
})

test('导入覆盖当前任务但不动其他任务和普通配置', () => {
  const raw = JSON.stringify({
    'boss:default': '高难首领',
    'leyline:daily': '速刷秘境',
  })
  const next = withTaskAdvancedAssignment(raw, 'leyline:daily', '默认高级策略')
  assert.deepEqual(parseTaskAdvancedStrategies(next), {
    'boss:default': '高难首领',
    'leyline:daily': '默认高级策略',
  })
  const imported = withTaskAdvancedAssignment(next, 'custom:主队路径组', '速刷秘境')
  assert.deepEqual(parseTaskAdvancedStrategies(imported), {
    'boss:default': '高难首领',
    'leyline:daily': '默认高级策略',
    'custom:主队路径组': '速刷秘境',
  })
})

test('失效引用回落到默认策略并收敛存储', () => {
  const raw = JSON.stringify({
    'domain:Monday': '已删除的策略',
    'boss:default': '高难首领',
  })
  assert.equal(
    normalizeTaskAdvancedAssignments(raw, profiles),
    JSON.stringify({
      'domain:Monday': DEFAULT_ADVANCED_STRATEGY_NAME,
      'boss:default': '高难首领',
    })
  )
  assert.equal(assignedTaskAdvancedStrategy(raw, 'domain:Monday', profiles), '默认高级策略')
  assert.equal(assignedTaskAdvancedStrategy(raw, 'boss:default', profiles), '高难首领')
  assert.equal(assignedTaskAdvancedStrategy(raw, 'stygian:default', profiles), '')
})

test('清空周表只移除对应的任务键', () => {
  const raw = JSON.stringify({
    'domain:default': '速刷秘境',
    'domain:Monday': '高难首领',
    'domain:Tuesday': '速刷秘境',
    'leyline:daily': '速刷秘境',
  })
  assert.deepEqual(
    parseTaskAdvancedStrategies(
      withoutTaskAdvancedAssignments(raw, ['domain:default', 'domain:Monday'])
    ),
    {
      'domain:Tuesday': '速刷秘境',
      'leyline:daily': '速刷秘境',
    }
  )
})
