#!/usr/bin/env bash
# Build the local scrcpy client. No phone access and no system installation.
set -euo pipefail
root="$(cd -- "$(dirname -- "$0")" && pwd -P)"
sources="${1:-$root/vendor}"
work="$(mktemp -d /tmp/redmi-build.XXXXXXXX)"
trap 'rm -rf -- "$work"' EXIT
jobs="${JOBS:-4}"
export CCACHE_DISABLE=1
python3 - "$root/source-manifest.json" "$sources" "$work" <<'PY'
import hashlib, json, pathlib, shutil, subprocess, sys
manifest, cache, tmp = map(pathlib.Path, sys.argv[1:])
info = json.loads(manifest.read_text())
for name in ("scrcpy", "sdl"):
    source = info[name]
    path = tmp / source["archive"]
    if (cache / path.name).is_file():
        shutil.copyfile(cache / path.name, path)
    else:
        subprocess.run(["curl", "--fail", "--location", "--proto", "=https",
                        "--connect-timeout", "15", "--max-time", "300",
                        "--output", str(path), source["url"]], check=True)
    if hashlib.sha256(path.read_bytes()).hexdigest() != source["sha256"]:
        sys.exit(f"{path.name} SHA-256 校验失败，已中止")
    subprocess.run(["tar", "-xzf", str(path), "-C", str(tmp)], check=True)
PY
cd "$work"
patch --batch --fuzz=0 -d scrcpy-5.1 -p1 < "$root/ime/desktop-ime.patch"
cmake -S SDL3-3.4.22 -B sdl-build -G Ninja -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_INSTALL_PREFIX="$PWD/deps/usr" -DCMAKE_INSTALL_LIBDIR=lib \
  -DSDL_IBUS=ON -DSDL_STATIC=ON -DSDL_SHARED=OFF -DSDL_TEST_LIBRARY=OFF \
  -DSDL_TESTS=OFF -DSDL_EXAMPLES=OFF -DSDL_UNIX_CONSOLE_BUILD=OFF \
  -DSDL_WAYLAND=OFF -DSDL_KMSDRM=OFF -DSDL_HIDAPI=OFF -DSDL_GPU=OFF \
  -DSDL_CAMERA=OFF -DSDL_VULKAN=OFF -DSDL_X11=ON
cmake --build sdl-build -j "$jobs"
cmake --install sdl-build
export PKG_CONFIG_PATH="$PWD/deps/usr/lib/pkgconfig${PKG_CONFIG_PATH:+:$PKG_CONFIG_PATH}"
meson setup client-build scrcpy-5.1 --buildtype=release --prefix=/usr/local \
  -Dcompile_server=false -Dportable=true -Dusb=true
ninja -C client-build -j "$jobs" app/scrcpy
meson install --no-rebuild --destdir "$work/stage" -C client-build
stage/usr/local/bin/scrcpy --version
cc -D_GNU_SOURCE -std=c11 -Iscrcpy-5.1/app/src -Iclient-build/app \
  -Ideps/usr/include "$root/ime/check-ime.c" \
  client-build/app/scrcpy.p/src_{keyboard_sdk,util_intmap}.c.o \
  deps/usr/lib/libSDL3.a -lpthread -lm -ldl -o check-ime
./check-ime
if [[ ${CHECK_IME_WINDOW:-0} == 1 ]]; then
    ./check-ime --window
fi
install -m755 stage/usr/local/bin/scrcpy "$root/ime/scrcpy-ime"
