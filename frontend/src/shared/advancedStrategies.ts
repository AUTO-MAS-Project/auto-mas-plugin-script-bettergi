import type { Value } from './operations'
import {
  AUTOFIGHT_BUILTIN_SECTIONS,
  AUTOFIGHT_GROUP_FIELDS,
  autoFightOptionBlocks,
} from './autofightSchema.ts'
import type { DragonSettingField } from './groupSettingsSchema.ts'

/**
 * 队伍配置「高级策略」的数据模型与真实 AutoFight 字段目录。
 *
 * 这些不是任务养成设置：它们就是五个「战斗策略高级」入口的字段——
 * 四个内置战斗专项（秘境/地脉花/首领/危战）与自定义配置组的组级 AutoFight。
 *
 * - `general`：五项共用或多项共用的字段，只保存一份并标注适用任务，
 *   运行时仅合并进字段声明适用的作用域；
 * - 其余五个作用域：各自完整的专属战斗高级字段；同名专属项优先于通用值；
 * - 仅保存用户显式覆盖的字段，未出现的键继续使用原任务/原组设置。
 */

export const DEFAULT_ADVANCED_STRATEGY_NAME = '默认高级策略'
// Only the protected built-in name is a display label; user-named strategies are unchanged.
export function advancedStrategyLabel(name: string, t: (key: string) => string): string {
  return name === DEFAULT_ADVANCED_STRATEGY_NAME ? t('bettergiTeamDefaultAdvancedStrategy') : name
}

export const ADVANCED_STRATEGY_NAME_MAX_LENGTH = 40

export const ADVANCED_STRATEGY_SCOPES = [
  'general',
  'domain',
  'leyline',
  'boss',
  'stygian',
  'custom',
] as const

export type AdvancedStrategyScope = (typeof ADVANCED_STRATEGY_SCOPES)[number]

export type AdvancedStrategySettings = Partial<
  Record<AdvancedStrategyScope, Record<string, Value>>
>

export type AdvancedStrategy = {
  name: string
  settings: AdvancedStrategySettings
  /** schema=2：默认项是原生快照，自定义项相对默认项增量继承。 */
  schema?: number
  /** 地脉花从原生 fightConfig 复制的基线，不覆盖用户显式 leyline 项。 */
  leylineBase?: Record<string, Value>
  /** 用户真正填写过的增量；与默认快照/迁移抵消项分开，供自由组消费。 */
  authored?: AdvancedStrategySettings
}

/**
 * 复制一个高级策略为新的独立策略。
 *
 * 默认策略的 settings.general 是完整原生快照。直接把它复制成自定义项的显式
 * general，会把完整基线（包括原生 global 与地脉花不同的字段）压到地脉花上。
 * schema=2 复制默认项时补全自己已生效的 leyline 增量，使副本在所有作用域与
 * 原件等价；普通自定义项本来就是增量，直接深拷即可。
 */
export function duplicateAdvancedStrategy(
  source: AdvancedStrategy,
  name: string
): AdvancedStrategy {
  const settings = JSON.parse(JSON.stringify(source.settings)) as AdvancedStrategySettings
  if (source.name === DEFAULT_ADVANCED_STRATEGY_NAME && source.schema === 2) {
    settings.leyline = {
      ...(source.leylineBase ?? {}),
      ...(settings.leyline ?? {}),
    }
  }
  return {
    name,
    settings,
    schema: 2,
    ...(source.authored
      ? { authored: JSON.parse(JSON.stringify(source.authored)) as AdvancedStrategySettings }
      : {}),
  }
}

/** 记录用户真正填写过的覆盖；即使值恰好等于原生默认值也必须保留作者归因。 */
export function recordAuthoredOverride(
  strategy: AdvancedStrategy,
  scope: AdvancedStrategyScope,
  key: string,
  value: Value
): void {
  strategy.authored = {
    ...(strategy.authored ?? {}),
    [scope]: {
      ...(strategy.authored?.[scope] ?? {}),
      [key]: value,
    },
  }
}

/** 用户清除某字段时只移除该字段的作者归因，不改变其他显式覆盖。 */
export function clearAuthoredOverride(
  strategy: AdvancedStrategy,
  scope: AdvancedStrategyScope,
  key: string
): void {
  const authored = strategy.authored?.[scope]
  if (!authored) return
  delete authored[key]
  if (Object.keys(authored).length) return
  delete strategy.authored?.[scope]
  if (!Object.keys(strategy.authored ?? {}).length) delete strategy.authored
}

