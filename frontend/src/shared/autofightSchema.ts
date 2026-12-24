import {
  BUILTIN_GROUP_SETTING_SECTIONS,
  type DragonSettingField,
  type DragonSettingSection,
} from './groupSettingsSchema.ts'
export { autoFightOptionBlocks } from './autofightGroups.ts'
export type { AutoFightOptionBlock } from './autofightGroups'

/**
 * 「战斗策略高级」字段。
 *
 * 四个内置战斗组共享适配层的 AutoFight 默认值记录，但每个标签页只展示该任务
 * 真正会消费的字段；写入目标由后端按任务投影，不是把同一扁平对象套给四组。
 * 自定义 ScriptGroup 使用自己独立的组级 pathingConfig.autoFightConfig。
 */

export const AUTOFIGHT_ADVANCED_TITLE = 'bettergiAutoFightAdvancedTab'

const DAMAGE_MODE_OPTIONS = [
  { label: '禁用', value: '0' },
  { label: 'OCR识别', value: '1' },
  { label: '颜色识别', value: '2' },
]

const AVATAR_INDEX_OPTIONS = ['1', '2', '3', '4'].map(value => ({
  label: `bettergiPartySlot${value}`,
  value,
}))

const ONLY_ELITE_OPTIONS = [
  { label: '关闭功能', value: 'Closed' },
  { label: '非精英允许自动拾取', value: 'AllowAutoPickupForNonElite' },
  { label: '非精英关闭自动拾取', value: 'DisableAutoPickupForNonElite' },
]

const shared = (
  key: string,
  label: string,
  type: DragonSettingField['type'],
  extra: Partial<DragonSettingField> = {}
): DragonSettingField => ({ key, label, type, source: 'autoFight', ...extra })

const groupField = (
  key: string,
  label: string,
  type: DragonSettingField['type'],
  extra: Partial<DragonSettingField> = {}
): DragonSettingField => ({ key, label, type, ...extra })

const sharedEnabled = shared(
  'enabled',
  '启用共享战斗默认',
  'bool',
  {
    help:
      'bettergiSharedEnabledHelp',
  }
)

const sharedTargeting: DragonSettingField[] = [
  shared('enableCombatTargeting', '战斗中持续索敌', 'bool', {
    autoFightGroup: 'combatVision',
    help: 'bettergiSharedEnableCombatTargetingHelp',
  }),
  shared('lockLostWaitTime', '脱锁等待时间（秒）', 'number', {
    min: 0,
    step: 0.1,
    autoFightGroup: 'combatVision',
    help: 'bettergiSharedLockLostWaitTimeHelp',
  }),
  shared('damageNumberRecognitionMode', '伤害数字识别模式', 'select', {
    options: DAMAGE_MODE_OPTIONS,
    ownDefault: true,
    autoFightGroup: 'combatVision',
    help: 'bettergiSharedDamageNumberRecognitionModeHelp',
  }),
  shared('targetingDetectionInterval', '索敌识别间隔（毫秒）', 'number', {
    min: 1,
    max: 200,
    step: 1,
    autoFightGroup: 'combatVision',
    help: 'bettergiSharedTargetingDetectionIntervalHelp',
  }),
  shared('drawRecognitionResults', '绘制识别结果位置', 'bool', {
    autoFightGroup: 'combatVision',
    help: 'bettergiSharedDrawRecognitionResultsHelp',
  }),
]

const sharedSwimming = shared(
  'swimmingEnabled',
  '游泳检测（自动战斗过程中）',
  'bool',
  {
    autoFightTail: true,
    help: 'bettergiSharedSwimmingEnabledHelp',
  }
)

const sharedActionScheduler = shared(
  'actionSchedulerByCd',
  '根据技能CD优化出招人员',
  'text',
  {
    help:
      'bettergiSharedActionSchedulerByCdHelp',
  }
)

