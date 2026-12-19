#!/usr/bin/python3
"""Desktop launcher for a USB-connected Redmi K40S on Ubuntu."""

import argparse
import fcntl
import os
import stat
import subprocess as sp
import tempfile
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TOOLS = ROOT / ".tools" / "scrcpy-linux-x86_64-v5.1"
ADB = TOOLS / "adb"
SCRCPY = TOOLS / "scrcpy"
IME_CLIENT = ROOT / "ime" / "scrcpy-ime"
SYS_USB = Path("/sys/bus/usb/devices")
MODEL = "Redmi K40S"
TITLES = {
    "normal": MODEL + " · 手机控制",
    "hid": MODEL + " · 左 Alt 释放鼠标",
    "otg": MODEL + " · 看手机屏幕操作 · 左 Alt 释放鼠标",
}


class ConnectionProblem(Exception):
    """A recoverable connection problem, displayed without device identifiers."""


def dialog(title, detail, *choices):
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib
    GLib.set_prgname("redmi-connect")
    from gi.repository import Gtk

    box = Gtk.MessageDialog(title="连接手机", text=title, message_type=Gtk.MessageType.INFO)
    box.format_secondary_text(detail)
    if (TOOLS / "scrcpy.png").is_file():
        box.set_icon_from_file(str(TOOLS / "scrcpy.png"))
    box.add_button("关闭", Gtk.ResponseType.CANCEL)
    for i, label in enumerate(choices, 1):
        box.add_button(label, i)
    answer = box.run()
    box.destroy()
    while Gtk.events_pending():
        Gtk.main_iteration_do(False)
    return answer


def focus_existing():
    # Match scrcpy's window class and the full title, including the original session.
    windows = sp.run(["wmctrl", "-lxp"], capture_output=True, text=True, errors="replace")
    for line in windows.stdout.splitlines():
        row = line.split(None, 5)
        if len(row) != 6:
            continue
        classes = row[3].lower().split(".")
        is_phone = bool({"scrcpy", "scrcpy-ime"}.intersection(classes)) and row[5] in TITLES.values()
        is_prompt = "redmi-connect" in classes and row[5] == "连接手机"
        if is_phone or is_prompt:
            return sp.run(["wmctrl", "-ia", row[0]], capture_output=True).returncode == 0
    return False


def read(path):
    try:
        return path.read_text(errors="replace").strip()
    except OSError:
        return ""


@dataclass(frozen=True)
class Phone:
    port: str
    node: Path
    serial: str
    debugging: bool


def find_phone():
    phones = []
    for usb in SYS_USB.glob("[0-9]*-*"):
        if ":" in usb.name or read(usb / "product") != MODEL:
            continue
        bus, device = read(usb / "busnum"), read(usb / "devnum")
        if not (bus.isdigit() and device.isdigit()):
            continue
        node = Path(f"/dev/bus/usb/{int(bus):03d}/{int(device):03d}")
        debugging = any(
            [read(i / field).lower() for field in
             ("bInterfaceClass", "bInterfaceSubClass", "bInterfaceProtocol")] == ["ff", "42", "01"]
            for i in usb.glob("*:*")
        )
        phones.append(Phone(usb.name, node, read(usb / "serial"), debugging))
    if len(phones) > 1:
        raise ConnectionProblem("检测到多台 Redmi K40S，请只保留需要控制的那台手机。")
    if not phones:
        raise ConnectionProblem("没有找到 Redmi K40S。请用支持数据传输的 USB 线连接手机，然后点「重试」。")
    return phones[0]


def ensure_access(phone):
    node = phone.node
    if not node.exists() or not stat.S_ISCHR(node.stat().st_mode) or node.is_symlink():
        raise ConnectionProblem("USB 设备已变化，请检查连接后重试。")
    if not os.access(node, os.R_OK | os.W_OK):
        # Use the system authentication agent only for this connection's USB node.
        result = sp.run(["/usr/bin/pkexec", "--disable-internal-agent", "/usr/bin/setfacl",
                         "-m", f"u:{os.getuid()}:rw", str(node)], stdin=sp.DEVNULL)
        if result.returncode == 126:
            raise SystemExit(0)
        if result.returncode or not os.access(node, os.R_OK | os.W_OK):
            raise ConnectionProblem("未取得 USB 读写权限。请重试并在系统验证框中输入电脑登录密码。")
    if find_phone() != phone:
        raise ConnectionProblem("手机刚刚重新连接，请重试。")


def adb(env, *args):
    result = sp.run([ADB, *args], env=env, capture_output=True, timeout=12,
                    text=True, errors="replace")
    if result.returncode:
        raise ConnectionProblem("ADB 未能完成连接。请检查数据线，重新插入手机后重试。")
    return result.stdout


def device_state(listing, phone):
    # ADB reports a USB port even when a permission error hides the serial number.
    for line in listing.splitlines():
        fields = line.split()
        if len(fields) < 2 or f"usb:{phone.port}" not in fields:
            continue
        if fields[1:3] == ["no", "permissions"]:
            return "denied"
        if fields[0] == phone.serial:
            return fields[1]
    return "missing"


def wait_state(env, phone):
    for attempt in range(12):
        if attempt:
            time.sleep(0.25)
        state = device_state(adb(env, "devices", "-l"), phone)
        if state not in ("offline", "missing", "authorizing"):
            break
    return state


