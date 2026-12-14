# Startup interface

Use `hardware/0`. Store these four fields in a local JSON file.
Replace the hash with the full lowercase SHA-256 of the NES file, including its
header. A relative ROM path is resolved from the binding's directory.

```json
{
  "interface": "hardware/0",
  "pack": "supermarioland",
  "rom": "candidate.nes",
  "sha256": "<64 hex digits>"
}
```

For example, `shasum -a 256 candidate.nes` prints the digest first.
A stale digest, mismatched pack, invalid header, wrong image size or invalid
vectors stops the check before emulation. See [target checks](../../docs/TARGETS.md).

No semantic events or candidate symbols are required. The harness sends no
buttons. It fills all 2 KiB of internal CPU RAM before each cold start and
corrupts PPU storage before console reset. During execution it observes
hardware accesses, cycle counts and rendered palette indices. It never
inspects the candidate's working variables.

`make GAME=supermarioland acceptance` runs the same [startup gate](README.md)
when supplied with `BINDING`. A successful report requires both PPU cores,
all three starts on each, and the [fault controls](REQUIREMENTS.md#controls).
The report records input hashes and the commands used. A preflight failure
may occur before a run directory exists.
