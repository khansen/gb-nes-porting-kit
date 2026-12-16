# NES target profiles

A game pack declares one NES cartridge configuration as the `target` object in
its `pack.json`. The stub build, candidate checks and shared hardware guards
follow that declaration. The pack's requirements state its target; changing a
public pack's target changes its specification.

## Declaration

Every field is required. Sizes are in bytes.

| Field | Values |
| --- | --- |
| `region` | `"NTSC"`. The harness runs FCEUX in NTSC mode. |
| `mapper` | iNES mapper number: `0` (NROM), `1` (MMC1) or `4` (MMC3). |
| `prg_bytes` | PRG-ROM size. |
| `chr_rom_bytes` | CHR-ROM size, or `0` on a CHR-RAM board. |
| `chr_ram_bytes` | `8192` on a CHR-RAM board, otherwise `0`. |
| `cartridge_ram_bytes` | RAM at CPU $6000–$7FFF: `0` or `8192`. |
| `cartridge_ram_battery` | `true` if that RAM is battery-backed. |

| Mapper | PRG-ROM | CHR | Cartridge RAM |
| --- | --- | --- | --- |
| NROM | 16 or 32 KiB | 8 KiB CHR-ROM | None |
| [MMC1](https://www.nesdev.org/wiki/MMC1) | 32–256 KiB | 8–128 KiB CHR-ROM, or 8 KiB CHR-RAM | None, or 8 KiB with or without a battery |
| [MMC3](https://www.nesdev.org/wiki/MMC3) | 32–512 KiB | 8–256 KiB CHR-ROM, or 8 KiB CHR-RAM | None, or 8 KiB with or without a battery |

The table lists the mapper profiles the checks accept, not manufactured
boards; some combinations never shipped on a licensed cartridge. ROM sizes are
powers of two. A target has CHR-ROM or CHR-RAM, not both. These are not
supported: MMC1 boards that bank PRG-ROM or cartridge RAM through the CHR
registers (more than 256 KiB PRG-ROM or 8 KiB RAM), MMC1 boards with unbanked
32 KiB PRG-ROM (NES 2.0 submapper 5), MMC6, other mappers, PAL timing and
four-screen nametables.

## Header

A candidate's 16-byte header must equal the header its target implies, with
two exceptions. Bit 0 of byte 6 is free: it sets NROM's hardwired nametable
mirroring, and MMC1 and MMC3 select mirroring in software. In an NES 2.0 header,
byte 15 (default expansion device) may be 0 (unspecified) or 1 (standard
controllers). No trainer is allowed, and the file must contain exactly the
declared PRG-ROM and CHR-ROM after the header. `core/tools/build_stub.py --pack`
writes the expected header around a stub, with byte 15 set to 1.

- **NROM** uses an [iNES](https://www.nesdev.org/wiki/INES) header: mapper 0,
  no battery, trainer or four-screen bit, and zeros in bytes 7–15.
- **MMC1 and MMC3** use an [NES 2.0](https://www.nesdev.org/wiki/NES_2.0)
  header, because iNES 1.0 cannot reliably declare cartridge RAM or CHR-RAM
  sizes. It has submapper 0, NTSC timing, console type 0 and no miscellaneous
  ROMs. Byte 10 holds 7 (8 KiB) for cartridge RAM: in the low nibble for
  volatile RAM, in the high nibble with a battery. Byte 11 holds 7 for 8 KiB
  CHR-RAM. The battery bit (byte 6, bit 1) is set only with battery-backed RAM.

For example, the stub build writes this header for MMC3 with 128 KiB PRG-ROM,
128 KiB CHR-ROM and 8 KiB volatile cartridge RAM:

```text
4E 45 53 1A 08 10 40 08 00 00 07 00 00 00 00 01
```

## Checks and limits

Before starting an emulator, `core/tools/hardware_interface.py` checks the
header, the file size and the NMI, reset and IRQ vectors. It reads the vectors
from the end of the final PRG-ROM bank, and all three must point into
$8000–$FFF9. The reset vector must also point into the window that holds the
last PRG-ROM bank: from $8000 on NROM, $C000 on MMC1 and $E000 on MMC3. MMC3
maps its last bank there at power-on; MMC1 does so in its fixed-last-bank mode.
The check does not show that a ROM starts from every MMC1 power-on state. NMI
and IRQ handlers may sit in switchable banks; the candidate must map them
before enabling those interrupts.

If the mapper uses separate register selection and data writes, decide
whether interrupt handlers may change the selection between writes.
Test interruption at each step and check the bank mapped when execution resumes.
For a worked comparison of CHR layouts and their costs, see
[background animation](BACKGROUND_ANIMATION.md).

The shared [hardware guards](../core/tests/hardware_guards.lua) take the
target's `cartridge_ram_bytes`. With `0`, any CPU access to $6000–$7FFF fails,
even if the emulator maps RAM there. With `8192`, the range is allowed. A
missing or other value fails at installation and keeps the range guarded. The
guards do not test battery persistence.

A pack for a bank-switched target must address two limits of the current tools:

- A CPU address does not identify a routine in a switchable PRG bank.
  Interfaces that observe execution addresses need those entry points in a
  fixed bank or an explicit bank rule.
- The sprite-clipping guard decodes sprite patterns through the CHR mapping
  current at OAM DMA. CHR bank changes before those sprites are displayed can
  make it inaccurate.

Shipped packs target NROM and MMC3. Host tests check target declarations,
headers, stub packaging and candidate images. See each pack’s testing
instructions for the emulator checks and hardware guards it actually runs.
MMC1 coverage is host-only.
