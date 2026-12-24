/**
 * 校验各语种词条集合和面板静态引用。
 *
 * 返回诊断而不是直接退出，便于回归测试覆盖“所有语种同时缺同一个引用词条”。
 * 键集一致只是必要条件；每个语种还必须实际定义界面会引用的词条。
 */
export function auditLocaleTables(tables, referencedKeys) {
  const messages = []
  const reference = tables.get('zh-CN')
  if (!reference) {
    return { ok: false, messages: ['✖ 缺少基准语种 zh-CN.json'] }
  }
  const referenceKeys = Object.keys(reference).sort()

  for (const [locale, table] of tables) {
    const missing = referenceKeys.filter(key => !(key in table))
    const extra = Object.keys(table)
      .filter(key => !(key in reference))
      .sort()
    if (missing.length) {
      messages.push(`✖ ${locale} 缺少 ${missing.length} 条：${missing.slice(0, 5).join(', ')}`)
    }
    if (extra.length) {
      messages.push(`✖ ${locale} 多出 ${extra.length} 条：${extra.slice(0, 5).join(', ')}`)
    }
    const missingReferences = [...referencedKeys].filter(
      key => !Object.hasOwn(table, `plugins.bettergi_adapter.panel.editor.${key}`)
    )
    if (missingReferences.length) {
      messages.push(
        `✖ ${locale} 缺少面板引用的 ${missingReferences.length} 条词条：${missingReferences.slice(0, 5).join(', ')}`
      )
    }
  }
  return {
    ok: messages.length === 0,
    messages,
    referenceKeyCount: referenceKeys.length,
    referencedKeyCount: referencedKeys.size,
  }
}
