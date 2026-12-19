#!/usr/bin/python3
"""Build versioned attachments locally using an explicit file list."""
import argparse
from hashlib import file_digest
import json
from pathlib import Path
import tarfile
import zipfile

ROOT = Path(__file__).resolve().parent
TRACKED = """
.gitattributes .gitignore README.md AGENT-SETUP.md AGENTS.md BUILD.md
TROUBLESHOOTING.md THIRD_PARTY.md VALIDATION.md 使用说明.md VERSION
source-manifest.json build-ime.sh connect-phone.py install-desktop.py package.py
ime/LICENSE.SDL ime/LICENSE.scrcpy ime/check-ime.c ime/desktop-ime.patch
tests/test_connect.py
""".split()


def digest(path):
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def checksums(paths):
    return "".join(f"{digest(path)}  {name}\n" for name, path in sorted(paths.items()))


def main():
    parser = argparse.ArgumentParser(description="生成独立的预发布附件，不上传")
    parser.add_argument("vendor", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    meta = json.loads((ROOT / "source-manifest.json").read_text())
    version = (ROOT / "VERSION").read_text().strip()
    if version != meta["version"] or meta["tag"] != f"redmi-connect-v{version}":
        raise ValueError("VERSION 和 source-manifest.json 不一致")
    prefix = f"RedmiConnect-{version}"
    runtime = args.output / f"{prefix}-Ubuntu-24.04-x64.tar.gz"
    source = args.output / f"{prefix}-source.zip"
    sums = args.output / "SHA256SUMS.txt"
    args.output.mkdir(parents=True, exist_ok=True)
    if any(path.exists() or path.is_symlink() for path in (runtime, source, sums)):
        raise FileExistsError("目标附件已存在，请使用空目录")
    files = {name: ROOT / name for name in TRACKED}
    client = ROOT / "ime/scrcpy-ime"
    upstream = {}
    for item in (meta["scrcpy"], meta["sdl"]):
        archive = args.vendor / item["archive"]
        if digest(archive) != item["sha256"]:
            raise ValueError(f"{archive.name} 摘要不符")
        upstream["vendor/" + archive.name] = archive
    manifest = ROOT / "SOURCE-SHA256SUMS"
    if manifest.is_symlink() or any(not path.is_file() or path.is_symlink()
                                    for path in [client, *files.values(), *upstream.values()]):
        raise ValueError("打包清单中的文件缺失或含有符号链接")
    manifest.write_text(checksums(files), encoding="utf-8")
    files[manifest.name] = manifest
    with tarfile.open(runtime, "x:gz") as tar:
        for name, path in sorted((files | {"ime/scrcpy-ime": client}).items()):
            entry = tar.gettarinfo(str(path), arcname=f"{prefix}/{name}")
            entry.uid = entry.gid = 0
            entry.uname = entry.gname = ""
            entry.mode = 0o755 if entry.mode & 0o111 else 0o644
            entry.mtime = 0
            with path.open("rb") as f:
                tar.addfile(entry, f)
    with zipfile.ZipFile(source, "x", zipfile.ZIP_DEFLATED) as out:
        for name, path in sorted((files | upstream).items()):
            out.write(path, f"{prefix}-source/{name}")
    sums.write_text(checksums({p.name: p for p in (source, runtime)}), encoding="utf-8")
    print(sums.read_text(), end="")


if __name__ == "__main__":
    main()
