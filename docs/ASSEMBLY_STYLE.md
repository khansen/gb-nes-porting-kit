# Assembly conventions

This guide applies to every game implementation. Follow it when writing new
routines and changing existing assembly. It follows the public
[NESrev assembly conventions](https://github.com/khansen/nesrev/blob/master/agent_playbook/ASM_STYLE.md).

## Names and structure

Use uppercase instruction mnemonics and directives. Use canonical hardware,
input and OAM names, and constants that belong to their consumer's semantic
domain. State IDs, scene IDs, flags, tile IDs and song IDs are distinct even
when values happen to coincide. If one load intentionally feeds different
domains, explain the relationship at each store and enforce it with assembler
assertions; otherwise use separate loads.

Pointers name their low/high bytes consistently. Lookup names end in `Table`;
split pointer tables use `PtrLoTable` / `PtrHiTable`, with symbolic targets.
Derive bounds from table ends or storage extents. Fixed-stride data is formatted
by record, and field walks identify the field reached by an increment. Use
named fields and offsets instead of magic numbers.

Use local lower-camel labels for routine-internal control flow; backward loop
targets begin with `loop`. Keep a global label only for a real external caller,
shared scope boundary or test/timing hook. Timing padding and deliberate
unconditional branches need truthful intent, not placeholder labels.

## Comments and data

Names and code structure should carry obvious meaning. Comments preserve
non-obvious ownership, entry/exit contracts, alias lifetimes, hardware timing
or source behavior. Do not narrate instructions or repeat raw RAM addresses.
Verify caller-dependent claims against callers.

Document nontrivial streams and tables with their format and consumer. Each
format's owning document should explain its fields, bounds, terminators and
malformed-data behavior. Keep those details alongside the implementation or
interface that owns them.

## Examples and further reading

- [Capturing NES hardware semantics](https://github.com/khansen/nesrev/blob/master/articles/reverse-engineering-nes-games.md#capturing-nes-hardware-semantics)
  illustrates register and flag names, register shadows and named OAM fields.
- [Similarities across games](https://github.com/khansen/nesrev/blob/master/articles/reverse-engineering-nes-games.md#similarities-across-games)
  describes recurring dispatch, PPU stream, object and audio patterns.
- [khansen/nesdev](https://github.com/khansen/nesdev) contains XORcyst projects.
  For a concrete example, see the
  [Welcome to Paradise build](https://github.com/khansen/nesdev/blob/main/music/welcome-to-paradise/Makefile),
  its [PPU buffer module](https://github.com/khansen/nesdev/blob/main/music/welcome-to-paradise/src/common/ppubuffer.asm)
  and [header](https://github.com/khansen/nesdev/blob/main/music/welcome-to-paradise/src/common/ppubuffer.h).
  These demonstrate separate assembly units, exported interfaces and
  `.dataseg` storage declarations.

These are optional implementation references. Apply this guide's naming and
formatting conventions to code written here; module layout, storage allocation
and renderer architecture remain implementation choices.

## PPU update streams

A PPU packet describes a destination, write count, control flags and payload;
a stream groups several packets. Static streams can describe screen content in
ROM. Dynamic streams let game logic prepare scattered video updates in RAM
while rendering continues, then publish the completed buffer for an NMI handler
to consume during VBlank. Preserve pending updates until consumed, and bound
the work to the available VBlank time; larger loads can use rendering-off periods.

See [PPU packets and streams](https://github.com/khansen/nesrev/blob/master/articles/reverse-engineering-nes-games.md#ppu-packets-and-streams)
for an illustrated format and producer/consumer explanation. Choose and document
your own capacity, termination and buffer-ownership rules. The optional
[bezel fragment](BEZEL.md) has its own format and ends at file length; it is not
a zero-terminated stream ready to pass unchanged to every renderer.

## Review

Mechanical checks can catch syntax, naming and formatting violations. They
cannot establish whether a constant belongs to its domain, whether an arbitrary
byte table contains pointers, or whether a comment is true. Composite offsets,
indirect expressions, aliases and ownership still require semantic review.

Keep implementation-specific checker commands, exceptions and migration notes
with the private project. Functional tests and byte identity do not establish
style conformance.
