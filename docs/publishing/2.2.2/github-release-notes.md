# SimpleTranslate 2.2.2

## 修复

- **HUD 快捷键**　选择快捷键模式后，按 K 翻译当前画面。即使旧配置曾开启持续翻译，后续文字变化也不会自动发起新的整帧请求。操作栏等单独设置的功能仍使用各自的开关。
- **物品提示**　修复按 Shift 展开后漏译新增行的问题。改善动态数值、其他模组追加的文字和自定义绘制文字的识别，修复部分 NeoForge 版本缺少翻译等待提示的问题。
- **告示牌**　修复编辑内容、切换正反面或更改文字样式后可能沿用旧译文的问题。翻译失败后会短暂等待再重试。
- **Minecraft 1.12.2**　Fabric 将翻译请求移出绘制线程，减少卡顿。Forge 读取其他模组处理后的物品提示，显示告示牌译文时不再改写原文，并修复取消翻译后请求仍继续运行的问题。
- **安装兼容性**　修复 NeoForge 1.20.5 的构建问题。Forge 1.19.2、1.20.1 和 NeoForge 1.20.2、1.20.3、1.20.5 的标准安装包现在包含所需的 MixinExtras 依赖。

## Fixes

- **HUD shortcuts**　In shortcut mode, K translates the current frame. Later text changes no longer trigger new whole-frame requests, even with an older configuration. Separately configured features such as the actionbar keep their own settings.
- **Item tooltips**　Fixed missing lines when holding Shift. Improved support for changing numbers, text added by other mods and custom text rendering. Restored the pending indicator on affected NeoForge versions.
- **Signs**　Fixed stale translations after edits, side changes or formatting changes. Failed translations now wait briefly before retrying.
- **Minecraft 1.12.2**　Fabric moves translation requests off the render thread to reduce stalls. Forge reads tooltips after other mods have modified them, keeps the original sign text intact and stops in-flight requests when canceled.
- **Installation**　Fixed the NeoForge 1.20.5 build. Standard downloads for Forge 1.19.2 and 1.20.1 and NeoForge 1.20.2, 1.20.3 and 1.20.5 now include the required MixinExtras dependency.

## 验证范围 / Test coverage

56 个构建目标均已通过构建和安装包校验。客户端抽测覆盖 Fabric 26.1.2 的设置入口、Forge 1.12.2 的物品提示、NeoForge 1.20.5 的启动，以及 NeoForge 26.1.2 的 HUD 快捷键、物品提示和告示牌。翻译请求使用本地模拟响应，未逐一测试所有整合包。

All 56 targets passed build and package checks. Client checks covered the settings entry on Fabric 26.1.2, item tooltips on Forge 1.12.2, startup on NeoForge 1.20.5, and HUD shortcuts, tooltips and signs on NeoForge 26.1.2. Translation tests used local test doubles. Modpack coverage is limited.
