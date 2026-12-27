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
  advancedStrategyTaskSettings,
  clearAuthoredOverride,
  duplicateAdvancedStrategy,
  effectiveAdvancedStrategyName,
  nextAdvancedStrategyCopyName,
  normalizeAdvancedStrategies,
  recordAuthoredOverride,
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
  // 多项共用字段只归并保存在通用；专属页只保留超出通用归并的字段，不再重复。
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
  for (const scope of ADVANCED_STRATEGY_SCOPES.filter(item => item !== 'general')) {
    const keys = keysOf(scope)
    for (const key of keys) {
      assert.equal(generalKeys.includes(key), false, `${scope} 不应重复通用字段 ${key}`)
    }
    assert.equal(keys.includes('enabled'), false)
    assert.equal(keys.includes('autoFightEnabled'), false)
    assert.equal(keys.includes('strategyName'), false)
    assert.equal(keys.length, new Set(keys).size)
  }

  // 秘境、危战的高级项全部是多项共用字段，归并后专属页为空。
  assert.deepEqual(keysOf('domain'), [])
  assert.deepEqual(keysOf('stygian'), [])
  assert.deepEqual(keysOf('leyline'), ['LeyLineTimeout'])
  const bossKeys = keysOf('boss')
  assert.deepEqual(bossKeys, [
    'AutoBossReviveRetryCount',
    'AutoBossReturnToStatueAfterEachRound',
    'AutoBossTimeout',
  ])
  assert.equal(bossKeys.includes('fightFinishDetectEnabled'), false)
  assert.equal(bossKeys.includes('strategyName'), false)
  assert.equal(bossKeys.includes('AutoBossStrategyName'), false)
  assert.equal(bossKeys.includes('AutoBossRunCount'), false)

  const customKeys = keysOf('custom')
  for (const key of [
    'fightFinishDetectEnabled',
    'pickDropsAfterFightEnabled',
    'pickDropsAfterFightSeconds',
    'kazuhaPickupEnabled',
    'qinDoublePickUp',
    'expBasedPickupEnabled',
    'battleThresholdForLoot',
    'onlyPickEliteDropsMode',
    'kazuhaPartyName',
    'timeout',
  ]) {
    assert.ok(customKeys.includes(key), `自定义组缺少 ${key}`)
  }
  assert.equal(customKeys.length, 10)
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
    tabByKey('general').sections.map(section => section.title),
    ['五项共用战斗选项', '自动检测战斗结束', '战斗中视觉识别配置', '盾奶位角色优先释放技能']
  )
  assert.deepEqual(
    tabByKey('general').sections.map(section => section.appliesTo),
    [
      ['domain', 'leyline', 'boss', 'stygian', 'custom'],
      ['boss', 'custom'],
      ['domain', 'boss', 'stygian', 'custom'],
      ['boss', 'leyline', 'custom'],
    ]
  )
  assert.deepEqual(tabByKey('domain').sections, [])
  assert.deepEqual(tabByKey('stygian').sections, [])
  assert.deepEqual(
    tabByKey('leyline').sections.map(section => [section.title, section.appliesTo]),
    [['地脉花任务专用项', ['leyline']]]
  )
  assert.deepEqual(
    tabByKey('boss').sections.map(section => [section.title, section.appliesTo]),
    [['首领任务专用项', ['boss']]]
  )
  assert.deepEqual(
    tabByKey('custom').sections.map(section => [section.title, section.appliesTo]),
    [
      ['自动检测战斗结束', ['custom']],
      ['战斗后拾取动作', ['custom']],
      ['超时设置', ['custom']],
    ]
  )
  for (const tab of ADVANCED_STRATEGY_TABS) {
    for (const section of tab.sections) assert.ok(section.appliesTo.length)
  }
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
      drawRecognitionResults: false,
      'finishDetectConfig.fastCheckEnabled': true,
    },
    boss: { AutoBossTimeout: 300 },
    custom: { timeout: 90, pickDropsAfterFightEnabled: false },
  })
  assert.deepEqual(normalized[2].settings, { custom: { timeout: 180 } })
  assert.deepEqual(normalized[3].settings, {})
})

