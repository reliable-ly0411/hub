# 自制小工具 · 下载中心

这里集中分发我自己开发、改造或移植的小工具。按项目找下载，不用在不同仓库间翻找。

| 类别 | 工具 | 用途 | 平台 | 下载与文档 |
| --- | --- | --- | --- | --- |
| 网络检测 | **[NodeScope](nodescope/)** | v2rayN 节点与当前网络连通性预检 | Windows、Linux、macOS | [beta.4 预发布](https://github.com/reliable-ly0411/hub/releases/tag/nodescope-v2.0.0-beta.4) · [beta.3](https://github.com/reliable-ly0411/hub/releases/tag/nodescope-v2.0.0-beta.3) · [beta.2](https://github.com/reliable-ly0411/hub/releases/tag/nodescope-v2.0.0-beta.2) · [beta.1](https://github.com/reliable-ly0411/hub/releases/tag/nodescope-v2.0.0-beta.1) · [访客 Agent 安装与排障](nodescope/AGENT-SETUP.md) · [开发 Agent 接续指南](nodescope/AGENTS.md) |
| 手机控制 | **[Redmi Connect](redmi-connect/)** | Redmi K40S 触屏失灵时，通过 USB 投屏、用电脑键鼠操作和输入中文 | Ubuntu 24.04 x64（X11） | [0.1.0-beta.1 预发布](https://github.com/reliable-ly0411/hub/releases/tag/redmi-connect-v0.1.0-beta.1) · [首次使用](redmi-connect/AGENT-SETUP.md) · [排错](redmi-connect/TROUBLESHOOTING.md) · [开发接续](redmi-connect/AGENTS.md) |
| 影音播放 | **Eleven**（CyanogenMod 独立移植版） | 本地音乐播放和音频频谱 | Android 9 / 11 模拟器已验证 | [推荐下载](Eleven-CM12.1-Standalone-Android9-11-tested.zip) · [安装与旧版](#eleven) |

## 下载与版本

- 新工具及更新统一放在 [Releases](https://github.com/reliable-ly0411/hub/releases)，已有直链不搬动。
- 每个工具单独编号、单独打标签（如 `工具名-v1.2.3`）。在发布页按系统和架构选包；预发布版用于试用，不代表所有平台均已验收。
- 发布说明列出改动、安装方法、已验证的平台和已知问题。下载后对照 `SHA256SUMS.txt` 校验；对应源码、许可证和上游归属随各项目发布。
- 遇到问题可在 [Issues](https://github.com/reliable-ly0411/hub/issues) 注明工具名、版本、系统和复现步骤。不要贴账号、令牌或私人配置。

<a id="eleven"></a>

## Eleven · CyanogenMod 独立移植版

### 推荐下载：CM12.1

**[下载 Eleven（Android 9 / 11 模拟器实测）](Eleven-CM12.1-Standalone-Android9-11-tested.zip)**

版本 `2.0-cm12.1-standalone.2`。解压后安装 `Eleven.apk`，允许读取本地音乐。要看频谱，在 Eleven 的 **设置 → Show music visualization** 打开开关，再允许系统的音频权限。普通播放不需要麦克风权限。

使用 [同期 CM12.1 Eleven 源码](https://github.com/CyanogenMod/android_packages_apps_Eleven/tree/9d2f80421cde3459362f94ea5de7a311081c5894)，不是从 XT910 的 RC5.6 ROM 提取的原 APK。原版界面、32 柱频谱绘制、动画与配色逻辑保留；青色来自原版封面或占位图配色，并非固定为青色。

同一签名包在 GPD 的 Android 9（API 28）和 Android 11（API 30）模拟器验证了本地播放和动态频谱。Android 9 还验证了首次权限拒绝/授权、曲库立即刷新及界面/媒体键暂停恢复。未做实体手机或扬声器试听。ZIP 内含源码补丁、构建说明、许可和校验值。

- APK SHA-256：`903f0fd6201b5d313b3a9413e886064ea26272a8f7fad09d463e4d710a8a5831`
- ZIP SHA-256：`a854c0a3d8220f6bdf76b4f2e6146ccfcb89aceb64fb61da2440a59f4b4dfd40`

### 历史包：CM12.0

[旧 v6 下载（仅 Android 11 模拟器验收）](Eleven-CM12-Standalone-v6-Android11-tested.zip)。v6 不是上面的 CM12.1 版本，不适合作为 Android 9 包。此前的 `UNTESTED.zip` 是 v6 验收前留档，两者的 APK 字节相同。
