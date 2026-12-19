# Redmi Connect 初次安装与使用

适用于 Ubuntu 24.04 x86_64、GNOME X11 和 Redmi K40S。其他机型不会被自动选中。已有安装遇到问题，请先查[排错表](TROUBLESHOOTING.md)。维护代码请看[开发接续](AGENTS.md)。

## 复制给本机 Agent

> 请按 [Redmi Connect 首次安装指南](https://github.com/reliable-ly0411/hub/blob/redmi-connect-v0.1.0-beta.1/redmi-connect/AGENT-SETUP.md) 检查我的系统、架构和桌面会话。下载并校验配套的 0.1.0-beta.1 运行包，解压到当前用户独立目录，保留已有文件和桌面入口。先做不连接手机的检查，再按我的任务范围连接 Redmi K40S。电脑验证框和手机授权由我操作。不要读取或上传密码、手机内容、剪贴板、ADB 私钥或完整设备序列号。遇到问题按排错表复查，告诉我实际做过的检查、启动路径和回退方法。

## 1. 先看设备和电脑

- 用能传数据的 USB 线。手机必须能正常开机。若手机屏幕还能显示但不能触摸，可尝试「仅用键鼠」。屏幕全黑且从未授权过这台电脑时，工具无法代替手机端确认。
- 在终端运行下列命令。预期看到 `24.04`、`x86_64` 和 `x11`。拼音功能使用电脑的 IBus 智能拼音。

```bash
. /etc/os-release
printf '%s / %s / %s\n' "$VERSION_ID" "$(uname -m)" "$XDG_SESSION_TYPE"
```

## 2. 下载和校验

从[本版预发布页](https://github.com/reliable-ly0411/hub/releases/tag/redmi-connect-v0.1.0-beta.1)下载 [Ubuntu 运行包](https://github.com/reliable-ly0411/hub/releases/download/redmi-connect-v0.1.0-beta.1/RedmiConnect-0.1.0-beta.1-Ubuntu-24.04-x64.tar.gz) 和 [SHA256SUMS.txt](https://github.com/reliable-ly0411/hub/releases/download/redmi-connect-v0.1.0-beta.1/SHA256SUMS.txt)。将两者按原名保存在同一空目录，在该目录执行以下命令。只有看到对应包名和校验成功才继续。校验失败时停止，重新从同一页面下载。

```bash
sha256sum --check --strict --ignore-missing SHA256SUMS.txt
```

## 3. 安装与离线自检

以下包名针对 Ubuntu 24.04。已满足的依赖可跳过。系统安装步骤使用 sudo，连接工具本身用普通账号运行。

```bash
sudo apt install python3 python3-gi gir1.2-gtk-3.0 wmctrl acl pkexec libglib2.0-bin curl \
  libavformat60 libavcodec60 libavutil58 libavdevice60 libswresample4 libusb-1.0-0 \
  ibus ibus-libpinyin
```

在下载目录打开终端。下面的命令会在用户目录下创建独立版本目录。如果目录已存在，先选一个新位置，保留现有文件。

```bash
mkdir -p "$HOME/Applications"
dest="$HOME/Applications/RedmiConnect-0.1.0-beta.1"
mkdir "$dest" && tar -xzf RedmiConnect-0.1.0-beta.1-Ubuntu-24.04-x64.tar.gz -C "$dest" --strip-components=1
```

确认解压成功后执行以下命令。

```bash
cd "$HOME/Applications/RedmiConnect-0.1.0-beta.1"
./install-desktop.py
./install-desktop.py --check
```

- 默认从 [scrcpy 官方发布页](https://github.com/Genymobile/scrcpy/releases/tag/v5.1) 获取 Linux x86_64 包，校验 SHA-256 后只解出清单中的文件。离线时把安装命令换成 `./install-desktop.py --archive "/实际路径/scrcpy-linux-x86_64-v5.1.tar.gz"`。
- 只想从终端启动可加 `--no-desktop`。安装器不会启动 ADB 或申请手机权限。`--check` 不联网、不接触手机。
- 如果桌面提示未信任，确认图标位于自己的桌面并指向刚解压的文件夹，再右键选「允许启动」。不要移动已创建入口对应的目录。

## 4. 第一次连接

1. 插入数据线，双击桌面 **连接手机**。出现 Ubuntu 系统验证框时，在系统窗口输入电脑登录密码。临时读写权限仅用于当前用户和本次插线。
2. 在自己的手机上确认「允许 USB 调试」。触屏无法点击且还能看清屏幕时，按提示使用「仅用键鼠」。单按左 Alt 释放鼠标。确认授权后关掉键鼠窗口，重新双击图标。
3. 在手机上打开一个空白、不会对外发送内容的普通输入框。先用鼠标点击，再敲 `nihao`，在电脑候选框选择「你好」。这会替换手机剪贴板，测试后可删掉输入的两个字。
4. 再次双击图标应唤回同一个窗口。关闭窗口结束操作。

[查看日常操作](使用说明.md) · [遇到问题](TROUBLESHOOTING.md) · [已验证的环境](VALIDATION.md)

## 回退

关闭投屏，删除本次创建的桌面入口和独立安装目录即可。保留旧版入口和其他 Android 开发工具。拔线后临时 USB 读写权限失效，手机端保存的调试授权由手机系统管理。