export type AdvancedSettingField = DragonSettingField & {
  scope: AdvancedStrategyScope
  /** 同一字段在不同作用域互不覆盖，Vue 列表用此值去重。 */
  scopeId: string
  /** 通用字段适用哪些战斗作用域；仅通用页字段携带，用于界面标注。 */
  appliesTo?: readonly AdvancedStrategyScope[]
}

export type AdvancedSettingSection = {
  key: string
  title: string
  fields: AdvancedSettingField[]
  /** 分组整体适用的战斗作用域，显示在分组标题栏。 */
  appliesTo: readonly AdvancedStrategyScope[]
}

export type AdvancedSettingTab = {
  key: AdvancedStrategyScope
  label: string
  sections: AdvancedSettingSection[]
}

/** 五项战斗高级页都有、且语义完全相同的字段。 */
export const ADVANCED_UNIVERSAL_KEYS = ['actionSchedulerByCd', 'swimmingEnabled'] as const

const ALL_TASK_SCOPES = ['domain', 'leyline', 'boss', 'stygian', 'custom'] as const
const TARGETING_SCOPES = ['domain', 'boss', 'stygian', 'custom'] as const
const GUARDIAN_SCOPES = ['boss', 'leyline', 'custom'] as const
const FINISH_SCOPES = ['boss', 'custom'] as const

export const ADVANCED_SCOPE_SHORT_LABELS: Record<AdvancedStrategyScope, string> = {
  general: '通用',
  domain: '秘境',
  leyline: '地脉花',
  boss: '首领',
  stygian: '危战',
  custom: '自定义配置组',
}

const BUILTIN_NATIVE_NAMES: Record<
  Exclude<AdvancedStrategyScope, 'general' | 'custom'>,
  string
> = {
  domain: '自动秘境',
  leyline: '自动地脉花',
  boss: '自动首领讨伐',
  stygian: '自动幽境危战',
}

