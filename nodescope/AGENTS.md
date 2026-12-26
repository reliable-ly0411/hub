# NodeScope 开发接续指南

本文件面向在 `hub/nodescope/` 维护源码的 Agent。访客在自己的设备安装、使用或排障，请直接读 [AGENT-SETUP.md](AGENT-SETUP.md)。两个任务都不需要取得用户的订阅、节点地址或配对密钥。

## 接手顺序

1. 先在仓库根核对状态。`hub` 还分发其他项目，改动限于 NodeScope 和对应的下载入口。保留未提交工作。
   ```sh
   git status --short --branch
   git log -6 --oneline -- nodescope
   git ls-remote origin refs/heads/main 'refs/heads/feature/nodescope-*' 'refs/heads/fix/nodescope-*' 'refs/tags/nodescope-*'
   cat nodescope/VERSION
   ```
2. 先核对维护基线。beta.4 从 `main@6b1d903` 开始，按顺序合并桥接 TAP 修复（`60da686` → `cbe18eb`）和别名显示修复（`225207d` → `92fe7a3`）。运行代码及版本对应 `b08b117`，完整快照为 `nodescope-v2.0.0-beta.4`。接续其他版本时按用户指定基线核对。用干净的维护仓库从已核对的提交新建分支，例如 `git switch -c fix/nodescope-startup nodescope-v2.0.0-beta.4`。不从安装目录或旧测试目录开发。
3. 读 [复现记录](BASELINE.md) 和 [验证记录](VALIDATION.md)，再读相关源码与测试。动手前记录系统、架构、提交或附件摘要、最短复现、预期和实测。无法复现时记录缺的证据。先补能覆盖问题的定向测试，按功能分别提交。核心约束和可替换参数用简短中文说明，参数写清格式、单位、影响和示例。

## 从现象找到代码

| 范围 | 先查这些文件 | 要保留的行为 |
| --- | --- | --- |
| 启动、应用图标、单文件 | `src/nodescope.py`、`src/portable.py`、`build_icons.py`、`build_portable.py`、`build_posix.py`、`install-desktop.py` | 启动不依赖网站 TLS 初始化。保留 Windows 目录包和单文件版、Linux 入口与 macOS 应用包。图标源是 `src/nodescope.png` |
| 主题、表格、输入 | `src/desktop.py`、`src/preferences.py`、`src/table_layout.py` | 暗色立即应用并写入 `data/ui.json`。列宽文件独立，保留拖动、复位和横滚。拖动不能触发行选择或双击。别名字形替换只用于显示，搜索和导出保留原名 |
| 检测和结果 | `src/` 下的 `control.py`、`checks.py`、`probes.py`、`diagnostics.py`、`profiles.py`、`rendercheck.py` | 保持 `checks_v2`、缓存、CSV、旧配置和已有 CLI 兼容。网站匿名结果不能证明登录、模型额度或真实对话可用 |
| 网络边界 | `src/current_network.py`、`src/isolation.py`、`src/posixhost.py`、`src/winhost.py` | 「检测当前网络」只用核实的既有回环代理，不回退直连，不写逐节点结果。逐节点检测须核实临时 Xray 隔离。仅确认从属网桥的以太网 TAP 可按桥端口分类。TUN 路由无法确认时保留「关闭 TUN 后再试」 |
| 联动协议 | `src/link.py`、`v2rayN.patch`、`native-tests/`、`test_pipe_host.py` | 联动固定 v2rayN 7.25.6，保持同用户配对、激活回执与失败回退。上游提交和组件摘要见 [来源清单](source-manifest.json) |

## 最短验证路径

在 `nodescope/` 或完整源码包根目录操作。使用 CPython 3.11+，确保 Tk、SSL、SQLite、psutil 和 Pillow 可用，版本参考 [构建说明](BUILD.md)。源码校验在改动前运行，改动后按新内容更新清单。以下 Linux 命令使用虚拟显示，避免占用桌面。

```sh
sha256sum --check --strict SOURCE-SHA256SUMS
xvfb-run -a python3 -B -m unittest discover -s tests -p 'test_preferences.py'
xvfb-run -a python3 -B -m unittest discover -s tests
git diff --check
```

将 `test_preferences.py` 换成对应测试文件即可定向复测，例如 `test_startup.py`、`test_desktop.py`、`test_layout.py`、`test_current_network.py` 或 `test_bundle.py`。`git diff` 仅适用于 Git 检出。完整源码包中的 `compile/` 已带补丁，勿重复应用。从 Git 检出重建时按 [源码还原说明](README.md#仓库与源码包) 取得固定的两个上游提交。修改原生协议还应运行 [原生和跨语言测试](BUILD.md#隔离验证)。

- 分发前在空目录重新解压，从实际入口跑 `--startup-check`，核对新报告和退出码。它只测 Tk 与 TLS 初始化。`--self-test --local-check` 另依赖运行中的原版客户端。无明确许可不操作真实桌面、不改代理、TUN、订阅、证书信任或系统防护，不启动真实联动或切节点。
- Windows 故障机先留存 EXE 摘要、事件编号、弹窗和新报告。分开处理 Authenticode、SmartScreen 和网站证书链。只用获授权的签名身份和时间戳服务。成功的 Win11 对照机、Wine、Xvfb 模拟输入都要分别记录。
- **仍待实机验收**的项目包括故障 Win11 双击与任务栏、Linux 真触屏和高精度滚轮、macOS Dock/Finder、Linux ARM64 启动。复查 Linux 旧入口时同时核对桌面文件 ID、实际路径、图标与重新打开的 `ui.json`，参见[访客故障表](AGENT-SETUP.md#按症状排障)。

## 提交和发布

- 交接时写明基线、分支、提交、复现步骤、改动、验证环境、失败和未测项目。默认本地增量验证，不新增 Actions 触发。推送分支、合并、预发布和正式发布分别按用户授权处理。
- 发版前核对远端标签、[发布记录](https://github.com/reliable-ly0411/hub/releases) 和公共契约。按 SemVer 比较。2.0.0 预发布阶段更换候选程序应递增先行编号，已发布的标签和附件保持不变。同步 `VERSION`、`source-manifest.json`、包名、使用说明、两份 Agent 入口、下载索引及发布说明。
- 用 Git 跟踪文件更新 `SOURCE-SHA256SUMS`，以 `nodescope/` 为根，排除该清单本身。发布附件另生成 `SHA256SUMS.txt`，源码目录同名文件仅留作 beta.1 历史记录。核实运行包、对应完整源码、许可证、上游声明和架构，检查无真实数据、日志或私密路径。上传后逐一核对摘要及标签指向。
