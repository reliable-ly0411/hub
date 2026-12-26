# NodeScope 2.0.0-beta.4 预发布验证

2026-12-26 · Ubuntu x86_64 · 基线 `main@6b1d903` · 程序、构建脚本和版本 `b08b117` · [完整快照](https://github.com/reliable-ly0411/hub/tree/nodescope-v2.0.0-beta.4/nodescope)

本次包含两项兼容性修复，沿用 2.0.0 的联动协议、CLI、配置、结果缓存和 CSV 格式。beta.3 已发布，本轮递增先行编号至 beta.4。校验值见[本版附件清单](https://github.com/reliable-ly0411/hub/releases/download/nodescope-v2.0.0-beta.4/SHA256SUMS.txt)。

| 修复 | 原提交与合并提交 | 验证结果 |
| --- | --- | --- |
| Linux 网桥 TAP | `60da686` → `cbe18eb` | 在独立用户、挂载和网络命名空间测试 Linux x64 包。真实内核 TAP 未桥接时拒绝，接入网桥后允许。随后创建自定义名称的 TUN，运行中复查和新建检测均拒绝并提示关闭 TUN。使用模拟客户端及监听信息，无外部探测。 |
| 节点别名 | `225207d` → `92fe7a3` | Linux x64 包在 96、108、120、125、144、168、192 DPI 下用合成名称验证。相同前缀的不同编号均可区分，略长的名称可完整显示，超长名称仍可在详情中查看。用原符号和编号搜索通过。 |

## 本版测试范围

- Ubuntu 的 Tk 8.6.14 完整测试共 87 项，86 项通过，跳过 Windows 图标句柄测试。Linux x64 随包 Tk 9.0.5 的离线启动检查通过。随包环境无构建依赖 Pillow，额外跳过两个图标生成测试。
- Windows x64 CPython 3.12.16 在 Proton 11.0 的 Wine 和 Xvfb 中 87 项通过。目录版和中文路径下的单文件版均显示 beta.4 主窗口，正常退出并通过 `--startup-check`。复用 Wine 前缀追加采集图标时单文件窗口曾超时，在全新前缀复测通过。跨进程读取 WM_GETICON 为 0，同进程图标句柄测试通过。两个 EXE 均含 9 层 ICO，实际窗口的 16 和 32 像素图层分别有 256 和 1024 个像素与 ICO 一致。
- 两个 Windows EXE 的 PE 校验和与独立计算一致，`osslsigncode` 均报告 `No signature found`。未签名，仍可能触发 SmartScreen。TLS 初始化检查不包含对真实站点的证书握手。
- Linux ARM64 和 macOS 两个架构仅检查归档结构、入口、组件和图标。未在 Win11 故障机、Linux ARM64 或 macOS 实机启动，未验证物理触屏、真实任务栏、Finder 或 Dock。未调整用户代理、虚拟机或宿主 TUN，未执行真实联动、逐节点联网检测或新增 Actions。

下方保留 beta.3 的历史验证和本地修复记录，供排查历史问题时对照。

## 历史记录 · NodeScope 2.0.0-beta.3

2026-12-19 · GPD Ubuntu · 分支 `feature/nodescope-desktop-portable` · 基线 `85ec5fc` · 成品代码 `34b67cb5e3eab5035d92f514bd7953012ef8db52`

本次程序验证使用隔离显示环境，保留 beta.2 发布和旧 Windows 目录包形式。未使用 Actions。新增的离线诊断、界面偏好和分发形态沿用 2.0.0 的协议与数据边界，因此采用下一个先行编号 beta.3。

## Windows 双击无主窗口

已在 Wine 复现并解决一条启动失败路径。还没有故障 Win11 机器的错误记录，不能确认其根因。此前成功的 GPD Win11 只作历史对照。原始记录见 BASELINE.md，取证命令见 BUILD.md。

| 环境 | 原 beta.2 Windows x64 | 候选目录版及单文件版 |
| --- | --- | --- |
| Proton 10.0 的 Wine，隔离 Xvfb | 加载 probes.py 时出现 `ssl.SSLError: [SSL] unknown error (_ssl.c:3094)`，仅错误对话框，退出 1 | 两款均显示 Tk 主窗口，关闭退出 0。单文件离线诊断仍能识别本机 TLS 初始化失败，返回 1，报告 `SSLError`、`errno=524324`、`library=SSL` |
| Proton 11.0 的 Wine，隔离 Xvfb | 主窗口显示，正常关闭退出 0 | 两款均显示主窗口，关闭退出 0，`--startup-check` 返回 0，Tk 8.6.15 |

两个环境都不是 Windows 实机。测试方法为后台启动、枚举窗口和正常关闭，未在真实资源管理器中双击。单文件版放在仅含一个 EXE 的中文和空格路径下验证。启动现在不依赖 TLS 上下文成功创建；检测时初始化失败仍禁止请求。没有把 TLS 错误视作可用结果。

### 文件签名、信誉与网络 TLS

- 原包和候选 EXE 的 Authenticode 检查均为 `No signature found`。没有项目授权的签名材料，未签名、未加时间戳、未申请证书。Windows SmartScreen、AppLocker 或 Defender 是否实际拦截尚无证据。未改变防护、执行策略、文件下载标记、信任库或证书校验。
- 单文件版的 PE 头校验和是 `0x056FBF6B`。osslsigncode 2.8 显示 `0x056FBF6A` 并警告。pefile、Wine 的 MapFileAndCheckSumW 和独立 16 位字求和均与头字段一致。目录版前端为 `0x00CF38C5`，各项一致。沿用的原生客户端 PE 校验和字段为 0，与 beta.2 原件逐字节相同。以上均不证明发行签名有效。
- Inspect-NodeScope.ps1 在 PowerShell 7.7.1 通过语法检查和模拟事件筛选；未实测 Windows 事件通道与签名策略。故障机须保留带时间的弹窗和事件 ID，并核对同一文件的 SHA-256。若系统允许执行，再检查本次 `%LOCALAPPDATA%\NodeScope\startup.json` 的时间与失败阶段。
- 在 Linux 系统 Python 和随包 Python 下，用独立回环 SOCKS5、HTTP CONNECT 测试服务返回不受信的测试证书，两条检测路径均拒绝并记录 `verify_code=18`。未使用实际代理或外部站点。未复现真实用户站点证书错误。
- 可信证书授权后的签名与时间戳流程见 BUILD.md 及 [Microsoft SignTool](https://learn.microsoft.com/en-us/windows/win32/seccrypto/signtool)。[SmartScreen](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/smartscreen-reputation) 还会考虑文件及发布者信誉。网络请求使用 [Python 系统默认信任链](https://docs.python.org/3.12/library/ssl.html#ssl.create_default_context)。

## 回归与小屏

- 运行 `python3 -B -m unittest discover -s tests`。基线 Linux 和 Wine 下的 Windows Python 各 61 项通过。候选 Ubuntu CPython 3.12.3、Tk 8.6 在 Xvfb 下 81 项通过，跳过 1 项 Windows 图标句柄测试。Windows CPython 3.12.16 在 Proton 11.0 的 Wine 下 82 项全部通过。
- 新增重开暗色与亮色、写入失败提示、旧列宽加载和复位、选择与详情保留、触点拖动回原点、双击、范围选择、重排取消、滚轮小增量、横滚和检测期间的键盘联动互锁等验证。保留了原有协议、配置、结果表、缓存和 CSV 回归。站点定义、诊断映射、重复选择刷新和详情格式化已合并。新增模块分别管理偏好、列宽和单文件联动组件。
- Xvfb 使用 120 个合成节点，窗口请求为 910×570 逻辑像素，隐藏地址列，无自定义列宽。小屏默认折叠检测设置，可手动展开。缩放上限也已调整，因此下表同时列出实际窗口尺寸。展开后核对全部操作按钮可见。大幅手调列宽后横滚仍可用。

| 屏幕与 DPI | 原窗口 → 新窗口 | 默认列超宽 | 可见整行 | 新版 delta=-15 的位移 |
| --- | --- | --- | --- | --- |
| 1024×600，96 | 809×507 → 867×543 | 73 → 0 px | 7 → 8 | 8 px |
| 1280×800，144 | 1079×676 → 1156×724 | 97 → 0 px | 7 → 8 | 10 px |
| 1920×1200，192 | 1618×1013 → 1733×1086 | 146 → 0 px | 7 → 8 | 15 px |

另在 Tk 9.0.5、1280×800、144 DPI 下复查。四组模拟输入拖动 77 px 均滚动 77 px 且保持原选择。未验证物理触屏、真实高精度触控板、跨显示器 DPI 变化或系统缩放下的真实任务栏。

## 分发与图标

| 包 | 本地证据 | 待验收 |
| --- | --- | --- |
| Windows x64 目录和单文件 | 核对 PE x64 GUI、版本、Tk、9 个图标资源和内嵌归档。Wine 桌面导出的 16×16 和 32×32 两层图标与 ICO 对应图层分别匹配 256 和 1024 个像素。跨进程 WM_GETICON 读数为 0，同进程检查能取得两个独立句柄。真实联动组件在临时目录展开并复用，核对 7.25.6 和原件摘要 | 实际故障 Win11、资源管理器、任务栏、签名及信誉、真实联动 |
| Linux x64 | 从最终归档全新解压，自带 Python 3.12.16 与 Tk 9.0.5 的离线检查通过。临时目录生成的入口通过 desktop-file-validate。X11 窗口类 Nodescope、图标属性 256×256 与入口匹配 | GPD 本机桌面和触摸操作 |
| Linux ARM64 | 核对 ELF 与 psutil 扩展架构、执行位、版本、PNG 和文件内容 | ARM64 运行 |
| macOS Intel 与 Apple Silicon | 两个 .app 的 Info.plist、入口可执行位、资源路径、Mach-O 和 psutil 架构、ICNS 及 256 px 源像素通过检查。保留命令入口。ICNS 最大 1024 px，由 256 px 源图放大 | Finder、Dock、Tk、签名与公证均未实机验证 |

macOS 和 Linux ARM64 需要目标机提供 Python 3.11+ 与 Tk。macOS 的数据保存在用户 Library/Application Support/NodeScope/data，未迁移旧数据。其余包使用程序旁 data 目录。Windows 单文件版首次主动联动时还需约 190 MiB 存放配套客户端。

## Linux 应用入口与偏好复查

GPD Ubuntu 的旧 `nodescope-local.desktop` 曾使用 v2rayN 图标。升级后收到菜单图标仍旧、暗色重开丢失的反馈。旧入口的实际运行版本未能还原。备份并移出旧入口后，使用独立的 `NodeScope.desktop`、`StartupWMClass=Nodescope` 和同源专用 PNG 图标。桌面文件校验通过，GTK 的 32、48、64、128、256 像素查询都指向新图标。

在私有 D-Bus 与 Xvfb 中通过 `gtk-launch NodeScope.desktop` 启动已安装的 beta.3，模拟点击后 `ui.json` 立即为 `{"dark": true}`。正常退出并从相同入口启动第二个进程，勾选状态与暗色背景均保持。验证只覆盖这个入口及隔离环境中的重启。尚未确认用户实际固定栏的渲染和物理输入表现。

## 操作边界

未改用户代理、节点、路由、DNS 或 TUN，未执行真实联动、节点切换、负载均衡、真实 TUN 重载或真实联网检测。未执行依赖真实 v2rayN 的 --self-test --local-check，未重建原生工程。isolation.py、checks.py 和 v2rayN.patch 与基线相同，仍保留无法确认路由时关闭 TUN 后再试的提示。只读「检测当前网络」不产生候选节点的检测结论。

各成品 SHA-256 以同一预发布页的 `SHA256SUMS.txt` 为准。源码目录内同名文件是旧版历史清单。预发布运行包同步了说明文件，程序和原生组件沿用通过上述验证的字节。独立源码包包含对应的 `compile/` 上游工程。

## 2026-12-26 别名显示修复（本地开发验证）

基线 `60da686`，分支 `fix/nodescope-alias-width`。本次仅改桌面显示，沿用当前配置、CSV 格式和检测接口。已发布的 beta.3 包与标签未更改。

- 在 Ubuntu x86_64 的 Xvfb 中分别用 Tk 9.0.5 和 Tk 8.6.14 运行 `python3 -B -m unittest discover -s tests`，各 86 项通过，跳过一项 Windows 图标句柄测试。定向复跑用 `python3 -B -m unittest discover -s tests -p test_desktop.py -k alias`。
- 对照 [复现记录](BASELINE.md)，Tk 9 的异常火箭字形显示为 `[火箭]`，Tk 8 保留原符号。列表、已选快照和详情均可区分不同编号。用合成数据验证搜索和 CSV 保留原名，特别长的别名在详情中自动换行。
- 在 96、108、120、125、144、168、192 DPI 下按 308 逻辑像素列宽逐页核对当前样本，无提前省略或跨列。仅在需要时减小字号，极窄列仍保留省略号。应用菜单入口在私有 D-Bus 和 Xvfb 中重启两次，核对列表内容和边界，列宽、主题和检测缓存文件摘要保持不变。未操作前台桌面，未在 Windows 或 macOS 实机复测。
