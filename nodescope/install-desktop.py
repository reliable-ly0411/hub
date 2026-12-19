"""解压后在目标位置调用，生成指向本版本的用户级 Linux 入口。"""
import os
from pathlib import Path

base = Path(__file__).resolve().parent
launcher = base / "NodeScope.command"
icon = base / "nodescope.png"
if "\n" in str(base) or "\r" in str(base):
    raise SystemExit("桌面入口路径不能包含换行。")
if not launcher.is_file() or not icon.is_file():
    raise SystemExit("请在完整解压的 Linux 包内运行此脚本。")
# Exec 的双引号转义先于 desktop 文件本身的反斜杠转义。
command = str(launcher).replace("%", "%%")
for char in ('\\', '"', '$', '`'):
    command = command.replace(char, '\\' + char)
command = command.replace('\\', '\\\\')
image = str(icon).replace('\\', '\\\\')
home = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
entry = home / "applications/NodeScope.desktop"
entry.parent.mkdir(parents=True, exist_ok=True)
entry.write_text(f"""[Desktop Entry]
Type=Application
Name=NodeScope
Comment=节点与当前网络预检
Exec=sh "{command}"
Icon={image}
StartupWMClass=Nodescope
Terminal=false
Categories=Network;
""", encoding="utf-8")
print(entry)
