/** 旧数字来源不明的占位；须与后端 REWARD_NEEDS_CONFIRM / main.js 同值。 */
export const REWARD_NEEDS_CONFIRM = '__mas_reward_needs_confirm__'

export type RewardSelectionUpdate = { ordinal: string; name: string }

/**
 * 把奖励下拉的一次选择转成要保存的两个值。
 *
 * 支持继承的周表行：空串表示“继承默认行”，`"0"` 表示明确选择“不指定奖励”。
 * 其他行没有继承层，空串仍按默认处理。两者都要清掉旧名称；待确认占位和目录外
 * 的名称不是有效选择，返回 null 让调用方不落库。
 */
export function rewardSelectionUpdate(
  selected: unknown,
  orderedRewards: string[],
  allowInherit = false
): RewardSelectionUpdate | null {
  const reward = String(selected ?? '')
  if (!reward) return { ordinal: allowInherit ? '' : '0', name: '' }
  if (reward === '0') return { ordinal: '0', name: '' }
  if (reward === REWARD_NEEDS_CONFIRM) return null
  const index = orderedRewards.indexOf(reward)
  if (index < 0) return null
  return { ordinal: String(index + 1), name: reward }
}
