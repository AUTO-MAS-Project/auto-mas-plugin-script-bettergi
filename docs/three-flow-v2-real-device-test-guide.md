# 三流程 v2 后端真机隔离验收指南

> 适用代码：`refactor/major-refactor` @ `b8932d4` 之后。
> 目标：在**独立 BetterGI 副本 + 专用测试账号**上，验证 FlowRunner 的真实运行、日志、清理与游戏保活。
> 本文只描述手工验收步骤，不修改真实账号配置。

## 0. 验收目标与非目标

### 要验证的

1. v2 配置由新 FlowRunner 消费，不再走旧两阶段运行器。
2. 日常：一次 `startOneDragon MAS独立配置`，MAS 体力作战组嵌入原生 `TaskOrder` 并被 BGI 等待完成。
3. 开启战前合成时，原生 `TaskOrder` 中两次「合成树脂」使用不同 UID，且都实际执行。
4. 自由流程在**日常之后**独立一次 `--startGroups`，只含非内置自定义段。
5. 活动流程在日历/严格执行器不可用时只跳过，不调用普通 Auto*。
6. 每流程结束（成功、失败、取消）后槽位、物化组、全局配置叶子恢复；owner 缓存不改写。
7. 连续 BGI 进程之间游戏 PID 保持；流程异常不会在收尾前提前关闭游戏。
8. 结果/日志显示三流程真实顺序与跳过原因。

### 本轮不验收

- 活动流程真实执行（宿主活动日历、BGI 严格 ResinPlan 入口均未就绪，预期只跳过）。
- 报告/掉落/路线专区按流程重做（另行排期；当前只做了步骤顺序兼容）。
- 多套高级策略冲突时自动解决（当前冲突时 fail-closed，不启动 BGI）。
- Pulonia/R5。

## 1. 环境准备（由用户完成）

### 1.1 隔离 BetterGI 副本

- 使用 `D:\nhljz\Documents\GitHub\AUTO-MAS-BetterGI-Adapter\acceptance\workspace\BetterGI-test`（本机当前为 **0.68.0.0**）。
- 确认该副本已登录**专用原神测试账号**，并先用它能独立完成一个最短低风险任务。
- 不要使用日常安装的 `D:\nhljz\Desktop\maa\BetterGI` 的真实账号做本次验收。
- 当前宿主 `D:\nhljz\Documents\GitHub\AUTO-MAS\config\scripts.yaml` 的 `root_path` 仍指向日常 BetterGI；**验收前请新建/切换一个测试托管指向隔离副本**，验收后切回。

### 1.2 启动 AUTO-MAS

- 右键「以管理员身份运行」AUTO-MAS；v2 有提权预检，未提权会直接中止（这是预期保护）。
- 确认加载的是当前代码的插件（本地开发工程加载 `AUTO-MAS-BetterGI-Adapter\src`，不是旧 wheel）。
- 关闭所有残留的 BetterGI 实例（含之前提权启动、任务管理器里残留的 `BetterGI.exe`）；单实例会吞掉后续启动参数。

### 1.3 备份与基线

