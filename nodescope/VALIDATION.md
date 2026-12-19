# NodeScope 2.0.0-beta.3 本地候选验证

2026-12-19 · GPD Ubuntu · 分支 `feature/nodescope-desktop-portable` · 基线 `85ec5fc` · 成品代码 `34b67cb5e3eab5035d92f514bd7953012ef8db52`

这是本地开发结果。已发布的 beta.2、旧 Windows 包和 GPD 上的 beta.1 安装均保留。未合并、推送、打标签、发布或触发 Actions。没有占用实际桌面。新增的离线诊断、界面偏好和分发形态沿用 2.0.0 的协议与数据边界，因此采用下一个先行编号 beta.3。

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

## 操作边界

未改用户代理、节点、路由、DNS 或 TUN，未执行真实联动、节点切换、负载均衡、真实 TUN 重载或真实联网检测。未执行依赖真实 v2rayN 的 --self-test --local-check，未重建原生工程。isolation.py、checks.py 和 v2rayN.patch 与基线相同，仍保留无法确认路由时关闭 TUN 后再试的提示。只读「检测当前网络」不产生候选节点的检测结论。

各成品 SHA-256 以本批输出目录的 SHA256SUMS.txt 为准。源码目录内同名文件是旧版历史清单。维护源码包不含编译后的第三方客户端及完整上游工程，按 README.md 的固定提交与补丁复现。
