# Testing and emulator setup

`make check` runs host tests for the tooling, including publication hooks in
disposable repositories and source-archive checks. It needs no original ROM
or emulator. A host-test pass does not establish game correctness.

[GitHub CI](../.github/workflows/ci.yml) runs the dependency check, host tests
and game stub builds on Linux and macOS. It builds a verified XORcyst release
without original ROMs or emulator inputs; it does not run game acceptance.

Each [game](../README.md#games) documents its acceptance command, input binding,
coverage and evidence format. Follow that contract before interpreting a pass.
Screenshots and recordings stay local. Two PPU cores in one emulator are not
independent emulators, and automated checks do not replace listening or hardware
validation.

## Dependency check

Run `make doctor` before setup. It reports installed paths and available versions,
with separate groups for:

- Build/host tools: the running Python, Make, Git and XORcyst's `xasm`. Git is
  needed by the host tests even when the source was downloaded as an archive.
- Acceptance inputs: FCEUX, a loadable SameBoy library with the required exports,
  a DMG boot ROM and, when a game is selected, the original ROM's size and hash.
- Optional source-build tools for the SameBoy recipe below: Clang, RGBDS
  (`rgbasm`, `rgblink`, `rgbgfx`) and `cppp`.

Supply `GAME=<name>` to check the selected pack's original ROM. With
`DOCTOR_SCOPE=acceptance`, that selection and all acceptance inputs are required;
otherwise missing acceptance/source-build dependencies are reported without
failing the build-tool check. `XASM`, `FCEUX_BIN`, `SAMEBOY_LIB`, `SAMEBOY_BOOT`
and `GB_ROM` select custom executables and inputs.

Doctor does not install anything or launch emulators. Executable presence and C
exports do not prove Lua support, ABI compatibility, callback behavior or game
correctness; run the selected pack's setup and acceptance checks afterward.
The commands assume a POSIX shell and its basic file utilities.

## Shared hardware observations

`core/tests/hardware_guards.lua` supplies CPU-stack, controller, cartridge-RAM
and OAM observations for game harnesses. It is a library, not a standalone test
suite. Callers use the game's declared hardware contract; internal queue layouts,
DMA page choices and sprite-layer assignments are not generic requirements.

## SameBoy setup

The harness has been tested with SameBoy v1.0.3 at
[`208ba4afabffab9edde416f2dbb8ae459e34adb8`](https://github.com/LIJI32/SameBoy/tree/208ba4afabffab9edde416f2dbb8ae459e34adb8).
This is a tested baseline, not an exact-version requirement. Other builds may
work if their C API and callback behavior remain compatible with the adapters.

The harness calls SameBoy in-process through Python's `ctypes`, so it needs a
shared library exporting the required C functions and a DMG boot ROM. A GUI
executable alone is insufficient. Set `SAMEBOY_LIB` and `SAMEBOY_BOOT` to an
existing compatible build, or use the macOS recipe below. The export check
(`python3 core/tools/check_sameboy.py`) is preliminary, not a compatibility test.

For this source-build recipe, install **Xcode Command Line Tools** (Clang and
the macOS SDK), Make, Git and **RGBDS**; see the
[upstream build dependencies](https://github.com/LIJI32/SameBoy/tree/208ba4afabffab9edde416f2dbb8ae459e34adb8#compilation).
RGBDS builds the boot ROMs. **cppp** is only needed to generate correct C headers;
the harness loads the library directly and does not use those headers. These
source-build tools are unnecessary when supplying an existing library and boot
ROM. The NES stub uses XORcyst.

The relink command exports the C API from the upstream static library. It changes
library packaging, not SameBoy's emulation code; it addresses missing exports
observed with the tested macOS shared-library target.

```sh
git clone --depth 1 --branch v1.0.3 https://github.com/LIJI32/SameBoy.git build/sameboy-src
make -C build/sameboy-src -j4 lib bootroms CONF=release
clang -dynamiclib -flto build/sameboy-src/build/lib/libsameboy.a \
  -Wl,-all_load -o build/sameboy-src/build/lib/libsameboy-capture.dylib
export SAMEBOY_LIB="$PWD/build/sameboy-src/build/lib/libsameboy-capture.dylib"
export SAMEBOY_BOOT="$PWD/build/sameboy-src/build/bin/BootROMs/dmg_boot.bin"
python3 core/tools/check_sameboy.py
```

For other platforms, use the upstream platform-specific library build and set
the same environment variables. An export check passing does not establish
that an untested emulator build produces equivalent results. Acceptance reports
fingerprint the actual library and boot ROM supplied to each run.

## FCEUX for automation

The tested platform is macOS ARM64 with NESrev's patched FCEUX 2.7.0,
documented in
[NESrev's local-build instructions](https://github.com/khansen/nesrev/blob/master/scripts/patches/fceux/LOCAL_BUILD.md).
Select that executable with `FCEUX_BIN=/path/to/patched/fceux`. It must include
Lua and `emu.getscreenpixel`. The emulator is an external dependency; this
repository does not install or replace it.

Other platforms and stock FCEUX are untested for these automated checks. A launch failure or
timeout is an error, not a passing or skipped case; the runners do not retry
silently. Candidate ROMs run in disposable directories with isolated emulator
configuration.