const sharedGuardian: DragonSettingField[] = [
  shared('guardianAvatar', '盾奶位角色在队伍中的位置', 'select', {
    options: AVATAR_INDEX_OPTIONS,
    autoFightGroup: 'guardian',
    help: 'bettergiSharedGuardianAvatarHelp',
  }),
  shared('guardianCombatSkip', '禁用该角色的战斗策略', 'bool', {
    autoFightGroup: 'guardian',
    help: 'bettergiSharedGuardianCombatSkipHelp',
  }),
  shared('burstEnabled', 'bettergiGuardianAutoBurst', 'bool', {
    autoFightGroup: 'guardian',
    help: 'bettergiSharedBurstEnabledHelp',
  }),
  shared('guardianAvatarHold', 'bettergiGuardianHoldSkill', 'bool', {
    autoFightGroup: 'guardian',
    help: 'bettergiSharedGuardianAvatarHoldHelp',
  }),
]

const finish = (
  key: string,
  label: string,
  type: DragonSettingField['type'],
  extra: Partial<DragonSettingField> = {}
): DragonSettingField =>
  shared(`finishDetectConfig.${key}`, label, type, {
    autoFightGroup: 'fightEnd',
    ...extra,
  })

/** 首领是四组中唯一真正继承结束检测调优的任务；其他三组已关闭或由外部判定。 */
const bossFinishDetect: DragonSettingField[] = [
  finish('fastCheckEnabled', '更快触发战斗结束检查', 'bool', {
    help: 'bettergiSharedFinishDetectConfigFastCheckEnabledHelp',
  }),
  finish('fastCheckParams', '更快触发战斗结束检查参数', 'text', {
    help: 'bettergiSharedFinishDetectConfigFastCheckParamsHelp',
  }),
  finish('checkAfterSwitchAvatar', '切人后再执行战斗结束检查', 'bool', {
    help: 'bettergiSharedFinishDetectConfigCheckAfterSwitchAvatarHelp',
  }),
  finish('checkEndDelay', '检查战斗结束的延时', 'text', {
    help: 'bettergiSharedFinishDetectConfigCheckEndDelayHelp',
  }),
  finish('beforeDetectDelay', '按键触发后检查延时', 'text', {
    help: 'bettergiSharedFinishDetectConfigBeforeDetectDelayHelp',
  }),
  finish('rotateFindEnemyEnabled', '旋转寻找敌人位置', 'bool', {
    help: 'bettergiSharedFinishDetectConfigRotateFindEnemyEnabledHelp',
  }),
  finish('rotaryFactor', '旋转速度', 'number', {
    min: 1,
    max: 13,
    step: 1,
    help: 'bettergiSharedFinishDetectConfigRotaryFactorHelp',
  }),
  finish('isFirstCheck', '尝试面敌（首次出招前检查）', 'bool', {
    help: 'bettergiSharedFinishDetectConfigIsFirstCheckHelp',
  }),
  finish('checkBeforeBurst', 'bettergiCheckBeforeBurst', 'bool', {
    help: 'bettergiSharedFinishDetectConfigCheckBeforeBurstHelp',
  }),
  finish('skipFightEndCheckWhenEnemyVisible', '敌人可见时跳过战斗结束检查', 'bool', {
    help: 'bettergiSharedFinishDetectConfigSkipFightEndCheckWhenEnemyVisibleHelp',
  }),
  finish('blockCheckBeforeBattleSeconds', '开战后阻断结束检查（秒）', 'number', {
    min: 0,
    max: 10,
    step: 0.1,
    help: 'bettergiSharedFinishDetectConfigBlockCheckBeforeBattleSecondsHelp',
  }),
  finish('paimonEndCheckEnabled', '派蒙辅助检测', 'bool', {
    help: 'bettergiSharedFinishDetectConfigPaimonEndCheckEnabledHelp',
  }),
  finish('paimonEndCheckDelay', '派蒙检测延时（秒）', 'number', {
    min: 0.05,
    max: 0.4,
    step: 0.05,
    help: 'bettergiSharedFinishDetectConfigPaimonEndCheckDelayHelp',
  }),
]

