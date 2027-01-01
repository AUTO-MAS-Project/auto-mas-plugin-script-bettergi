/** 表格固定首行「通用队伍」使用的直绑字段与纯映射。 */

import { DEFAULT_ADVANCED_STRATEGY_NAME } from './advancedStrategies.ts'

export const DEFAULT_TEAM_ADVANCED_STRATEGY = DEFAULT_ADVANCED_STRATEGY_NAME
export type DefaultTeamField = 'name' | 'strategy' | 'advancedStrategy'

export function defaultTeamName(raw: unknown): string {
  return String(raw ?? '')
}

/** 与顶部通用战斗策略同口径：原生空值回显候选首项。 */
export function defaultTeamStrategy(
  raw: unknown,
  strategies: readonly { value: string }[]
): string {
  return String(raw ?? '') || strategies[0]?.value || ''
}

export function defaultTeamAdvanced(raw: unknown): string {
  return raw == null ? DEFAULT_TEAM_ADVANCED_STRATEGY : String(raw)
}

/** 默认行三个输入分别直绑 one_dragon 字段，不写入 teams JSON。 */
export function defaultTeamFieldPatch(
  field: DefaultTeamField,
  value: string
): Record<string, string> {
  if (field === 'name') return { party_name: value }
  if (field === 'strategy') return { auto_boss_strategy_name: value }
  return { default_advanced_strategy: value }
}

/** 复制通用兜底队伍时生成可编辑的新名称；不占用虚拟默认行，也不与自定义队伍重名。 */
export function nextTeamCopyName(
  sourceName: string,
  existingNames: readonly string[],
  fallback = '队伍'
): string {
  const source = String(sourceName ?? '').trim() || fallback
  const taken = new Set(existingNames)
  for (let serial = 1; ; serial += 1) {
    const suffix = serial === 1 ? ' - 副本' : ` - 副本 ${serial}`
    const candidate = source + suffix
    if (!taken.has(candidate)) return candidate
  }
}
