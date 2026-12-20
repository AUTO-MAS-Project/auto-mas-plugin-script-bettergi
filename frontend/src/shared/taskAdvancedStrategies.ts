import {
  DEFAULT_ADVANCED_STRATEGY_NAME,
  effectiveAdvancedStrategyName,
  type AdvancedStrategy,
} from './advancedStrategies.ts'

/**
 * 五项战斗任务各自选用的高级策略。
 *
 * 存在 OneDragon.TaskAdvancedStrategies（JSON 对象）中，键标识任务里的一组队伍栏：
 * - 秘境：domain:default（每日/每周默认共用底层字段）、domain:Monday…
 * - 地脉花：leyline:daily、leyline:default、leyline:Monday…
 * - 首领 / 危战：boss:default、stygian:default
 * - 自定义配置组：custom:<组实例名>
 *
 * 值是对 AdvancedStrategies 名称的显式选择；缺省时继续沿队伍配置的场景/固定队伍解析。
 */
export type TaskAdvancedStrategyMap = Record<string, string>
export type ImportedTeamSelection = {
  name: string
  strategy: string
  advancedStrategy: string
}

export function parseTaskAdvancedStrategies(raw: unknown): TaskAdvancedStrategyMap {
  let value: unknown = raw
  if (typeof raw === 'string') {
    if (!raw.trim()) return {}
    try {
      value = JSON.parse(raw)
    } catch {
      return {}
    }
  }
  if (!value || typeof value !== 'object' || Array.isArray(value)) return {}
  const out: TaskAdvancedStrategyMap = {}
  for (const [key, assigned] of Object.entries(value as Record<string, unknown>)) {
    const name = typeof assigned === 'string' ? assigned.trim() : ''
    if (key.trim() && name) out[key] = name
  }
  return out
}

export function serializeTaskAdvancedStrategies(
  assignments: TaskAdvancedStrategyMap
): string {
  return JSON.stringify(assignments)
}

/** 失效引用在存储层也收敛到默认策略，避免删掉策略后留下悬空名称。 */
export function normalizeTaskAdvancedAssignments(
  raw: unknown,
  strategies: readonly AdvancedStrategy[]
): string {
  const normalized: TaskAdvancedStrategyMap = {}
  for (const [key, name] of Object.entries(parseTaskAdvancedStrategies(raw))) {
    normalized[key] = effectiveAdvancedStrategyName(name, strategies)
  }
  return serializeTaskAdvancedStrategies(normalized)
}

export function withTaskAdvancedAssignment(
  raw: unknown,
  key: string,
  value: string
): string {
  const next = { ...parseTaskAdvancedStrategies(raw) }
  const cleanKey = key.trim()
  const cleanValue = value.trim()
  if (cleanKey && cleanValue) next[cleanKey] = cleanValue
  else if (cleanKey) delete next[cleanKey]
  return serializeTaskAdvancedStrategies(next)
}

export function withoutTaskAdvancedAssignments(
  raw: unknown,
  keys: readonly string[]
): string {
  const next = { ...parseTaskAdvancedStrategies(raw) }
  for (const key of keys) delete next[key]
  return serializeTaskAdvancedStrategies(next)
}

export function assignedTaskAdvancedStrategy(
  raw: unknown,
  key: string,
  strategies: readonly AdvancedStrategy[]
): string {
  const name = parseTaskAdvancedStrategies(raw)[key]
  return name ? effectiveAdvancedStrategyName(name, strategies) : ''
}

export function domainTaskAdvancedKey(rowUid: string): string {
  return `domain:${rowUid === 'daily' || rowUid === 'default' ? 'default' : rowUid}`
}

export function leylineTaskAdvancedKey(
  sectionKind: string | undefined,
  rowUid: string
): string {
  if (sectionKind === 'daily-leyline') return 'leyline:daily'
  return `leyline:${rowUid === 'default' ? 'default' : rowUid}`
}

export function customTaskAdvancedKey(instanceName: string): string {
  return `custom:${instanceName}`
}

export { DEFAULT_ADVANCED_STRATEGY_NAME }
