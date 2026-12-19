# Redmi Connect 0.1.0-beta.1 构建与测试

从[独立源码包](https://github.com/reliable-ly0411/hub/releases/download/redmi-connect-v0.1.0-beta.1/RedmiConnect-0.1.0-beta.1-source.zip)解压，或进入仓库的 `redmi-connect/`。以下命令针对 Ubuntu 24.04 x86_64，以该工具目录为工作目录。

## 输入链路

普通投屏在 scrcpy 5.1 的 SDK 键盘模式启用 `--prefer-text`。本地[补丁](ime/desktop-ime.patch)使已提交的非 ASCII 片段通过一条带 paste 标志的 SET_CLIPBOARD 消息到达手机。ASCII 继续走原文本路径，手机端服务保持原版。模拟实体键鼠和 OTG 使用上游客户端。上游、提交、包名和摘要见[来源清单](source-manifest.json)。

## 准备环境

先按[初次安装](AGENT-SETUP.md)安装运行依赖。再准备以下编译依赖，并在未修改的源码目录核对清单。

```bash
sudo apt install build-essential cmake ninja-build meson pkg-config patch desktop-file-utils \
  libavcodec-dev libavformat-dev libavutil-dev libavdevice-dev libswresample-dev \
  libusb-1.0-0-dev libdrm-dev libva-dev libibus-1.0-dev libdbus-1-dev \
  libx11-dev libxext-dev libxrandr-dev libxcursor-dev libxfixes-dev libxi-dev \
  libxkbcommon-dev libxss-dev libxtst-dev libgl1-mesa-dev libegl1-mesa-dev
sha256sum --check --strict SOURCE-SHA256SUMS
/usr/bin/python3 -B -m unittest discover -s tests -v
```

## 重建与测试

```bash
./build-ime.sh
./ime/scrcpy-ime --version
./install-desktop.py --no-desktop
./install-desktop.py --check
```

- 脚本优先使用 `vendor/scrcpy-v5.1.tar.gz` 和 `vendor/SDL3-3.4.22.tar.gz`。独立源码 ZIP 已带这两个原包。仓库快照缺少的文件会按清单下载，也可以用 `./build-ime.sh /原包所在目录` 指定缓存。
- 两个源码包校验通过后，在临时目录以零模糊匹配应用补丁，构建启用 X11 的静态 SDL，再构建动态链接系统 FFmpeg 和 libusb 的客户端。默认并行 4 个任务，可用 `JOBS=2` 等调整。
- `ime/check-ime.c` 用计数器代替设备连接。默认覆盖中文、ASCII、中英混合与重复词组。若要测试实际桌面候选框，执行 `CHECK_IME_WINDOW=1 ./build-ime.sh`，在自检窗口出现后 8 秒内输入 `nihao`，选择「你好」。预期 `expected=1, paste=1, stray_text=0`。两类自检都不会往手机写字。
- 测试通过后写入 `ime/scrcpy-ime`。重建会更换工作副本中的这个文件，请在独立源码目录执行。不同编译器和系统库可能生成不同字节。
- 安装工具步骤还需要官方运行包，离线时加 `--archive /本地路径/scrcpy-linux-x86_64-v5.1.tar.gz`。本机验证请再按[首次连接](AGENT-SETUP.md)逐项操作。

## 发布文件

`./package.py /上游原包目录 /新的输出目录` 使用明确的维护文件清单，先更新 SOURCE-SHA256SUMS，再生成 Ubuntu 运行包、带上游源码的独立源码 ZIP 和 SHA256SUMS.txt。传入的原包目录须包含上述两个源码压缩包。脚本仅在本地生成文件，不推送、不打标签。

运行包中保留本项目维护文件和编译后的客户端，源码包内保留维护文件和两份原始源码。两者都不附开发机的 ADB、个人桌面入口和手机授权文件。
