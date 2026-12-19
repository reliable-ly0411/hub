"""由同一份透明 PNG 在构建时生成平台资源。运行时无 Pillow 依赖。"""
from pathlib import Path

SOURCE = Path(__file__).resolve().parent / "src/nodescope.png"
# Windows 常用的显示缩放档，单位 px。例如 150% 的小图标为 24 px。
ICO_SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def generate(target):
    from PIL import Image

    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(SOURCE) as image:
        if target.suffix == ".ico":
            # Tk 8.6 在全 PNG 的 ICO 中可能只放大首帧。DIB 让窗口分别加载大小图标。
            image.save(target, bitmap_format="bmp", sizes=[(n, n) for n in ICO_SIZES])
        else:
            image.save(target)
    with Image.open(target) as check:
        if check.format == "ICO":
            if check.ico.sizes() != {(n, n) for n in ICO_SIZES}:
                raise ValueError("ICO 分辨率不完整")
        elif check.format == "ICNS":
            if not {128, 256, 512, 1024} <= {w*s for w, h, s in check.info["sizes"]}:
                raise ValueError("ICNS 分辨率不完整")
        check.load()
    return target
