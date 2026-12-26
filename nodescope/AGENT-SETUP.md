# 用 Agent 安装和排查 NodeScope 2.0.0-beta.4

NodeScope 是配合 v2rayN 使用的桌面预检工具。它可以检查当前代理访问 Gemini、ChatGPT、GitHub 的匿名响应，也能逐个检查候选节点，显示 HTTP、延迟、地区线索和失败原因。无需登录网站。结果不能证明账号能登录、有可用额度或能对话。程序没有公开 HTTP 控制接口，也不需要配置 MCP。

**复制给本机 Agent**

> 请按 [NodeScope 访客指南](https://github.com/reliable-ly0411/hub/blob/nodescope-v2.0.0-beta.4/nodescope/AGENT-SETUP.md) 识别我的系统和架构，下载并校验 beta.4，保留旧版和数据，装到当前用户的独立目录并创建可识别的入口。先做离线启动检查。要操作桌面、联网检测或改已有入口时先告诉我并等我同意。只做已授权的检查，不切节点、不启动联动、不改代理或 TUN。遇到错误按表排查并复测，最后告诉我安装路径、启动方法、验证结果和回退办法。不要上传配置或输出隐私信息。

维护源码的 Agent 请读[开发接续指南](https://github.com/reliable-ly0411/hub/blob/nodescope-v2.0.0-beta.4/nodescope/AGENTS.md)。只想安装可以直接从下面开始。

## 1. 选包并校验

从 [beta.4 预发布页](https://github.com/reliable-ly0411/hub/releases/tag/nodescope-v2.0.0-beta.4) 下载一个运行包和同页的 [SHA256SUMS.txt](https://github.com/reliable-ly0411/hub/releases/download/nodescope-v2.0.0-beta.4/SHA256SUMS.txt)。公开下载无需登录。保留原文件名，忽略 GitHub 自动生成的 Source code。旧源码目录内同名清单只适用于 beta.1。

| 本机系统 | 附件名，省略共同前缀 `NodeScope-2.0.0-beta.4-` | 启动方式 |
| --- | --- | --- |
| Windows x64，便携使用 | `Windows-x64-Portable.exe` | 放进单独的可写文件夹，直接双击 |
| Windows x64，目录版 | `Windows-x64.zip` | 完整解压，保留 `native`，双击 `NodeScope.exe` |
| Linux x86_64 | `Linux-x64.tar.gz` | 自带 Python 和 Tk，在桌面会话运行 `sh NodeScope.command` |
| Linux aarch64/arm64 | `Linux-arm64.tar.gz` | 准备下述 Python 环境后运行 `sh NodeScope.command` |
| macOS Apple Silicon / Intel | `macOS-arm64.tar.gz` / `macOS-x64.tar.gz` | 打开 `NodeScope.app` 或运行 `sh NodeScope.command` |

Windows 在「设置 → 系统 → 系统信息」核对处理器架构。本版仅提供 Windows x64 包。Linux/macOS 可用 `uname -m`，Mac 在转译环境下以「关于本机」显示的芯片为准。下列示例在下载目录执行。**只有文件名唯一匹配且摘要一致才继续**。不一致时重新从同一发布页下载，仍不一致就停止并报告。

```powershell
# 把文件名换成实际附件全名，例如目录版用 NodeScope-2.0.0-beta.4-Windows-x64.zip
$file = 'NodeScope-2.0.0-beta.4-Windows-x64-Portable.exe'
$hash = (Get-FileHash -LiteralPath $file -Algorithm SHA256 -ErrorAction Stop).Hash
$lines = @(Get-Content -LiteralPath .\SHA256SUMS.txt | Where-Object { $_ -like "*  $file" })
if ($lines.Count -ne 1 -or $lines[0] -ne "$hash  $file") { throw '校验失败，停止安装' }
"SHA-256 OK  $file"
```

```sh
# 换成表中对应的完整文件名，例如 Mac M 系列用 NodeScope-2.0.0-beta.4-macOS-arm64.tar.gz
file=NodeScope-2.0.0-beta.4-Linux-x64.tar.gz
expected=$(awk -v f="$file" '$2 == f {print $1}' SHA256SUMS.txt)
if [ "$(uname -s)" = Darwin ]; then
    actual=$(shasum -a 256 "$file" | awk '{print $1}')
else
    actual=$(sha256sum "$file" | awk '{print $1}')
fi
if [ -n "$actual" ] && [ "$actual" = "$expected" ]; then
    echo "SHA-256 OK  $file"
else
    echo "校验失败，停止安装" >&2
    false
fi
```

## 2. 安装和离线检查

- 使用用户可写的新目录，保留旧安装。Windows 两种包都包含运行环境。目录版可创建指向新 EXE 的快捷方式。单文件版首次主动联动时需要额外约 190 MiB。Windows 未作发行签名，macOS 未公证，遵从系统安全策略。
- Linux/macOS 可用 `tar -xzf "$file" -C "$dest"`，其中 `dest` 是已创建的空目录，例如 `dest="$HOME/Applications/NodeScope-test"`。进入解出的 `NodeScope-2.0.0-beta.4`。macOS 和 Linux ARM64 需标准 CPython 3.11+、Tk 8.6+、SSL、SQLite。可用 `python3 -EsB -c 'import sys, tkinter, ssl, sqlite3; print(sys.version, tkinter.TkVersion)'` 检查。包内已带匹配架构的 psutil。
- Linux 在最终位置运行 `python3 install-desktop.py`，x64 也可用 `./runtime/bin/python3 install-desktop.py`。先备份同名旧入口。脚本输出用户级 `NodeScope.desktop` 的位置。移动安装目录后需重新生成。macOS 可将完整应用包放到用户的 `~/Applications`，保留外层命令入口时请一起移动其所在目录。
- **启动检查**需要图形会话。没有桌面操作许可时，Linux 可在隔离显示下运行 `xvfb-run -a sh NodeScope.command --startup-check`。其他情况等授权后再验证。Windows 在 PowerShell 中运行 `(Start-Process -FilePath .\NodeScope.exe -ArgumentList '--startup-check' -Wait -PassThru).ExitCode`，单文件版将路径换成实际 EXE。Linux/macOS 使用 `sh NodeScope.command --startup-check`。
- 退出码 `0` 表示界面和本机 TLS 初始化通过，`1` 表示失败，`3` 表示检查通过但无法写报告。核对刚生成的报告时间、`stage` 和错误码。Windows 在 `%LOCALAPPDATA%\NodeScope\startup.json`，Linux/macOS 在 `~/.local/state/nodescope/startup.json`。启动器被拦截或缺少运行库时可能没有新报告。此检查不读取代理配置，也不访问网络。

## 3. 首次使用

1. 确认已配置的原版 v2rayN 运行中，主核心为 Xray。配套联动版本固定为 7.25.6。缺少原版时先报告，不自动安装或升级它。仅做检测时让原版继续运行。
2. 打开 NodeScope，确认窗口版本和目录。小屏点击「设置 · 3 站」展开选项。点行选择，双击看详情，按住滑动滚动列表，Shift＋滚轮横移。拖列表头右边缘调宽，双击边缘复位。
3. 用户同意联网后，点「检测当前网络」检查当前回环代理。它不切节点，也不写入候选节点的成绩。需要逐节点验证时，另行确认范围，勾选少量节点再检测选中项。先看分项证据，区分地区提示、超时、限流和验证页。
4. 激活、策略组、联动和撤销会影响正在使用的连接，须单独获得许可。详见[使用说明](使用说明.md)。默认不提权、不修改订阅、系统代理、防火墙、路由、DNS 或 TUN，不强行退出其他程序。

## 按症状排障

| 现象 | 如何定位和恢复 | 怎样确认 |
| --- | --- | --- |
| Linux 菜单或固定栏还是 v2rayN 图标，或打开了旧版 | 检查用户应用目录（通常是 `~/.local/share/applications`）中的 `NodeScope.desktop` 和旧 `nodescope-local.desktop`。核对 `Exec`、`Icon` 和 `StartupWMClass=Nodescope`。确认旧文件确实属于旧 NodeScope 后，经同意备份并移出应用目录，在新包重建入口。保留 v2rayN 自己的启动器 | 若桌面仍缓存旧固定项，取消固定旧项，从应用菜单重新打开并固定新项。核对窗口版本、图标和实际程序路径 |
| 暗色切换后重开变亮 | 从同一个入口打开，勾选「暗色」后立即检查 `data/ui.json` 的 `dark` 是否为 `true`。Windows 和 Linux 的 `data` 在程序旁，macOS 应用包使用 `~/Library/Application Support/NodeScope/data`。检查写入提示、目录权限和空间。若装在只读位置，将完整安装移到用户可写目录并更新入口 | 正常关闭后用同一入口再开，核对勾选与界面。文件已写对而界面仍亮时记录两个进程各自路径，不清空 `data` |
| Windows 双击无窗口 | 先记时间、弹窗、文件摘要。策略允许时在解压的目录版运行 `.\Inspect-NodeScope.ps1 -File .\NodeScope.exe`，也可指定单文件 EXE 的完整路径。检查签名、事件编号和新的启动报告。目录包缺件时重新完整解压 | 按[启动诊断](https://github.com/reliable-ly0411/hub/blob/nodescope-v2.0.0-beta.4/nodescope/BUILD.md#启动问题与签名)分开记录 Authenticode、SmartScreen 和 TLS。遇到系统拦截立即停止，不改防护或执行策略 |
| Linux/macOS 缺 Tk、psutil 或启动失败 | 从解压目录在终端执行启动检查，记录首条错误。核对架构、完整解压、显示会话和上述 Python 检查。缺依赖时，经同意使用系统包管理器或可信的 CPython 安装包补齐 | 再跑启动检查并核对新报告。在 macOS 安全策略拦截时不要移除隔离标记 |
| 列表为空或找不到原版 | 点「目录」选择包含 `guiConfigs`、`bin`、`binConfigs` 的原版数据目录。程序与数据分开时可仅对本次启动指定路径，例如 `V2RAYN_HOME="/path/to/data" V2RAYN_BIN="/path/to/app" sh NodeScope.command`，把示例换成真实目录，Mac 的后者也可指向 `v2rayN.app` | 核对分组和节点数量，版本不匹配时不启动联动。不要把数据库上传给 Agent 服务 |
| 别名提前省略、多个节点只显示相同前缀 | 核对窗口版本，拖宽「别名」列或双击行查看完整编号。Linux 字体无法正常绘制 🚀 时显示 `[火箭]`，其他异常符号显示 Unicode 编码 | 用原名中的编号搜索。搜索和 CSV 保留原名，排障不需要分享节点列表 |
| Linux 开着虚拟机时提示 TUN | beta.4 可识别已接入 Linux 网桥的以太网 TAP。可只读核对接口的 `type`、`tun_flags` 和 `master/bridge`，仅凭接口名无法判断 | 确认打开了新版。仍有提示时遵循下一行，不改虚拟机、路由或网卡 |
| 提示关闭 TUN、端口无法核实 | 停止逐节点检测，保留「关闭 TUN 后再试」提示。由用户决定是否调整环境。当前网络检查也必须能确认现有回环代理 | 只有原检查实际重新通过才能报告成功。不要绕过隔离检查或回退直连 |
| 网站证书异常、超时、限流 | 记录站点、失败阶段、HTTP 和 `verify_code`，核对系统时间及证书链。由可信渠道修复系统根证书或由服务端补齐证书链。限流时暂停请求 | 仅在许可范围内复测同一站点。保留证书校验，勿把网络 TLS 错误归为 EXE 签名问题 |

## 回退和反馈

先退出 NodeScope，恢复之前备份的入口并启动原安装。若用过联动版，先正常退出联动版再打开原版 v2rayN。保留各版 `data`，不自动覆盖或合并。向用户报告版本、系统与架构、校验结果、安装与回退路径、复现步骤、修复和未验证项。对外反馈仅附脱敏错误码和必要截图，不附订阅、节点、IP、令牌、浏览器资料、配对文件或完整数据目录。
