import type { DragonSettingField } from './groupSettingsSchema'

// 原生 BetterGI 0.68.0（2026-12-12 安装包）ScriptGroup.config.pathingConfig
// 中由 PathExecutor 真实消费的字段。键名保持原生 camelCase；中文标签由词条翻译。

const walkingBool = (
  key: string,
  label: string,
  help?: string
): DragonSettingField => ({ key, label, type: 'bool', help })

const walkingNumber = (
  key: string,
  label: string,
  extra: Partial<DragonSettingField> = {}
): DragonSettingField => ({ key, label, type: 'number', ...extra })

const slotOptions = [
  { label: 'defaultValue', value: '' },
  { label: '1', value: '1' },
  { label: '2', value: '2' },
  { label: '3', value: '3' },
  { label: '4', value: '4' },
]

export const WALKING_GENERAL_FIELDS: DragonSettingField[] = [
  walkingBool(
    'enabled',
    'bettergiWalkingEnabled',
    'bettergiWalkingEnabledHelp'
  ),
  walkingBool(
    'autoPickEnabled',
    'bettergiWalkingAutoPickEnabled',
    'bettergiWalkingAutoPickEnabledHelp'
  ),
  walkingBool(
    'autoRunEnabled',
    'bettergiWalkingAutoRunEnabled',
    'bettergiWalkingAutoRunEnabledHelp'
  ),
  walkingBool(
    'autoSkipEnabled',
    'bettergiWalkingAutoSkipEnabled',
    'bettergiWalkingAutoSkipEnabledHelp'
  ),
  walkingNumber('useGadgetIntervalMs', 'bettergiWalkingGadgetIntervalMs', {
    min: 0,
    step: 50,
    help: 'bettergiWalkingGadgetIntervalMsHelp',
  }),
  {
    key: 'recoverTiming',
    label: 'bettergiWalkingRecoverTiming',
    type: 'select',
    ownDefault: true,
    help: 'bettergiWalkingRecoverTimingHelp',
    options: [
      { label: 'bettergiWalkingRecoverAny', value: '0' },
      { label: 'bettergiWalkingRecoverTeleport', value: '1' },
      { label: 'bettergiWalkingRecoverNever', value: '2' },
    ],
  },
]

export const WALKING_AVATAR_FIELDS: DragonSettingField[] = [
  {
    key: 'mainAvatarIndex',
    label: 'bettergiWalkingMainAvatarIndex',
    type: 'select',
    ownDefault: true,
    help: 'bettergiWalkingMainAvatarIndexHelp',
    options: slotOptions,
  },
  {
    key: 'guardianAvatarIndex',
    label: 'bettergiWalkingGuardianAvatarIndex',
    type: 'select',
    ownDefault: true,
    help: 'bettergiWalkingGuardianAvatarIndexHelp',
    options: slotOptions,
  },
  {
    key: 'guardianElementalSkillSecondInterval',
    label: 'bettergiWalkingGuardianSkillInterval',
    type: 'text',
    help: 'bettergiWalkingGuardianSkillIntervalHelp',
  },
  walkingBool(
    'guardianElementalSkillLongPress',
    'bettergiWalkingGuardianSkillLongPress',
    'bettergiWalkingGuardianSkillLongPressHelp'
  ),
]

const HURRY_AVATARS = [
  { label: 'bettergiWalkingHurryNone', value: '' },
  { label: 'bettergiWalkingHurryAuto', value: '自动' },
  { label: '玛薇卡', value: '玛薇卡' },
  { label: '瓦雷莎', value: '瓦雷莎' },
  { label: '闲云', value: '闲云' },
  { label: '桑多涅', value: '桑多涅' },
  { label: '恰斯卡', value: '恰斯卡' },
  { label: '流浪者', value: '流浪者' },
  { label: '伊法', value: '伊法' },
  { label: '希诺宁', value: '希诺宁' },
  { label: '法尔伽', value: '法尔伽' },
  { label: '夜兰', value: '夜兰' },
]

export const WALKING_TEAM_FIELDS: DragonSettingField[] = [
  {
    key: 'isVisitStatueBeforeSwitchParty',
    label: 'bettergiWalkingVisitStatue',
    type: 'bool',
    help: 'bettergiWalkingVisitStatueHelp',
  },
]

