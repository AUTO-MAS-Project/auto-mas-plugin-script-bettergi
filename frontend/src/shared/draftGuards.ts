/** 页内自管防抖草稿的统一刷新/丢弃协议（用于来源切换、切行、离页守卫）。 */
export type DraftGuard = {
  /** 立即冲刷所有已确认的草稿（含在途写入后的新编辑）；失败返回 false，不得丢弃草稿。 */
  flush: () => Promise<boolean>
  /** 仅由守卫确认结果后调用：使用户明确放弃失败草稿，后续卸载不再补交。 */
  discard: () => void
}

export type DraftGuardRegistry = {
  register: (guard: DraftGuard) => () => void
  flush: () => Promise<boolean>
  discard: () => void
  readonly size: number
}

/** 一个页面内的草稿守卫集合；注册返回注销函数，组件卸载必须调用。 */
export function createDraftGuardRegistry(): DraftGuardRegistry {
  const guards = new Set<DraftGuard>()
  return {
    register(guard) {
      guards.add(guard)
      let active = true
      return () => {
        if (!active) return
        active = false
        guards.delete(guard)
      }
    },
    async flush() {
      const pending = [...guards]
      if (!pending.length) return true
      const settled = await Promise.allSettled(pending.map(guard => guard.flush()))
      return settled.every(
        outcome => outcome.status === 'fulfilled' && outcome.value === true
      )
    },
    discard() {
      for (const guard of [...guards]) guard.discard()
    },
    get size() {
      return guards.size
    },
  }
}
