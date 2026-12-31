<!-- auto-mas:i18n
{"display_name_i18n":{"de_DE":"BetterGI-Adapter","sv_SE":"BetterGI-adapter","zh_TW":"BetterGI 專項","zh_CN":"BetterGI 专项","en":"BetterGI adapter","ja":"BetterGI アダプター"},"description_i18n":{"de_DE":"BetterGI-Aufgaben ausführen und Genshin-Impact-Konten und Konfigurationssicherungen verwalten.","sv_SE":"Kör BetterGI-uppgifter och hantera Genshin Impact-konton och säkerhetskopior av inställningarna.","zh_TW":"使用 BetterGI 執行原神一條龍，管理帳號配置和備份。","zh_CN":"使用 BetterGI 运行原神一条龙，管理账号配置和备份。","en":"Run BetterGI tasks and manage Genshin Impact accounts and configuration backups.","ja":"BetterGI で原神のタスクを実行し、アカウント設定とバックアップを管理します。"},"tags_i18n":{"de_DE":["Genshin Impact", "Skriptadapter"],"sv_SE":["Genshin Impact", "Skriptadapter"],"zh_TW":["原神","腳本轉接"],"zh_CN":["原神","脚本适配"],"en":["Genshin Impact","Script adapter"],"ja":["原神","スクリプト"]}}
-->

<h1 align="center">AUTO-MAS · BetterGI 专项</h1>

<p align="center">在 AUTO-MAS 中为《原神》账号安排 BetterGI 一条龙任务。</p>

<p align="center">
  <a href="https://github.com/AUTO-MAS-Project/auto-mas-plugin-script-bettergi/stargazers"><img alt="Stars" src="https://img.shields.io/github/stars/AUTO-MAS-Project/auto-mas-plugin-script-bettergi?style=flat-square"></a>
  <a href="https://github.com/AUTO-MAS-Project/auto-mas-plugin-script-bettergi/forks"><img alt="Forks" src="https://img.shields.io/github/forks/AUTO-MAS-Project/auto-mas-plugin-script-bettergi?style=flat-square"></a>
  <a href="https://github.com/AUTO-MAS-Project/auto-mas-plugin-script-bettergi/commits/main"><img alt="最近提交" src="https://img.shields.io/github/last-commit/AUTO-MAS-Project/auto-mas-plugin-script-bettergi?style=flat-square"></a>
  <a href="https://github.com/AUTO-MAS-Project/auto-mas-plugin-script-bettergi/graphs/contributors"><img alt="贡献人数" src="https://img.shields.io/github/contributors/AUTO-MAS-Project/auto-mas-plugin-script-bettergi?style=flat-square"></a>
  <a href="https://github.com/AUTO-MAS-Project/auto-mas-plugin-script-bettergi/actions/workflows/ci.yml"><img alt="CI" src="https://img.shields.io/github/actions/workflow/status/AUTO-MAS-Project/auto-mas-plugin-script-bettergi/ci.yml?style=flat-square"></a>
  <a href="https://pypi.org/project/auto-mas-bettergi-adapter/"><img alt="PyPI" src="https://img.shields.io/pypi/v/auto-mas-bettergi-adapter?style=flat-square"></a>
  <a href="https://github.com/AUTO-MAS-Project/auto-mas-plugin-script-bettergi/blob/main/LICENSE"><img alt="许可证" src="https://img.shields.io/github/license/AUTO-MAS-Project/auto-mas-plugin-script-bettergi?style=flat-square"></a>
</p>

<!-- maintainers:start -->
**主要负责人**　[@TCddddd](https://github.com/TCddddd)
<!-- maintainers:end -->

## 功能介绍

为各账号选择《原神》客户端和 BetterGI 一条龙配置，再由 AUTO-MAS 按队列安排运行。已有托管升级后沿用原账号、队列和配置目录，可继续管理配置备份。

## 首次使用

1. 在插件中心启用 BetterGI 专项，创建托管并选择 BetterGI 安装目录。
2. 打开账号页，选择《原神》客户端，配置一条龙任务。
3. 先手动运行并查看任务报告，再安排定时调度。

## 问题反馈

遇到问题或有功能建议，请前往 [AUTO-MAS 主仓 Issues](https://github.com/AUTO-MAS-Project/AUTO-MAS/issues) 反馈。

## 参与贡献

先阅读[插件开发与调试](https://doc.auto-mas.top/developer/plugins/fundamentals/develop.html)。插件源码位于 [src](https://github.com/AUTO-MAS-Project/auto-mas-plugin-script-bettergi/tree/main/src)，SDK 和第三方依赖见 [pyproject.toml](https://github.com/AUTO-MAS-Project/auto-mas-plugin-script-bettergi/blob/main/pyproject.toml)。历次更新见[更新日志](https://github.com/AUTO-MAS-Project/auto-mas-plugin-script-bettergi/blob/main/CHANGELOG.md)。

<details>
<summary>开发、测试与发布说明</summary>

桌面分身写回剩余天数和同步节点报告模式需要包含[主仓 #2630](https://github.com/AUTO-MAS-Project/AUTO-MAS/pull/2630) 的宿主。

### 发布验收

CI、演练和发布按插件声明的 `auto-mas-core` 依赖匹配主仓 SDK 标签。手动运行 `publish.yml` 可在 Windows 和 Linux 上严格验收，不会上传 PyPI。

</details>

## 关于

### 特别鸣谢

- 感谢 BetterGI 开发者维护《原神》一条龙和原生配置工具。

### 贡献者

感谢以下贡献者对本项目做出的贡献

<a href="https://github.com/AUTO-MAS-Project/auto-mas-plugin-script-bettergi/graphs/contributors">

  <img src="https://contrib.rocks/image?repo=AUTO-MAS-Project/auto-mas-plugin-script-bettergi" />

</a>

### Star History

[![仓库 Star 趋势](https://api.star-history.com/chart?repos=AUTO-MAS-Project/auto-mas-plugin-script-bettergi&type=date)](https://www.star-history.com/?repos=AUTO-MAS-Project/auto-mas-plugin-script-bettergi&type=date)

### 官方社区

欢迎加入 AUTO-MAS 项目组官方社群！

- QQ 交流群：[957750551](https://qm.qq.com/q/bd9fISNoME)
- QQ 开发者交流群：[1094208135](https://qm.qq.com/q/MJYbfjwScM)
- Telegram：[@AUTO_MAS_top](https://t.me/AUTO_MAS_top)

## 更新日志维护

日常改动按 [碎片规则](changelog.d/README.md) 提交，不直接改根日志。发版 PR 由维护者加 `release` 标签，提升版本后运行 `python scripts/changelog.py collect`，把新版本段和已收录碎片的删除一起提交。标签不会触发发布，现有发版方式不变。
