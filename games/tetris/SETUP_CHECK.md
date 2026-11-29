# Tetris operator setup check

Use this guide in a clean checkout containing only the public files. It checks
the build tools, emulator setup and intended failure of the empty stub.
You do not need a working game implementation.

## Inputs and boundaries

Obtain these separately from the public source:

- The original GB ROM identified by [the pack](pack.json).
- The [verified patched FCEUX build](../../docs/TESTING.md#fceux-for-automation) and the
  SameBoy library/boot ROM described in [testing setup](../../docs/TESTING.md#sameboy-setup).

Keep ROMs and generated output outside tracked source.

## Build and host checks

Install Python 3, Make and [XORcyst](https://github.com/khansen/xorcyst), with
`python3`, `make` and `xasm` available on `PATH`. In a Git clone:

```sh
git status --short
git rev-parse HEAD
make install-hooks
make GAME=tetris
make check
```

Expected: a clean starting tree, installed hooks, an explicitly empty hardware
stub at `build/tetris.nes`, and passing host tests. No original ROM or emulator
is needed for this step. For a source archive, omit the Git commands and hook
installation; the build and host checks still apply.

## Configure external inputs

Supply an existing compatible SameBoy library and boot ROM, or build them
using the [SameBoy setup recipe](../../docs/TESTING.md#sameboy-setup), then set:

```sh
export GB_ROM=/path/to/original.gb
export FCEUX_BIN=/path/to/patched/fceux
export SAMEBOY_LIB=/path/to/libsameboy-capture.dylib
export SAMEBOY_BOOT=/path/to/dmg_boot.bin
make doctor GAME=tetris DOCTOR_SCOPE=acceptance
```

Use your platform's shared library or an existing compatible installation.
`FCEUX_BIN` must select the verified patched executable for this setup check.
Check the remaining inputs before launching an emulator:

```sh
python3 - <<'PY'
import hashlib, json, os, shutil
from pathlib import Path
pack = json.loads(Path('games/tetris/pack.json').read_text())
source = Path(os.environ['GB_ROM']).read_bytes()
assert len(source) == pack['source']['bytes'], 'wrong original ROM size'
assert hashlib.sha256(source).hexdigest() == pack['source']['sha256'], 'wrong original ROM'
assert Path(os.environ['SAMEBOY_BOOT']).is_file(), 'boot ROM missing'
assert shutil.which(os.environ['FCEUX_BIN']), 'FCEUX executable missing'
print('External input checks passed.')
PY
```

## Confirm that the stub fails behaviorally

Create a hardware-only binding to the stub built above:

```sh
python3 - <<'PY'
import hashlib, json
from pathlib import Path
rom = Path('build/stub/tetris.nes').resolve()
binding = dict(interface='hardware/0', pack='tetris', rom=str(rom),
               sha256=hashlib.sha256(rom.read_bytes()).hexdigest())
Path('build/stub-startup.json').write_text(json.dumps(binding, indent=2) + '\n')
PY
make GAME=tetris startup-pilot BINDING=build/stub-startup.json GB_ROM="$GB_ROM" FCEUX_BIN="$FCEUX_BIN"
```

Expected: nonzero exit, a failed startup report, and an emulator assertion
containing `did not reach original` and `copyright`. A missing library, bad ROM
digest, timeout or launch error does not demonstrate behavioral rejection.
The stub has no gameplay events; do not invent them to satisfy replay validation.

## Continue with your implementation

A setup check succeeds when the tools work and the stub reaches its intended
behavioral failure. It is not game acceptance. Start implementing from the
[game README](README.md#start-an-implementation); when your candidate supports
the [replay interface](INTERFACE.md#gameplay-replay-pilot), run the
[basic gate](TESTING.md#basic-gate).

Keep reports and captures local. If a step fails because a tool or input is
missing, resolve that setup error before interpreting behavioral results.
