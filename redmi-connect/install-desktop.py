#!/usr/bin/python3
"""Prepare scrcpy and a user desktop shortcut without running ADB or changing USB access."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess as sp
import sys
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parent
META = json.loads((ROOT / "source-manifest.json").read_text(encoding="utf-8"))
RUNTIME = META["runtime"]
NAME = RUNTIME["archive"].removesuffix(".tar.gz")
TOOLS = ROOT / ".tools" / NAME


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def check_runtime(directory):
    for filename, expected in RUNTIME["files"].items():
        path = directory / filename
        if path.is_symlink() or not path.is_file() or digest(path) != expected:
            raise ValueError(f"{filename} 缺失或校验不符。请在新的解压目录重新安装。")
    for name in ("adb", "scrcpy"):
        if not os.access(directory / name, os.X_OK):
            raise ValueError(f"{name} 没有执行权限，请检查文件权限和挂载选项。")


def prepare(archive):
    if TOOLS.is_symlink() or TOOLS.parent.is_symlink():
        raise ValueError("工具目录不能是符号链接。")
    if TOOLS.exists():
        check_runtime(TOOLS)
        return
    TOOLS.parent.mkdir(mode=0o700, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=TOOLS.parent) as tmp:
        staged = Path(tmp) / NAME
        staged.mkdir()
        if archive is None:
            archive = Path(tmp) / RUNTIME["archive"]
            print("正在从 scrcpy 官方发布页下载 " + archive.name, flush=True)
            sp.run(["curl", "--fail", "--location", "--proto", "=https",
                    "--connect-timeout", "15", "--max-time", "300",
                    "--output", str(archive), RUNTIME["url"]], check=True)
        if digest(archive) != RUNTIME["sha256"]:
            raise ValueError("scrcpy 压缩包 SHA-256 不符，已停止解包。")
        with tarfile.open(archive, "r:gz") as tar:
            for name in RUNTIME["files"]:
                entry = tar.getmember(f"{NAME}/{name}")
                if not entry.isfile():
                    raise ValueError("压缩包成员类型不符。")
                dst = staged / name
                with tar.extractfile(entry) as src, dst.open("xb") as out:
                    shutil.copyfileobj(src, out)
                dst.chmod(0o755 if name in ("adb", "scrcpy") else 0o644)
        check_runtime(staged)
        staged.rename(TOOLS)


def check_host():
    if platform.system() != "Linux" or platform.machine() != "x86_64":
        raise ValueError("此包适用于 Ubuntu 24.04 x86_64。")
    for tool in ("wmctrl", "pkexec", "setfacl", "gio"):
        if not shutil.which(tool):
            raise ValueError(f"缺少 {tool}，请按 AGENT-SETUP.md 安装依赖。")
    import gi
    gi.require_version("Gtk", "3.0")
    client = ROOT / "ime" / "scrcpy-ime"
    if not client.is_file():
        raise ValueError("缺少中文客户端。请下载运行包，或在源码目录执行 ./build-ime.sh。")
    sp.run([client, "--version"], check=True, stdout=sp.DEVNULL)


def desktop_entry(root):
    # The Exec key uses desktop-entry escaping in addition to argument quoting.
    path = str(root / "connect-phone.py")
    if any(c in path for c in '\n\r\t'):
        raise ValueError("安装路径不能含换行或制表符。")
    quoted = "".join(("\\" + c) if c in '\\"$`' else c for c in path)
    quoted = quoted.replace("\\", "\\\\").replace("%", "%%")
    command = f'/usr/bin/python3 "{quoted}"'
    icon = str(root / ".tools" / NAME / "scrcpy.png").replace("\\", "\\\\")
    return f"""[Desktop Entry]
Type=Application
Name=连接手机
Comment=用电脑键鼠操作 Redmi K40S，支持中文输入
Exec={command}
Icon={icon}
Terminal=false
StartupNotify=false
Categories=Utility;
Actions=HID;OTG;

[Desktop Action HID]
Name=用模拟键鼠投屏
Exec={command} --hid

[Desktop Action OTG]
Name=仅用键鼠操作手机（不投屏）
Exec={command} --otg
"""


def install_shortcut(desktop):
    dest = desktop / "连接手机.desktop"
    content = desktop_entry(ROOT)
    if not desktop.is_dir() or not desktop.is_absolute():
        raise ValueError("未找到桌面目录。可使用 --no-desktop 安装后直接运行 ./connect-phone.py。")
    if dest.is_symlink() or (dest.exists() and dest.read_text(encoding="utf-8") != content):
        raise ValueError("已有同名入口，未覆盖。可先移走旧图标，或直接运行 ./connect-phone.py。")
    if not dest.exists():
        with dest.open("x", encoding="utf-8") as f:
            f.write(content)
    dest.chmod(0o700)
    result = sp.run(["gio", "set", str(dest), "metadata::trusted", "true"], capture_output=True)
    if result.returncode:
        print("如无法双击，请在桌面右键图标，选择「允许启动」。")
    print(f"桌面入口已就绪  {dest}")


def main():
    parser = argparse.ArgumentParser(description="安装 Redmi Connect，或离线检查运行文件")
    parser.add_argument("--archive", type=Path, help="使用已下载的官方 scrcpy Linux 压缩包")
    parser.add_argument("--no-desktop", action="store_true", help="仅准备工具，不创建入口")
    parser.add_argument("--check", action="store_true", help="只检查本机文件和依赖，不联网、不接触手机")
    args = parser.parse_args()
    check_host()
    if args.check:
        check_runtime(TOOLS)
    else:
        if os.geteuid() == 0:
            raise ValueError("请以当前桌面用户运行安装脚本，无需 sudo。")
        prepare(args.archive)
        if not args.no_desktop:
            from gi.repository import GLib
            desktop = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DESKTOP)
            if not desktop or Path(desktop) == Path.home():
                raise ValueError("当前用户未配置独立桌面目录，可用 --no-desktop。")
            install_shortcut(Path(desktop))
    print(f"Redmi Connect {META['version']} 运行文件检查通过。")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, ImportError, tarfile.TarError, sp.CalledProcessError) as error:
        sys.exit(f"未完成安装或检查。{error}")
