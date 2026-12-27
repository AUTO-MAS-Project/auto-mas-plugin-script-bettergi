# BetterGI 高级战斗策略：完整默认基线与自定义增量

关联：AUTO-MAS #2839、适配层三流程 v2 日常容器。

## 问题

旧版 `AdvancedStrategies` 的每一项都只保存显式覆盖。运行时把所有实例显式要求的
AutoFight 叶子合并进进程级 `config.json`。这会把“没有填写、应当继承”的实例漏出
冲突检测之外：A 只覆盖一个字段，B 没写，最后 A 的覆盖也会作用于 B；A、B 各覆盖
不同字段时，并集同样会串用。地脉花还曾把公共 `autoFightConfig` 当镜像载体，与
只读公共配置的秘境、首领等制造假冲突。

## 当前实现

运行时求值位于 `tools/fight_profiles.py`，仅三流程 v2 独立配置启用；旧执行层保留
原有行为，避免一次升级同时改变两套调度。

### schema=2

```json
[
  {
    "name": "默认高级策略",
    "schema": 2,
    "settings": { "general": { "...": "适配层管理的完整原生快照" } },
    "leylineBase": { "...": "地脉花自己 fightConfig 的原生值" }
  },
  {
    "name": "省资源队",
    "schema": 2,
    "settings": { "general": { "lockLostWaitTime": 0.2 } },
    "authored": { "general": { "lockLostWaitTime": 0.2 } }
  }
]
```

- 默认项是创建/首次编辑时读取的原生快照。`general` 包含所有通用高级字段；
  原生缺失字段使用 BetterGI 0.68.0 默认值；显式 `false`、`0`、空字符串均保留。
- 地脉花使用独立 `leylineBase`，不会因为全局 `autoFightConfig` 的值不同而被覆盖。
- 自定义项仍只保存自身显式增量。运行时先继承**完整**默认值，再叠加增量；
  默认值为 `false` 时，自定义写 `true` 是正常的差异覆盖。
- 共享 AutoFight 默认值在播种/首次迁移时折入默认基线，运行时不再作为第二层
  全局写入。之后修改共享默认值时，只同步仍等于旧共享基线的默认字段，
  默认策略里用户手工改过的值保持不动。
- 默认快照固定后，之后原生界面再改同一字段不会自动进入已有 MAS 配置。
  重新创建配置或重新读取原生值才能刷新；这是确定的快照语义，不在运行时混读。

### settings 与 authored 的来源边界

schema=2 的 `settings` 是运行时有效配置的输入：默认项里是完整快照/用户修改，
自定义项里是增量，迁移还可能在其中写入抵消默认策略差异的值。这些值不能用来
推断“用户显式要求覆盖自定义组”。

`authored` 单独保存用户真正填写过的字段：默认/自定义项的字段被编辑时记录，
清除时移除。即使填写值恰好等于原生默认值（例如原生已为 `false`、用户仍明确
选择 `false`），也凭填写动作保留归因；播种、复制补齐、共享默认值同步和迁移
抵消项绝不写入 `authored`。

- 内置战斗比较继续使用解析后的完整 `settings`（含继承与迁移抵消）。
- 自由流程的自定义配置组只消费 `authored`（`parse_explicit_strategies`）；没有
  作者增量时原组 `pathingConfig.autoFightConfig` 和两个启用开关完全不变，
  有真实增量时仍按原有组级规则生效。
- 无 `authored` 的 schema=2 数据按“没有可证实的显式覆盖”处理；schema=1 旧档
  仍由旧解析器解释其显式 settings。这样不会把完整基线误当作者覆盖。

### 旧档迁移

缺 `schema=2` 的存档不直接落盘。打开高级策略编辑页时，后端读取原生值并返回迁移
草稿；用户保存后才写入新格式。运行时也会在内存中采用相同迁移结果。

迁移保护旧自定义策略：旧模型里自定义项不继承默认策略自己的修改。新格式里它们
会继承，因此按真实作用域逐项比较旧有效值与继承后的值，只有确实不同才写显式增量：

- 公共作用域（秘境/首领/危境/自动战斗）使用旧共享基线与自定义自己的覆盖；
- 地脉花单独比较自己的原生 `fightConfig` 有效值，不用公共 `general` 抵消值
  去覆盖原有地脉花值；必要时生成 `leyline` 私有增量；
- 首领/地脉花任务级字段若被旧默认策略设置、旧自定义没有写，则显式补回从原生
  任务配置读取的实际值（例如原生首领复活重试数），不会把缺省当成 `0`。

迁移补写的值是显式增量；之后由用户按需清除，才开始跟随默认策略。旧自定义
自己写过的任务/拾取字段保持不变。

复制默认高级策略时，schema=2 副本保留完整通用快照以维持自定义组/任务级等价，
同时把默认项已生效的地脉花值（`leylineBase` 叠加显式 `leyline`）写入副本的
私有增量，避免通用快照把地脉花原本不同的原生值压成公共值。

### 全局交付边界

完整有效值用于**比较**，不是把完整默认值都写进全局。`_v2_advanced_global_plan`
仍比较每个启用的日常体力实例的实际要求：

- 任何公共叶子的有效值不同（包括“A 覆盖、B 继承”）都会在启动前报
  `advanced_strategy_global_conflict`，不再静默合并；
- 有效值相同则交给原有写入逻辑，值已等于原生值的叶子不会登记/改写/恢复；
- 地脉花使用自有的 `autoLeyLineOutcropConfig.fightConfig.*` 载体，不再写公共
  `autoFightConfig.*`，与其他任务不同值不构成假冲突；
- 自定义配置组的组级 `pathingConfig.autoFightConfig` 继续使用其原生作用域配置，
  不套用内置战斗的默认快照。

`_shared_autofight_settings_enabled()` 在 v2 返回 false，因为共享值已经是默认策略
快照的一部分；避免共享全局层再次覆盖实例显式增量。

## 尚未消除的限制

当前上游 BetterGI 0.68 的内置秘境/首领/幽境任务没有完整的逐调用高级战斗参数。
因此 schema=2 能保证不再静默串用、能消除地脉花假冲突，但**两个实例真正要求不同
的全局值且都只能写公共 `autoFightConfig` 时，仍按安全策略拒绝整轮日常**。这需要
上游提供调用作用域的 AutoFight 覆盖对象，或产品启用显式多进程兼容模式；本次没有
让适配层偷偷重写已在内存中加载的 BGI 全局配置。

## 涉及入口与测试

- `tools/fight_profiles.py`：原生快照、schema=2 继承求值、旧档迁移、共享值同步。
- `AutoProxy`：v2 初始化解析有效策略；规划与物化使用有效值；地脉花私有载体。
- `GET /bettergi/advanced-strategies/prepared`：编辑页打开时读取原生快照/迁移草稿。
- 前端 `normalizeAdvancedStrategies`：保留 `schema`、`authored`、`leylineBase` 与地脉花私有项；
  编辑弹窗用 `recordAuthoredOverride`/`clearAuthoredOverride` 维护真实填写归因。
- `tests/test_fight_profiles.py`、`tests/test_v2_auto_proxy.py` 与
  `frontend/scripts/test-advanced-strategies.mjs`。