// 以下任务自身的高级项仍走一条龙 plan，不是四组共享 AutoFight 默认值。
// 它们从各组原来的「刷取设置」/「每日讨伐」页移入本页，字段 key、存储和运行时映射不变。
const bossTaskAdvanced: DragonSettingField[] = [
  groupField('AutoBossReviveRetryCount', '角色死亡后重试次数', 'number', {
    min: 0,
    autoFightTail: true,
    help: '战斗中存在角色死亡时，复活后重新讨伐当前首领。',
  }),
  groupField('AutoBossReturnToStatueAfterEachRound', '每轮讨伐后返回七天神像', 'bool', {
    autoFightTail: true,
    help: '开启后每次领奖后先回血，再重新前往首领。',
  }),
  groupField('AutoBossTimeout', '战斗超时（秒）', 'number', {
    min: 1,
    autoFightTail: true,
    help: '单轮战斗超时秒数，超时后按失败处理（默认 240）。',
  }),
]

const leyLineTaskAdvanced: DragonSettingField[] = [
  groupField('LeyLineTimeout', '战斗超时(秒)', 'number', {
    min: 0,
    autoFightTail: true,
    help: '单次执行最长等待时间（秒）；0 表示不限制（使用 BetterGI 默认）。',
  }),
]

/**
 * 四个内置战斗组的「战斗策略高级」字段。
 * 未列入的字段不是遗漏，而是对该任务被原生强制覆盖、无对应模型或不消费。
 */
export const AUTOFIGHT_BUILTIN_SECTIONS: Record<
  string,
  DragonSettingSection[]
> = {
  自动首领讨伐: [
    {
      title: AUTOFIGHT_ADVANCED_TITLE,
      fields: [
        sharedEnabled,
        sharedActionScheduler,
        ...bossFinishDetect,
        ...sharedTargeting,
        ...sharedGuardian,
        ...bossTaskAdvanced,
        sharedSwimming,
      ],
    },
  ],
  自动秘境: [
    {
      title: AUTOFIGHT_ADVANCED_TITLE,
      fields: [
        sharedEnabled,
        sharedActionScheduler,
        ...sharedTargeting,
        sharedSwimming,
      ],
    },
  ],
  自动幽境危战: [
    {
      title: AUTOFIGHT_ADVANCED_TITLE,
      fields: [
        sharedEnabled,
        sharedActionScheduler,
        ...sharedTargeting,
        sharedSwimming,
      ],
    },
  ],
  自动地脉花: [
    {
      title: AUTOFIGHT_ADVANCED_TITLE,
      fields: [
        sharedEnabled,
        sharedActionScheduler,
        ...sharedGuardian,
        ...leyLineTaskAdvanced,
        sharedSwimming,
      ],
    },
  ],
}

// 仅调整右栏标签页的从左到右顺序；schema 各分区仍可按原有语义维护。
const BUILTIN_SECTION_ORDER: Record<string, string[]> = {
  自动地脉花: ['每日地脉花', '每周地脉花', '次数与树脂'],
  自动秘境: ['每日秘境', '每周秘境', '刷取设置', '次数与树脂', '培养计划'],
}

/** 归并内置组原有分区与高级分区；右栏与页面级草稿状态共用。 */
export function builtinGroupSettingSections(
  group: string
): DragonSettingSection[] {
  const base = BUILTIN_GROUP_SETTING_SECTIONS[group] ?? []
  const order = BUILTIN_SECTION_ORDER[group]
  const ordered = order
    ? [
        ...order.flatMap(title => base.filter(section => section.title === title)),
        ...base.filter(section => !order.includes(section.title)),
      ]
    : base
  return [
    ...ordered,
    ...(AUTOFIGHT_BUILTIN_SECTIONS[group] ?? []),
  ]
}

