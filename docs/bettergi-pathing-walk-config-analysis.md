# BetterGI 地图追踪行走配置：原生边界与 BGI 专项适配方案

> 状态：首版已落地。原生调研仍按安装包事实记录；实现范围、与建议稿的差异和验证结果见第 8 节。真实 BGI 游戏内手工验收尚未执行。
>
> 原生基线：`D:\nhljz\Desktop\maa\BetterGI` 实际安装包。`BetterGI.exe` 产品版本为 `0.68.0`，文件时间为 2026-12-12。结论以安装包内 `BetterGI.dll` 的反编译结果和本机 `User` 实配为准，不以远程分支上更新的 Pulonia 代码代替这个版本的行为。
>
> 适配基线：分支 `feat/bgi-map-tracking-adaptation`，从 `feat/bettergi-advanced-strategy-modal` 的 `bd1e107` 开出。AutoFight 字段的既有结论见[《BetterGI AutoFight 字段说明与适用任务》](./bettergi-autofight-fields-guide.md)，本文只展开行走部分及其与现有实现的交叉点。

## 1. 先回答两个问题

### 1.1 是不是只有自定义配置组才能使用？

要分开回答“使用地图追踪能力”和“使用组级地图追踪行走配置”：

- **组级行走配置只存在于 `ScriptGroup` 上。** 它落在 `User/ScriptGroup/{组名}.json` 的 `config.pathingConfig`，类型是 `PathingPartyConfig`。原生的一条龙八个内置任务没有各自独立的这个对象，项目级也没有第二份行走配置。
- **地图追踪本身不是自定义配置组专属。** 原生“地图追踪”页可以直接启动单条路线，不经过用户配置组；内置的自动首领讨伐、自动地脉花等也会在内部调用同一个 `PathExecutor`。但这些入口用自己构造或回退的配置，不会读取你某个自定义组的 `pathingConfig`。
- **在一条龙/调度器里按顺序编排地图追踪项目，需要配置组。** 直接执行多个 `type=Pathing` 项目时，承载它们的是自定义 `ScriptGroup`。此外，`Javascript` 项目调用 `pathingScript` 时也会收到所属组的行走配置；原生安装目录里被检查的 14 个配置组全是 `Javascript` 项目，其中采矿、锄地系列等实际通过脚本调用 `pathingScript.runFile`。所以不能把“行走配置的使用者”等同于“项目类型为 Pathing 的行”。

因此，**“只有自定义配置组才有组级行走配置”成立；“只有自定义配置组才能跑地图追踪”不成立。**

### 1.2 建议的适配方向

不新造一套全局“BGI 行走默认值”，也不把原生字段翻译到别处。直接以 `ScriptGroup.config.pathingConfig` 为唯一载体，在适配层增加按 owner、按组实例保存的“地图追踪行走”编辑能力：

1. 只编辑 0.68.0 行走链路中已确认消费的字段；AutoFight 继续由现有“战斗策略高级”页管理，调度/完成跳过/优先级字段首版只保留、不暴露。
2. 原生 `enabled=true` 才启用本组覆盖；`enabled=false` 不是“关闭这些功能”，而是整份改用全局 `PathingConditionConfig` 生成条件选队/生存位/回复策略等。UI 必须如实表达这个语义。
3. 写入只改 MAS owner 副本；读取不落盘，保存做字段白名单、整体校验、原子合并，未知字段和未提交字段原样保留。
4. `pathingConfig.enabled` 现在会被 AutoFight、独立选队和高级策略写入联动打开。新增编辑入口前先把这些写入收口；否则用户在新页关掉开关，运行时仍可能被“选队模式”重新设为 `true`。
5. 对适配层为直接加入的地图追踪行合成的单项目组，明确区分“原生独立运行的全局条件回退”与“本行自己的组级覆盖”。新的直接路径行推荐默认回退；旧行不悄悄迁移。

下面给出证据、字段清单和落地拆分。

## 2. 原生数据结构与实际安装状态

配置组文件的形状：

```text
User/ScriptGroup/{组名}.json
├─ index
├─ name
├─ config                         ScriptGroupConfig
│  ├─ pathingConfig               PathingPartyConfig ← 本文的组级行走配置
│  ├─ shellConfig
│  └─ enableShellConfig
└─ projects[]
   ├─ type: Pathing               name / folderName 定位 AutoPathing 下路线
   ├─ type: Javascript            folderName 定位 JsScript 下脚本
   ├─ type: KeyMouse
   └─ type: Shell
```

本机 `User/ScriptGroup` 实查结果：

| 项目 | 实际情况 |
| --- | --- |
| 配置组文件 | 14 个，全部带完整 `config.pathingConfig` |
| 项目类型 | 14 个组均只有 `Javascript` 项目，没有直接 `type=Pathing` 的组 |
| 组级开关 | 13 个 `enabled=true`，1 个（锄地圣遗物）为 `false` |
| 行走值 | 实际出现了非默认的 `mainAvatarIndex="1"`、生存位与长按、技能间隔 `"13.5"`；其余多数是默认值或关闭的周期规则 |
| 全局条件 | 本机 `User/config.json` 没有 `PathingConditionConfig` 键，原生运行时使用内存默认值；这不代表其他安装没有该段 |
| JS 实际调用 | 采矿组内的铁匠铺脚本调用 `pathingScript.runFile`；锄地_传奇/精英等的 AutoHoeingOneDragon、锄地圣遗物的 AAA-Artifacts-Bulk-Supply 也调用它 |

这组样本说明两件事：当前用户的原生配置里，行走配置主要服务于 **JavaScript 配置组**；不能等看到 `type=Pathing` 才让设置生效。

## 3. 原生执行证据链

### 3.1 直接 Pathing 项目

`ScriptGroupProject.Run()`：