export const WALKING_TRAVEL_FIELDS: DragonSettingField[] = [
  {
    key: 'travelMode',
    label: 'bettergiWalkingTravelMode',
    type: 'select',
    ownDefault: true,
    help: 'bettergiWalkingTravelModeHelp',
    options: [
      { label: 'bettergiWalkingTravelAccurate', value: '精准靠近' },
      { label: 'bettergiWalkingTravelContinuous', value: '连续赶路' },
    ],
  },
  {
    key: 'hurryOnAvatar',
    label: 'bettergiWalkingHurryOnAvatar',
    type: 'select',
    ownDefault: true,
    help: 'bettergiWalkingHurryOnAvatarHelp',
    options: HURRY_AVATARS,
  },
  walkingNumber('hurryOnFrameInterval', 'bettergiWalkingHurryFrameInterval', {
    min: 5,
    max: 150,
    step: 5,
    help: 'bettergiWalkingHurryFrameIntervalHelp',
  }),
  walkingNumber('distance', 'bettergiWalkingDistance', {
    min: 0,
    step: 1,
    help: 'bettergiWalkingDistanceHelp',
  }),
  walkingNumber('approachStopDistance', 'bettergiWalkingApproachStopDistance', {
    min: 0,
    step: 1,
    help: 'bettergiWalkingApproachStopDistanceHelp',
  }),
  walkingBool(
    'switchToWalkEnabled',
    'bettergiWalkingSwitchToWalkEnabled',
    'bettergiWalkingSwitchToWalkEnabledHelp'
  ),
  walkingBool(
    'mwkJumpFlyEnabled',
    'bettergiWalkingMwkJumpFlyEnabled',
    'bettergiWalkingMwkJumpFlyEnabledHelp'
  ),
  walkingNumber('mwkJumpFlyDistance', 'bettergiWalkingMwkJumpFlyDistance', {
    min: 0,
    step: 1,
    help: 'bettergiWalkingMwkJumpFlyDistanceHelp',
  }),
  walkingNumber(
    'mwkJumpFlyIntervalSeconds',
    'bettergiWalkingMwkJumpFlyIntervalSeconds',
    {
      min: 0.01,
      step: 0.1,
      help: 'bettergiWalkingMwkJumpFlyIntervalSecondsHelp',
    }
  ),
  walkingBool(
    'mwkDisableSprintEnabled',
    'bettergiWalkingMwkDisableSprintEnabled',
    'bettergiWalkingMwkDisableSprintEnabledHelp'
  ),
  walkingNumber(
    'mwkJumpFlySprintCount',
    'bettergiWalkingMwkJumpFlySprintCount',
    {
      min: 0,
      step: 1,
      help: 'bettergiWalkingMwkJumpFlySprintCountHelp',
    }
  ),
]

const MWK_OR_AUTO = ['自动', '玛薇卡']
const MWK_INTERVAL = ['自动', '玛薇卡', '闲云']
const SWITCH_TO_WALK = ['自动', '玛薇卡', '希诺宁']
const APPROACH_AVATARS = [
  '自动',
  '玛薇卡',
  '希诺宁',
  '桑多涅',
  '恰斯卡',
  '伊法',
  '流浪者',
  '夜兰',
]

/**
 * 原生 0.68.0 的行走进阶字段可见性。
 * 这里只过滤界面，不删除值：换成其他赶路角色再换回来，隐藏配置仍在。
 */
export function visibleTravelFields(
  values: Record<string, unknown>
): DragonSettingField[] {
  const hurry = String(values.hurryOnAvatar ?? '')
  const mwk = MWK_OR_AUTO.includes(hurry)
  const mwkJump = mwk && values.mwkJumpFlyEnabled !== false
  return WALKING_TRAVEL_FIELDS.filter(field => {
    switch (field.key) {
      case 'switchToWalkEnabled':
        return SWITCH_TO_WALK.includes(hurry)
      case 'approachStopDistance':
        return APPROACH_AVATARS.includes(hurry)
      case 'mwkJumpFlyEnabled':
      case 'mwkDisableSprintEnabled':
      case 'mwkJumpFlySprintCount':
        return mwk
      case 'mwkJumpFlyDistance':
        return mwkJump
      case 'mwkJumpFlyIntervalSeconds':
        return MWK_INTERVAL.includes(hurry)
      default:
        return true
    }
  })
}

export const WALKING_FIELD_KEYS = [
  ...WALKING_GENERAL_FIELDS,
  ...WALKING_TEAM_FIELDS,
  ...WALKING_AVATAR_FIELDS,
  ...WALKING_TRAVEL_FIELDS,
].map(field => field.key)
