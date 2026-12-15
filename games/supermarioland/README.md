# Super Mario Land · startup and replay pilots

This experimental pack checks startup, the attract cycle and bounded 1-1
movement and pause. Supply your own original and candidate ROMs. The empty
stub fails behavioural acceptance.

1. Follow [emulator setup](../../docs/TESTING.md). Set `GB_ROM`, `SAMEBOY_LIB`,
   `SAMEBOY_BOOT` and `FCEUX_BIN`. Check the [source and target](pack.json).
   Replay also needs SameBoy's `GB_set_execution_callback`.
2. Run `make check` for host checks. To exercise the assembler and packaging,
   run `make GAME=supermarioland stub`. This creates
   `build/stub/supermarioland.nes`.
3. Write a local [binding](INTERFACE.md). From the kit root choose a gate.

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
[Tests and clips](TESTING.md) · [Porting guide](PORTING_GUIDE.md)
