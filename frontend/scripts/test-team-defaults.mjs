import assert from 'node:assert/strict'
import test from 'node:test'

import {
  DEFAULT_TEAM_ADVANCED_STRATEGY,
  defaultTeamAdvanced,
  defaultTeamFieldPatch,
  defaultTeamName,
  defaultTeamStrategy,
  nextTeamCopyName,
} from '../src/shared/teamDefaults.ts'

const STRATEGIES = [
  { value: '根据队伍自动选择', label: '根据队伍自动选择' },
  { value: '雷电将军-班尼特-行秋-香菱', label: '雷电将军-班尼特-行秋-香菱' },
]

test('默认队伍的名称与通用战斗队伍同源，包括空值', () => {
  assert.equal(defaultTeamName('主队'), '主队')
  assert.equal(defaultTeamName(''), '')
  assert.equal(defaultTeamName(undefined), '')
  assert.deepEqual(defaultTeamFieldPatch('name', '新主队'), { party_name: '新主队' })
  assert.deepEqual(defaultTeamFieldPatch('name', ''), { party_name: '' })
})

test('默认队伍的普通策略与顶部通用策略同口径，空值回显首项', () => {
  assert.equal(defaultTeamStrategy('', STRATEGIES), '根据队伍自动选择')
  assert.equal(defaultTeamStrategy('雷电将军-班尼特-行秋-香菱', STRATEGIES), '雷电将军-班尼特-行秋-香菱')
  assert.equal(defaultTeamStrategy(undefined, []), '')
  const explicit = defaultTeamFieldPatch('strategy', '雷电将军-班尼特-行秋-香菱')
  assert.deepEqual(explicit, { auto_boss_strategy_name: '雷电将军-班尼特-行秋-香菱' })
  assert.deepEqual(defaultTeamFieldPatch('strategy', ''), { auto_boss_strategy_name: '' })
})

test('默认高级策略有独立字段与默认值，清空后保持为空', () => {
  assert.equal(DEFAULT_TEAM_ADVANCED_STRATEGY, '默认高级策略')
  assert.equal(defaultTeamAdvanced(undefined), DEFAULT_TEAM_ADVANCED_STRATEGY)
  assert.equal(defaultTeamAdvanced(null), DEFAULT_TEAM_ADVANCED_STRATEGY)
  assert.equal(defaultTeamAdvanced(''), '')
  assert.equal(defaultTeamAdvanced('自定义默认文本'), '自定义默认文本')
  assert.deepEqual(defaultTeamFieldPatch('advancedStrategy', '自定义默认文本'), {
    default_advanced_strategy: '自定义默认文本',
  })
})

test('三个默认行字段映射到互不相同的 one_dragon 字段', () => {
  const fields = [
    defaultTeamFieldPatch('name', 'x'),
    defaultTeamFieldPatch('strategy', 'x'),
    defaultTeamFieldPatch('advancedStrategy', 'x'),
  ].map(patch => Object.keys(patch)[0])
  assert.deepEqual(fields, ['party_name', 'auto_boss_strategy_name', 'default_advanced_strategy'])
  assert.equal(fields.includes('teams'), false)
})

test('复制通用兜底队伍生成不重名、可递增的副本名称', () => {
  assert.equal(nextTeamCopyName('通用主队', []), '通用主队 - 副本')
  assert.equal(nextTeamCopyName('通用主队', ['通用主队 - 副本']), '通用主队 - 副本 2')
  assert.equal(
    nextTeamCopyName('通用主队', ['通用主队 - 副本', '通用主队 - 副本 2']),
    '通用主队 - 副本 3'
  )
  assert.equal(nextTeamCopyName('', [], '通用队伍'), '通用队伍 - 副本')
  assert.equal(nextTeamCopyName('  主队  ', ['主队 - 副本']), '主队 - 副本 2')
})
