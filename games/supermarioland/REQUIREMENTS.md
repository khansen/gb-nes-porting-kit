# Super Mario Land · startup and replay requirements

## Hardware and scope

Use Super Mario Land (World) (Rev 1), revision byte `$01` at `$014C`.
Verify the entire DMG image by size and SHA-256 using [pack.json](pack.json).
The candidate must target an NTSC NES with MMC3, 256 KiB PRG-ROM, 64 KiB
CHR-ROM, no CHR-RAM, no cartridge RAM and no battery. Use a NES 2.0 header.
B01 identifies the source and target. H01 covers starts and hardware guards.
S01 covers the title picture and its controls. The [hardware interface](INTERFACE.md)
requires a ROM binding only. The replay interface also requires one execution
event. The picture and hold rules below apply to startup. A pass covers only
the cases listed in the selected [acceptance manifest](acceptance.json).

## Picture

All coordinates and tile columns start at zero. With no input, take SameBoy
frame 400 and require all four shades and 20 more identical frames.
Map shades from light to dark to NES palette indices `$39 $27 $1C $0F`.
Compare the full 256×240 output using the [checkpoint values](startup.json).

| Region | Required pixels |
|---|---|
| Center | Place the 160×144 image at (48, 48). |
| Left 48 pixels | Repeat the first eight source pixels of each row six times. On source lines 72–79 use tile columns 5, 5, 5, 5, 5, 2. |
| Right 48 pixels | Repeat the last eight source pixels of each row six times. On source lines 72–79 use tile columns 1, 5, 5, 5, 5, 5. |
| Top and bottom | From each outer edge inward, fill 40 lines with `$10`, two with `$00`, two with `$20` and four with `$0F`. |

## Starts and hardware guards

On each FCEUX PPU core, use two power starts with internal RAM byte `i` set to
`(37 × i + seed) mod 256` for seeds 85 and 163. After the second, invert bit
zero at one location in each of the four nametable windows and two palette
entries. Snapshot before writing to account for aliases. Verify all six
changes before soft reset. Require fresh VRAM initialization and rendering
on every start. Reach the exact title within 180 NES frames and hold it for
120 further frames. Startup latency within that window may vary.

- Explicitly disable rendering and MMC3 IRQs before initializing VRAM on
  power-up and reset. Keep IRQs disabled during blanked VRAM writes.
- Enable rendering only in VBlank. With rendering enabled, confine PPUDATA
  writes and the entire OAM DMA to VBlank. The guard allows 514 CPU cycles
  for DMA and leaves eight cycles at the end of the VBlank window.
- Never read or write the cartridge RAM window.

## Controls

Each core must detect a one-pixel change in the center, each extension and
each bezel at the changed coordinate. Synthetic events also challenge the
guard predicates. These checks cover the observed starts. They cannot prove
every byte was initialized, establish RGB color accuracy or establish safe
interrupt handling throughout gameplay.

## A01 · Attract

From an idle title, show 1-1, 1-2 and 3-3 in order and cycle back to 1-1.
Return to the title between demonstrations. Start during a demonstration
must return to the title. A fresh Start from that title must begin ordinary
play.

## V01 · Wide presentation

Keep the title backdrop black (`$0F`). Use the full 256-pixel width for
scrolling levels. The game occupies lines 48–191. Center the 160×16 status
display at (48,48) and scroll the field below it. Keep the status display
and bezel stationary. In a settled underground room or bonus game center
the original scene at (48,48).

During play the universal backdrop, and so the bezel highlight colour,
is the port's choice. An object behind the background must remain visible
over open sky and be hidden by opaque scenery as on the original.

## P01–P02 · Bounded play

Start 1-1 with ordinary controller input. Match the original's movement,
jump arc, landing and status display during the opening (P01).

Start must toggle pause once per fresh press. Keep the player and timer
stopped while paused, show PAUSE near the lower right of the wide field,
remove it on resume and restore movement (P02).

The [opening replay cadence](TESTING.md#1-1-observations) sets no rule
for reproducing slowdown elsewhere in the game.

## Additional coverage

Track scrolling and contacts (P03), rooms (R01), goals (R02), bonus awards
(R03), death and recovery (D01), submarine and flight (F01–F02), bosses
(K01–K02), ending and quest changes (E01–E02) and sound (M01) separately
in the [coverage map](requirements.json). A startup or bounded replay pass
makes no claim about unexercised scenes, complete playthroughs, exact sound
or console behaviour. Report raw timing and outcome differences alongside
any controlled comparisons.

### E02 · Second quest and level select

On the [Rev 1 original](pack.json) the title cursor starts as a mushroom.
Clear the game, wait for THE END to settle and press a button. Mario's
head replaces the mushroom. START now begins the **second quest** (expert
mode). The same twelve levels have extra enemies and obstacles. In 1-1,
a second Chibibo appears shortly after the first. It paces just beyond
the first pipe ahead of Mario and turns back when it reaches that pipe.

Clear the game again without resetting. **Level select** appears beside
START at 1-1. Each fresh A press advances one level, with no repeat on
hold. The order runs 1-1, 1-2, 1-3, 2-1 and so on through 4-3, then wraps
to 1-1. Press Start to play the displayed level in expert mode. A third
clear keeps both unlocks and returns the selection to 1-1.

At Game Over, each full 100,000 points adds one continue credit, up to
nine in total. CONTINUE spends one credit and restarts the lost level
from the beginning. START and CONTINUE both reset the score. Choosing
START or clearing the game discards unused credits.

| Event | Effect on progress |
|---|---|
| Game Over after one clear | With a credit, the cursor defaults to CONTINUE. START begins at 1-1. Both keep expert mode. |
| Game Over with level select | The selector shows the lost level. CONTINUE is hidden. With a credit, press Select to move to the blank row. Pressing Start there restarts the lost level even if A changed the displayed choice. |
| Demonstration | Demos use normal difficulty and preserve unlocks, credits and the continue destination. On return, level select, if unlocked, shows the demo's level. |
| Reset chord or power cycle | A+B+Select+Start during play or pause clears both unlocks, as does power cycling. |

At the title, the game treats a one-frame press of the chord as Start.
If all four buttons are still down on the next update, the new game
immediately resets to the mushroom title and both unlocks are lost.
During a demo, Start ends the demo and the chord does not reset the game.

E02 remains `not-covered` in the [coverage map](requirements.json).
The [manual checks](TESTING.md#manual-quest-checks) are outside acceptance.
