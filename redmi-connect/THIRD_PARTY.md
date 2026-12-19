# 上游来源与许可

Redmi Connect 是独立的 Ubuntu 启动工具，版本按本项目单独编号。本次只改动 scrcpy 客户端的输入处理和版本说明。改动集中在 [desktop-ime.patch](ime/desktop-ime.patch)，可用 [构建脚本](build-ime.sh) 复现。

| 组件 | 用途 | 来源与随附文本 |
| --- | --- | --- |
| scrcpy 5.1 | 中文客户端基于该版本的 SDK 键盘路径，其他模式使用官方程序 | [上游源码](https://github.com/Genymobile/scrcpy/tree/3d624f8bab1295f3e8afc104296024128f62189a) · [Apache License 2.0](ime/LICENSE.scrcpy) |
| SDL 3.4.22 | 中文客户端静态链接的窗口和输入事件库，使用原始 SDL 源码 | [上游源码](https://github.com/libsdl-org/SDL/tree/4efb4a0d95e8187a77f2574d197e6843e483c5bf) · [SDL 许可](ime/LICENSE.SDL) |
| scrcpy Linux x86_64 官方工具包 | 安装时从官方获取 ADB、原版客户端、服务端、图标和随包说明 | [v5.1 官方发布](https://github.com/Genymobile/scrcpy/releases/tag/v5.1) · [下载地址和摘要](source-manifest.json) |
| FFmpeg、libusb、GTK、IBus 等 | 通过系统库或桌面服务提供 | 由 Ubuntu 发行包提供，许可文本可在对应系统包的 /usr/share/doc 目录中查阅 |

独立源码 ZIP 内的 vendor 目录保留 scrcpy 和 SDL 未修改的原始源码档案。运行包只附构建好的本地客户端和相应维护文件，上游 Android 工具包单独下载。上述许可文本对应各自组件。本项目未另外指定原创启动与安装脚本的开源许可证。