1. `ScriptService.RunMulti()` 先从配置组重载项目并保留 `GroupInfo`。
2. `type=="Pathing"` 时按 `AutoPathing/{FolderName}/{Name}` 读取路线，新建 `PathExecutor`。
3. 把 `GroupInfo?.Config.PathingConfig` 赋给执行器的 `PartyConfig`。
4. 只有 `!PartyConfig.Enabled || PartyConfig.AutoPickEnabled` 才在进入执行器前添加 `AutoPick` 触发器。也就是说 `enabled=true, autoPickEnabled=false` 才会关掉这一路的自动拾取；`enabled=false` 时反而不看 `autoPickEnabled`，仍会添加触发器。
5. `PathExecutor.Pathing()` 在移动前调用 `SwitchPartyBefore(task)` 和 `ValidateGameWithTask(task)`，从这两个入口决定实际队伍与角色位。

同一配置组里的多个项目共用这一份 `GroupInfo.Config.PathingConfig`，没有按项目覆盖的字段。

### 3.2 `enabled` 的真实语义

| 状态 | `PathExecutor` 实际使用什么 | 结果 |
| --- | --- | --- |
| `enabled=true` | 传入的组级 `PathingPartyConfig` | 赶路、行走位、生存位、回复、小道具、组级 AutoFight 等按组值生效 |
| `enabled=false` | `PathingConditionConfig.BuildPartyConfigByCondition(...)` 新建的回退对象 | 整份丢弃组值，不是逐字段合并，也不是“不走路” |
| 执行器没有收到配置（独立地图追踪页） | getter 中 `PathingPartyConfig.BuildDefault()` | 同样是条件回退 |

回退对象的关键值：

- `Enabled=false`、`AutoFightEnabled=false`；
- `RecoverTiming`、旧的 `OnlyInTeleportRecover`、`UseGadgetIntervalMs`、`AutoEatEnabled` 取全局 `PathingConditionConfig`；
- 其余未赋值字段是 `PathingPartyConfig` 构造默认值，例如 `autoPickEnabled=true`、`distance=45`、`hurryOnAvatar=""`、`travelMode="精准靠近"`；
- 队伍由全局队伍条件匹配路线的采集物/动作；生活位和行走位由全局角色条件与当前队伍识别得到。

这就是原生组设置页标题“地图追踪行走配置（不启用则使用地图追踪内的条件配置）”背后的行为。它意味着用户在适配层关闭总开关时，**之前填的 `distance`、`hurryOnAvatar`、`autoPickEnabled=false` 等全部不生效**，而不是保留部分值。UI 不应把它写成普通的“启用走路”。

### 3.3 各入口对照

| 入口 | 实际载体 | 是否读取自定义组的 `pathingConfig` |
| --- | --- | --- |
| 原生“地图追踪”页启动单条路线 | `MapPathingViewModel.OnStart` 合成临时的单项目 `Pathing` 项目，不赋 `GroupInfo`；`PathExecutor` 取 `BuildDefault()` | **否**；用全局条件回退。页面提示执行多条请用调度器 |
| 一条龙/调度器运行自定义组里的 `type=Pathing` | `ScriptGroupConfig.PathingConfig` | **是**；`enabled` 控制组覆盖或全局回退 |
| 自定义组里的 `Javascript` 调 `pathingScript.runFile/Run/RunFileFromUser` | 安装版 `ScriptGroupProject.Run` 把所属组配置传给脚本引擎，`AutoPathingScript` 再交给 `PathExecutor` | **是**，效果取决于脚本是否真的走到该调用；普通业务 JS 不因此自动走路 |
| 自定义组里的 JS 走默认 AutoFight / 默认 AutoEat | `Dispatcher` 收到组配置；AutoFight 处理器在组配置启用且 `autoFightEnabled` 时使用组级实例，否则全局 | **是，但受入口和开关限制**；详见现有 AutoFight 文档，不能推广到显式传参的 `runAutoFightTask(param)` |
| 内置自动首领讨伐内部前往首领的路线 | `AutoBossTask` 自己 `BuildPathingPartyConfig()`：`BuildDefault()` 后 `SkipPartySwitch=true`、`AutoFightEnabled=false` | **否**；内置自己的参数和全局回退，不是当前自定义组 |
| 内置自动地脉花内部行走 | `AutoLeyLineOutcropTask` 自己 `new PathingPartyConfig { Enabled=true, AutoFightEnabled=true, SkipPartySwitch=true }` | **否**；使用自己构造的默认对象 |
| `KeyMouse` / `Shell` 项目 | 键鼠回放或外部命令，不执行 `PathExecutor` | **否**；组级开关中的时段/周期等调度字段是另一层行为 |
| 适配层内部 `MASOneDragon` / 切号组 | 适配器自有、临时物化，不是用户维护的原生配置组 | 不应把它们当作用户组行走设置的编辑对象 |

### 3.4 全局地图追踪条件到底是什么

它指原生 `User/config.json → PathingConditionConfig`，由原生“地图追踪设置”维护，和配置组里的 `config.pathingConfig` 是两份不同的数据：

| 全局条件内容 | 原生作用 |
| --- | --- |
| `PartyConditions`（队伍条件） | 按路线的“采集物”或路径点里的“动作”匹配目标队伍名。比如某采集物/“全部”映射到“采集队”，或某种动作映射到指定队伍。路线没有任何匹配条件时不因此指定队伍 |
| `AvatarConditions`（角色条件） | 按当前识别到的队伍角色决定功能位。原生默认示例：绮良良/莱依拉等对应循环短 E、钟离对应循环长 E、迪希雅作为主要行走角色；结果会填回生存位/行走位及技能长按、间隔 |
| `RecoverTiming`、旧 `OnlyInTeleportRecover` | 低血量回复策略的全局初值；旧布尔会在读取时迁移成新枚举 |
| `UseGadgetIntervalMs`、`AutoEatEnabled` | 小道具间隔、自动吃药开关等全局初值；只有回退配置构造时才复制到临时 `PathingPartyConfig` |
| `MapMatchingMethod` | 地图图像匹配方式（原生默认 `TemplateMatch`），影响地图识别/导航，不负责选队 |

