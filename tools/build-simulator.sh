#!/bin/bash
# Build everything the simulator screenshots and the first-time install need,
# on Apple Silicon without Homebrew:
#   tools/sdl2/                       SDL2 (static), for the simulator
#   src/rockbox/build-sim/rockboxui   Rockbox simulator for the iPod mini 2G,
#                                     with a full install in its simdisk/
#   lang/sim/podmod.lng               menu names matching the simulator build
#   tools/convbdf                     BDF to Rockbox .fnt converter
#   tools/ipodpatcher                 used by install-rockbox.sh
#
# Fetches Rockbox at the commit pinned in firmware/build.sh (first run only)
# and applies both podmod patches. Safe to re-run: finished steps are skipped
# and the simulator is rebuilt incrementally.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
SRC=$ROOT/src/rockbox
COMMIT=$(sed -n 's/^COMMIT=//p' "$ROOT/firmware/build.sh")
SDL_VER=2.32.10
SDL_SHA256=5f5993c530f084535c65a6879e9b26ad441169b3e25d789d83287040a9ca5165
SDL_URL=https://github.com/libsdl-org/SDL/releases/download/release-$SDL_VER
SDL_PREFIX=$ROOT/tools/sdl2
J=$(sysctl -n hw.physicalcpu 2>/dev/null || nproc)
say() { echo "== $*"; }

# Rockbox source with the firmware patch (as firmware/build.sh does it) and
# the simulator patch on top.
if [ ! -d "$SRC" ]; then
  say "fetch Rockbox $COMMIT"
  git clone https://github.com/Rockbox/rockbox.git "$SRC"
  git -C "$SRC" checkout "$COMMIT"
  git -C "$SRC" apply "$ROOT/firmware/podmod-firmware.patch"
fi
if ! git -C "$SRC" apply --reverse --check "$ROOT/simulator/podmod-simulator.patch" 2>/dev/null; then
  say "apply simulator patch"
  git -C "$SRC" apply "$ROOT/simulator/podmod-simulator.patch"
fi

# SDL2, static, into tools/sdl2.
if [ ! -x "$SDL_PREFIX/bin/sdl2-config" ]; then
  D=$ROOT/src/sdl; T=SDL2-$SDL_VER.tar.gz
  mkdir -p "$D"; cd "$D"
  [ -s "$T" ] || { say "download $T"; curl -fL -o "$T.part" "$SDL_URL/$T" && mv "$T.part" "$T"; }
  echo "$SDL_SHA256  $T" | shasum -a 256 -c - >/dev/null || { echo "$D/$T: checksum mismatch"; exit 1; }
  say "build SDL2 $SDL_VER (log: src/sdl/*.log)"
  rm -rf "SDL2-$SDL_VER"; tar xf "$T"; cd "SDL2-$SDL_VER"
  ./configure --prefix="$SDL_PREFIX" --disable-shared --enable-static > ../configure.log 2>&1
  make -j"$J" > ../make.log 2>&1
  make install >> ../make.log 2>&1
fi

# Small host tools from the Rockbox source.
if [ ! -x "$ROOT/tools/convbdf" ]; then
  say "build convbdf"
  cc -O2 -o "$ROOT/tools/convbdf" "$SRC/tools/convbdf.c"
fi
if [ ! -x "$ROOT/tools/ipodpatcher" ]; then
  say "build ipodpatcher"
  make -C "$SRC/utils/ipodpatcher" > /dev/null
  cp "$SRC/utils/ipodpatcher/ipodpatcher" "$ROOT/tools/ipodpatcher"
fi

# Simulator. Apple's clang cannot compile one codec (SID), so build with -k and
# judge success by the simulator binary itself.
B=$SRC/build-sim
mkdir -p "$B"; cd "$B"
export PATH="$SDL_PREFIX/bin:$PATH"
[ -f Makefile ] || ../tools/configure --target=ipodmini2g --type=S < /dev/null > configure.log
# macOS's fortified string.h macros clash with Rockbox's own strlcpy/strlcat.
grep -q '^export GCCOPTS=-U_FORTIFY_SOURCE' Makefile ||
  sed -i '' 's/^export GCCOPTS=/export GCCOPTS=-U_FORTIFY_SOURCE -D_FORTIFY_SOURCE=0 /' Makefile
# Codecs and plugins link with -lgcc, which Apple's toolchain does not have;
# an empty stand-in library satisfies the linker.
if [ ! -f fakelib/libgcc.a ]; then
  mkdir -p fakelib
  echo 'int __podmod_dummy;' > fakelib/d.c
  cc -c fakelib/d.c -o fakelib/d.o
  ar rcs fakelib/libgcc.a fakelib/d.o
fi
export LIBRARY_PATH="$B/fakelib${LIBRARY_PATH:+:$LIBRARY_PATH}"
say "build simulator (log: src/rockbox/build-sim/make.err)"
rm -f rockboxui
# Rockbox's dependency scan mis-files its entries with clang, so make does not
# know which sources need the generated headers. Generate those first; a second
# pass picks up anything that still raced with the bitmap headers.
make "$B/rbversion.h" "$B/lang/lang.h" "$B/lang_enum.h" "$B/lang/max_language_size.h" \
  "$B/sysfont.h" "$B/credits.raw" > gen.out 2> gen.err
make -k -j"$J" > make.out 2> make.err || true
[ -x rockboxui ] || make -k -j"$J" > make.out 2> make.err || true
[ -x rockboxui ] || { grep -E 'error|Error' make.err | head -20; echo "simulator did not build"; exit 1; }
make -k install > inst.out 2> inst.err || true
[ -d simdisk/.rockbox/codecs ] || { tail -20 inst.err; echo "simulator install failed"; exit 1; }

# Language file with the friendlier menu names, matching this simulator build.
L=$ROOT/lang/sim; mkdir -p "$L"
python3 "$ROOT/lang/mklang.py" "$SRC/apps/lang/english.lang" "$L/podmod.lang"
perl "$SRC/tools/updatelang" "$SRC/apps/lang/english.lang" "$L/podmod.lang" "$L/p.tmp" > /dev/null
perl "$SRC/tools/genlang" -e="$SRC/apps/lang/english.lang" \
  -t=ipodmini2g:"$(cat apps/genlang-features)" -i="$(sed -n 's/^Target id: //p' rockbox-info.txt)" \
  -b="$L/podmod.lng" "$L/p.tmp"

ls -l "$B/rockboxui" "$L/podmod.lng" "$ROOT/tools/convbdf" "$ROOT/tools/ipodpatcher"
