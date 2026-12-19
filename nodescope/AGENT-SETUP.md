# 让 Agent 安装和配置 NodeScope

适用：Windows x64、Linux x64/ARM64、macOS Intel/Apple Silicon。目标是安装独立的 NodeScope，默认只检测现有网络，不接管 v2rayN。NodeScope 不是 MCP 服务，也没有供 Agent 控制的公开 HTTP 接口。

给本地 Agent 的任务可以这样写：

> 在这台电脑上按本指南安装 NodeScope 2.0.0-beta.2，保留旧版和现有 v2rayN/TUN。只检查当前网络，不切节点。报告安装目录、软件版本、代理模式和三个站点的匿名检查结果。不要输出订阅链接、节点地址和凭据。

## 本地开发候选

当前工作树为 2.0.0-beta.3，尚未发布。下方公开链接只指向 beta.2。测试本地包请用本批独立的 SHA256SUMS.txt，在新目录解压，保留旧安装和启动器。Windows 单文件版内含联动组件；Linux 可选运行 `python3 install-desktop.py`；macOS 可用 NodeScope.app。无前台许可时只在隔离的虚拟显示环境下运行 UI。离线 `--startup-check` 不读取代理配置或联网，不代表通过逐节点检测。不要为了排障修改 SmartScreen、信任库或 TUN。

## 已发布 beta.2 的安装与识别

1. 识别系统和 CPU（Windows: `$env:PROCESSOR_ARCHITECTURE`；Linux/macOS: `uname -m`）。从 [公开预发布](https://github.com/reliable-ly0411/hub/releases/tag/nodescope-v2.0.0-beta.2) 下载对应的系统包，以及同一发布页附件中的 `SHA256SUMS.txt`（不要用源码目录中的历史校验文件）。下载无需 GitHub 登录，不索要或记录令牌。Windows 用 `Get-FileHash -Algorithm SHA256`；Linux 用 `sha256sum`；macOS 用 `shasum -a 256`。校验不一致则停止。
2. 解压到当前用户可写的独立版本目录，不覆盖旧版；保留 `native/`。Windows 启动 `NodeScope.exe`。Linux/macOS 在桌面会话中运行 `sh NodeScope.command`，要求 CPython 3.11+、Tk 8.6、SSL 和 SQLite；不绕过 OS 安全提示。Linux 可建用户级桌面入口，启动路径指向新版本；不要修改系统代理或设置开机启动。
3. 确认原版 v2rayN 已运行且使用 Xray。NodeScope 默认自动定位；找不到时，在界面点「目录」选择包含 `guiConfigs`、`bin`、`binConfigs` 的现有目录。Linux/macOS 启动器可设置 `V2RAYN_HOME`（数据目录）和 `V2RAYN_BIN`（原版程序目录或 macOS 的应用包）。路径用引号包住，不写机器通用的全局变量。v2rayN 联动要求 7.25.6，版本不符不改原版、不启动联动。

## 验收与边界

- 在软件窗口点「检测当前网络」。只通过本机配置中与运行配置一致的回环代理发送匿名 HTTPS 请求；不切节点、不登录、不调用模型。即使开着 TUN，也与「逐节点检测」区分。转发失败、证书失败、超时或端口无法确认时报告，不回退为直连。
- 逐节点检测是另一项操作；只在用户要求且程序能核实主进程与临时核心隔离时使用。Linux/macOS 的活动 TUN 不放行逐节点检测。不要为通过预检改防火墙、路由、DNS、TUN 或绕过端口归属检查。
- 需要切节点、轮询或启动联动版时，先明确征求用户同意；可能重连。默认不提权、不强杀原版、不改订阅和配置，也不将测试结果自动上传。没有前台授权时，Agent 可完成文件安装，但不要抢焦点，不能确认的 GUI 测试标记未验证。
- 回退：退出 NodeScope，打开上一版，与旧应用分开的安装目录保持不变；如曾切到联动版，先正常退出联动版再打开原版。不要复制 `data/` 到共享仓库；其中可含检测历史和本地配对数据。