它之所以叫“条件配置”，是因为最重要的用途是**给原生条件选队/选角色位提供条件表**。例如路线需要采集某材料且全局条件把该材料映射到“采集队”，原生就在行走前切到该队；队伍里识别到钟离，则把他所在的队伍位置填成生存位并按配置长按 E。这不需要路线 JSON 里写角色编号。

当组配置被关闭（或原生独立地图追踪页直接启动单路线）时，`PathExecutor` 调用 `PathingConditionConfig.BuildPartyConfigByCondition`，得到的回退对象具有这些特征：

1. `Enabled=false`、`AutoFightEnabled=false`。所以组级选队、组级 AutoFight 不生效；若路线有 `fight` 点，AutoFight 走全局 `autoFightConfig`。
2. 队伍、行走位、生存位及长按/CD 由上面的全局条件与当前队伍算出。
3. 回复策略、小道具间隔、自动吃药初值从全局条件复制。
4. `distance`、`travelMode`、`hurryOnAvatar`、跳飞/切人步行等**没有一整套全局用户配置**，回到代码默认值（如距离 45、精准靠近、不自动用角色技能赶路）。因此关闭组覆盖以后，不是把本页的选项换一份默认值继续生效，而是本页的赶路调优整体不参与。

它是**安装级全局**，不是 `ScriptGroup` 的一部分，也不是按账号独立的；同机所有原生独立路线、未指定组配置的 JS 追踪和内置首领的全局回退都受它影响。适配层“一个账号一份配置”的 owner 副本不能假装承载它。本机真实 `User/config.json` 当前没有该键，因此原生用内存默认值；首版行走设置只读说明回退来源，不编辑该全局段。

## 4. 行走字段清点

### 4.1 首版建议开放的原生字段

以下键名、类型和默认值来自安装包中的 `PathingPartyConfig` 构造器及 `PathExecutor` 实际读取点。`enabled=true` 时才有组级意义。

| 分组 | 原生键 | 类型 / 默认 | 实际作用与适配注意 |
| --- | --- | --- | --- |
| 总开关 | `enabled` | bool，组对象默认 `true`；回退对象 `false` | 本组行走配置总开关，同时是任何组级 AutoFight 生效的前提。关闭=整份走全局条件回退 |
| 拾取 | `autoPickEnabled` | bool，`true` | 仅在 `enabled=true` 时决定是否因本组配置跳过自动拾取触发器。开启它不保证路线必掉落，见 3.1 |
| 赶路 | `travelMode` | `"精准靠近"` / `"连续赶路"`，默认 `"精准靠近"` | 靠近时减速/停车的行为模式 |
| 赶路 | `distance` | int，`45` | 通用赶路临界距离；`0` 在原生说明中表示关闭赶路进入条件 |
| 赶路 | `approachStopDistance` | int，`25` | 接近节点时减速/下车/切人距离；原生 setter 要求不大于 `distance` |
| 赶路 | `hurryOnAvatar` | string，`""` | 空=不用技能赶路；具体角色=只用该角色；`"自动"`=先行走位再按支持列表找 |
| 赶路 | `hurryOnFrameInterval` | int，`100`（ms） | 原生读取时钳到 `[5,150]`；瓦雷莎上限为 `50`，其余 150 |
| 赶路 | `switchToWalkEnabled` | bool，`false` | 接近节点时切人步行，只对有该逻辑的赶路角色有实际意义 |
| 玛薇卡/跳飞 | `mwkJumpFlyEnabled` | bool，`true` | 启用跳飞赶路；只在适用赶路角色下被读取 |
| 玛薇卡/跳飞 | `mwkJumpFlyDistance` | int，`75` | 原生 setter 要求大于 `distance`，否则改成 `distance+1` |
| 玛薇卡/跳飞 | `mwkJumpFlyIntervalSeconds` | double，`1` | 跳飞间隔；闲云实际使用一半值；非正值按内部 `1` 处理 |
| 玛薇卡/跳飞 | `mwkDisableSprintEnabled` | bool，`false` | 玛薇卡在车上禁用冲刺；非适用角色不消费 |
| 玛薇卡/跳飞 | `mwkJumpFlySprintCount` | int，`0` | 每次上车后额外冲刺跳飞次数，`0` 为不用 |
| 行走角色 | `mainAvatarIndex` | `""` 或 `"1"`…`"4"`，默认 `""` | 主要行走位；生存/元素采集等动作另有自身校验 |
| 生存位 | `guardianAvatarIndex` | `""` 或 `"1"`…`"4"`，默认 `""` | 行走中按间隔使用元素战技的盾/奶位 |
| 生存位 | `guardianElementalSkillSecondInterval` | string，`""` | 秒数文本，如 `"13.5"`；运行时按浮点解析，空串不启用 |
| 生存位 | `guardianElementalSkillLongPress` | bool，`false` | 生存位元素战技长按 |
| 回复 | `recoverTiming` | 枚举数值：`0` AnyWaypoint、`1` OnlyTeleport、`2` Never；缺省由旧布尔迁移，默认得到 `0` | 任一路径点/仅传送点/不回复。新版本优先读它 |
| 回复 | `onlyInTeleportRecover` | bool，`false` | 旧字段；仅当 `recoverTiming` 缺失或为 null 时用于迁移。不单独做第二个开关 |
| 行进 | `autoRunEnabled` | bool，`true` | 满足距离时自动冲刺/奔跑 |
| 行进 | `autoSkipEnabled` | bool，`true` | 行走意外进入剧情时自动脱离 |
| 行进 | `useGadgetIntervalMs` | int，`0` | 移动期间自动用小道具的间隔；`0` 不使用 |