test('旧存档专属重复字段迁入通用，已有通用值优先', () => {
  const [strategy] = normalizeAdvancedStrategies(
    JSON.stringify([
      {
        name: '默认高级策略',
        settings: {
          general: { guardianAvatar: '1' },
          domain: { enableCombatTargeting: true, guardianAvatar: '4' },
          boss: { guardianAvatar: '2', AutoBossTimeout: 360 },
          leyline: { burstEnabled: true, LeyLineTimeout: 60 },
          custom: { guardianAvatar: '4', kazuhaPickupEnabled: true },
        },
      },
    ])
  )
  assert.deepEqual(strategy.settings, {
    general: {
      guardianAvatar: '1',
      enableCombatTargeting: true,
      burstEnabled: true,
    },
    boss: { AutoBossTimeout: 360 },
    leyline: { LeyLineTimeout: 60 },
    custom: { kazuhaPickupEnabled: true },
  })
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

test('从命名策略提取当前任务设置时仅带出适用且显式设置的字段', () => {
  const [emptyDefault, strategy] = normalizeAdvancedStrategies(
    JSON.stringify([
      { name: '默认高级策略', settings: {} },
      {
        name: '综合方案',
        settings: {
          general: {
            actionSchedulerByCd: '钟离,10',
            swimmingEnabled: false,
            enableCombatTargeting: true,
            lockLostWaitTime: 0.8,
            guardianAvatar: '3',
            burstEnabled: false,
            'finishDetectConfig.fastCheckEnabled': true,
            'finishDetectConfig.rotaryFactor': 10,
          },
          leyline: { LeyLineTimeout: 75 },
          boss: {
            AutoBossReviveRetryCount: 5,
            AutoBossReturnToStatueAfterEachRound: false,
            AutoBossTimeout: 360,
          },
          custom: {
            fightFinishDetectEnabled: true,
            timeout: 90,
            pickDropsAfterFightEnabled: true,
            kazuhaPickupEnabled: false,
          },
        },
      },
    ])
  )
  assert.deepEqual(advancedStrategyTaskSettings(emptyDefault, 'domain'), {})
  assert.deepEqual(advancedStrategyTaskSettings(strategy, 'domain'), {
    actionSchedulerByCd: '钟离,10',
    swimmingEnabled: false,
    enableCombatTargeting: true,
    lockLostWaitTime: 0.8,
  })
  assert.deepEqual(advancedStrategyTaskSettings(strategy, 'stygian'), {
    actionSchedulerByCd: '钟离,10',
    swimmingEnabled: false,
    enableCombatTargeting: true,
    lockLostWaitTime: 0.8,
  })
  assert.deepEqual(advancedStrategyTaskSettings(strategy, 'leyline'), {
    actionSchedulerByCd: '钟离,10',
    swimmingEnabled: false,
    guardianAvatar: '3',
    burstEnabled: false,
    LeyLineTimeout: 75,
  })
  const boss = advancedStrategyTaskSettings(strategy, 'boss')
  assert.deepEqual(boss, {
    actionSchedulerByCd: '钟离,10',
    swimmingEnabled: false,
    enableCombatTargeting: true,
    lockLostWaitTime: 0.8,
    guardianAvatar: '3',
    burstEnabled: false,
    'finishDetectConfig.fastCheckEnabled': true,
    'finishDetectConfig.rotaryFactor': 10,
    AutoBossReviveRetryCount: 5,
    AutoBossReturnToStatueAfterEachRound: false,
    AutoBossTimeout: 360,
  })
  assert.equal('guardianAvatar' in advancedStrategyTaskSettings(strategy, 'domain'), false)
  assert.equal('AutoBossTimeout' in advancedStrategyTaskSettings(strategy, 'custom'), false)
  assert.equal('LeyLineTimeout' in advancedStrategyTaskSettings(strategy, 'custom'), false)
  assert.deepEqual(advancedStrategyTaskSettings(strategy, 'custom'), {
    actionSchedulerByCd: '钟离,10',
    swimmingEnabled: false,
    enableCombatTargeting: true,
    lockLostWaitTime: 0.8,
    guardianAvatar: '3',
    burstEnabled: false,
    'finishDetectConfig.fastCheckEnabled': true,
    'finishDetectConfig.rotaryFactor': 10,
    fightFinishDetectEnabled: true,
    timeout: 90,
    pickDropsAfterFightEnabled: true,
    kazuhaPickupEnabled: false,
  })
})

test('schema=2 preserves inherited model metadata and leyline private values', () => {
  const stored = [
    {
      name: DEFAULT_ADVANCED_STRATEGY_NAME,
      schema: 2,
      settings: { general: { lockLostWaitTime: 0.4 }, leyline: { burstEnabled: true } },
      leylineBase: { burstEnabled: false, swimmingEnabled: true },
      authored: { general: { burstEnabled: false } },
    },
    {
      name: 'delta',
      schema: 2,
      settings: {
        general: { enableCombatTargeting: true },
        leyline: { burstEnabled: false },
      },
      authored: { general: { enableCombatTargeting: true } },
    },
  ]
  const normalized = normalizeAdvancedStrategies(stored)
  assert.equal(normalized[0].schema, 2)
  assert.deepEqual(normalized[0].leylineBase, stored[0].leylineBase)
  assert.deepEqual(normalized[0].authored, { general: { burstEnabled: false } })
  assert.equal(normalized[0].settings.leyline?.burstEnabled, true)
  assert.equal(normalized[1].schema, 2)
  assert.deepEqual(normalized[1].authored, { general: { enableCombatTargeting: true } })
  assert.deepEqual(normalized[1].settings.general, { enableCombatTargeting: true })
  assert.equal(normalized[1].settings.leyline?.burstEnabled, false)
  assert.equal('burstEnabled' in (normalized[1].settings.general ?? {}), false)
})

test('copying schema=2 default keeps the effective leylline values instead of leaking global baseline', () => {
  const source = {
    name: DEFAULT_ADVANCED_STRATEGY_NAME,
    schema: 2,
    settings: {
      general: { burstEnabled: false, lockLostWaitTime: 0.5 },
      leyline: { burstEnabled: true },
    },
    leylineBase: { burstEnabled: true, swimmingEnabled: true },
  }
  const copied = duplicateAdvancedStrategy(source, '副本')
  assert.equal(copied.name, '副本')
  assert.equal(copied.schema, 2)
  assert.equal(copied.settings.leyline?.burstEnabled, true)
  // 通用完整快照保留用于自定义组/任务继承，但副本有等价的地脉花显式值。
  assert.equal(copied.settings.general?.burstEnabled, false)
  assert.equal(copied.settings.leyline?.swimmingEnabled, true)
  // 播种/补齐的完整 settings 不是作者增量；只有用户真正写过的才进入 authored。
  assert.equal(copied.authored, undefined)

  source.authored = { general: { burstEnabled: false } }
  const explicitCopy = duplicateAdvancedStrategy(source, 'explicit-copy')
  assert.deepEqual(explicitCopy.authored, { general: { burstEnabled: false } })
  assert.notEqual(explicitCopy.authored, source.authored)
})

test('authored provenance records explicit values equal to native defaults and clears only that field', () => {
  const strategy = { name: 'default', schema: 2, settings: { general: { burstEnabled: false } } }
  recordAuthoredOverride(strategy, 'general', 'burstEnabled', false)
  assert.deepEqual(strategy.authored, { general: { burstEnabled: false } })
  recordAuthoredOverride(strategy, 'custom', 'timeout', 90)
  assert.deepEqual(strategy.authored, {
    general: { burstEnabled: false },
    custom: { timeout: 90 },
  })
  clearAuthoredOverride(strategy, 'general', 'burstEnabled')
  assert.deepEqual(strategy.authored, { custom: { timeout: 90 } })
  clearAuthoredOverride(strategy, 'custom', 'timeout')
  assert.equal(strategy.authored, undefined)
})
