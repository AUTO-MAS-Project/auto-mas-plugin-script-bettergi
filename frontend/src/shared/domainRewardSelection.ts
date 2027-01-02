/** 旧数字来源不明的占位；须与后端 REWARD_NEEDS_CONFIRM / main.js 同值。 */
export const REWARD_NEEDS_CONFIRM = '__mas_reward_needs_confirm__'

export type RewardSelectionUpdate = { ordinal: string; name: string }

/**
 * 把奖励下拉的一次选择转成要保存的两个值。
 *
 * 默认项在 SettingInput 中是字符串 `"0"`：它是用户明确选择的“不指定奖励”，
 * 必须写回 0 并清掉旧名称/待确认标记。待确认占位和目录外的名称不是有效选择，
 * 返回 null 让调用方不落库。
 */
export function rewardSelectionUpdate(
  selected: unknown,
  orderedRewards: string[]
): RewardSelectionUpdate | null {
  const reward = String(selected ?? '')
  if (!reward || reward === '0') return { ordinal: '0', name: '' }
  if (reward === REWARD_NEEDS_CONFIRM) return null
  const index = orderedRewards.indexOf(reward)
  if (index < 0) return null
  return { ordinal: String(index + 1), name: reward }
}
