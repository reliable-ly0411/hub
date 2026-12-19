"""界面偏好独立于检测缓存和联动记录。"""
import json
from pathlib import Path
from tempfile import NamedTemporaryFile


def load(path):
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def save(path, value):
    # 同目录替换，避免中途中断留下半个 JSON。Windows 上先关闭文件。
    path.parent.mkdir(parents=True, exist_ok=True)
    stream = NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                prefix=f".{path.stem}-", delete=False)
    temp = Path(stream.name)
    try:
        with stream:
            json.dump(value, stream)
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)