// ---- 自定义 ScriptGroup：35 个组级有效字段 + autoFightEnabled ----
// 原生 camelCase 键；finishDetectConfig 子项展平为点路径。teamNames 在 0.68.0
// 不进 AutoFightParam 且由引擎读全局，因此不在这里提供可编辑假象。
const groupBool = (
  key: string,
  label: string,
  help?: string,
  extra: Partial<DragonSettingField> = {}
) => groupField(key, label, 'bool', { help, ...extra })
const groupNumber = (
  key: string,
  label: string,
  extra: Partial<DragonSettingField> = {}
) => groupField(key, label, 'number', extra)
const groupText = (
  key: string,
  label: string,
  help?: string,
  extra: Partial<DragonSettingField> = {}
) => groupField(key, label, 'text', { help, ...extra })
const groupFinish = (
  key: string,
  label: string,
  type: DragonSettingField['type'],
  extra: Partial<DragonSettingField> = {}
) =>
  groupField(`finishDetectConfig.${key}`, label, type, {
    autoFightGroup: 'fightEnd',
    ...extra,
  })

export const AUTOFIGHT_GROUP_FIELDS: DragonSettingField[] = [
  // 普通项：组级开关、策略与 CD 调度（对应原生顶部通用区）。
  groupBool(
    'autoFightEnabled',
    '使用组级战斗配置',
    'bettergiGroupAutoFightEnabledHelp'
  ),
  groupText(
    'strategyName',
    '选择战斗策略',
    'bettergiGroupStrategyNameHelp'
  ),
  groupText(
    'actionSchedulerByCd',
    '根据技能CD优化出招人员',
    'bettergiGroupActionSchedulerByCdHelp'
  ),

  // 自动检测战斗结束：原生分组头开关 + finishDetectConfig 调优。
  groupBool(
    'fightFinishDetectEnabled',
    '自动检测战斗结束',
    'bettergiGroupFightFinishDetectEnabledHelp',
    { autoFightGroup: 'fightEnd' }
  ),
  groupFinish('fastCheckEnabled', '更快触发战斗结束检查', 'bool'),
  groupFinish(
    'fastCheckParams',
    '更快触发战斗结束检查参数',
    'text',
    { help: 'bettergiGroupFinishDetectConfigFastCheckParamsHelp' }
  ),
  groupFinish(
    'checkAfterSwitchAvatar',
    '切人后再执行结束检查',
    'bool',
    { help: 'bettergiGroupFinishDetectConfigCheckAfterSwitchAvatarHelp' }
  ),
  groupFinish('checkEndDelay', '检查战斗结束的延时', 'text'),
  groupFinish('beforeDetectDelay', '按键触发后检查延时', 'text'),
  groupFinish(
    'rotateFindEnemyEnabled',
    '旋转寻找敌人位置',
    'bool',
    { help: 'bettergiGroupFinishDetectConfigRotateFindEnemyEnabledHelp' }
  ),
  groupFinish('rotaryFactor', '旋转速度', 'number', { min: 1, max: 13, step: 1 }),
  groupFinish('isFirstCheck', '尝试面敌（首次检查）', 'bool', {
    help: 'bettergiGroupFinishDetectConfigIsFirstCheckHelp',
  }),
  groupFinish('checkBeforeBurst', 'bettergiCheckBeforeBurst', 'bool', {
    help: 'bettergiGroupFinishDetectConfigIsFirstCheckHelp',
  }),
  groupFinish('skipFightEndCheckWhenEnemyVisible', '敌人可见时跳过结束检查', 'bool'),
  groupFinish(
    'blockCheckBeforeBattleSeconds',
    '开战后阻断结束检查（秒）',
    'number',
    { min: 0, max: 10, step: 0.1 }
  ),
  groupFinish('paimonEndCheckEnabled', '派蒙辅助检测', 'bool'),
  groupFinish('paimonEndCheckDelay', '派蒙检测延时（秒）', 'number', {
    min: 0.05,
    max: 0.4,
    step: 0.05,
  }),

  // 战斗中视觉识别配置。
  groupBool(
    'enableCombatTargeting',
    '战斗中持续索敌',
    'bettergiGroupEnableCombatTargetingHelp',
    { autoFightGroup: 'combatVision' }
  ),
  groupNumber('lockLostWaitTime', '脱锁等待时间（秒）', {
    min: 0,
    step: 0.1,
    autoFightGroup: 'combatVision',
    help: 'bettergiGroupLockLostWaitTimeHelp',
  }),
  groupField('damageNumberRecognitionMode', '伤害数字识别模式', 'select', {
    options: DAMAGE_MODE_OPTIONS,
    ownDefault: true,
    autoFightGroup: 'combatVision',
    help: 'bettergiGroupDamageNumberRecognitionModeHelp',
  }),
  groupNumber('targetingDetectionInterval', '索敌识别间隔（毫秒）', {
    min: 1,
    max: 200,
    step: 1,
    autoFightGroup: 'combatVision',
    help: 'bettergiGroupTargetingDetectionIntervalHelp',
  }),
  groupBool(
    'drawRecognitionResults',
    '绘制识别结果位置',
    'bettergiGroupDrawRecognitionResultsHelp',
    { autoFightGroup: 'combatVision' }
  ),

  // 盾奶位角色优先释放技能。
  groupField('guardianAvatar', '盾奶位角色在队伍中的位置', 'select', {
    options: AVATAR_INDEX_OPTIONS,
    autoFightGroup: 'guardian',
    help: 'bettergiGroupGuardianAvatarHelp',
  }),
  groupBool(
    'guardianCombatSkip',
    '禁用该角色的战斗策略',
    'bettergiGroupGuardianCombatSkipHelp',
    { autoFightGroup: 'guardian' }
  ),
  groupBool(
    'burstEnabled',
    'bettergiGuardianAutoBurst',
    'bettergiGroupBurstEnabledHelp',
    { autoFightGroup: 'guardian' }
  ),
  groupBool(
    'guardianAvatarHold',
    '盾奶位战技长按',
    'bettergiGroupGuardianAvatarHoldHelp',
    { autoFightGroup: 'guardian' }
  ),

  // 战斗后拾取动作（保持原生顺序）。
  groupBool(
    'pickDropsAfterFightEnabled',
    '扫描掉落物光柱',
    'bettergiGroupPickDropsAfterFightEnabledHelp',
    { autoFightGroup: 'pickup' }
  ),
  groupNumber('pickDropsAfterFightSeconds', '扫描掉落物光柱最大时长（秒）', {
    min: 0,
    max: 86400,
    step: 1,
    autoFightGroup: 'pickup',
  }),
  groupBool(
    'kazuhaPickupEnabled',
    '聚集材料动作（万叶/琴拾取）',
    'bettergiGroupKazuhaPickupEnabledHelp',
    { autoFightGroup: 'pickup' }
  ),
  groupBool(
    'qinDoublePickUp',
    '二次拾取',
    'bettergiGroupQinDoublePickUpHelp',
    { autoFightGroup: 'pickup' }
  ),
  groupBool(
    'expBasedPickupEnabled',
    '基于经验值判断拾取',
    'bettergiGroupExpBasedPickupEnabledHelp',
    { autoFightGroup: 'pickup' }
  ),
  groupText(
    'battleThresholdForLoot',
    '拾取战斗人次阈值',
    'bettergiGroupBattleThresholdForLootHelp',
    { autoFightGroup: 'pickup' }
  ),
  groupField('onlyPickEliteDropsMode', '只拾取精英掉落模式', 'select', {
    options: ONLY_ELITE_OPTIONS,
    ownDefault: true,
    autoFightGroup: 'pickup',
    help: 'bettergiGroupOnlyPickEliteDropsModeHelp',
  }),
  groupText(
    'kazuhaPartyName',
    '万叶拾取队伍名',
    'bettergiGroupKazuhaPartyNameHelp',
    { autoFightGroup: 'pickup' }
  ),

  // 普通项尾部：超时与游泳检测（与原生展开器之后的顺序一致）。
  groupNumber('timeout', '自动战斗超时（秒）', {
    min: 1,
    max: 86400,
    step: 1,
    autoFightTail: true,
    help: 'bettergiGroupTimeoutHelp',
  }),
  groupBool(
    'swimmingEnabled',
    '游泳检测（自动战斗过程中）',
    'bettergiGroupSwimmingEnabledHelp',
    { autoFightTail: true }
  ),
]
