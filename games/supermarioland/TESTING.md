# Reading the pilot results

Start with the [commands](README.md) and [binding](INTERFACE.md).
[Acceptance](acceptance.json) needs one successful result per named case
and PPU core. Both cores run inside FCEUX. A missing result, failed control
or stale input prevents a pass. Read the [coverage map](requirements.json)
using the [shared definitions](../../docs/TESTING.md#reading-a-coverage-map).

[Startup](REQUIREMENTS.md#starts-and-hardware-guards) exercises Reset from
the title and checks rendering initialization. Attract and gameplay also run
the [shared bus checks](../../docs/TESTING.md#replay-hardware-guards). The
gameplay driver checks MMC3 bank selection for event ownership. Reset
during play remains outside these replays.

## Attract observations

Frames count from 1 at power. Both cases use the controller and displayed
palette indices only. The original ROM supplies the patches at run time.
The 16×8 title patch starts at original (48,32) and NES (96,80). The
24×8 level label starts at (96,8) and (144,56). Eight samples after the
label appears, compare 32×24 of terrain at (0,112) and (0,160).

| Case | Buttons and end | Required observations |
|---|---|---|
| attract-cycle | None through 6,900 | Four titles alternating with 1-1, 1-2, 3-3, 1-1. Three complete demos. |
| attract-start | Hold Start for three frames at 820 and 900, then A for six at 946. End at 980. | First demo interrupted, second title, 1-1 label. Compare the 32×16 patch above the player with and without A. |

The first title starts by frame 180. Idle holds last 640 or 641 pictures,
allowing one presentation boundary. Allow 0–24 blank or transition samples
into play and 0–16 on return. A complete demo keeps its label for
1,280–1,312 pictures, a bounded interval around the original 1,293.
Start ends the first demo at 820–824, returns to title by 836 and leaves
it at 900–904. Require the final label through EOF for at least 40 pictures.
Compare the patch exactly with the original at samples 940, 950, 958,
964 and 978. The original must change between 940 and 958. A second run
on both machines omits A and requires the patch to stay still at all five
samples. This tests the visible response at those points. The full jump
and each demo move remain outside the comparison.

## 1-1 observations

The Start request begins at power-on sample 420. The first play entry
at 421–452 sets offset zero independently on each machine. From there
require one [play event](INTERFACE.md#replay-binding) per video sample
through the endpoint. Keep all repeats. Never slide a comparison after
a discrepancy. Each button triple in the manifest gives
the first offset, duration and mask. Unlisted samples are neutral. Right
is 1, A is 16 and Start is 128.

Start remains held through sample 422 or the entry sample, whichever
comes first. A play entry at 421 or 422 therefore includes Start. The
first offset after entry uses the manifest's gameplay input.

| Case | Stimulus | Last offset |
|---|---|---:|
| opening-jump | Walk four samples from 12. Hold A eight from 30. | 76 |
| pause-resume | Hold Start six from 20. Try Right five from 35. Press Start three from 85. Hold A eight from 95. | 141 |

Compare the 160×16 HUD at (48,48) and the 56×40 field at (24,144)
against original (0,0) and (24,96). Compare at offset 6, four samples
before A, 6, 9, 17 and 37 after A, and at the endpoint. The original
must show airborne and landed pictures. Check both crops throughout
the pause hold from 22 through 84. Find the original five-letter PAUSE
shape once inside the NES 80×24 lower-right area at (176,168) during
that interval. Require its absence at the other checkpoints. These are
7 of 77 samples for the jump and 70 of 142 for pause and resume. The
first six pictures and the exact frame when PAUSE disappears are unscored.
The report also lists `differing_offsets` for HUD and field crops across
every sample. Differences outside the required samples are diagnostic.

The SameBoy observer uses execution callbacks in fixed ROM on the
specified revision. A loop begins at $0226. Dispatch at $0293 leading to
$0627 identifies platform play. The shooter entry is $2376. After play
has started, a poll at $07DA followed by $0296 without dispatch marks
a paused update. Further visits to the wait at $0296 do not count.
The observer ignores instruction contents. The two timelines preserve
supplied button masks and event counts independently of displayed pixels.
The masks alone cannot establish when the candidate read the controller.

## Evidence and limits

Start with the first failing case in `report.json`. In each replay folder
`samples.tsv` records sample, input mask, events and an invalid-owner flag.
`pixels.bin` holds successive cropped palette-index pictures in
[observer rectangle order](tools/sml_compare.py). Gameplay pictures begin
at the entry sample. During gameplay `selector.tsv` records MMC3 selector writes
by sample, address and value. A close receipt precedes comparison. Keep
a failure even when trying another binding. Run the specific pilot to
investigate it.

The comparator mutates passing records to challenge identity, pixels,
input, missed or duplicate entries, bank ownership and repeated samples.
The [map](requirements.json) distinguishes covered paths from the backlog.
Long shooter runs are outside the gate. No award or clock value is forced.

## Manual quest checks

Compare [E02](REQUIREMENTS.md#e02--second-quest-and-level-select) on
the original and candidate. Clear the game twice from power in one
session. Save a state at each title before a demo starts to repeat trials.

1. Compare 1-1 before and after the first clear. Record the cursor and
   jump over the first Chibibo. Stop just left of the first pipe ahead
   of Mario. Watch the far side for the extra Chibibo and its turn.
   Compare when each enemy appears and when it can hit Mario.
2. After two clears, hold A, release it and tap through a complete cycle.
   Check 1-3 to 2-1 and 4-3 to 1-1. Start a platform level and a shooter
   such as 2-3 separately. Verify the scene and controls as well as the label.
3. Select a level other than 1-1. Let one demo finish and interrupt the
   next with Start. Check the cursor and selection on both returns.
   Release Start and press it again to check which game begins.
4. After each clear, score at least 100,000 points and lose the last life
   past a checkpoint in a later level. On the title, change the displayed
   level with A if available, then save. From that save, press Start on
   each row in separate trials, using Select to switch.
   Check the level, starting position, difficulty, score and credits.
5. From the two-clear title, use frame advance to press A+B+Select+Start
   for one frame, then release. Restore the title and hold for two frames.
   Compare entry into play with the return to the mushroom title. Also
   try the chord in play, while paused and during a demo. Check the cursor
   and response to A against a fresh power-up.

## Manual terrain checks

Compare [terrain changes](PORTING_GUIDE.md#choose-how-to-store-terrain-for-collision-checks)
at the same landmarks on the original and candidate.

- **Shared blocks.** In 3-1, look for two rows of six coins, each above
  blocks before a pipe. Collect the leftmost coin in the first row.
  The second row should still have all six.
- **Slot reuse.** The rightmost coin in the middle row of the next
  three-by-three group is 64 tile columns from that first coin, at the
  same height. In the example window they share a bit. Check that the
  later coin appears and pays out once. For other window sizes, find
  two pickups on the same row one window width apart.
- **Reloads.** In 1-1, hit the question block just right of the first
  pipe Mario can enter. Jump back onto the pipe, press Down and exit
  the underground room. Hit the restored block for another coin.
  Separately, hit the opening question block and lose a life before
  the first checkpoint. Check that the block returns on restart.
- **Contact.** Bump an ordinary brick as small Mario. As Super Mario,
  break a brick and pass through the gap. Hit a block with a coin on
  top. Compare the bounce, solidity and reward count while scrolling.
  Check that a spent question block still supports Mario.

## Footage

Use the [shared capture workflow](../../docs/FOOTAGE.md). Keep separate
output directories for these fixed guides. Replace `FOOTAGE=tools` with
`FOOTAGE=all` to produce local media.

```sh
make GAME=supermarioland footage BINDING=build/hardware.json \
  FOOTAGE_DIR=build/sml-idle FOOTAGE=tools
make GAME=supermarioland footage BINDING=build/replay.json \
  RECIPES=games/supermarioland/footage/opening FOOTAGE_DIR=build/sml-play FOOTAGE=tools
```

The first recipe shows boot, title and the first demonstration. Its fixed
guide aligns the title and later the HUD. The second shows the 1-1 jump
using the left-aligned field. The header remains centered. Treat whole
guide shade counts as descriptive. Use the separate gate crops for a verdict.
