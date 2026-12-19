"""在 Windows x64 Python 下构建原目录版，并可选生成含联动组件的单文件版。"""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys
import sysconfig
from zipfile import ZIP_DEFLATED, ZipFile

from build_icons import generate

BASE = Path(__file__).resolve().parent
SRC = BASE / "src"
BUILD = BASE / "build"
OUT = BASE / "dist"


def bundle_client(native, output):
    from src.portable import digest

    exe = native / "v2rayN.exe"
    marker = native / "NodeScope.version"
    if marker.read_text(encoding="utf-8-sig").strip() != "7.25.6":
        raise ValueError("需要已经核验的 7.25.6 联动版")
    # 只允许这两个构建文件，排除配置、日志和测试数据。
    with ZipFile(output, "w", ZIP_DEFLATED) as archive:
        archive.write(exe, exe.name)
        archive.write(marker, marker.name)
        archive.writestr("v2rayN.sha256", digest(exe))


def version_info(name):
    version = (BASE / "VERSION").read_text().strip()
    core = tuple(map(int, version.split("-")[0].split("."))) + (0,)
    # Windows 数值字段仅存核心版本，资源管理器中的字符串保留完整先行标识。
    path = BUILD / f"{name}.version"
    path.write_text(f"""VSVersionInfo(
        ffi=FixedFileInfo(filevers={core}, prodvers={core}, fileType=1, flags={2 if '-' in version else 0}),
        kids=[StringFileInfo([StringTable('040904B0', [
            StringStruct('ProductName', 'NodeScope'),
            StringStruct('FileDescription', '{name}'),
            StringStruct('FileVersion', '{version}'),
            StringStruct('ProductVersion', '{version}'),
            StringStruct('OriginalFilename', '{name}.exe')])]),
            VarFileInfo([VarStruct('Translation', [1033, 1200])])])""", encoding="utf-8")
    return path


def freeze(name, icon, files):
    from PyInstaller.__main__ import run

    opts = ["--noconfirm", "--onefile", "--windowed", "--noupx", "--name", name,
            "--icon", str(icon), "--version-file", str(version_info(name)),
            "--workpath", str(BUILD), "--specpath", str(BUILD),
            "--distpath", str(OUT)]
    for path in files:
        opts += ["--add-data", f"{path}:."]
    run(opts + [str(SRC / "nodescope.py")])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--with-portable", type=Path, metavar="NATIVE",
                        help="指定已核验的 native 目录，例如 dist/native，同时生成 NodeScope-Portable.exe")
    args = parser.parse_args()
    subprocess.run([sys.executable, "-B", "-m", "unittest", "discover", "-s", str(BASE / "tests")], check=True)
    icon = generate(BUILD / "nodescope.ico")
    files = [icon, BASE / "VERSION"]
    # 保留特定 Python 发行版自带的 CA 拒绝清单。
    extra = Path(sysconfig.get_path("stdlib")) / "codex-rejected-cas.pem"
    if extra.is_file():
        files.append(extra)
    freeze("NodeScope", icon, files)
    if args.with_portable:
        native = args.with_portable.resolve()
        payload = BUILD / "companion.zip"
        bundle_client(native, payload)
        target = OUT / "native"
        if target.resolve() != native:
            target.mkdir(exist_ok=True)
            for name in ("v2rayN.exe", "NodeScope.version"):
                shutil.copy2(native / name, target / name)
        freeze("NodeScope-Portable", icon, [*files, payload, BASE / "LICENSE"])


if __name__ == "__main__":
    main()
