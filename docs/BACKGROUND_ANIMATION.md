# Animating an NES background

Suppose a row of warning lamps blinks in unison. One lamp shares a tile
pattern with a light on the status bar. Should that light blink too?
The answer determines which parts of the picture can share an update.

Start with the operator-supplied Game Boy ROM. Watch two complete cycles,
then pause, scroll a new instance into view and reload the room. Record the
first displayed picture, the interval between changes and what keeps moving
when play stops. Count video frames and completed game updates separately.
See [timing goals](TESTING.md#timing-goals).

## Choose what changes

Check the pack’s [cartridge target](TARGETS.md) first. A nametable cell
selects an 8×8 [pattern](https://www.nesdev.org/wiki/PPU_pattern_tables).
The mapped CHR supplies the pixel indices. The background palette supplies
the colours.

| Method | What changes together | Cost to check |
| --- | --- | --- |
| Switch a CHR-ROM bank | Every pattern fetched through that window | Extra pages for each picture, mapper writes and any displaced graphics |
| Change nametable entries | Just the cells you write | Spare tile IDs, live addresses and VBlank time per cell |
| Swap palette colours | Every pixel using the changed palette entries | Free colours, shared attributes and sprite priority |

On a CHR-RAM target you can also upload a new pattern. A complete tile takes
16 bytes. Budget the source data, transfer time and all users of the slot.

## Switch a CHR bank

If every lamp should blink, give both pictures the same tile ID in two
banks. Keep the other patterns in the window identical. Changing the mapping
selects the other picture without uploading tile data. If the status light
must stay steady, give it a separate ID with identical pixels in both banks.
Check the border, text and other screens that use the same mapping.

### MMC3 CHR inversion

The [MMC3 bank selector](https://www.nesdev.org/wiki/MMC3) assigns two
2 KiB windows to one half of pattern memory and four 1 KiB windows to the
other. With the background at $0000 and 8×8 sprites at $1000, bit 7 of
$8000 chooses the layout.

| Bit 7 | Background | Sprites |
| --- | --- | --- |
| 0 | Two 2 KiB windows | Four 1 KiB windows |
| 1 | Four 1 KiB windows | Two 2 KiB windows |

One 1 KiB page holds 64 tiles. If only one tile changes in a 128-tile
window, a second picture normally needs another 2 KiB pair. With inversion
you can keep the unchanged page mapped and spend just 1 KiB on the alternate.
Now check whether any sprite page must change independently of its partner.
A 2 KiB selection always starts on an even page. Repacking sprites or
duplicating a partner can consume the saving.

Keep the chosen mode bits consistent across bank selections. Test an
interrupt between selector and data writes. Check the resumed mapping and
any scanline split. Freeing pages creates room within the declared target.
Reducing the ROM size also requires a complete layout that fits a smaller
supported size and a corresponding change to the pack specification.

## Change individual cells

Store both pictures as separate tiles. Keep gameplay properties tied to
the terrain so changing a picture cannot change collision. For three
isolated lamps, a direct update needs three tile bytes and three address
pairs. Count the instructions to find and write them, too.

At a horizontal offset of one pixel, a 256-pixel window touches 33 tile
columns. Count both partial edges, any additional prefetched columns and
the old cells that must survive until the new scroll is displayed. Check
the extremes on the actual map. Retire an address before reusing it for
terrain and rebuild the list after a jump to another room.

If a column arrives on the same frame as a blink, write the correct phase
into the column or patch it after the column transfer. If the game misses
an update but the animation clock keeps running, animate the displayed
cells while leaving the pending column alone.

## Swap palette colours

For a lamp with a highlight that moves from left to right, draw the two
positions with indices 1 and 2. Swap their bright and dim colours. The tile
stays fixed. Every other pixel using those entries also swaps colours.
Index 3 can keep the housing a constant colour. To test whether a pair of
pictures fits, label each pixel by its colours in the two frames. Pixels
that need different colour pairs need different indices, and only three
indices are opaque.

In a standard NES [attribute table](https://www.nesdev.org/wiki/PPU_attribute_tables),
each 2×2 tile quadrant selects one background palette. Inspect all four
tiles and every other quadrant using that palette. A neighbour can safely
use an unchanged index. Test a sprite passing behind the lamp, too. A
nonzero pixel painted the backdrop colour still hides a [behind-background
sprite](https://www.nesdev.org/wiki/PPU_sprite_priority). Changing colours
alone cannot create a transparent hole.

## Verify the displayed result

1. Capture consecutive frames at a transition. Follow the actual nametable
   entry through the mapped pattern and palette. Compare the whole picture,
   including the status bar, against the intended changes.
2. Repeat at a nametable seam, on pause and resume, and just after a reload.
   Force a held frame with a new column pending. Check both the held picture
   and the first new one.
3. Combine the busiest change with scrolling, status updates, other
   [PPU transfers](ASSEMBLY_STYLE.md#ppu-update-streams) and sprite DMA.
   Write VRAM during VBlank or with rendering disabled. After palette writes,
   [point the PPU address at $3F00](https://www.nesdev.org/wiki/PPU_registers#Palette_corruption)
   before moving it outside palette memory to avoid palette corruption.
   Restore [scroll](https://www.nesdev.org/wiki/PPU_scrolling) after the last
   address write. Measure through interrupt return and check the split.
4. Record the largest observed cost separately from any bound proved by the
   map or code. Include fixed PRG space and working RAM in the decision.
   The [shared guards](TARGETS.md#checks-and-limits) have limited visibility
   into later CHR changes. Check the pack’s test coverage and keep additional
   measurements with the private port.
