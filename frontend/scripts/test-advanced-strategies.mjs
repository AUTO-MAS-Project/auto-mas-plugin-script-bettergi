import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

import {
  ADVANCED_GENERAL_APPLICABILITY,
  ADVANCED_GENERAL_KEYS,
  ADVANCED_STRATEGY_NAME_MAX_LENGTH,
  ADVANCED_STRATEGY_SCOPES,
  ADVANCED_STRATEGY_TABS,
  ADVANCED_UNIVERSAL_KEYS,
  DEFAULT_ADVANCED_STRATEGY_NAME,
  effectiveAdvancedStrategyName,
  nextAdvancedStrategyCopyName,
  normalizeAdvancedStrategies,
  validateAdvancedStrategyName,
} from '../src/shared/advancedStrategies.ts'

const zh = JSON.parse(
  readFileSync(
    new URL('../../src/bettergi_adapter/i18n/zh-CN.json', import.meta.url),
    'utf8'
  )
)
const editorText = key => zh[`plugins.bettergi_adapter.panel.editor.${key}`]
const tabByKey = key => ADVANCED_STRATEGY_TABS.find(tab => tab.key === key)
const keysOf = key => tabByKey(key).sections.flatMap(section => section.fields.map(field => field.key))

test('高级策略固定提供五个战斗高级标签与通用归并标签', () => {
  assert.deepEqual(
    ADVANCED_STRATEGY_TABS.map(tab => tab.key),
    ['general', 'domain', 'leyline', 'boss', 'stygian', 'custom']
  )
  assert.deepEqual(
    ADVANCED_STRATEGY_TABS.map(tab => editorText(tab.label)),
    [
      '通用策略设置',
      '秘境策略设置',
      '地脉花策略设置',
      '首领策略设置',
      '危战策略设置',
      '自定义配置策略设置',
    ]
  )
})

