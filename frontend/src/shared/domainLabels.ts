/**
 * BetterGI 官方 tp.json 的名称是配置值，显示层才查询精确的游戏本地化词条。
 * 新版本的未知名称保持原样；不把用户脚本或文件名传给此函数。
 */
type Translate = (key: string) => string

function catalogLabel(t: Translate, kind: 'name' | 'reward', value: string): string {
  if (!value) return value
  const key = `domain.${kind}.${value}`
  const translated = t(key)
  return translated && translated !== key ? translated : value
}

export function domainNameLabel(t: Translate, value: string): string {
  return catalogLabel(t, 'name', value)
}

export function domainRewardLabel(t: Translate, value: string): string {
  return catalogLabel(t, 'reward', value)
}
