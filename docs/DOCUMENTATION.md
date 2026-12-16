# Documenting a port

Write for someone who can read NES assembly and has never seen this game.
Start with a path they can follow from an input edge to a displayed frame.
Keep implementation details in the [private tree](WORKFLOW.md#implement-a-game-privately).
Public instructions cover the operator's inputs, the interface and observable checks.

## Reading map

Give each topic one owner. Combine short topics and link to a section instead
of repeating it. Put today's behavior first and keep development history out.

| Topic | What a reader should find |
| --- | --- |
| Onboarding | Prerequisites, a reading order, build and test commands, one trace to follow and one safe edit |
| Systems | Reset, interrupts, update and presentation order, sound clock, camera, data flow and bank changes |
| Memory and banks | Owners of RAM, aliases and their lifetimes, stack rules, mapped windows, PRG and CHR layout |
| Quick reference | One page mapping player names to modules, entry points, data, narrow checks and guides |
| Formats | Layout, units, byte order, bounds, terminator or count, reader and one worked decode from built bytes |
| Game rules | Scoring, interactions and state tables with entry and exit conditions. Distinguish clock ticks, completed updates and video frames. |
| Curiosities | Start with what a player sees. Give the trigger, mechanism, revision and evidence limit. Separate reports still awaiting reproduction. |
| Listening | Driver setup, track assignments, timing and outputs. Link to the shared [listening procedure](LISTENING.md). |

## Glitch policy

Pin the original revision and reproduce each trigger. Decide which logic
quirks to preserve or fix, how to recover from hangs and crashes, and how
to handle hardware effects and slowdown. Record the reason and test. If a
build flag changes behavior, report each build against the pack separately.

## Architecture decision records

Write a short architecture decision record (ADR) when a choice affects play,
consumes a scarce resource or would be expensive to reverse. Aim for one
page per decision in the private tree.

| Field | Question to answer |
|---|---|
| Decision, date and status | What was proposed, accepted or superseded? |
| Context | Which original behavior, requirement or measured limit matters? |
| Alternatives | What does each option cost in player experience, space or time? |
| Consequences | What does the choice preserve, change or leave unresolved? |
| Evidence and review | Which checks support it? What would justify revisiting it? |

Link to the current system description for implementation details. If the
choice changes, link the old and new records in both directions.

## Keep it accurate

- Link to the build report and the command that produces it. Check space
  in each fixed and switchable bank after tables, alignment and vectors.
  For RAM, report the largest contiguous span with stack space reserved
  alongside total free bytes. Check stable constants and example bytes
  against the built image.
- Use tables for lookups. Check links, commands and symbols. Put short
  `Format:` and `Used by:` comments at nontrivial data definitions or in
  their generators. Leave the full grammar on the format page. Follow the
  [comment conventions](ASSEMBLY_STYLE.md#comments-and-data).
- Omit disassembly recovery machinery such as address-label inventories,
  rename ledgers and progress scores. Record the port's choices and
  [evidence limits](TESTING.md#what-a-pass-establishes).

## Cold read

Write questions and a scoring key first. Include a bank trace, a timing
boundary, a new record to decode, the narrow test for one change and a safe
edit. Seal both files by recording their SHA-256 values. Give a fresh reader
only the questions, source and docs. Ask for evidence locations and unknowns.

Score against the unchanged key. Separate wrong answers from facts that need
build artifacts. Fix the smallest gap that explains each miss. Repeat with
another fresh reader and record both results and the sealed hashes.