test('字段来自真实 AutoFight 战斗高级项，不再混入任务养成/树脂/日常设置', () => {
  // 五项都有且语义一致的字段只在通用保存一份；多项共用的字段也归并到通用，
  // 但继续保留在各自任务高级页中作为该任务的专属覆盖。
  assert.deepEqual(ADVANCED_UNIVERSAL_KEYS, ['actionSchedulerByCd', 'swimmingEnabled'])
  const generalKeys = keysOf('general')
  assert.equal(generalKeys.length, 24)
  assert.deepEqual(generalKeys, ADVANCED_GENERAL_KEYS)
  assert.equal(new Set(generalKeys).size, generalKeys.length)
  const generalFields = tabByKey('general').sections.flatMap(section => section.fields)
  for (const item of generalFields) assert.ok(item.appliesTo?.length, `${item.key} 缺少适用任务标注`)
  for (const scope of ADVANCED_STRATEGY_SCOPES.filter(item => item !== 'general')) {
    assert.ok(generalKeys.includes('actionSchedulerByCd') && keysOf(scope).includes('actionSchedulerByCd') === false)
    assert.ok(generalKeys.includes('swimmingEnabled') && keysOf(scope).includes('swimmingEnabled') === false)
  }
  const allTasks = ['domain', 'leyline', 'boss', 'stygian', 'custom']
  for (const key of ADVANCED_UNIVERSAL_KEYS) {
    assert.deepEqual(ADVANCED_GENERAL_APPLICABILITY[key], allTasks)
  }
  for (const key of [
    'enableCombatTargeting',
    'lockLostWaitTime',
    'damageNumberRecognitionMode',
    'targetingDetectionInterval',
    'drawRecognitionResults',
  ]) {
    assert.ok(generalKeys.includes(key), `通用缺少索敌字段 ${key}`)
    assert.deepEqual(ADVANCED_GENERAL_APPLICABILITY[key], ['domain', 'boss', 'stygian', 'custom'])
  }
  for (const key of ['guardianAvatar', 'guardianCombatSkip', 'burstEnabled', 'guardianAvatarHold']) {
    assert.ok(generalKeys.includes(key), `通用缺少盾奶字段 ${key}`)
    assert.deepEqual(ADVANCED_GENERAL_APPLICABILITY[key], ['boss', 'leyline', 'custom'])
  }
  for (const key of generalKeys.filter(key => key.startsWith('finishDetectConfig.'))) {
    assert.deepEqual(ADVANCED_GENERAL_APPLICABILITY[key], ['boss', 'custom'])
  }
  assert.equal(generalKeys.filter(key => key.startsWith('finishDetectConfig.')).length, 13)
  assert.equal(generalKeys.includes('timeout'), false)
  assert.equal(generalKeys.includes('fightFinishDetectEnabled'), false)
  assert.equal(generalKeys.includes('LeyLineTimeout'), false)
  // 专属页保持完整，通用同名字段只是该任务的基线，专属值可以覆盖它。
  assert.ok(keysOf('domain').includes('enableCombatTargeting'))
  assert.ok(keysOf('boss').includes('guardianAvatar'))
  assert.ok(keysOf('custom').includes('finishDetectConfig.fastCheckEnabled'))
  for (const scope of ADVANCED_STRATEGY_SCOPES.filter(item => item !== 'general')) {
    const keys = keysOf(scope)
    assert.equal(keys.includes('actionSchedulerByCd'), false, `${scope} 不应重复 CD 调度`)
    assert.equal(keys.includes('swimmingEnabled'), false, `${scope} 不应重复游泳检测`)
    assert.equal(keys.includes('enabled'), false)
    assert.equal(keys.includes('autoFightEnabled'), false)
    assert.equal(keys.includes('strategyName'), false)
    assert.equal(keys.includes('autoFightEnabled'), false)
    assert.equal(keys.length, new Set(keys).size)
  }

  assert.deepEqual(keysOf('domain'), [
    'enableCombatTargeting',
    'lockLostWaitTime',
    'damageNumberRecognitionMode',
    'targetingDetectionInterval',
    'drawRecognitionResults',
  ])
  assert.deepEqual(keysOf('stygian'), keysOf('domain'))
  assert.deepEqual(keysOf('leyline'), [
    'guardianAvatar',
    'guardianCombatSkip',
    'burstEnabled',
    'guardianAvatarHold',
    'LeyLineTimeout',
  ])
  const bossKeys = keysOf('boss')
  for (const key of [
    'finishDetectConfig.fastCheckEnabled',
    'finishDetectConfig.rotaryFactor',
    'finishDetectConfig.paimonEndCheckDelay',
    'enableCombatTargeting',
    'lockLostWaitTime',
    'guardianAvatar',
    'burstEnabled',
    'AutoBossReviveRetryCount',
    'AutoBossReturnToStatueAfterEachRound',
    'AutoBossTimeout',
  ]) {
    assert.ok(bossKeys.includes(key), `首领缺少 ${key}`)
  }
  assert.equal(bossKeys.includes('fightFinishDetectEnabled'), false)
  assert.equal(bossKeys.includes('strategyName'), false)
  assert.equal(bossKeys.includes('AutoBossStrategyName'), false)
  assert.equal(bossKeys.includes('AutoBossRunCount'), false)

  const customKeys = keysOf('custom')
  for (const key of [
    'fightFinishDetectEnabled',
    'finishDetectConfig.fastCheckEnabled',
    'enableCombatTargeting',
    'guardianAvatar',
    'pickDropsAfterFightEnabled',
    'pickDropsAfterFightSeconds',
    'onlyPickEliteDropsMode',
    'battleThresholdForLoot',
    'kazuhaPickupEnabled',
    'timeout',
  ]) {
    assert.ok(customKeys.includes(key), `自定义组缺少 ${key}`)
  }
  assert.equal(customKeys.includes('strategyName'), false)

  // 旧错误模型中的任务设置名不得再出现。
  const allKeys = new Set(ADVANCED_STRATEGY_TABS.flatMap(tab => keysOf(tab.key)))
  for (const forbidden of [
    'CraftingBenchCountry',
    'SecretTreasureObjects',
    'originalResinUseCount',
    'AutoBossRunCount',
    'stygian.bossNum',
    'DomainName',
    'leylineDailyEnabled',
  ]) {
    assert.equal(allKeys.has(forbidden), false, `不应包含 ${forbidden}`)
  }
})

