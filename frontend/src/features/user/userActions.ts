import type { PluginPanelContext } from '@auto-mas/host'
import type { useBetterGiAccount } from '../../shared/api'
import type { DraftGuard } from '../../shared/draftGuards'
import type { translate, useOperationStatus } from '../../shared/operations'

export type UserActions = ReturnType<typeof useBetterGiAccount> &
  Pick<ReturnType<typeof useOperationStatus>, 'disabled' | 'report' | 'runOperation'> & {
    panel: PluginPanelContext
    t: (key: string, params?: Parameters<typeof translate>[2]) => string
    /** 页面级注册表：来源切换/切行/离页前必须先冲刷本页自管草稿。 */
    registerDraftGuard?: (guard: DraftGuard) => () => void
  }