角色位的类型是字符串 `"1"`–`"4"`，不是数字。原生有效赶路角色列表以安装包构造器为准：`""`、`自动`、`玛薇卡`、`瓦雷莎`、`闲云`、`桑多涅`、`恰斯卡`、`流浪者`、`伊法`、`希诺宁`、`法尔伽`、`夜兰`。其中部分字段只在对应角色下参与逻辑；首版可沿用原生联动显示，但隐藏字段的已存值必须保留，切换到其他角色不能把值擦掉。

`recoverTiming` 需要特别处理：

- 读：有效枚举优先；缺失或 null 时用 `onlyInTeleportRecover ? OnlyTeleport : AnyWaypoint`；不因读取写回文件。
- 写：写原生数值枚举，同时镜像 `onlyInTeleportRecover = (值 == 1)`，兼顾尚未读新字段的旧逻辑。
- 损坏/越界枚举不要静默映射成“不回复”；回显标为无效并拒绝原样保存，允许用户改成合法值。

### 4.2 同属 `pathingConfig`、但不放进“行走”页的字段

| 字段 | 处置 | 原因 |
| --- | --- | --- |
| `autoFightEnabled`、`autoFightConfig` | 继续由现有“战斗策略高级”页管理，行走页只显示联动摘要 | 同一对象上的战斗子域；已有 35 项字段、选队和高级策略。不要复制两套编辑器和转换器 |
| `partyName`、`isVisitStatueBeforeSwitchParty`、适配层 `masTeamSelection` | 已迁到行走页的“队伍与角色位”分组，只保留一个界面编辑入口；旧 AutoFight API 的入参暂时兼容 | 原生只在 `enabled=true` 且 `partyName` 非空时按名字切队；适配层 `fixed/inherit/keep` 是对它的扩展，不能与行走总开关相互打架 |
| `taskCycleConfig`、`skipDuring`、`hideOnRepeat`、`taskCompletionSkipRuleConfig`、`preExecutionPriorityConfig` | 首版原样保留，不提供编辑 | 它们控制调度器何时跳过/优先/显示组或项目，不是行走动作。其完成记录还依赖原生组名，而适配层会按账号改名物化；在 MAS 中暴露需要单独的跨组调度语义，不能冒充行走配置 |
| `jsScriptUseEnabled`、`soloTaskUseFightEnabled` | 原样保留，不提供开关 | 安装版实际执行链中，`ScriptGroupProject` 无条件把组配置传给 JS 引擎，所选路径未发现这两个字段有门控效果。不要给用户“关掉就能禁止 JS 使用”的假象 |
| `autoEatEnabled`、`autoEatConfig` | 原样保留；首版不混入行走控件 | 组对象的 `autoEatEnabled` 在已核对的 `PathExecutor` 行走链中未见独立消费点；`autoEatConfig` 可被 JS 的默认 AutoEat 分支用于选菜。它与全局 AutoEatTrigger 的实际开关不是同一份数据，需单独立项核对 |

首版开放的 22 个原生持久字段是 4.1 表除 `onlyInTeleportRecover` 外的 21 项，加上队伍区域的 `isVisitStatueBeforeSwitchParty`；旧布尔是 `recoverTiming` 的兼容镜像，不单独出控件。`teamMode/teamName` 仍是适配层选队抽象，不是新增原生字段。组级行走编辑范围因此明确且不与战斗、调度混在一起。

## 5. 适配层现状与必须处理的冲突

### 5.1 已有能力

