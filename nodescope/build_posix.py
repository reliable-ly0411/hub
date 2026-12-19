"""将已核验的同平台组件与当前工作树前端组合，避免复制旧代码或个人数据。"""
import argparse
from pathlib import Path
import plistlib
import shutil

from build_icons import generate

BASE = Path(__file__).resolve().parent


def mac_bundle(out, version):
    contents = out / "NodeScope.app/Contents"
    resources = contents / "Resources"
    launcher = contents / "MacOS/NodeScope"
    launcher.parent.mkdir(parents=True)
    launcher.write_text('#!/bin/sh\nset -eu\ncd "$(dirname "$0")/../Resources"\nexec sh ./NodeScope.command "$@"\n')
    launcher.chmod(0o755)
    generate(resources / "NodeScope.icns")
    core, _, prerelease = version.partition("-")
    number = core + prerelease.replace("beta.", "b").replace("alpha.", "a").replace("rc.", "fc")
    info = dict(CFBundleIdentifier="com.github.reliable-ly0411.NodeScope", CFBundleName="NodeScope",
                CFBundleExecutable=launcher.name, CFBundlePackageType="APPL", CFBundleIconFile="NodeScope.icns",
                CFBundleVersion=number, CFBundleShortVersionString=core, NSHighResolutionCapable=True)
    (contents / "Info.plist").write_bytes(plistlib.dumps(info))
    # 保留原命令入口，与 Finder 共用同一前端和数据目录。
    command = out / "NodeScope.command"
    command.write_text('#!/bin/sh\nexec "$(dirname "$0")/NodeScope.app/Contents/MacOS/NodeScope" "$@"\n')
    command.chmod(0o755)
    return resources


def build(platform, components, out, runtime=None):
    version = (BASE / "VERSION").read_text().strip()
    if (components / "native/NodeScope.version").read_text().strip() != "7.25.6":
        raise ValueError("联动组件版本不匹配")
    out.mkdir(parents=True)
    target = mac_bundle(out, version) if platform == "macos" else out
    if platform == "linux":
        shutil.copy2(BASE / "install-desktop.py", out)
    for name in ("LICENSE", "使用说明.md", "AGENT-SETUP.md"):
        shutil.copy2(BASE / name, out)
    shutil.copy2(components / "ThirdPartyNotices.txt", out)
    for file in [*(BASE / "src").glob("*.py"), BASE / "NodeScope.command", BASE / "VERSION"]:
        shutil.copy2(file, target)
    generate(target / "nodescope.png")
    for folder in ("psutil", "psutil-7.2.2.dist-info"):
        shutil.copytree(components / folder, target / folder, ignore=shutil.ignore_patterns("__pycache__"))
    (target / "native").mkdir()
    for name in ("NodeScope.version", "v2rayN", "v2rayN.png", "v2rayN.icns"):
        shutil.copy2(components / "native" / name, target / "native")
    (target / "native/v2rayN").chmod(0o755)
    (target / "NodeScope.command").chmod(0o755)
    if runtime:
        shutil.copytree(runtime, target / "runtime", symlinks=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("platform", choices=("linux", "macos"))
    parser.add_argument("components", type=Path, help="已校验的同平台、同架构组件包解压目录")
    parser.add_argument("out", type=Path, help="新建的目标目录，例如 dist/linux-x64")
    parser.add_argument("--runtime", type=Path, help="可选的同平台独立 Python 根目录，需含 bin/python3 与 Tk")
    build(**vars(parser.parse_args()))