1. 整体备份隔离副本的 `User\` 目录（至少 `User\OneDragon`、`User\ScriptGroup`、`User\config.json`）。
2. 备份测试账号的插件数据目录：`<宿主工作目录>\data\<script_uid>\<owner_uid>\`。
3. 找到并记录 owner 缓存哈希（运行前后必须完全一致）：

   ```powershell
   $owner = '<宿主数据目录>\data\<script_uid>\<owner_uid>\OneDragon\MAS独立配置.json'
   (Get-FileHash $owner -Algorithm SHA256).Hash | Tee-Object "$env:TEMP\owner-before.txt"
   ```

4. 记录隔离副本的槽位现状（预期不存在或先记录原内容）：

   ```powershell
   Test-Path 'D:\nhljz\Documents\GitHub\AUTO-MAS-BetterGI-Adapter\acceptance\workspace\BetterGI-test\User\OneDragon\MAS独立配置.json'
   ```

5. 记录开始时间，便于回查插件 `debug\app.log` 与 BGI `log\better-genshin-impactYYYYMMDD.log`。
6. 记录测试账号当前原粹/浓缩树脂数量（资源项验收用）。

## 2. 测试用例

建议顺序执行：先无消耗冒烟，确认基础容器可用，再做资源验证。

### T1 无消耗冒烟：日常只做领奖

**测试账号 v2 配置**

- 日常流程：开
- 体力作战：四项全部关闭
- 合成树脂：关；战前合成：关
- 日常奖励：只开「领取邮件」（或邮件 + 每日奖励，但先只开一项最稳）
- 自由流程：关
- 活动流程：保持默认（预期因日程不可用而跳过）

**操作**：在 AUTO-MAS 手动运行该测试账号一次，等待结束。

**预期**

- 插件日志出现 `三流程日常容器 TaskOrder: 领取邮件`（或对应任务名）。
- 只出现一次 `启动 BetterGI: startOneDragon MAS独立配置`；**没有** `开始执行层: --startGroups`（自由流程关闭时）。
- BGI 日志出现 `启用一条龙配置：MAS独立配置`、`一条龙任务执行: 1/1`、`一条龙和配置组任务结束`。
- 摘要形如：`活动流程：跳过 — 活动日程不可用或已过期 | 日常流程：完成（BGI 启动 1 次） | 自由流程：跳过 — 流程已关闭`。
- 结束后：隔离副本 `User\OneDragon\MAS独立配置.json` 不存在（原本不存在时）；`User\ScriptGroup\MAS-*-执行层段*.json` 无残留；owner 哈希与运行前一致。

### T2 日常内嵌体力：单个低风险体力项 + 普通合成

**前置**：T1 已通过；测试账号有可消耗树脂。

**配置**

- 日常：开
- 体力作战：只启用**一个低风险**体力项（例如自动秘境已配置好的低风险本/一次）
- 合成树脂：开；战前合成：关
- 奖励：领取邮件（或按需）
- 自由：关

**操作**：运行一次，记录测试账号树脂变化。

**预期**

- 容器 `TaskOrder` 类似：`MAS-<短id>-执行层段1 → 合成树脂 → 领取邮件`。
- BGI 日志顺序：`配置组任务执行: 1/1`（进入 MAS 体力组）→ 组内 `MAS_STEP_BEGIN ...` / `MAS_STEP_DONE ...` → `配置组 "<MAS-...-执行层段1>" 执行结束` → 之后的 `一条龙任务执行: 2/...`（合成树脂）→ 领奖任务。
- 体力组内的战斗步骤确实执行（日志出现对应 BGI 自动秘境/自动战斗步骤，而不是只有 `MAS_STEP_BEGIN` 空转）。
- 结束时槽位/执行层段清理；owner 哈希不变；BGI 日志有 `一条龙和配置组任务结束`。

### T3 战前合成：两次合成树脂 UID

**前置**：T2 已通过；测试账号有足够树脂，能接受测试消耗。

**配置**：在 T2 基础上把 `daily.resin.beforeStaminaEnabled=true`（普通合成也保持开）。

**操作**：运行一次，重点观察 BGI 日志与报告步骤名。

**预期**

- 容器 `TaskOrder`：`合成树脂 → MAS-<短id>-执行层段1 → 合成树脂 → 领取邮件 → ...`。
- 运行期槽位里 `TaskDefinitions` 有两个不同 UID 的「合成树脂」（可在运行中复制槽位 JSON 检查，或用本仓库 `tests` 的离线结论；运行结束槽位会被清理）。
- BGI 日志出现两次「一条龙任务执行」序号推进跨过两次合成树脂所在位置；最终报告的步骤名中「合成树脂」出现两次（不是只解析到一个索引）。
- 测试账号原粹树脂按两次合成预期变化（如有记录）。
- 运行后清理同上，owner 哈希不变。

### T4 自由流程：日常之后独立 --startGroups + 游戏保活

**前置**：T1 或 T2 已通过；测试账号有一个简单的自定义配置组/JS/路径项（不要选 `MAS*` 内部资产）。

**配置**

- 日常：按 T1 或 T2 维持
- 自由流程：开，加入一个低风险自定义项
- 资源设置里建议先把 `close_on_finish` 关闭（本用例要观察游戏 PID 跨流程保持）

**操作**

1. 运行前记录原神进程 PID（如有）。
2. 运行账号；可在另一个 PowerShell 窗口轮询记录：

   ```powershell
   while ($true) {
     Get-Process YuanShen,GenshinImpact -ErrorAction SilentlyContinue |
       ForEach-Object { "{0:HH:mm:ss} {1} {2}" -f (Get-Date),$_.Id,$_.ProcessName }
     Start-Sleep -Seconds 2
   }
   ```

3. 等待账号结束。

**预期**

- 插件日志先出现日常完成，再出现 `开始执行层: --startGroups MAS-<短id>-执行层段1`（自由流程只有这一次）。
- 自由流程摘要：`自由流程：完成（BGI 启动 1 次）`，总启动数为 2（日常 1 + 自由 1；活动跳过不计）。
- 自由段的配置组内容仅来自 v2 自由项，不包含日常体力项或旧队列项。
- 全程游戏 PID 不变；两次 BGI 退出后由第二个 BGI 接管同一游戏进程，没有重启游戏。
- 自由段结束执行层组被清理。

### T5 取消 / 异常清理（通过 T1–T4 后做）

任选一种安全注入：

- **取消**：在自由流程正在跑自定义组时，从 AUTO-MAS 任务页面停止账号；等待收尾完成。
- **步骤失败**：在测试副本里临时把一个自由自定义项的脚本内容改坏（先备份原文件），运行后恢复。

**预期**

- 账号状态显示取消/失败/部分失败，而不是卡在运行中。
- 无论哪种退出路径，隔离副本槽位、`MAS-*-执行层段*.json`、全局 `config.json` 叶子恢复到运行前；owner 哈希不变。
- 如果 `close_on_finish=false`，流程异常/取消不应提前关闭游戏；如果开启，则只应在账号最终收尾按设置关闭。

## 3. 验收证据清单

请保留以下材料（保存在隔离目录，避免提交真实账号敏感信息到 issue）：

- [ ] 测试账号名称/托管名（可脱敏）、宿主版本/提交、隔离 BGI 路径与版本
- [ ] owner 缓存运行前/后 SHA-256（或 `Get-FileHash` 输出）
- [ ] 插件 `debug\app.log` 中本次运行时段（搜索 `三流程` / `startOneDragon` / `MAS独立配置`）
- [ ] 隔离 BGI `log\better-genshin-impactYYYYMMDD.log` 本次时段
- [ ] T1–T4 每项的实际摘要行、BGI 关键行、步骤名/次数
- [ ] 运行后 `Test-Path` 槽位结果、`ScriptGroup\MAS-*-执行层段*.json` 列表
- [ ] 原神进程 PID 轮询记录（T4）
- [ ] 测试账号树脂前后数量（T2/T3）
- [ ] 任何失败/警告的完整原文

## 4. 记录模板

```text
日期：
宿主版本/提交：
隔离 BGI 路径/版本：
测试账号（脱敏）：
是否管理员运行 AUTO-MAS：是 / 否
close_on_finish：
owner 缓存路径（脱敏）：
owner SHA-256 运行前：
owner SHA-256 运行后：

T1 结果：PASS / FAIL / 未执行
  摘要：
  BGI 关键日志：
  清理检查：
T2 结果：
  TaskOrder：
  步骤日志：
  树脂变化：
  清理/owner：
T3 结果：
  两次合成证据：
  清理/owner：
T4 结果：
  启动次数/顺序：
  游戏 PID 变化：
  清理：
T5 结果：
  注入方式/状态：
  清理/游戏：

异常/截图/日志位置：
```

## 5. 中止与回滚

- 任何一步出现异常：先在 AUTO-MAS 任务页停止；不要继续用真实账号重复尝试。
- 若 BGI 残留：以管理员身份手动结束残留 `BetterGI.exe`，检查隔离副本槽位与 `ScriptGroup` 残留。
- 用 1.3 的备份恢复隔离副本 `User\` 与测试账号数据；owner 哈希应能回到运行前值。
- 记录日志与现象后把证据返回，再决定修复或继续下一步。
