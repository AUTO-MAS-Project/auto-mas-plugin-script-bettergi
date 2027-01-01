import assert from 'node:assert/strict'
import test from 'node:test'
import {
  COMBAT_TYPES,
  FLOW_KEYS,
  FREE_BEFORE_INSTANCE_UID_BASE,
  FREE_FLOW_KEYS,
  allocateFreeBeforeInstanceKey,
  dailySequence,
  dailySummary,
  freeInstanceName,
  freeRunWeekdays,
  isFreeGroupKind,
  isFreeEligibleName,
  moveStamina,
  normalizeRunWeekdays,
} from '../src/shared/flows.ts'

const item = (uid, type, enabled = true) => ({ uid, type, enabled })
const base = () => ({
  version: 2,
  activity: { enabled: true, tasks: {} },
  daily: {
    enabled: true,
    staminaOrder: [item('a', '自动秘境'), item('b', '自动地脉花', false), item('c', '自动首领讨伐')],
    resin: { enabled: true, beforeStaminaEnabled: false },
    rewards: { mail: true, serenitea: true, daily: true },
  },
  freeBefore: { enabled: false, items: [] },
  free: { enabled: false, items: [] },
})

test('moveStamina 只重排副本，不修改原数组', () => {
  const list = [item('a', '自动秘境'), item('b', '自动地脉花'), item('c', '自动首领讨伐')]
  assert.deepEqual(moveStamina(list, 0, 2).map(x => x.uid), ['b', 'c', 'a'])
  assert.deepEqual(moveStamina(list, 2, 1).map(x => x.uid), ['a', 'c', 'b'])
  assert.deepEqual(list.map(x => x.uid), ['a', 'b', 'c'])
  assert.deepEqual(moveStamina(list, -1, 2), list)
  assert.deepEqual(moveStamina(list, 0, 9), list)
  assert.deepEqual(moveStamina(list, 1, 1), list)
})

test('自由流程资格过滤四类默认战斗组及其他默认项', () => {
  for (const name of ['自动秘境', '自动地脉花', '自动幽境危战', '自动首领讨伐', '领取邮件', '合成树脂', '领取尘歌壶奖励', '领取每日奖励']) {
    assert.equal(isFreeEligibleName(name), false, name)
  }
  for (const name of ['MASOneDragon', 'MAS切换账号', 'MAS-123-执行层段1']) assert.equal(isFreeEligibleName(name), false, name)
  for (const name of ['我的配置组', '一条路线', '用户脚本']) assert.equal(isFreeEligibleName(name), true, name)
  assert.equal(COMBAT_TYPES.length, 4)
})

test('日常预估固定外层/奖励顺序，合成前缀只在有可用体力项时出现', () => {
  const cfg = base()
  assert.deepEqual(dailySequence(cfg).map(x => x.kind), ['stamina', 'stamina', 'resin-after', 'reward-mail', 'reward-serenitea', 'reward-daily'])
  cfg.daily.resin.beforeStaminaEnabled = true
  assert.deepEqual(dailySequence(cfg).map(x => x.kind), ['resin-before', 'stamina', 'stamina', 'resin-after', 'reward-mail', 'reward-serenitea', 'reward-daily'])
  assert.match(dailySummary(cfg), /合成树脂共 2 次/)
  // 关闭普通合成只保留独立的战前任务，不再依赖 enabled。
  cfg.daily.resin.enabled = false
  assert.deepEqual(dailySequence(cfg).map(x => x.kind), ['resin-before', 'stamina', 'stamina', 'reward-mail', 'reward-serenitea', 'reward-daily'])
  cfg.daily.resin.enabled = true
  cfg.daily.rewards = { daily: true, mail: true, serenitea: false }
  assert.deepEqual(dailySequence(cfg).map(x => x.kind), ['resin-before', 'stamina', 'stamina', 'resin-after', 'reward-mail', 'reward-daily'])
  for (const row of cfg.daily.staminaOrder) row.enabled = false
  assert.deepEqual(dailySequence(cfg).map(x => x.kind), ['resin-after', 'reward-mail', 'reward-daily'])
  cfg.daily.enabled = false
  assert.deepEqual(dailySequence(cfg), [])
})