@contextmanager
def connection(env, phone):
    state = wait_state(env, phone)
    if state != "denied":
        yield env, state
        return
    # A running ADB server can retain the old USB permissions. Keep other
    # programs' connections intact by using a temporary server for this phone.
    with tempfile.TemporaryDirectory(prefix="redmi-adb-") as tmp:
        private = dict(env, ADB_SERVER_SOCKET=f"localfilesystem:{tmp}/adb.sock",
                       ADB_MDNS_AUTO_CONNECT="0")
        adb(private, "--one-device", phone.serial, "start-server")
        try:
            yield private, wait_state(private, phone)
        finally:
            sp.run([ADB, "kill-server"], env=private, capture_output=True, timeout=5)


def mirror(env, phone, mode):
    if mode == "normal":
        wake = sp.run([ADB, "-s", phone.serial, "shell", "input", "keyevent", "KEYCODE_WAKEUP"],
                      env=env, capture_output=True, timeout=8)
        if wake.returncode or (wake.stdout + wake.stderr).strip():
            mode = "hid"
    client = IME_CLIENT if mode == "normal" else SCRCPY
    args = [client, "-s", phone.serial, "--window-title=" + TITLES[mode]]
    if mode == "otg":
        args += ["--otg"]
    else:
        args += ["--window-height=915", "--max-size=1920", "--max-fps=60",
                 "--no-audio", "--no-clipboard-autosync"]
        if mode == "hid":
            args += ["--mouse=uhid", "--keyboard=uhid"]
        else:
            # Only the desktop keyboard uses the local UTF-8 commit handler.
            # The Android server, ADB, and both HID modes remain upstream.
            args += ["--keyboard=sdk", "--prefer-text"]
            env = dict(env, SCRCPY_SERVER_PATH=str(TOOLS / "scrcpy-server"),
                       SCRCPY_ICON_DIR=str(TOOLS), XMODIFIERS="@im=ibus",
                       SDL_IM_MODULE="ibus")
    status = sp.run(args, cwd=TOOLS, env=env, stdout=sp.DEVNULL, stderr=sp.DEVNULL).returncode
    if status == 2:
        raise ConnectionProblem("手机已断开。重新插好数据线后，点「重试」恢复连接。")
    if status and mode == "otg":
        raise ConnectionProblem("键鼠连接失败。请检查数据线和手机的 USB 配件支持，重新插线后重试。")
    if status:
        raise ConnectionProblem("无法打开手机控制窗口。请检查手机是否连接且已允许 USB 调试，然后重试。")


def connect(mode):
    phone = find_phone()
    if not phone.serial:
        raise ConnectionProblem("无法确认手机的 USB 序列号，请重新插线后重试。")
    env = os.environ.copy()
    for key in ("ADB_SERVER_SOCKET", "ANDROID_ADB_SERVER_ADDRESS", "ANDROID_ADB_SERVER_PORT",
                "ANDROID_SERIAL", "SCRCPY_SERVER_PATH"):
        env.pop(key, None)
    env["ADB"] = str(ADB)
    if not phone.debugging and mode != "otg":
        return "手机未开启 USB 调试"
    ensure_access(phone)
    if mode == "otg":
        mirror(env, phone, mode)
        return
    with connection(env, phone) as (session, state):
        if state == "unauthorized":
            return "请在手机上允许这台电脑进行 USB 调试"
        if state != "device":
            raise ConnectionProblem("手机尚未就绪。请重新插线，检查 USB 调试授权后重试。")
        mirror(session, phone, mode)


def main():
    parser = argparse.ArgumentParser(description="通过 USB 投屏并操作 Redmi K40S")
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    parser.add_argument("--version", action="version", version=f"Redmi Connect {version}")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--hid", action="store_true", help="模拟实体键盘和鼠标")
    modes.add_argument("--otg", action="store_true", help="仅用电脑键鼠操作手机，不投屏")
    args = parser.parse_args()
    mode = "otg" if args.otg else "hid" if args.hid else "normal"
    if focus_existing():
        return
    runtime = Path(os.environ.get("XDG_RUNTIME_DIR") or ROOT)
    with (runtime / "redmi-k40s.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            focus_existing()
            return
        if not all(p.is_file() for p in (ADB, SCRCPY, TOOLS / "scrcpy-server")):
            dialog("缺少投屏工具", "请先在运行包内执行 ./install-desktop.py 准备工具。")
            return
        if mode == "normal" and not os.access(IME_CLIENT, os.X_OK):
            dialog("缺少中文输入组件", f"请检查 {IME_CLIENT} 是否存在并可执行。")
            return
        while True:
            try:
                prompt = connect(mode)
                if not prompt:
                    return
                choice = dialog(prompt, "触屏失灵时，可选「仅用键鼠」并看着手机屏幕操作。"
                                "按左 Alt 释放鼠标。完成授权后，关闭键鼠窗口，再双击「连接手机」投屏。",
                                "重试", "仅用键鼠")
                if choice == 2:
                    mode = "otg"
                    continue
            except (ConnectionProblem, OSError, sp.TimeoutExpired) as error:
                detail = str(error) if isinstance(error, ConnectionProblem) else "连接超时或设备不可用，请检查 USB 连接后重试。"
                choice = dialog("连接手机", detail, "重试")
            if choice != 1:
                return


if __name__ == "__main__":
    main()
