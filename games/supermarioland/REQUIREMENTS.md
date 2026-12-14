# Startup requirements

## Hardware and scope

Use the original DMG image identified by size and SHA-256 in [pack.json](pack.json).
The candidate must target an NTSC NES with MMC3, 256 KiB PRG-ROM, 64 KiB
CHR-ROM, no CHR-RAM, no cartridge RAM and no battery. Use a NES 2.0 header.
The [hardware interface](INTERFACE.md) covers only startup.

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
