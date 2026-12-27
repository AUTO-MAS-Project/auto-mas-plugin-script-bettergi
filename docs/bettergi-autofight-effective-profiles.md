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
    "settings": { "general": { "lockLostWaitTime": 0.2 } }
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

### 旧档迁移

缺 `schema=2` 的存档不直接落盘。打开高级策略编辑页时，后端读取原生值并返回迁移
草稿；用户保存后才写入新格式。运行时也会在内存中采用相同迁移结果。

迁移保护旧自定义策略：旧模型里自定义项不继承默认策略自己的修改。新格式里它们
会继承，因此在自定义增量中显式写回原先继承到的值以抵消差异；这是迁移唯一会
补很多键的地方。之后清除这些显式值即可开始跟随默认策略。旧默认策略的任务专用
字段、自定义项自己的任务/拾取字段保持不变。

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
- 前端 `normalizeAdvancedStrategies`：保留 `schema`、`leylineBase` 与地脉花私有项。
- `tests/test_fight_profiles.py`、`tests/test_v2_auto_proxy.py` 与
  `frontend/scripts/test-advanced-strategies.mjs`。
