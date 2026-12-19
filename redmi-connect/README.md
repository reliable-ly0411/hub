# Redmi Connect 0.1.0-beta.1 预发布

[下载 Ubuntu x64 运行包](https://github.com/reliable-ly0411/hub/releases/download/redmi-connect-v0.1.0-beta.1/RedmiConnect-0.1.0-beta.1-Ubuntu-24.04-x64.tar.gz) · [校验清单](https://github.com/reliable-ly0411/hub/releases/download/redmi-connect-v0.1.0-beta.1/SHA256SUMS.txt) · [源码包](https://github.com/reliable-ly0411/hub/releases/download/redmi-connect-v0.1.0-beta.1/RedmiConnect-0.1.0-beta.1-source.zip) · [预发布页](https://github.com/reliable-ly0411/hub/releases/tag/redmi-connect-v0.1.0-beta.1)

Redmi K40S 触摸屏失灵时，把手机用 USB 数据线接到电脑，就能在投屏窗口里点击、滑动，还能用电脑的智能拼音选字。日常使用只需双击桌面的 **连接手机**。

**适用环境**　Ubuntu 24.04 x86_64、GNOME X11、IBus 智能拼音。启动器按 USB 产品名识别 Redmi K40S。投屏需要手机开启 USB 调试并授权这台电脑。手机仍能显示画面时，可以尝试仅用键鼠完成授权。

## 按任务找说明

| 你要做什么 | 从这里开始 |
| --- | --- |
| 第一次安装，或交给本机 Agent 安装 | [下载、校验、安装和首次连接](AGENT-SETUP.md) |
| 用鼠标操作手机，在电脑上选中文 | [日常使用与快捷键](使用说明.md) |
| 双击没反应、连不上或中文输不进去 | [按症状排错](TROUBLESHOOTING.md) |
| 让开发 Agent 接手 | [开发接续指南](AGENTS.md) |
| 复现客户端、检查改动或打包 | [构建与测试](BUILD.md) · [验证范围](VALIDATION.md) · [上游与许可](THIRD_PARTY.md) |

## 快速开始

从上方下载运行包与校验清单。按[首次安装指南](AGENT-SETUP.md)核对摘要、安装系统依赖，再将运行包解压到最终位置。在解压出的目录中执行以下命令。

```bash
./install-desktop.py
./install-desktop.py --check
./connect-phone.py
```

首次安装会下载并核对 scrcpy 官方工具包。没有网络时，可提前下载 [scrcpy 5.1 Linux x86_64](https://github.com/Genymobile/scrcpy/releases/download/v5.1/scrcpy-linux-x86_64-v5.1.tar.gz)，把第一行改为 `./install-desktop.py --archive /路径/scrcpy-linux-x86_64-v5.1.tar.gz`。重复安装会校验已准备好的文件，并保留不同内容的同名桌面入口。

## 三种连接方式

| 入口 | 适用情况 | 在哪里选字 |
| --- | --- | --- |
| `./connect-phone.py` | 日常投屏，鼠标左键点击或拖动 | 电脑候选框 |
| `./connect-phone.py --hid` | 有画面但模拟触摸受限，尝试模拟实体键鼠 | 手机输入法 |
| `./connect-phone.py --otg` | 尚未授权调试，直接看手机屏幕操作，无投屏 | 手机输入法 |

普通模式下，中文和全角标点会覆盖**手机剪贴板**，不改动电脑剪贴板。输入敏感内容时建议用手机软键盘。默认关闭音频转发和剪贴板自动同步。切换模式前先关闭原窗口。

## 版本和交付范围

首次公开预发布，标签为 `redmi-connect-v0.1.0-beta.1`。本机开发版上已验证 USB 投屏和电脑拼音选字。独立安装包和备用模式的实测范围见[验证记录](VALIDATION.md)。其他手机、Wayland、Windows 和 macOS 未验收。

仓库保留启动器、安装器、[客户端补丁](ime/desktop-ime.patch)、测试与文档。运行包带编译好的中文客户端，独立源码 ZIP 另带两个原始上游源码压缩包。GitHub 自动生成的 Source code 包是整个仓库的快照。
