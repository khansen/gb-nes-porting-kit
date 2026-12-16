# Replaceable geometric bezel

`assets/template/bezel.json` describes rectangles surrounding the LCD viewport.
The generator supports one viewport and up to 74 patterns. Check the
selected pack's display requirements before using it.

| JSON field | Contract |
| --- | --- |
| `schema` | Version 1 |
| `canvas` | `[256,240]` |
| `viewport` | `[48,32,160,144]` |
| `palette` | Four hexadecimal NES colors; first is backdrop black |
| `body_index` | 3; emitted tile zero is solid body |
| `rectangles` | Ordered half-open `[left,top,right,bottom]` fills, index 0–3 |

Later rectangles overwrite earlier ones outside the LCD. `make bezel` writes
raw planar CHR and a sparse addressed packet fragment. `make verify-bezel`
regenerates both in memory and rejects stale files. A palette edit can
change the displayed pixels while leaving both files identical. Inspect a
rendering and revalidate the whole implementation after replacing the bezel.

The fragment starts with each packet's big-endian PPU destination followed by
flags/count: low six bits are the nonzero count, bit 6 repeats one payload byte,
and bit 7 selects vertical stride 32 instead of stride 1. Otherwise the payload
contains one byte per write. The fragment ends at file length, without a zero
terminator, and never writes the LCD or attribute table. A consuming extractor
may remap tile IDs and re-encode this data for its own renderer.

Generator: [core/tools/generate_bezel.py](../core/tools/generate_bezel.py).
