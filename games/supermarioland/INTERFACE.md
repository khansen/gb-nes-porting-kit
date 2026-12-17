# Candidate interface

Use hardware/0 for startup and attract checks. Use sml-replay/0 for bounded
gameplay and the combined `sml-basic/1` gate. The combined gate requires both
PPU cores and every required case. A hardware-only binding can still run
startup-pilot.

## Hardware binding

Save a local JSON file with exactly the [four keys](interface.json) below.
Paths resolve relative to that file. Replace the example digest with the full
lowercase SHA-256 of the headered image. Use `shasum -a 256 candidate.nes`.

```json
{
  "interface": "hardware/0",
  "pack": "supermarioland",
  "rom": "candidate.nes",
  "sha256": "<64 hex digits>"
}
```

The [target checks](../../docs/TARGETS.md) include size, header and vectors.
The harness rejects stale bindings. Startup initializes hardware memory
patterns before power and corrupts video memory before Reset. Attract uses
only buttons and pictures.

## Replay binding

For a second file change `interface` to `sml-replay/0` and add one member.
Replace the placeholder 57344 with the decimal CPU address of your event.

```json
{
  "interface": "sml-replay/0",
  "pack": "supermarioland",
  "rom": "candidate.nes",
  "sha256": "<64 hex digits>",
  "events": {"play_update": {"pc": 57344}}
}
```

[`play_update`](replay-interface.json) fires once at entry to an accepted
level-play update after physical controller sampling and before applying
the input. The phase determines whether a poll counts.

| Situation | Events |
|---|---|
| Level play, including demos and shooters | One per accepted update |
| Start pauses play, two polls with Start released follow, then Start resumes | Four, even if the picture repeats |
| Play update initiates an exit or death | One for that update |
| Separate pipe transition or death wait, even if buttons are read | Zero |
| Title, loading, tally, bonus, intermission, ending or a video repeat without a poll | Zero |

Only the [bounded 1-1 cases](TESTING.md#1-1-observations) exercise this
binding. Each machine aligns once at its first play entry. There is no
second alignment after a transition in `sml-replay/0`.

Expose a common dispatch entry or fixed trampoline. The observer counts
executions. It reads no working state and neither supplies nor replaces
registers. No symbol file is needed. Use MMC3's fixed $E000–$FFF9 window
or $C000–$DFFF with PRG mode zero for the entire run. For the latter the
observer rejects any mode-one selector write, including mirrored writes.
The PC must belong exclusively to this event. Bus and count checks only
establish ownership on the observed paths. The [opening footage loader](../../docs/FOOTAGE.md#commands)
also requires $C000–$FFF9. Address validation alone leaves selector
ownership at $C000–$DFFF unverified. Run the gameplay pilot to check it.

[Combined acceptance](acceptance.json) derives a hardware binding for the
same candidate. Use the [commands and report paths](README.md) to run
individual gates. A wrong pack, stale hash or missing event fails preflight.
