# NodeScope 2.0.0-beta.4 源码和复现说明

本项目按 GPL-3.0 交付，许可文本见 LICENSE。检测前端、桥接和测试为本次新增。compile 目录来自 [2dust/v2rayN](https://github.com/2dust/v2rayN/tree/1883178b5f1e222b6c6db2782e7a3d989b7cc18f/v2rayN)，已包含 GlobalHotKeys 子模块 162d401dfe0140b41d1fa349b9aadb4060e739b1。修改日期为 2026-12-17。保留了上游程序本身的设置和界面。

## 改动位置

- src 目录包含 Python 检测器、平台监护、结果缓存、窗口与本机联动客户端。tests 是其离线测试。
- compile/ServiceLib/Manager/NodeScopeLink.cs 提供同用户命名管道、状态校验、策略组生成及失败回退。Manager/AppManager.cs 限制未配对重启，Manager/CoreManager.cs 返回本客户端所管理的核心状态，Common/Utils.cs 处理数据目录，ViewModels/MainWindowViewModel.cs 在正常启动后接入 UI 线程并重载核心。
- WPF 的 App.xaml.cs、Avalonia 的 Program.cs 要求启动参数来自本地配对，两个 MainWindow 的标题均标注联动版。所有改动均有 NodeScope 标记。
- native-tests 通过原版 ServiceLib 和全新临时数据库测试，替代重载回调，不拉起真实代理或 TUN。test_pipe_host.py 以该独立进程测试跨语言通信。

## 从完整上游源码重建原生联动组件

采用 CPython 3.12.16、Tk 8.6、PyInstaller 6.22.3、.NET SDK 10.0.405。以下命令在解压后的源码根目录执行。Windows 使用已确认的实际 Python 解释器。不要使用系统商店占位程序。

```powershell
py -3.12 -m unittest discover -s tests
py -3.12 -m pip install PyInstaller==6.22.3 Pillow==13.0.0 psutil==7.2.2
py -3.12 build_portable.py
dotnet publish compile/v2rayN/v2rayN.csproj -c Release -r win-x64 --self-contained true -p:PublishSingleFile=true -p:IncludeNativeLibrariesForSelfExtract=true -p:DebugType=None "-p:PathMap=$PWD=/_/nodescope" -o dist/native
Set-Content -LiteralPath dist/native/NodeScope.version -Value 7.25.6 -Encoding ascii
```

Linux 和 macOS 将 RID 换成 linux-x64、linux-arm64、osx-x64 或 osx-arm64，使用标准 CPython 3.11 以上和 Tk。发布包将 PyPI 同平台 psutil 7.2.2 的 abi3 wheel 解包至启动目录。下面是 Linux x64 的示例。

```sh
mkdir -p dist
cp src/*.py src/nodescope.png VERSION NodeScope.command install-desktop.py dist/
python3 -m pip install --target dist psutil==7.2.2
dotnet publish compile/v2rayN.Desktop/v2rayN.Desktop.csproj -c Release -r linux-x64 --self-contained true -p:PublishSingleFile=true -p:IncludeNativeLibrariesForSelfExtract=true -p:DebugType=None "-p:PathMap=$PWD=/_/nodescope" -o dist/native
printf '7.25.6\n' > dist/native/NodeScope.version
chmod +x dist/NodeScope.command dist/native/v2rayN
```

重新发布时附上对应源码、许可和依赖声明，不要分发 data 或 guiConfigs。检测用核心取自用户的原版安装。测试专用的 .NET 工程不进入成品。

## 隔离验证

```powershell
dotnet build native-tests/NodeScopeTests.csproj -c Release -p:PublishSingleFile=false
dotnet native-tests/bin/Release/net10.0/NodeScopeTests.dll
py -3.12 test_pipe_host.py
```

最后一项通过 DOTNET_ROOT 查找 dotnet，未设置时使用系统 PATH。Windows 版程序支持 `--self-test --local-check`，需原版已在运行。它只检查窗口、只读解析和临时 blackhole 出站，不实际切换节点。Linux 和 macOS 构建只核对了文件格式、目标架构和打包内容，未做当地桌面的完整联动实验。

## 历史 beta.2 增量打包

beta.2 没有修改原生联动补丁或其上游。四个 Linux/macOS 包更新 Python 前端并保留已校验的 beta.1 同平台原生联动与 psutil 组件；Windows 前端单独使用 PyInstaller 生成。正式校验值以对应预发布附件为准。

## beta.4 增量打包

本轮从 main 的 `6b1d903` 开始，两项修复分别合并，代码及版本对应 `b08b117`。使用 [beta.3 附件](https://github.com/reliable-ly0411/hub/releases/tag/nodescope-v2.0.0-beta.3) 中已核验的原生联动和 POSIX psutil。先核对同页 SHA256SUMS.txt 和本目录 source-manifest.json 中的摘要，解压到新的 components 子目录。勿从运行中的安装目录复制。下文的 win-x64 等占位目录直接包含 native。构建前端不需要重新发布 .NET 或运行 Actions。

Linux 从解压后的包根目录读取组件。macOS 的 `native` 和 psutil 位于 `NodeScope.app/Contents/Resources/`，将它们与包根目录的 `ThirdPartyNotices.txt` 一同放到对应架构的 components 目录。Linux x64 的 `runtime/` 作为下方命令的 `components/linux-python-x64`。

Windows 使用 x64 CPython 3.12.16、PyInstaller 6.22.3、Pillow 13.0.0。缺省命令仍只构建目录版前端。要同时生成完整单文件版，执行下列命令。

```powershell
py -3.12 -m pip install PyInstaller==6.22.3 Pillow==13.0.0 psutil==7.2.2
py -3.12 -B build_portable.py --with-portable components/win-x64/native
```

- 将 dist/NodeScope.exe、dist/native、VERSION、LICENSE、ThirdPartyNotices.txt、Inspect-NodeScope.ps1、本文、AGENT-SETUP.md 和使用说明放入新的目录包。另取 dist/NodeScope-Portable.exe 作为唯一可执行交付文件，可加版本号。随交付提供许可、依赖声明和源码。
- 单文件包嵌入压缩后的联动客户端、版本文件及客户端摘要。启动检测器不启动联动。仅用户确认启动联动后才会将客户端写入本机 data 下的独立版本目录，重新使用时核对摘要和版本，发现不一致即停止。避免运行时间长的客户端依赖前端临时解包目录。
- 两个 EXE 通过相同源图生成 16、20、24、32、40、48、64、128、256 px DIB 图层，Tk 单独设置窗口和类图标。Windows 版本资源的产品版本字符串保留先行后缀。

Linux/macOS 在有 Pillow 的构建环境运行。每条命令需要全新的输出目录。macOS 资源和原生组件置于 NodeScope.app/Contents/Resources，保留同级命令入口。图标从 src/nodescope.png 生成。该源图是旧 ICO 的 256 px 原始 PNG 帧，ICNS 更大图层按比例放大。

```sh
python3 -B build_posix.py linux components/linux-x64 dist/linux-x64 --runtime components/linux-python-x64
python3 -B build_posix.py linux components/linux-arm64 dist/linux-arm64
python3 -B build_posix.py macos components/osx-x64 dist/osx-x64
python3 -B build_posix.py macos components/osx-arm64 dist/osx-arm64
```

本轮 Linux x64 复用已校验 beta.3 目录包内的 `runtime/`，对应 [python-build-standalone 20261215](https://github.com/astral-sh/python-build-standalone/releases/tag/20261215) 的 x86_64-unknown-linux-gnu 安装树（解压后的 python 目录），便于没有系统 Tk 的 GPD 使用。用同一来源的 Windows x64 CPython 构建 Windows 前端。具体文件和摘要见 source-manifest.json。省略 --runtime 时使用系统 Python。打包为 tar.gz 时保留符号链接和执行权限。Linux 在解压目录执行 `python3 install-desktop.py` 生成用户入口，验证时可指定临时 XDG_DATA_HOME。升级时先核对旧入口的目标与图标，按 [访客排障指南](AGENT-SETUP.md#按症状排障) 处理重复入口。

独立源码包以标签的 `nodescope/` 目录为根，加入已验证的 beta.3 独立源码包中未变的 `compile/`。原包摘要见 `source-manifest.json`。`SOURCE-SHA256SUMS` 校验维护文件，单独的 `compile/SOURCE-SHA256SUMS` 从 `compile/` 内执行，校验原生源码。运行包中只附访客指南，开发指南随源码包提供。

## 启动问题与签名

按 [原始复现](BASELINE.md) 核对文件名和 SHA-256。Windows 故障机若允许本地脚本，先运行只读检查。将路径替换为实际 EXE；脚本不会启动程序，只导出签名状态、下载区号、近一天按文件名匹配的事件编号等。事件匹配只能提供线索。保留故障时间、弹窗原文与记录 ID，分享前检查个人信息。

```powershell
.\Inspect-NodeScope.ps1 -File .\NodeScope.exe | Set-Content -Encoding UTF8 .\file-check.json
```

仅在允许执行该版本的环境运行离线启动检查。原 beta.2 没有这个选项。出现策略拦截时先保留错误，不修改执行策略、系统防护或文件下载标记。

```powershell
$p = Start-Process -FilePath .\NodeScope.exe -ArgumentList '--startup-check' -Wait -PassThru
$p.ExitCode
Get-Content -Encoding UTF8 "$env:LOCALAPPDATA\NodeScope\startup.json"
```

- 启动检查不读取代理配置，不访问网络。返回 0 表示已初始化 Tk 和本机 TLS，1 表示初始化失败，3 表示成功后无法写报告。检查时间戳，防止误读旧报告。系统拦截、引导器或临时解包阶段可能没有本轮 JSON。POSIX 报告在 `~/.local/state/nodescope/startup.json`。原 --self-test 和 --local-check 仍有独立的本机运行条件。
- EXE 文件身份使用 Authenticode。仅在项目已获授权并有可信代码签名证书时，在专门的 Windows 签名环境对新的构建副本操作。下例的变量须由维护者指定，Thumbprint 为指定证书的 SHA-1 指纹，仅用于选证；文件和 RFC 3161 时间戳均为 SHA-256。先签并验证新构建的原生联动组件，再内嵌或配套，最后分别签两个 EXE。出现警告、证书链不受信任、时间戳缺失或非零退出码都需停止，保留原始错误。签完后再打包并重算摘要。不要覆盖任何历史发布文件。本次没有执行签名。

```powershell
signtool sign /sha1 $Thumbprint /fd SHA256 /tr $AuthorizedTimestampUrl /td SHA256 $NewBuild
if ($LASTEXITCODE -ne 0) { throw '签名或时间戳失败' }
signtool verify /pa /all /tw /v $NewBuild
if ($LASTEXITCODE -ne 0) { throw '签名验证失败' }
```

[SignTool 文档](https://learn.microsoft.com/en-us/windows/win32/seccrypto/signtool)列出签名和时间戳参数。[SmartScreen 文档](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/smartscreen-reputation)说明还要考虑文件和发布者信誉。仅凭未签名无法确认拦截原因，完成签名也不能保证首次运行无警告。

网络 TLS 使用 [Python 默认信任链和主机名检查](https://docs.python.org/3.12/library/ssl.html#ssl.create_default_context)。按本机初始化、网站证书 verify_code 和临时核心的节点 TLS 分类记录。排查系统时间、站点主机名、服务器中间证书链和受信根的正常更新。未确定来源时不要导入证书、设置跳过验证或回退到直连。
