"""Windows 单文件版只在主动启动联动时展开配套客户端。"""
import hashlib
from pathlib import Path
from shutil import copyfileobj
from tempfile import TemporaryDirectory
from zipfile import ZipFile


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


class Companion:
    def __init__(self, bundle, data):
        self.bundle = bundle
        with ZipFile(bundle) as archive:
            self.expected = archive.read("v2rayN.sha256").decode("ascii")
        self.exe = data / ("native-" + self.expected[:16]) / "v2rayN.exe"

    def prepare(self):
        # 联动进程可以在检测器退出后继续运行，不能从 PyInstaller 临时目录启动。
        folder = self.exe.parent
        if folder.exists():
            if folder.is_symlink() or self.exe.is_symlink() or digest(self.exe) != self.expected:
                raise ValueError("联动组件与内置副本不一致")
            return
        folder.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=folder.parent) as temp, ZipFile(self.bundle) as archive:
            staging = Path(temp) / "native"
            staging.mkdir()
            for name in ("v2rayN.exe", "NodeScope.version"):
                with archive.open(name) as source, (staging / name).open("wb") as target:
                    copyfileobj(source, target)
            if digest(staging / self.exe.name) != self.expected:
                raise ValueError("内置联动组件校验失败")
            staging.rename(folder)