const SCOPED_TITLES: Record<Exclude<AdvancedStrategyScope, 'general'>, string> = {
  domain: 'bettergiAdvancedTabDomain',
  leyline: 'bettergiAdvancedTabLeyline',
  boss: 'bettergiAdvancedTabBoss',
  stygian: 'bettergiAdvancedTabStygian',
  custom: 'bettergiAdvancedTabCustom',
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

/** 仅保留可 JSON 序列化的值，并断开与入参的引用。 */
function cloneJsonValue(value: unknown): { ok: boolean; value?: Value } {
  if (value === undefined) return { ok: false }
  try {
    const cloned: unknown = JSON.parse(JSON.stringify(value))
    return cloned === undefined
      ? { ok: false }
      : { ok: true, value: cloned as Value }
  } catch {
    return { ok: false }
  }
}

function scopedField(
  scope: AdvancedStrategyScope,
  original: DragonSettingField
): AdvancedSettingField {
  return {
    ...original,
    scope,
    scopeId: `${scope}:${original.id || original.key}`,
    id: `${scope}:${original.id || original.key}`,
    options: original.options?.map(option => ({ ...option })),
    enabledWhen: original.enabledWhen?.map(condition => ({ ...condition })),
  }
}

const builtinAdvancedFields = Object.values(AUTOFIGHT_BUILTIN_SECTIONS).flatMap(
  sections => sections.flatMap(section => section.fields)
)

function pickGeneralField(key: string): AdvancedSettingField {
  const original = builtinAdvancedFields.find(field => field.key === key)
  if (!original) throw new Error(`缺少战斗高级通用字段: ${key}`)
  return scopedField('general', original)
}

function uniqueFieldsByKey(fields: DragonSettingField[]): DragonSettingField[] {
  const seen = new Set<string>()
  return fields.filter(field => {
    if (seen.has(field.key)) return false
    seen.add(field.key)
    return true
  })
}

const TARGETING_KEYS = uniqueFieldsByKey(
  builtinAdvancedFields.filter(field => field.autoFightGroup === 'combatVision')
).map(field => field.key)
const GUARDIAN_KEYS = uniqueFieldsByKey(
  builtinAdvancedFields.filter(field => field.autoFightGroup === 'guardian')
).map(field => field.key)
const FINISH_KEYS = uniqueFieldsByKey(
  builtinAdvancedFields.filter(field => field.key.startsWith('finishDetectConfig.'))
).map(field => field.key)

/**
 * 通用页的归并规则：字段在哪些战斗作用域的高级页中存在，就标注哪些适用范围。
 * 运算时只向这些作用域提供通用值，绝不会因为“放进了通用”就写入不消费它的任务。
 */
export const ADVANCED_GENERAL_APPLICABILITY: Record<
  string,
  readonly AdvancedStrategyScope[]
> = {
  ...Object.fromEntries(ADVANCED_UNIVERSAL_KEYS.map(key => [key, ALL_TASK_SCOPES])),
  ...Object.fromEntries(FINISH_KEYS.map(key => [key, FINISH_SCOPES])),
  ...Object.fromEntries(TARGETING_KEYS.map(key => [key, TARGETING_SCOPES])),
  ...Object.fromEntries(GUARDIAN_KEYS.map(key => [key, GUARDIAN_SCOPES])),
}

export const ADVANCED_GENERAL_KEYS = Object.keys(ADVANCED_GENERAL_APPLICABILITY)

function pickGeneralFields(keys: readonly string[]): AdvancedSettingField[] {
  return keys.map(key => ({
    ...pickGeneralField(key),
    appliesTo: ADVANCED_GENERAL_APPLICABILITY[key],
  }))
}

const generalUniversalFields = pickGeneralFields(ADVANCED_UNIVERSAL_KEYS)
const generalFinishFields = pickGeneralFields(FINISH_KEYS)
const generalTargetingFields = pickGeneralFields(TARGETING_KEYS)
const generalGuardianFields = pickGeneralFields(GUARDIAN_KEYS)

function scopedNativeFields(
  scope: Exclude<AdvancedStrategyScope, 'general' | 'custom'>
): AdvancedSettingField[] {
  const native = BUILTIN_NATIVE_NAMES[scope]
  return AUTOFIGHT_BUILTIN_SECTIONS[native]
    .flatMap(section => section.fields)
    .filter(
      field =>
        field.key !== 'enabled' &&
        !ADVANCED_GENERAL_KEYS.includes(field.key)
    )
    .map(field => scopedField(scope, field))
}

const customFields = AUTOFIGHT_GROUP_FIELDS.filter(
  field =>
    field.key !== 'autoFightEnabled' &&
    field.key !== 'strategyName' &&
    !ADVANCED_GENERAL_KEYS.includes(field.key)
).map(field => scopedField('custom', field))

const TAIL_TITLES: Record<Exclude<AdvancedStrategyScope, 'general'>, string> = {
  domain: '其他高级选项',
  leyline: '地脉花任务专用项',
  boss: '首领任务专用项',
  stygian: '其他高级选项',
  custom: '超时设置',
}

function sectionsForScope(
  scope: Exclude<AdvancedStrategyScope, 'general'>,
  fields: AdvancedSettingField[]
): AdvancedSettingSection[] {
  return autoFightOptionBlocks(fields).map((block, index) => ({
    key: `${scope}:${block.key ?? `block-${index}`}`,
    title: block.title ?? TAIL_TITLES[scope],
    fields: block.fields as AdvancedSettingField[],
    appliesTo: [scope] as const,
  }))
}

const nativeSections = Object.fromEntries(
  (['domain', 'leyline', 'boss', 'stygian'] as const).map(scope => [
    scope,
    sectionsForScope(scope, scopedNativeFields(scope)),
  ])
) as Record<
  Exclude<AdvancedStrategyScope, 'general' | 'custom'>,
  AdvancedSettingSection[]
>

export const ADVANCED_STRATEGY_TABS: AdvancedSettingTab[] = [
  {
    key: 'general',
    label: 'bettergiAdvancedTabGeneral',
    sections: [
      {
        key: 'general:universal',
        title: '五项共用战斗选项',
        fields: generalUniversalFields,
        appliesTo: ALL_TASK_SCOPES,
      },
      {
        key: 'general:finish',
        title: '自动检测战斗结束',
        fields: generalFinishFields,
        appliesTo: FINISH_SCOPES,
      },
      {
        key: 'general:targeting',
        title: '战斗中视觉识别配置',
        fields: generalTargetingFields,
        appliesTo: TARGETING_SCOPES,
      },
      {
        key: 'general:guardian',
        title: '盾奶位角色优先释放技能',
        fields: generalGuardianFields,
        appliesTo: GUARDIAN_SCOPES,
      },
    ],
  },
  {
    key: 'domain',
    label: SCOPED_TITLES.domain,
    sections: nativeSections.domain,
  },
  {
    key: 'leyline',
    label: SCOPED_TITLES.leyline,
    sections: nativeSections.leyline,
  },
  {
    key: 'boss',
    label: SCOPED_TITLES.boss,
    sections: nativeSections.boss,
  },
  {
    key: 'stygian',
    label: SCOPED_TITLES.stygian,
    sections: nativeSections.stygian,
  },
  {
    key: 'custom',
    label: SCOPED_TITLES.custom,
    sections: sectionsForScope('custom', customFields),
  },
]

export const ADVANCED_FIELDS_BY_SCOPE = Object.fromEntries(
  ADVANCED_STRATEGY_TABS.map(tab => [
    tab.key,
    new Map(
      tab.sections.flatMap(section =>
        section.fields.map(field => [field.key, field] as const)
      )
    ),
  ])
) as Record<AdvancedStrategyScope, Map<string, AdvancedSettingField>>

/** ---- 策略命名、副本与持久化规范化 ---- */

function sanitizeSettings(raw: unknown, schema2 = false): AdvancedStrategySettings {
  if (!isRecord(raw)) return {}
  const general: Record<string, Value> = {}
  const generalAllowed = ADVANCED_FIELDS_BY_SCOPE.general
  const rawGeneral = raw.general
  if (isRecord(rawGeneral)) {
    for (const [key, value] of Object.entries(rawGeneral)) {
      if (!generalAllowed.has(key)) continue
      const cloned = cloneJsonValue(value)
      if (cloned.ok) general[key] = cloned.value as Value
    }
  }
  const specific: AdvancedStrategySettings = {}
  for (const scope of ADVANCED_STRATEGY_SCOPES) {
    if (scope === 'general') continue
    const values = raw[scope]
    if (!isRecord(values)) continue
    const allowed = ADVANCED_FIELDS_BY_SCOPE[scope]
    const clean: Record<string, Value> = {}
    for (const [key, value] of Object.entries(values)) {
      const cloned = cloneJsonValue(value)
      if (!cloned.ok) continue
      // 旧存档把多项共用字段分别存在专属作用域；升级时迁入通用基线（已有通用值不覆盖）。
      const applicable = ADVANCED_GENERAL_APPLICABILITY[key]
      if (!schema2 && applicable?.includes(scope) && !(key in general)) {
        general[key] = cloned.value as Value
      }
      // schema=2 的地脉花保存自己的原生基线/显式覆盖，即使该键也是通用字段。
      if (allowed.has(key) || (schema2 && scope === 'leyline' && applicable?.includes(scope))) {
        clean[key] = cloned.value as Value
      }
    }
    if (Object.keys(clean).length) specific[scope] = clean
  }
  const out: AdvancedStrategySettings = {}
  if (Object.keys(general).length) out.general = general
  for (const scope of ADVANCED_STRATEGY_SCOPES) {
    if (scope === 'general') continue
    const values = specific[scope]
    if (values) out[scope] = values
  }
  return out
}

/**
 * 规范化持久化数据。无论原始值如何，返回值第一项始终是内置默认策略。
 * 同名自定义策略只保留第一个；旧版自由文本引用会补成空覆盖策略，避免升级后引用丢失。
 */
export function normalizeAdvancedStrategies(
  raw: unknown,
  referencedNames: readonly unknown[] = []
): AdvancedStrategy[] {
  let items: unknown = raw
  if (typeof raw === 'string') {
    try {
      items = JSON.parse(raw)
    } catch {
      items = []
    }
  }
  const entries = Array.isArray(items) ? items : []
  let defaultSettings: AdvancedStrategySettings = {}
  let defaultSchema: number | undefined
  let defaultLeylineBase: Record<string, Value> | undefined
  let defaultAuthored: AdvancedStrategySettings | undefined
  let defaultSeen = false
  const result: AdvancedStrategy[] = []
  const names = new Set<string>()

  for (const entry of entries) {
    if (!isRecord(entry)) continue
    const name = String(entry.name ?? '').trim()
    if (!name) continue
    if (name === DEFAULT_ADVANCED_STRATEGY_NAME) {
      if (!defaultSeen) {
        defaultSchema = Number(entry.schema) === 2 ? 2 : undefined
        defaultSettings = sanitizeSettings(entry.settings, defaultSchema === 2)
        if (defaultSchema === 2 && isRecord(entry.authored)) {
          defaultAuthored = sanitizeSettings(entry.authored, true)
        }
        if (defaultSchema === 2 && isRecord(entry.leylineBase)) {
          const base: Record<string, Value> = {}
          for (const [key, value] of Object.entries(entry.leylineBase)) {
            const cloned = cloneJsonValue(value)
            if (cloned.ok) base[key] = cloned.value as Value
          }
          defaultLeylineBase = base
        }
        defaultSeen = true
      }
      continue
    }
    if (names.has(name)) continue
    names.add(name)
    const schema = Number(entry.schema) === 2 ? 2 : defaultSchema
    const row: AdvancedStrategy = {
      name,
      settings: sanitizeSettings(entry.settings, schema === 2),
    }
    if (schema === 2) row.schema = 2
    if (schema === 2 && isRecord(entry.authored)) {
      row.authored = sanitizeSettings(entry.authored, true)
    }
    result.push(row)
  }

  for (const rawName of referencedNames) {
    const name = String(rawName ?? '').trim()
    if (!name || name === DEFAULT_ADVANCED_STRATEGY_NAME || names.has(name)) continue
    names.add(name)
    result.push({ name, settings: {} })
  }

  return [
    {
      name: DEFAULT_ADVANCED_STRATEGY_NAME,
      settings: defaultSettings,
      ...(defaultSchema === 2 ? { schema: 2 } : {}),
      ...(defaultLeylineBase ? { leylineBase: defaultLeylineBase } : {}),
      ...(defaultAuthored ? { authored: defaultAuthored } : {}),
    },
    ...result,
  ]
}

/**
 * 提取一个命名高级策略中「适用于某个任务且已显式设置」的字段。
 * 通用字段只按适用标注投影，专属字段原样带出；未设置的字段不会出现在结果中。
 */
export function advancedStrategyTaskSettings(
  strategy: AdvancedStrategy,
  scope: Exclude<AdvancedStrategyScope, 'general'>
): Record<string, Value> {
  const result: Record<string, Value> = {}
  const general = strategy.settings.general
  if (isRecord(general)) {
    for (const [key, value] of Object.entries(general)) {
      if (!ADVANCED_GENERAL_APPLICABILITY[key]?.includes(scope)) continue
      const cloned = cloneJsonValue(value)
      if (cloned.ok) result[key] = cloned.value as Value
    }
  }
  const specific = strategy.settings[scope]
  if (isRecord(specific)) {
    for (const [key, value] of Object.entries(specific)) {
      const cloned = cloneJsonValue(value)
      if (cloned.ok) result[key] = cloned.value as Value
    }
  }
  return result
}

/** 队伍引用 → 实际策略名。空值、已不存在或非法引用都回落到固定默认策略。 */
export function effectiveAdvancedStrategyName(
  raw: unknown,
  strategies: readonly AdvancedStrategy[]
): string {
  const name = String(raw ?? '').trim()
  if (!name) return DEFAULT_ADVANCED_STRATEGY_NAME
  return strategies.some(item => item.name === name)
    ? name
    : DEFAULT_ADVANCED_STRATEGY_NAME
}

export type AdvancedStrategyNameError =
  | ''
  | 'empty'
  | 'too_long'
  | 'reserved'
  | 'duplicate'

/** 新建与重命名共用的名校验；ignoreName 为正在重命名的原名称。 */
export function validateAdvancedStrategyName(
  candidate: unknown,
  strategies: readonly AdvancedStrategy[],
  ignoreName?: string
): AdvancedStrategyNameError {
  const name = String(candidate ?? '').trim()
  if (!name) return 'empty'
  if (Array.from(name).length > ADVANCED_STRATEGY_NAME_MAX_LENGTH) return 'too_long'
  if (name === DEFAULT_ADVANCED_STRATEGY_NAME) return 'reserved'
  if (
    strategies.some(
      item => item.name === name && item.name !== String(ignoreName ?? '').trim()
    )
  ) {
    return 'duplicate'
  }
  return ''
}

/** 复制策略时生成不重名、且不超过长度上限的名称。 */
export function nextAdvancedStrategyCopyName(
  sourceName: string,
  strategies: readonly AdvancedStrategy[]
): string {
  const source = String(sourceName ?? '').trim() || '高级策略'
  for (let serial = 1; ; serial += 1) {
    const suffix = serial === 1 ? ' - 副本' : ` - 副本 ${serial}`
    const room = Math.max(
      1,
      ADVANCED_STRATEGY_NAME_MAX_LENGTH - Array.from(suffix).length
    )
    const candidate = Array.from(source).slice(0, room).join('') + suffix
    if (!strategies.some(item => item.name === candidate)) return candidate
  }
}

export type AdvancedStrategySavePayload = {
  strategies: AdvancedStrategy[]
  /** 与传入队伍表同下标：每支队伍保存后的高级策略名。 */
  assignments: string[]
}
