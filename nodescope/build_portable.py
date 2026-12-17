"""Build with Windows x64 Python 3.12, Tk and PyInstaller 6.22.3, from the source root."""
import sys
import subprocess
import sysconfig
from pathlib import Path
from PyInstaller.__main__ import run

base = Path(__file__).resolve().parent
src = base / "src"
out = base / "dist"
build = base / "build"
ico = src / "nodescope.ico"
# Some Python distributions use a deny-list in their standard library's ssl module.
extra = Path(sysconfig.get_path("stdlib")) / "codex-rejected-cas.pem"
opts = ["--noconfirm","--onefile","--windowed","--noupx","--name","NodeScope",
        "--icon",str(ico),"--add-data",f"{ico}:.",
        "--workpath",str(build),"--specpath",str(build),"--distpath",str(out)]
if extra.is_file():
    opts += ["--add-data",f"{extra}:."]
if __name__=="__main__":
    subprocess.run([sys.executable,"-B","-m","unittest","discover","-s",str(base/"tests")],check=True)
    run(opts+[str(src/"nodescope.py")])