test('AutoFight 字段分组沿用原生顺序与分组标题', () => {
  assert.deepEqual(
    tabByKey('domain').sections.map(section => section.title),
    ['战斗中视觉识别配置']
  )
  assert.deepEqual(
    tabByKey('custom').sections.map(section => section.title),
    [
      '自动检测战斗结束',
      '战斗中视觉识别配置',
      '盾奶位角色优先释放技能',
      '战斗后拾取动作',
      '其他高级选项',
    ]
  )
  assert.deepEqual(
    tabByKey('boss').sections.map(section => section.title),
    [
      '自动检测战斗结束',
      '战斗中视觉识别配置',
      '盾奶位角色优先释放技能',
      '其他高级选项',
    ]
  )
})

test('按作用域保存真实 AutoFight 覆盖值，兼容旧自由文本引用但丢弃未知设置', () => {
  const raw = JSON.stringify([
    {
      name: ' 速刷方案 ',
      settings: {
        general: {
          actionSchedulerByCd: '钟离,12;白术',
          swimmingEnabled: false,
          enableCombatTargeting: true,
          guardianAvatar: '4',
          'finishDetectConfig.checkEndDelay': '0.5',
          timeout: 999,
          illegitimate: true,
        },
        domain: {
          enableCombatTargeting: true,
          drawRecognitionResults: false,
          originalResinUseCount: 5,
        },
        boss: {
          'finishDetectConfig.fastCheckEnabled': true,
          AutoBossTimeout: 300,
          AutoBossRunCount: 99,
        },
        custom: { timeout: 90, pickDropsAfterFightEnabled: false },
      },
    },
    {
      name: '默认高级策略',
      settings: {
        general: { swimmingEnabled: true },
        custom: { timeout: 120 },
      },
    },
    { name: '速刷方案', settings: { general: { swimmingEnabled: true } } },
    { name: '第二个方案', settings: { custom: { timeout: 180 } } },
    { name: '  ', settings: {} },
    null,
  ])
  const normalized = normalizeAdvancedStrategies(raw, [
    '旧版高级策略',
    '速刷方案',
    '',
    '默认高级策略',
    '旧版高级策略',
  ])
  assert.deepEqual(
    normalized.map(item => item.name),
    ['默认高级策略', '速刷方案', '第二个方案', '旧版高级策略']
  )
  assert.deepEqual(normalized[0].settings, {
    general: { swimmingEnabled: true },
    custom: { timeout: 120 },
  })
  assert.deepEqual(normalized[1].settings, {
    general: {
      actionSchedulerByCd: '钟离,12;白术',
      swimmingEnabled: false,
      enableCombatTargeting: true,
      guardianAvatar: '4',
      'finishDetectConfig.checkEndDelay': '0.5',
    },
    domain: { enableCombatTargeting: true, drawRecognitionResults: false },
    boss: { 'finishDetectConfig.fastCheckEnabled': true, AutoBossTimeout: 300 },
    custom: { timeout: 90, pickDropsAfterFightEnabled: false },
  })
  assert.deepEqual(normalized[2].settings, { custom: { timeout: 180 } })
  assert.deepEqual(normalized[3].settings, {})
})

test('旧错误扁平键不会被当成真实战斗高级设置', () => {
  const [strategy] = normalizeAdvancedStrategies(
    JSON.stringify([
      {
        name: '默认高级策略',
        settings: { 'general.timeout': 90, 'domain.originalResinUseCount': 5 },
      },
    ])
  )
  assert.deepEqual(strategy.settings, {})
})

