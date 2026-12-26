# NodeScope 2.0.0-beta.4 预发布

[下载 beta.4](https://github.com/reliable-ly0411/hub/releases/tag/nodescope-v2.0.0-beta.4) · [本轮验证与限制](VALIDATION.md) · [beta.3](https://github.com/reliable-ly0411/hub/releases/tag/nodescope-v2.0.0-beta.3) · [beta.2](https://github.com/reliable-ly0411/hub/releases/tag/nodescope-v2.0.0-beta.2) · [使用说明](使用说明.md) · [构建与测试](BUILD.md) · [历史 beta.1 校验值](SHA256SUMS.txt) · [来源与构建环境](source-manifest.json)

**给 Agent 的两条入口**

- [在自己的设备上安装、使用和排障](AGENT-SETUP.md) · 可直接复制任务给 Agent，按系统选包、核对摘要，处理启动、入口、主题和检测错误。
- [接续开发和验证代码](AGENTS.md) · 确认基线与模块边界，复现问题、跑定向测试，核对构建和交付范围。

NodeScope 配合 v2rayN 7.25.6 使用。它按节点检查 Gemini、ChatGPT 和 GitHub 的匿名响应，显示地区线索、HTTP、连接错误及分项证据。通过预检不能确认登录、订阅、额度或真实对话可用。浏览器复核使用独立的临时目录。

## beta.4 改动

- 修复 Linux 上将 KVM 普通桥接 TAP 误认为活动 TUN 的问题。只有内核信息确认其为以太网 TAP 并接入 Linux 网桥时才按网桥端口处理。真实 TUN 或无法确认的活动隧道仍会阻止逐节点检测。
- 修复部分符号让别名提前省略的问题。列表优先用合适的字号显示完整编号，拖动表头仍可调整列宽。X11 字体无法正确显示 🚀 时用 `[火箭]` 标记。搜索、导出和配置中的原名不变。

本版兼容 beta.3 的设置、检测结果和联动协议。升级前保留原目录和 `data`。使用 [访客指南](AGENT-SETUP.md) 核对版本与入口。

## beta.3 历史改动

本轮新增单文件分发、离线启动诊断和界面偏好，继续验证 2.0.0 的联动协议与结果格式。版本从已发布的 beta.2 递进至 beta.3。保留 7.25.6 原生组件、命令行、数据库和列宽格式。对应标签为 `nodescope-v2.0.0-beta.3`。

- Windows 保留目录包，另提供包含联动组件的单文件 EXE。两者都可直接启动。单文件版在首次主动联动时才展开配套客户端。见 [启动问题与签名](BUILD.md#启动问题与签名) 和 [基线复现](BASELINE.md)。
- 启动时先显示窗口，按需初始化网络 TLS。设置、节点检测和“检测当前网络”保持独立，后者的结果不写进节点表。逐节点检测遇到无法核实的 TUN 路由，仍提示关闭 TUN 后再试。
- 暗色在当前窗口即刻切换，保存在 `data/ui.json`。小屏可展开检测设置，列宽自动适配。列表支持轻点选择、双击详情、拖动滚动、Shift＋滚轮横移。
- Linux 提供独立桌面入口生成脚本，macOS 提供 .app 和命令入口，三端图标统一使用 `src/nodescope.png` 中的 256 像素透明图。

## beta.2 历史改动

- 拖表头右边缘改变列宽，双击复位；窗口不够宽时，使用底部滚动条或 Shift＋滚轮横移。列宽单独保存。
- Linux X11/XWayland 节点列表支持按住上下拖动，滑动不改变选择，轻点仍可选中。
- 「检测当前网络」通过现有本机代理匿名检查 Gemini、ChatGPT、GitHub，不切节点或更改 TUN。开启 Linux TUN 时仍不允许逐节点测速；当前网络检查不能证明候选节点、登录或 API 可用。
- 验证：GPD 上 31 项定向测试通过，并在隔离显示环境验证列宽、横移、模拟触屏与当前网络按钮；三站 HTTP 200 的联网实测在 TUN 关闭时完成，未验证物理触屏或 TUN 开启的实际运行。

## 使用与回退

- Windows x64 解压后运行 `NodeScope.exe`。Linux 和 macOS 选择对应架构的包，可运行 `sh NodeScope.command`。macOS 也可启动 NodeScope.app。未带运行时的包需 Python 3.11+ 与 Tk。请保留包内原有目录。
- 逐节点检测时保留原版运行，使用独立的本地 Xray 进程和回环端口，不切换节点。Linux/macOS 活动 TUN 下只可尝试「检测当前网络」，不做逐节点检测。
- 启动联动前需手动正常退出原版，再从 NodeScope 启动配套客户端。两者共用原有节点、核心和配置。使用 Windows TUN 时须保持管理员权限。激活、轮询、随机、最低延迟和撤销都可能使代理与 TUN 短暂重连。
- 恢复原版时正常退出联动版，再打开原版。撤销只恢复活动项。需要删除策略组时请先切换到其他节点，通过 v2rayN 删除。保留上游版本 7.25.6，未经验证请勿与其他版本混用。

## 仓库与源码包

本目录维护跨平台检测器、测试、使用文档、许可证和针对固定上游的 [补丁](v2rayN.patch)。打包产物放在预发布附件中。[beta.4 独立源码包](https://github.com/reliable-ly0411/hub/releases/download/nodescope-v2.0.0-beta.4/NodeScope-2.0.0-beta.4-source.zip) 包含本目录的维护文件、已应用补丁的上游工程和 GlobalHotKeys。GitHub 自动生成的源码包以标签内容为准，并不包含该附件里的完整联动工程。

在对应版本独立源码包内按 BUILD.md 构建。若从本仓库还原，请在本目录以外新建空目录，将本目录内容复制进去，保留源文件换行。将以下两个提交对应的源码放入该副本，再从副本根目录执行 `git apply --check v2rayN.patch` 和 `git apply v2rayN.patch`，随后按 BUILD.md 构建。

| 来源 | 副本中的位置 |
| --- | --- |
| [v2rayN 7.25.6 的 v2rayN 子目录](https://github.com/2dust/v2rayN/tree/1883178b5f1e222b6c6db2782e7a3d989b7cc18f/v2rayN) | `compile/` |
| [GlobalHotKeys](https://github.com/2dust/GlobalHotKeys/tree/162d401dfe0140b41d1fa349b9aadb4060e739b1) | `compile/GlobalHotKeys/` |

本工具的 SemVer 以联动协议和本地结果格式为边界。2.x 引入独立的联合预检结果表与本地联动协议，不复用旧版首页通过记录。标签以 `nodescope-v` 加版本号命名。原生联动程序及 `native/NodeScope.version` 维持上游版本号，不用它们推断 NodeScope 版本。

## 此前发布的验证范围

Windows 检测器 57 项测试及原生测试工程的 23 项断言通过。使用合成数据库验证配对、激活请求、三种策略组、失效选择拒绝和回退，另用本机 Xray 的配置校验模式核对三种策略。使用解压后的 Windows 成品通过 `--self-test --local-check`，只创建临时 blackhole 出站。未切换真实活动节点，未对真实 TUN 做重载测试。

Linux 和 macOS 的 x64、ARM64 包已核验原生程序架构、执行权限与内容。目标机交互、系统签名与实际联网尚未验收。Windows 和 macOS 软件包未由本项目进行发行签名，macOS 未公证。

校验时将同一预发布页的附件 `SHA256SUMS.txt` 放到下载目录，按其中列出的原始文件名计算 SHA-256。仓库内的 [SOURCE-SHA256SUMS](SOURCE-SHA256SUMS) 以本目录为基准，覆盖除该清单自身以外的维护文件。
