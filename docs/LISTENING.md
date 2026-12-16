# Compare two sound drivers

Use a listening pair to find a pitch bend going the wrong way, a missing
attack, an uneven pulse or a note that rings into the next one. A correct
request ID and a correct note count can hide all four.

## Build locally

1. Build the NES sound driver with its tables and a small entry program.
   Prepare a second entry program for the original driver. Each init routine
   takes a zero-based track index in A, initializes the chip and driver,
   translates the index to a request and returns. Play advances the driver
   once and returns. Supply any needed bank switching and rate conversion.
2. Choose the same order for both request tables. Describe the binary slices
   and addresses in a private JSON file. Keep the layout, programs and output
   under ignored paths. The tool packages bytes supplied by the operator.
   It cannot locate a driver or generate its calling convention.
3. From the kit root, set `GAME` to the pack ID, choose a new output directory
   and supply the original image with `--gb-rom` or `GB_ROM`.

```sh
python3 core/tools/listening.py --pack "games/$GAME/pack.json" \
  --config /path/to/layout.json --gb-rom /path/to/original.gb \
  --out build/listening/take-01
```

Keep the printed SHA-256 values with `driver.nsf`, `driver.gbs` and
`tracks.txt`. The UTF-8 list pairs each **one-based** player number with its
name. Both v1 files start on track 1. Names live in this list because the
headers hold metadata for the whole set.

## Layout

This example describes the [synthetic test programs](../core/tests/test_listening.py).
Paths are relative to the JSON file. All numbers are decimal.

```json
{
  "pack": "demo",
  "title": "Tone",
  "artist": "Test",
  "tracks": ["First", "Second"],
  "nsf": {
    "load": 32768, "init": 32768, "play": 32802,
    "parts": [{"file": "pulse.bin", "at": 0}]
  },
  "gbs": {
    "load": 4096, "init": 4096, "play": 16416, "tac": 7,
    "parts": [
      {"file": "init.bin", "at": 0},
      {"file": "GB_ROM", "offset": 6, "size": 33, "at": 12288}
    ]
  }
}
```

| Field | Meaning |
| --- | --- |
| `pack` | Must equal the pack ID. The original must match its full byte count and SHA-256. Use `GB_ROM` for at least one GBS part. |
| `title`, optional `artist` and `copyright` | Up to 31 printable ASCII characters each, zero-padded to 32 bytes |
| `tracks` | 1–255 nonempty single-line names. The list sets the count. The entry programs determine what plays. |
| `parts` | Read `size` bytes from file `offset` (default start to EOF). Place at `at` bytes after the header, counting from zero. Gaps fill with zero. Overlaps and truncated reads fail. |
| `load`, `init`, `play` | CPU addresses. Entry points must fall on supplied bytes in the initial mapping. |
| [NSF v1](https://www.nesdev.org/wiki/NSF) | NTSC, 128-byte header. Linear load in $8000–$FFFF. Optional `period_us` defaults to 16639. |
| NSF `banks` | Eight 4 KiB page numbers for $8000–$FFFF. Omit or use all zeros for linear loading. For switching, load at $8000 and put page N at N × 4096. Last page zero-padded. |
| [GBS v1](https://fileformats.org/audio/midi-tracker/gbs/) | 112-byte header. Load in $0400–$7FFF. Bank 0 stays fixed. Page 1 starts at $4000, so the example places it at 16384 − 4096. Further 16 KiB pages follow. |
| GBS `stack`, `tma` and `tac` | Defaults $FFFE, 0 and 0 (VBlank). Normal-speed timer control 0–7. Here 7 selects 16,384 Hz with a 256-count period, giving 64 calls/s. |

## Listen

Use players that honor each clock. Disable enhancements, fades and track
advance. Restart each track from silence at comparable volume. Compare the
first attack, pitch movement, sustain, release and loop. Note the player
version, pair hashes, track, channel and time of the first audible difference.

An isolated request cannot establish the in-game trigger, competition for
channels, tempo during loads or the console mix. Check a suspected fault in
gameplay and inspect timed register writes before attributing it to the port.
For a tempo change, compare crossing the threshold during play with entering
the scene already past it. Record the request, first write and audible change.
Noise generation and player emulation can change the sound. See
[limits of a pass](TESTING.md#what-a-pass-establishes).
