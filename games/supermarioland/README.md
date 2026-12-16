# Super Mario Land · startup and replay pilots

This experimental pack checks startup, the attract cycle and bounded 1-1
movement and pause. Supply your own original and candidate ROMs. The empty
stub fails behavioural acceptance. Read the [porting guide](PORTING_GUIDE.md)
before choosing a camera, collision map or update schedule.

## Check the setup

Follow the [private workflow](../../docs/WORKFLOW.md) and
[emulator setup](../../docs/TESTING.md). Export `GB_ROM`, `SAMEBOY_LIB`,
`SAMEBOY_BOOT` and `FCEUX_BIN`. From the kit root, check the
[source and target](pack.json) and build the empty stub.

```sh
make doctor GAME=supermarioland DOCTOR_SCOPE=acceptance
make check
make GAME=supermarioland stub
```

To verify startup testing before you have a candidate, bind the stub.

```sh
python3 - <<'PY'
import hashlib, json
from pathlib import Path
rom = Path('build/stub/supermarioland.nes')
binding = dict(interface='hardware/0', pack='supermarioland',
               rom='stub/supermarioland.nes',
               sha256=hashlib.sha256(rom.read_bytes()).hexdigest())
Path('build/stub-startup-sml.json').write_text(json.dumps(binding) + '\n')
PY
make GAME=supermarioland startup-pilot BINDING=build/stub-startup-sml.json
```

Expect a nonzero exit and `missing stable title within 180 frames` on
**both** PPU cores in `report.json`. A timeout, launch error or bad hash
leaves setup unverified. The stub has no gameplay event.

## Test a candidate

Build your own ROM privately. The pack's default build produces only the
stub. Create [hardware and replay bindings](INTERFACE.md) for your ROM.
Gameplay, combined acceptance and opening footage need an additional
SameBoy export that `make doctor` does not check. Verify it before replay.

```sh
python3 - <<'PY'
import ctypes, os
lib = ctypes.CDLL(os.environ['SAMEBOY_LIB'])
getattr(lib, 'GB_set_execution_callback')
print('Execution callback available')
PY
```

If the symbol is missing, use a [library that exports the C API](../../docs/TESTING.md#sameboy-setup).
Startup and attract checks work without that export.

```sh
make GAME=supermarioland startup-pilot BINDING=build/hardware.json
make GAME=supermarioland attract-pilot BINDING=build/hardware.json
make GAME=supermarioland gameplay-pilot BINDING=build/replay.json
make GAME=supermarioland acceptance BINDING=build/replay.json
```

Read `report.json` in the printed directory. Keep reports local. Captures
include candidate copies and original-derived pixels. Use `STARTUP_DIR` for
the standalone startup run or `REPLAY_DIR` for the other commands.

[Requirements](REQUIREMENTS.md) · [Coverage map](requirements.json) ·
[Tests and clips](TESTING.md)