test('损坏或缺失的持久化数据回退为唯一的默认策略', () => {
  for (const raw of [undefined, null, '', 'not-json', '{}', '123', '[null, 1]']) {
    assert.deepEqual(normalizeAdvancedStrategies(raw), [
      { name: DEFAULT_ADVANCED_STRATEGY_NAME, settings: {} },
    ])
  }
})

test('队伍引用为空或失效时回落到默认高级策略', () => {
  const strategies = normalizeAdvancedStrategies(
    JSON.stringify([{ name: '高难首领', settings: { boss: { AutoBossTimeout: 360 } } }])
  )
  assert.equal(effectiveAdvancedStrategyName('', strategies), '默认高级策略')
  assert.equal(effectiveAdvancedStrategyName(undefined, strategies), '默认高级策略')
  assert.equal(effectiveAdvancedStrategyName('已删除', strategies), '默认高级策略')
  assert.equal(effectiveAdvancedStrategyName(' 高难首领 ', strategies), '高难首领')
  assert.equal(effectiveAdvancedStrategyName('默认高级策略', []), '默认高级策略')
})

test('新建与重命名共用校验：必填、长度、默认保留名、同名报错', () => {
  const strategies = normalizeAdvancedStrategies(
    JSON.stringify([{ name: '高难首领', settings: {} }])
  )
  assert.equal(validateAdvancedStrategyName('', strategies), 'empty')
  assert.equal(validateAdvancedStrategyName('   ', strategies), 'empty')
  assert.equal(validateAdvancedStrategyName(undefined, strategies), 'empty')
  assert.equal(validateAdvancedStrategyName('默认高级策略', strategies), 'reserved')
  assert.equal(validateAdvancedStrategyName(' 默认高级策略 ', strategies), 'reserved')
  assert.equal(validateAdvancedStrategyName('高难首领', strategies), 'duplicate')
  assert.equal(validateAdvancedStrategyName('高难首领', strategies, '高难首领'), '')
  assert.equal(validateAdvancedStrategyName('高难首领', strategies, '其他名称'), 'duplicate')
  assert.equal(validateAdvancedStrategyName('新方案', strategies), '')
  assert.equal(
    validateAdvancedStrategyName('策'.repeat(ADVANCED_STRATEGY_NAME_MAX_LENGTH), strategies),
    ''
  )
  assert.equal(
    validateAdvancedStrategyName('策'.repeat(ADVANCED_STRATEGY_NAME_MAX_LENGTH + 1), strategies),
    'too_long'
  )
})

test('复制自动生成不重名且不超长的候选名称', () => {
  const existing = normalizeAdvancedStrategies(
    JSON.stringify([
      { name: '高难首领 - 副本', settings: {} },
      { name: '高难首领 - 副本 2', settings: {} },
    ])
  )
  const next = nextAdvancedStrategyCopyName('高难首领', existing)
  assert.equal(next, '高难首领 - 副本 3')
  assert.equal(validateAdvancedStrategyName(next, existing), '')

  const defaultCopy = nextAdvancedStrategyCopyName('默认高级策略', existing)
  assert.equal(defaultCopy, '默认高级策略 - 副本')
  assert.equal(validateAdvancedStrategyName(defaultCopy, existing), '')

  const longName = '长'.repeat(ADVANCED_STRATEGY_NAME_MAX_LENGTH)
  const first = nextAdvancedStrategyCopyName(longName, existing)
  assert.equal(Array.from(first).length, ADVANCED_STRATEGY_NAME_MAX_LENGTH)
  assert.ok(first.endsWith(' - 副本'))
  const second = nextAdvancedStrategyCopyName(longName, [
    ...existing,
    { name: first, settings: {} },
  ])
  assert.notEqual(second, first)
  assert.ok(Array.from(second).length <= ADVANCED_STRATEGY_NAME_MAX_LENGTH)
})
