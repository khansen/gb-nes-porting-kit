# Super Mario Land · startup gate

This experimental pack checks a candidate from power-on or reset through
the stable title. Supply your own original GB ROM and candidate NES ROM.
The included assembly builds an empty cartridge that fails the title check.

1. Set up [the tools and emulators](../../docs/TESTING.md). Export
   `GB_ROM`, `SAMEBOY_LIB`, `SAMEBOY_BOOT` and `FCEUX_BIN`. Check the
   [supported source and target](pack.json).
2. From the kit root, run `make check` for host tests. To check the
   assembler and cartridge packaging, run `make GAME=supermarioland stub`.
   The output is `build/stub/supermarioland.nes`.
3. Prepare a local [hardware binding](INTERFACE.md) for your candidate.
   Run the following from the kit root.

```sh
make GAME=supermarioland startup-pilot BINDING=/absolute/path/to/candidate.json
```

Read the printed directory's `report.json` and the two `trace.log` files.
Keep runs local. Each run includes copies of the candidate and expected pixels.
Set `STARTUP_DIR` to place runs outside the default `games/supermarioland/build/startup`.

A pass covers the [startup requirements](REQUIREMENTS.md) only.
Gameplay, sound, demos, later resets and console behavior remain untested.
