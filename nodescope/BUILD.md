# NodeScope 2.0.0-beta.2 源码和复现说明

本项目按 GPL-3.0 交付，许可文本见 LICENSE。检测前端、桥接和测试为本次新增。compile 目录来自 [2dust/v2rayN](https://github.com/2dust/v2rayN/tree/1883178b5f1e222b6c6db2782e7a3d989b7cc18f/v2rayN)，已包含 GlobalHotKeys 子模块 162d401dfe0140b41d1fa349b9aadb4060e739b1。修改日期为 2026-12-17。保留了上游程序本身的设置和界面。

## 改动位置

- src 目录包含 Python 检测器、平台监护、结果缓存、窗口与本机联动客户端。tests 是其离线测试。
- compile/ServiceLib/Manager/NodeScopeLink.cs 提供同用户命名管道、状态校验、策略组生成及失败回退。Manager/AppManager.cs 限制未配对重启，Manager/CoreManager.cs 返回本客户端所管理的核心状态，Common/Utils.cs 处理数据目录，ViewModels/MainWindowViewModel.cs 在正常启动后接入 UI 线程并重载核心。
- WPF 的 App.xaml.cs、Avalonia 的 Program.cs 要求启动参数来自本地配对，两个 MainWindow 的标题均标注联动版。所有改动均有 NodeScope 标记。
- native-tests 通过原版 ServiceLib 和全新临时数据库测试，替代重载回调，不拉起真实代理或 TUN。test_pipe_host.py 以该独立进程测试跨语言通信。

## 编译

采用 CPython 3.12.16、Tk 8.6、PyInstaller 6.22.3、.NET SDK 10.0.405。以下命令在解压后的源码根目录执行。Windows 使用已确认的实际 Python 解释器。不要使用系统商店占位程序。

```powershell
py -3.12 -m unittest discover -s tests
py -3.12 -m pip install PyInstaller==6.22.3
py -3.12 build_portable.py
dotnet publish compile/v2rayN/v2rayN.csproj -c Release -r win-x64 --self-contained true -p:PublishSingleFile=true -p:IncludeNativeLibrariesForSelfExtract=true -p:DebugType=None "-p:PathMap=$PWD=/_/nodescope" -o dist/native
Set-Content -LiteralPath dist/native/NodeScope.version -Value 7.25.6 -Encoding ascii
```

Linux 和 macOS 将 RID 换成 linux-x64、linux-arm64、osx-x64 或 osx-arm64，使用标准 CPython 3.11 以上和 Tk。发布包将 PyPI 同平台 psutil 7.2.2 的 abi3 wheel 解包至启动目录。下面是 Linux x64 的示例。

```sh
mkdir -p dist
cp src/*.py NodeScope.command dist/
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

## beta.2 增量打包

本次没有修改原生联动补丁或其上游。四个 Linux/macOS 包更新 Python 前端并保留已校验的 beta.1 同平台原生联动与 psutil 组件；Windows 前端单独使用 PyInstaller 生成。正式校验值以对应预发布附件为准。