- [one_dragon.py](../src/bettergi_adapter/tools/one_dragon.py#L1388) 保存 owner 副本，读取时优先 owner 副本再回退原生实配；完整 `config` 本来就随组透传，所以原生已配的行走字段不会丢。问题是没有专用、经校验的编辑入口。
- [one_dragon_bridge.py](../src/bettergi_adapter/tools/one_dragon_bridge.py#L234) 把 `js/pathing/keymouse/scriptgroup` 自定义项切成独立执行段；每个自定义段保留自己的组配置，经 `autofight.materialize_group_team(...)` 后写入临时 `MAS-{短id}-执行层段N.json`。新字段只要留在原对象里就能到达原生执行器，不需要改 `PathExecutor` 或注入脚本。
- [autofight.py](../src/bettergi_adapter/tools/autofight.py) 继续拥有组级战斗子域和旧选队 API；[GroupAutoFightAdvanced.vue](../frontend/src/features/user/GroupAutoFightAdvanced.vue) 已不再渲染第二个选队入口，队伍编辑集中到新建的 [GroupTeamField.vue](../frontend/src/features/user/GroupTeamField.vue)。行走字段没有塞进已经 35 项的 AutoFight schema。
- [ProjectEditor.vue](../frontend/src/features/user/ProjectEditor.vue#L408) 当前只有“项目”和“战斗策略高级”两个 tab。

### 5.2 `enabled` 当前有多个隐含写者

这是新功能最容易做出“UI 显示关闭、实际启用”的地方。下表记录改造前的问题形态，首版已按表后的规则收口：

| 写入/物化点 | 现有行为 | 和新行走开关的冲突 |
| --- | --- | --- |
| [`autofight.write_group_autofight`](../src/bettergi_adapter/tools/autofight.py#L1027-L1032) | 提交 `autoFightEnabled=true` 时同时把 `pathingConfig.enabled=true` | 这是对齐原生 UI 的联动，应保留；但返回后行走页必须刷新总开关，关闭总开关也意味着组级 AutoFight 暂不生效 |
| [`autofight.materialize_group_team`](../src/bettergi_adapter/tools/autofight.py#L917-L959) | `fixed/inherit/keep` 三种模式在**每次运行时**把 `enabled` 改成 `true` | 即使 owner 的原始值是 false，运行时仍强制打开整份组配置。用户在新页关总开关会失效，且其他行走值会突然全部生效 |
| [`autofight.apply_advanced_strategy_to_group`](../src/bettergi_adapter/tools/autofight.py#L831-L866) | 只要写入任一组级战斗覆盖，就把 `enabled` 和 `autoFightEnabled` 置 true | 对显式关闭的组不能继续在运行时反向打开 |
| 直接 `pathing`/`js` 行首次解析 | [`_make_pathing_group`](../src/bettergi_adapter/tools/one_dragon.py#L1653-L1685)/`_make_js_script_group` 用 `_default_script_group_config()`，其中 `enabled=true`，AutoFight 还是固定模板 | 这不是原生独立地图追踪的 `BuildDefault()`；直接路径行虽然显示为单项目组，实际拿到的是“启用的组默认值”，不是全局条件回退 |

建议的规则：

1. **持久化的 `pathingConfig.enabled` 是总开关。** 选队/高级策略若需要它，应在用户那次编辑保存时就明确置 true 并回显；不在每次物化时偷偷改写。
2. **`enabled=false` 时所有组级覆盖休眠。** 包括适配层 `masTeamSelection`；`partyName` 等原值可以保留，但原生回退不读取它们。重新打开后恢复。
3. 新行走保存接口提交 `enabled=false` 时保留已填的 `masTeamSelection`、`partyName` 供重新启用后恢复，但物化与运行时覆盖都不能把它们重新变成 true。旧数据里“只有 `masTeamSelection`、原始 enabled=false”的组同样视为休眠。
4. AutoFight 页仍可遵循原生“打开组级战斗时顺便启用组级配置”的联动，但两页应共享保存返回的有效状态；不要各自缓存一份 `enabled`。

这不是纯 UI 细节：不改上述规则，新页的关闭状态没有可信的运行语义。

## 6. 推荐落地方案

### 6.1 数据真源与作用域

```text
原生 User/ScriptGroup/{组名}.json ──只读种子──┐
                                             ▼
data/{script_id}/{owner}/ScriptGroup/{实例}.json   ← 新接口唯一写目标
   └─ config.pathingConfig                          （owner=Default 或账号 UUID）
                         │
                         ├─ 执行层：按段复制到临时 MAS-…-执行层段N.json，运行后删除
                         └─ 原生一条龙承接：按既有物化路径写临时 MAS-…-自定义配置组N.json
```

- 原生实配零改写；`shared` 写 `Default`，账号独立写各自 UUID。不同账号不共享覆盖。
- 多实例以带行后缀的实例副本为编辑目标；首实例和后续实例各自可不同。无专属副本时读取继承基名，第一次保存才创建该实例副本，不能动兄弟实例。
- 自动派生的 `js/pathing/keymouse` 项目也走同一 owner 存储；只读请求绝不因“合成一个默认组”而写盘。当前写 AutoFight 时用 `resolve_custom_group` 补种子的方式可以沿用，但读取视图应有一个统一解析器，不再出现 `detail` 404 后前端自己拼默认组的情况。
- `MAS-*` 内部组、`MAS切换账号` 和内置八组不在新接口可写范围。原生来源（不由 MAS 管 owner）保持只读透传；需要边界检查不能因传入同名实例误写原生目录。

不新增全局 `User/config.json` 行走叶子，不把原生字段搬进 `OneDragon.Plan.steps[].settings`，也不做“多个组共享并在运行时合并”的行走默认层。需要复用 commonly used values 时最多做显式“复制当前值到另一组/新组”的 UI 动作，落盘仍是每组自己的原生对象。

### 6.2 页面和信息架构

在自定义组右栏增加第三个 tab，最终顺序：**配置组项目 / 战斗策略高级 / 地图追踪行走**。新组件为 `GroupWalkingSettings.vue`，集中定义 `walkingSchema.ts`，沿用现有 SettingInput、自动保存/行切换冲刷/错误回显模式，但使用独立接口与字段表。

页面顶部先显示“当前配置怎么生效”，而不是先摆一大片输入框：

- `使用本组行走配置`：对原生 `enabled`。帮助文字明确“关闭后整份改用原生全局地图追踪条件选队/角色位/回复策略，不是停止行走；本页字段不生效”。
- 关闭时字段仍可查看和修改（预配置），页顶警告标记“当前未生效”；不要在关闭时擦除它们。
- 显示只读摘要：项目构成、是否受本组配置影响、组级 AutoFight 当前开/关，并链接到相邻 tab。不要在新页重复编辑 AutoFight。
- 页内三个分组（启用与行进辅助 / 队伍与角色位 / 自动赶路）各自使用原生 CardExpander 风格的可折叠面板，默认全部折叠；点击标题展开，不折叠整个页签顶部的状态/警告摘要。

按原生逻辑分组，不按 JSON 顺序堆字段：

1. **启用与行进辅助**：总开关、自动拾取、自动奔跑、剧情脱离、小道具间隔、低血量回复时机。`autoPickEnabled` 旁明确写“仅在本组配置启用时可由本页关闭；回退模式下原生会添加自动拾取触发器”。
2. **队伍与角色位**：队伍选择（原生固定名 / 跟随通用 / 不切换的现有适配层三态）、切队前拜访神像、行走位、生存位、元素战技间隔、长按。将现有 AutoFight 页里的队伍控件迁到这里，或至少让它只存在于一个共享组件；其他页只读摘要。没有队伍覆盖时由全局条件选队。
3. **自动赶路**：赶路角色、模式、启用距离、接近停车距离、帧间隔。只有“自动”、玛薇卡、闲云等相应角色才有意义的跳飞/切人步行子项，沿用原生可见性；保留被隐藏的原值。角色位选项用字符串，不提交整数。
4. **不在此页**：战斗、任务周期/优先级/完成跳过、吃药细项。说明这些由相邻页或原生管理，未知/未开放键不会被保存动作清掉。

能力提示按组内实际项目而不是只看行类型：

| 组内实际内容 | 行走页行为 |
| --- | --- |
| 有 `type=Pathing` | 显示“直接地图追踪生效”，这些项目确实由 `PathExecutor` 消费 |
| 只有 `Javascript` | 仍显示可编辑；提示“仅当脚本实际调用 `pathingScript` 或走默认 AutoFight 等组级入口时生效，本页不改变任意第三方 JS 的行为”。本机原生核心用例如采矿/锄地正属于此列 |
| Pathing + JS 混合 | 提示同一份配置被两类项目共用；无法只给其中某条路线单独设距离。需要分开就拆成不同组/队列实例 |
| 只有 KeyMouse / Shell | 不显示“能调行走”的假控件，可只读说明该项目类型不消费行走配置 |
| 内置组、切号组、适配层内部执行层组 | 不显示该页 |

**独立加入的 `pathing` 行**：适配层为了执行它，实际会创建一个单项目 ScriptGroup。它是“每行单独覆盖行走”的天然载体，但这是适配层基于原生组能力的扩展，不等同于原生独立页。建议：

- 新行默认不写启用的组级覆盖，以 `enabled=false`/原生回退语义匹配原生独立运行，标题写“跟随原生地图追踪条件（默认）”或“为此行启用专属行走覆盖”。决定持久区分方式时不要用默认值猜测：可以只给真正保存过的新建单项目组写完整配置，或在 owner 副本加适配层元数据；不得改原生路线 JSON。
- 旧版本已经合成且保存过的行保留原值和原行为；不自动从 `enabled=true` 改成回退。用户可在行走页显式关闭总开关，写 `enabled=false` 使适配层选队和其他覆盖一起休眠，重新打开后恢复。
- 没有专属 owner 副本的裸路径项运行时仍按既有方式解析；新的“读取”不要为了显示这个页面而生成副本。

### 6.3 后端模块与接口

建议新增纯领域模块 `src/bettergi_adapter/tools/group_walking.py`（名称可调整），职责是字段目录、默认值、校验、视图、写入；不在 Vue 里复制字段范围，也不把这些逻辑加到 `one_dragon.py` 的通用 JSON 工具里。

建议接口沿用既有 `script-group/autofight` 风格：

- 读：`GET /bettergi/script-group/walking?name=...&sourceName=...`。
- 写：`POST /bettergi/script-group/walking`，body 含 `name/sourceName/settings`；`settings` 只带本次改动键，空串、`false`、`0` 是合法显式值，不等同“未提交”。

读视图可以包含但**不持久化**：

```json
{
  "source": "owner | native | synthetic",
  "editable": true,
  "capabilities": {"hasPathing": false, "hasJavascript": true},
  "values": {
    "enabled": true,
    "autoPickEnabled": true,
    "travelMode": "精准靠近",
    "distance": 45,
    "recoverTiming": 0
  }
}
```

实现规则：

1. **读取宽容、写入严格。** 缺失键回显安装版本的原生默认；不把默认值写回。损坏值在视图标明，不能悄悄当成默认后覆盖保存。写前先构造完整候选对象并校验全部提交字段，任一失败 422/ValueError，原文件零变更。
2. **只合并白名单提交键。** 深拷贝后沿原生路径写值，其他 `pathingConfig`、`autoFightConfig`、`shellConfig`、`projects`、未知扩展键、索引顺序全部保留。不要拿 `_default_script_group_config()` 当写底稿回填全量默认。
3. **显式列出边界。** 角色位 `""/"1".."4"`；角色名只接受安装版列表；`travelMode` 只接受两个原生值；整数字段保持整数，秒可接受有限非负小数并规范为原生字符串；`approachStopDistance<=distance`、`mwkJumpFlyDistance>distance`；帧间隔按版本只做合法性错误提示，不写一个原生实际会钳掉的假值。读取旧原生越界值时保留并在 UI 提示原生会如何处理，用户不编辑就不重写它。
4. **兼容镜像。** 写 `recoverTiming` 同步旧布尔；只改其他字段时不碰这一对值。不要让旧 bool 反过来盖住已有的新枚举。
5. **同一组实例一条串行写事务。** 新页自动保存、ProjectEditor 整组保存、AutoFight 保存都可能读写同一个 owner 文件。后端按规范路径加锁并在锁内重新读取；带修订版本（如保存前 owner 哈希）拒绝过期整组覆写。前端保存返回后重载目标组/摘要，不跨页保留可覆盖他人的完整旧快照。仅有原子替换只能防半截 JSON，防不了最后写入者丢更新。
6. **不自动改这些地方：** `User/config.json`、`User/ScriptGroup/*.json`、AutoPathing 路线正文、`resources/` 的静态模板、内置组的 Plan/AutoFight 路径。成功保存只产生/更新目标 owner 组副本。

`autofight.py` 保留 AutoFight 字段校验，但组级总开关/队伍的实现应与新模块共用同一个有效状态解析器。可以让 `group_walking` 拥有 `enabled`、队伍和本表字段，`autofight` 只拥有嵌套战斗字段和读取摘要；不要反向 import 形成循环。

### 6.4 运行时收口

```text
owner 组（唯一持久源）
  → 计算有效状态：raw.enabled ? 应用组值 : 休眠，交由原生条件回退
  → AutoFight/队伍/高级策略仅按上述状态显式写入
  → 执行层段或原生物化副本
  → 原生 ScriptGroupProject.Run
       ├─ Pathing → PathExecutor(PartyConfig=副本 config)
       └─ JS → pathingScript / 默认 Dispatcher（脚本自行决定调用）
```

- 原生已实现的 `PathExecutor` 是唯一执行者。不写另一个 Python 寻路模拟器，不把行走参数注入 `MASOneDragon` 的 Plan，也不尝试给内置自动首领/地花套组级值。
- 执行层物化拿到的段 `config` 应保留所有新字段；原生一条龙承接路径物化 owner 组时同样保留。测试两条路径，不只测 `build_execution_segments()` 的返回值。
- `autofight.materialize_group_team` 保留原函数名兼容入口，但不再“每运行时强制 enabled=true”：raw `enabled=false` 时原样返回，选队元数据休眠。通过新行走页或旧 AutoFight API 选择非 native 队伍时，在保存阶段持久化 `enabled=true`；运行时只读取结果，不再反向改 owner 语义。
- `apply_advanced_strategy_to_group` 一类运行时覆盖若目标是自定义组，不得绕过总开关自行打开 `enabled`；若它属于用户本次选择的应用策略，应先在保存阶段写明开关与策略，再在运行时只读取结果。内置战斗段的策略覆盖是另一条路径，不受本改影响。

## 7. 实施顺序与验收

### 7.1 建议拆分

1. **先写规则和纯后端。** 新模块 + owner 读取/原子保存 + API + 单测。先能对真实安装配置只读回显，再允许写。同步解决 `enabled` 多写者与按组串行写，避免先交付一个会撒谎的开关。
2. **接入行走 tab。** 先 4.1 的简单字段与角色位；队伍控件从 AutoFight 页迁移为共享区域。保留未知键，联调自动保存、切行、保存冲突和禁用态。
3. **处理直接路径行。** 新合成默认回退、旧行保留、显式恢复全局条件；然后做真实 BGI 手工验收。
4. **以后另立项。** 全局地图追踪条件管理、行走预设导入导出/跨组复制、任务周期与完成跳过在 MAS 队列下的语义、自动吃药组级开关；不要作为首版隐含能力。

### 7.2 自动化验收清单

以下测试在首版已有对应实现：独立文件为 `tests/test_group_walking.py`，另有被调整的 AutoFight/高级策略旧用例和前端 `test:walking`；实际验证结果见第 8 节。

- **读取**：空/missing `pathingConfig` 返回完整原生默认且不落盘；本机 14 份真实形状的脱敏 fixture 全部可读；旧 `onlyInTeleportRecover` 迁移正确；未知新字段、AutoFight 子对象、项目数组原样可回读。
- **校验**：错误角色位、角色名、模式枚举、负数/非有限秒、超关系距离全部在写前失败；失败前后 owner 字节不变；合法边界值及 `false/0/""` 能保存且不会当作未提交。
- **写入范围**：GET 无任何文件变化；保存不改原生 `User/ScriptGroup`、全局 `config.json`、AutoPathing；shared/两账号各自副本不串；基名/首实例/第二实例/含斜杠路径别名各自正确；只写提交键且保留同对象未知键。
- **并发**：自动保存与整组保存/另一页保存竞争不会丢更新；过期修订得到明确错误并可重载。
- **物化**：执行层各段与原生承接两条路线都携带行走值和 `recoverTiming`；AutoFight 开启联动后两页读回一致；关闭总开关后运行时不会因 `fixed/inherit/keep` 或其他适配层覆盖重新启用；旧 `masTeamSelection` 兼容行为有明确迁移用例。
- **隔离**：修改/启用某组行走字段不改变四个内置战斗组的 Plan、全局 AutoFight 或内置首领/地花参数；`MASOneDragon` 与切号组不可写；仅有 KeyMouse/Shell 的组不显示为可调行走。
- **前端**：纯 JS、纯 Pathing、混合、不支持类型四类提示正确；总开关关闭时字段可见但标为不生效；切换赶路角色再切回不丢隐藏值；保存中再次编辑/切行不丢最后一次修改。

### 7.3 真实 BGI 手工验收

自动化只能证明写到了正确位置，最终要由原生执行器证明消费：

1. 在临时隔离的 BGI 安装/测试账号下，对一份纯 Pathing 测试组先保持原生实配，记录一次 `enabled=true` 的组覆盖运行日志和行走表现；再在适配层 owner 改一个可观察值（例如 `distance`、帧间隔或角色位），经临时物化组运行，确认日志/行为采用新值，物化文件里其他键与原生 owner 一致。
2. 关闭总开关，确认原生回退日志/条件选队出现，且本次组里的自定义队伍、距离等不再生效，自动拾取触发器仍按 3.1 存在。不能只看适配层 UI 灰显。
3. 对一台实际使用 `pathingScript.runFile` 的 JS 自定义组（本机如锄地系列）重复第 1 步，确认脚本调用仍能进入执行器；仅写字段但脚本不调用的普通 JS 不应被期待产生行走效果。
4. 检查运行全过程未改原生实配和全局段，执行结束临时 `MAS-` 组清理干净；重启/换账号后各 owner 值独立回显正确。

## 8. 首版落地记录

### 8.1 已实现范围

| 层 | 落地内容 |
| --- | --- |
| 字段与持久化 | 新增 `src/bettergi_adapter/tools/group_walking.py`：22 个原生行走键、`teamMode/teamName` 选队适配、`recoverTiming` 旧布尔迁移/镜像、只读合成、严格校验、原生 `distance` 联动、基于整个组快照的 revision、保留未知字段的 owner 副本合并。 |
| 并发与归属 | `one_dragon.script_group_write_lock` 提供按 owner 副本规范路径的进程内 RLock；新行走写入、AutoFight 写入与整组保存都在锁内重读后写。行走 API 另带 revision，过期编辑拒绝覆盖。读取返回 `owner`，保存必须带回同一 `owner`，来源已切换则拒绝，不能按到达时来源错投。跨进程并发隔离不在本次实现范围。 |
| API | `api_service.read_script_group_walking` / `save_script_group_walking` 与 `GET/POST /bettergi/script-group/walking`；保存请求带 `revision` 与绑定 `owner`。返回 `source/owner/editable/revision/autoFightEnabled/capabilities/values/invalidFields`，读取不落盘。组级 AutoFight API 同样返回并校验 `owner`。 |
| 运行时总开关 | `materialize_group_team` 不再在物化阶段把 raw `enabled=false` 改回 true；队伍/高级策略写入或运行时覆盖不再唤醒休眠组。通过选队/旧 AutoFight API 显式启用时，在保存阶段持久化 `enabled=true`。 |
| 合成与解析 | `_make_pathing_group` 的新单路径行默认 `enabled=false`，对齐原生独立运行；已有 owner 副本及 JS/KeyMouse 存量模板行为不变。行走只读视图复用 `resolve_custom_group_with_source(... persist=False)`：owner → KeyMouse → JS → Pathing → 原生组，与执行侧一致且读取无写入。 |
| 前端 | [GroupWalkingSettings.vue](../frontend/src/features/user/GroupWalkingSettings.vue) 接入项目编辑的“地图追踪行走”页签（位于“战斗策略高级”之后）：来源、能力范围、失效字段/休眠提示、分组表单、总开关关闭时仍可预配置、角色条件显示但保留隐藏值、自动保存/切回重读/保存期间的新编辑保留。三个字段分组各自为独立 `<details>` 折叠面板，默认折叠。队伍字段从 AutoFight 页迁移到共享的 [GroupTeamField.vue](../frontend/src/features/user/GroupTeamField.vue)。字段表在 [walkingSchema.ts](../frontend/src/shared/walkingSchema.ts)。 |
| 前端产物/词条 | 六语种同步补齐 70 个行走词条，重建 `src/bettergi_adapter/ui` 的 user/script 产物。新增样式并入全局面板样式，不增加 scoped id 映射数量。 |

相对建议稿的细化：

- 第 4.1 表的 21 个原生键再加队伍区域的 `isVisitStatueBeforeSwitchParty`，共 22 个原生持久字段；`teamMode/teamName` 只映射到现有 `partyName` 与 `masTeamSelection`。
- 选队三态（fixed/inherit/keep）现在会在保存时写 `enabled=true`；若同一请求显式带 `enabled=false`，保留队伍元数据但保持休眠。旧数据里只有 `masTeamSelection`、原生 `enabled=false` 的组也按休眠处理，用户重新启用后恢复选队；这是从“运行时强制唤醒”改为“保存时显式启用”的有意行为变化。
- `apply_advanced_strategy_to_group` 对显式 `enabled=false` 的组直接返回原对象，不再在运行时补写 `autoFightEnabled` 或策略字段。原生规则的 AutoFight 页开启联动仍保留。
- 前端自动保存在切页/离开时冲刷；服务端以修订号防止静默覆盖。若其他编辑器已更新，旧草稿会被拒绝并报告，不会自动覆盖新值。
- 自定义组草稿统一走 `useAutosaveDraft` + `draftGuards` 注册表：切页签、切行、切来源、离页都先等待在途请求并冲刷期间新增编辑；来源切换失败不写入 `info.mode`，成功后才按来源重建编辑器并重读。明确放弃时同步 `discard` 自管草稿，卸载不再补交。

### 8.2 验证结果

- Python：`ruff check src tests` 通过；完整 `pytest` **237 passed**（含 `test_group_walking.py` 的 34 项：默认/合成只读、真实形状、枚举迁移、全字段回填、原子拒绝、关系联动、实例/owner 隔离、路径别名、同名 JS 与原生组优先级、休眠/唤醒、执行层与原生物化、API 包装、owner 绑定与修订冲突）。
- 前端：`vue-tsc --noEmit` 通过；`test:walking` 覆盖 22 键白名单、角色联动可见性和六语种词条引用；`test:autosave` 覆盖切页防抖竞态、在途新增编辑、owner 绑定防错投、放弃草稿、守卫注册表与组件接线；完整 `npm test` 通过（含产物一致性）。
- 对真实安装做只读核验：能读取本机所有非切号的 13 个原生配置组，`invalidFields` 均为空，启用/关闭状态及 JS 能力识别正确；没有对真实原生配置执行写入。切号组由适配层临时管理，按设计排除。
- **未执行**真实游戏内手工验收（启动 BetterGI 行走路线观察距离/赶路等行为、核对日志和清理临时组）；因此本文不把“字段到达原生载体、测试通过”夸大为已证明每种角色/动作的实机效果。

### 8.3 审查修复记录

1. **来源切换错投**：新增页面级 `draftGuards`。`UserPanel` 的配置来源切换、切行、离页统一冲刷自管草稿；ProjectEditor 的 key 加入 `config.info.mode`，切换后重建并按新来源重读。行走与组级 AutoFight 请求都携带读取时的 `owner`，后端校验当前 owner，相同内容/修订号也不能跨来源写入。
2. **同名组项目被替换**：`group_walking` 不再自行“先原生”。执行与只读编辑共用 `resolve_custom_group_with_source` 的同一优先级（owner → KeyMouse → JS → Pathing → 原生组）；只读调用 `persist=False`，不因看图生成副本。回归用例覆盖同名 JS 目录 + 原生组：保存 distance 前后实际执行项目仍是 JS 行的那一条。
3. **AutoFight 切回丢草稿**：`GroupAutoFightAdvanced` 与 `GroupWalkingSettings` 共用 `useAutosaveDraft`。重读前先等待并完成在途保存以及保存期间的新编辑；离开页签立即冲刷而非等待 500ms 防抖。失败的草稿保留，不被旧快照覆盖；自动保存、切页、来源守卫共用同一串行队列。

## 9. 一页摘要

- **只有 `ScriptGroup` 有组级 `pathingConfig`；地图追踪执行器并不只服务配置组。** 原生单路线独立运行走全局条件回退，内置任务用自己的构造，只有自定义组及其 JS/Pathing 项目能消费组级配置。
- **行走页编辑原生字段，不造新执行层。** 首版 22 个行走相关原生持久键，战斗仍归现有 AutoFight 页，调度类字段保留不暴露。
- **`enabled=false` 是整份回退，不是停走。** 选队覆盖也不能在运行时偷偷把它改回 true。
- **owner 副本唯一写目标、保存严格且原子、未知字段保留。** 读不落盘，不触碰原生、全局和内置任务。
- **`enabled` 多写者、运行时强制启用、来源错投与同名解析漂移已收口**：写入按读取时 owner 绑定，草稿可冲刷/可放弃，编辑与执行共用同一解析优先级。