test('流程固定顺序为活动→自由（日常前）→日常→自由（日常后），两段自由字段独立', () => {
  assert.deepEqual([...FLOW_KEYS], ['activity', 'freeBefore', 'daily', 'free'])
  assert.deepEqual([...FREE_FLOW_KEYS], ['freeBefore', 'free'])
  const cfg = base()
  cfg.freeBefore = {
    enabled: true,
    items: [{ uid: 1, kind: 'scriptgroup', name: '日常前组', enabled: true }],
  }
  cfg.free = {
    enabled: false,
    items: [{ uid: 1, kind: 'js', name: '日常后脚本', enabled: true }],
  }
  // 两段自由流程各自持有 enabled/items；一段的开关或条目不会改到另一段。
  assert.equal(cfg.freeBefore.enabled, true)
  assert.equal(cfg.free.enabled, false)
  assert.deepEqual(cfg.freeBefore.items.map(x => x.name), ['日常前组'])
  assert.deepEqual(cfg.free.items.map(x => x.name), ['日常后脚本'])
})

test('同源组在日常前拿到独立实例键，旧 free 的基名/uid 实例键保持不变', () => {
  const afterItems = [
    { uid: 1, kind: 'scriptgroup', name: '同一来源组', enabled: true },
    { uid: 2, kind: 'scriptgroup', name: '同一来源组', enabled: true },
    { uid: 3, kind: 'js', name: '旧脚本', step: '旧脚本显式键', enabled: true },
  ]
  assert.equal(freeInstanceName(afterItems[0], afterItems), '同一来源组')
  assert.equal(freeInstanceName(afterItems[1], afterItems), '同一来源组-2')
  assert.equal(freeInstanceName(afterItems[2], afterItems), '旧脚本显式键')

  const beforeItems = []
  const key1 = allocateFreeBeforeInstanceKey(beforeItems, afterItems, '同一来源组', 1)
  assert.equal(key1, `同一来源组-${FREE_BEFORE_INSTANCE_UID_BASE + 1}`)
  assert.notEqual(key1, freeInstanceName(afterItems[0], afterItems))
  beforeItems.push({ uid: 1, kind: 'scriptgroup', name: '同一来源组', step: key1, enabled: true })
  const key2 = allocateFreeBeforeInstanceKey(beforeItems, afterItems, '同一来源组', 2)
  assert.equal(key2, `同一来源组-${FREE_BEFORE_INSTANCE_UID_BASE + 2}`)
  assert.notEqual(key1, key2)
  assert.equal(freeInstanceName(beforeItems[0], beforeItems), key1)

  // 旧流程若已显式占用同值键，新分配的键自动避让，不与旧副本合并。
  const collidingAfter = [
    { uid: 1, kind: 'scriptgroup', name: '同名', step: `同名-${FREE_BEFORE_INSTANCE_UID_BASE + 5}`, enabled: true },
  ]
  const avoided = allocateFreeBeforeInstanceKey([], collidingAfter, '同名', 5)
  assert.equal(avoided, `同名-${FREE_BEFORE_INSTANCE_UID_BASE + 6}`)
})

test('自由流程自定义组的运行日缺省七天全选，显式空数组保持全部取消', () => {
  assert.deepEqual(freeRunWeekdays({}), [1, 2, 3, 4, 5, 6, 7])
  assert.deepEqual(freeRunWeekdays({ runWeekdays: [] }), [])
  assert.deepEqual(freeRunWeekdays({ runWeekdays: [5, 1, 3] }), [1, 3, 5])
  // 外部脏值不会让前端把复选框画成非法值；最终仍由后端严格校验。
  assert.deepEqual(freeRunWeekdays({ runWeekdays: [0, 2, 2, 8] }), [2])
})

test('复选框值规范为升序星期编号，全不选可正常提交', () => {
  assert.deepEqual(normalizeRunWeekdays([]), [])
  assert.deepEqual(normalizeRunWeekdays([7, 1, 4]), [1, 4, 7])
  assert.deepEqual(normalizeRunWeekdays(['3', 2, 9, true]), [2])
})

test('只有以完整自定义配置组加入的条目属于组级运行日范围', () => {
  for (const kind of ['custom', 'scriptgroup']) assert.equal(isFreeGroupKind(kind), true, kind)
  for (const kind of ['js', 'pathing', 'keymouse']) assert.equal(isFreeGroupKind(kind), false, kind)
})
