# 桌面维护复现记录 · 2026-12-19

改动前从 main 的 85ec5fc 导出 nodescope，未使用安装目录或其他测试目录的代码。上次预发布为 nodescope-v2.0.0-beta.2。保留 7.25.6 联动协议、checks_v2、列宽文件、CSV、现有 CLI 和 TUN 预检。已安装 beta.1 和 GPD Win11 成功对照均不作为故障样本。

## 启动与证书

- 下载预发布附件，按同页 SHA256SUMS.txt 复核。Windows x64 ZIP 的 SHA-256 为 `073e6ae45a74c8f47cf93465a422e444f4ac7ff01afc6176ee996e9cf04094e8`。NodeScope.exe 为 x64 GUI，SHA-256 为 `ba76b24f398119950d338b9c8b37bfd9a88f59b3c841749f570d7f25b723aa8d`。PyInstaller 归档含 Tk、winhost、SSL、ICO。现有 EXE 已是 onefile，联动依赖旁边的 native/v2rayN.exe 和版本文件。
- 在解压目录运行 `osslsigncode verify -in NodeScope.exe` 及对 native/v2rayN.exe 的同一检查，两者均为 `No signature found`。后者另报 `Warning: invalid PE checksum`（PE checksum 字段为 0）。无故障机 SmartScreen、事件日志、签名策略或网络请求错误记录。
- GPD Ubuntu，独立 Xvfb 1366×768、Proton 10.0 的 Wine x64、空前缀，V2RAYN_HOME 指向空目录。直接启动已校验 EXE，枚举可见窗口及错误对话框，记录如下。用同环境 Windows CPython 3.12.16 调用 `ssl.create_default_context()` 也触发相同异常，Proton 11.0 的 Wine 初始化成功。这里尚未访问网站，不能外推到 Win11。

```text
Unhandled exception in script
Failed to execute script 'nodescope' due to unhandled exception: [SSL] unknown error (_ssl.c:3094)
nodescope.py:14 -> control.py:10 -> checks.py:6 -> isolation.py:13 -> probes.py:25
ssl.py:702 create_default_context -> ssl.py:438 __new__
ssl.SSLError: [SSL] unknown error (_ssl.c:3094)
exit 1
```

## 交互与图标

Ubuntu、Python 3.12.3、Tk 8.6，Xvfb 下 `python3 -B -m unittest discover -s tests` 通过 61 项。用 test_desktop.py 同类的模拟控制器，120 行，缓存指向新临时目录。显示窗口并处理空闲任务，宽设为 `u(910)`，高设为 `u(570)`，关闭“显示地址端口”。

| 虚拟屏幕与 DPI | 窗口像素 | 列表宽度 | 默认超出宽度 | 可见整行 |
| --- | --- | ---: | ---: | ---: |
| 1024×600 @96 | 809×507 | 787 | 73 | 7 |
| 1280×800 @144 | 1079×676 | 1050 | 97 | 7 |
| 1920×1200 @192 | 1618×1013 | 1575 | 146 | 7 |

- 勾选暗色，窗口变色，缓存目录无设置文件。销毁窗口后从同一目录新建，暗色为 False。切换时还会销毁详情窗口。
- 列表从 (280,20) 拖到 (100,20) 并释放，首行被误选。合成 MouseWheel delta=-15 即跳 3 行。Win32/Aqua 的源码在按下时就选择，只有 X11 区分滑动。这些结果不包含物理触控。
- 仅 Windows 使用 ICO。Linux 打包步骤未复制图标，GPD 旧启动器指向 native/v2rayN.png。macOS 只有命令脚本，无 NodeScope.app。

## 别名列提前省略 · 2026-12-26

- 基线 `60da686`，Ubuntu 24.04 x86_64，Linux x64 beta.3 自带 Tk 9.0.5。隔离显示设为 120 DPI，别名列设为 308 逻辑像素，可用宽度为 370 物理像素。
- 用合成别名 `🇺🇸美国🚀01 | 高速专线` 和 `🇺🇸美国🚀04 | 备用线路` 填入列表。预期能区分两行，实际均显示为 `🇺🇸美国…`。Noto Sans CJK SC 回退到 Noto Color Emoji 时，正文把单个 🚀 量成了超过 15000 像素，其他字号也出现过零宽。对照 Tk 8.6.14 正文为 22 像素。
- 另用 `🇸🇬新加坡 06 | 专线双向优化低延迟测试节点 08` 验证真实超宽。正文需要 381 像素，现有小一号字体可以显示完整编号。
