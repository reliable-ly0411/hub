# Redmi Connect 开发接续指南

本页用于接续 `hub/redmi-connect/` 下的开发。若任务是给使用者安装或排障，请先读[首次使用](AGENT-SETUP.md)和[排错手册](TROUBLESHOOTING.md)。

## 接手顺序

1. 从仓库根确认工作区、分支、标签和最近改动，保留现有工作。工具单独版本化。首次预发布是 [redmi-connect-v0.1.0-beta.1](https://github.com/reliable-ly0411/hub/releases/tag/redmi-connect-v0.1.0-beta.1)，对应的上游版本是 scrcpy 5.1。
   ```bash
   git status --short --branch
   git log -5 --oneline -- redmi-connect
   git ls-remote origin refs/heads/main 'refs/tags/redmi-connect-*'
   cat redmi-connect/VERSION
   ```
2. 读[验证记录](VALIDATION.md)和[构建说明](BUILD.md)。区分旧开发目录的真机结果、当前包的离线结果，以及尚未验收的设备或模式。记录用户看到的现象、系统和架构、桌面会话、软件版本、连接模式。
3. 确认任务属于哪个模块。用临时目录复现，在最小改动前后运行对应测试。保持原有其他工具、桌面入口、已发布制品和私人文件不变。

## 从现象定位代码

| 现象或改动 | 入口与验证重点 |
| --- | --- |
| 找不到手机、权限或授权失败 | `connect-phone.py` 的 `find_phone`、`ensure_access`、`device_state`。按产品名筛选，再核对 USB 端口与序列号。覆盖多机、拔线和权限取消。 |
| 重新插线后仍报权限不足 | `connection`。公共 ADB 显示 no permissions 时创建独立本地套接字，只结束此实例。避免无条件重启公共服务。 |
| 双击打开多个窗口、安装路径带空格 | `install-desktop.py` 的入口转义及 `focus_existing` 的窗口类名、标题和进程锁。测试重复安装、同名冲突、原版及中文客户端。 |
| 选字不进手机、字母重复 | `mirror` 的普通模式参数、`ime/desktop-ime.patch` 和 `ime/check-ime.c`。检查电脑是否拿到已提交的整段文字，区分预编辑、ASCII 输入、中文粘贴和手机实体键盘路径。 |
| 更换 scrcpy 或 SDL | 同步检查 `source-manifest.json` 中的源码和运行时摘要、目录名、客户端与服务端版本、补丁、许可及安装说明。升级后重新构建并做真机验证。 |

## 最短检查

在 `redmi-connect/` 内执行。首条用于核实未改动的源码快照，开发中的差异需单独确认。

```bash
sha256sum --check --strict SOURCE-SHA256SUMS
/usr/bin/python3 -B -m unittest discover -s tests -v
./connect-phone.py --version
git diff --check
```

构建中文客户端用 `./build-ime.sh`，可传入上游源码压缩包目录。测试桌面安装时使用临时 HOME 和 XDG 配置。手机授权、真机测试和敏感界面的操作须符合使用者交代的范围。只用空白测试框验证选字，说明会写手机剪贴板，不发送消息。

## 维护和发布

- 接口包括普通、`--hid` 和 `--otg` 三种启动方式、桌面操作、安装参数、目录结构和校验清单。按兼容性选择 SemVer，候选包内容变化时递增先行编号。既有版本、标签和附件保持不变。
- 在独立目录打包。核对 VERSION、清单、包名、文档、首页和发布说明。用明确的文件名单生成附件，避免收集个人配置、序列号、缓存、日志和开发机绝对路径。
- 维护文件生成 SOURCE-SHA256SUMS，发布附件另附 SHA256SUMS.txt。先测试实际解压包，再按用户授权上传，核对远端标签指向和附件摘要。默认使用本地测试。
- 交接记录包括基线、变更提交、测试命令、结果、限制和回退方法。不要把备用键鼠或其他系统未做的验证写成通过。
