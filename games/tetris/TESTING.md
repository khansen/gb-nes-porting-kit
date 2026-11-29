# Tetris requirements and public test design

[requirements.json](requirements.json) maps each obligation to the output that
an independent implementation can expose, its setup method, and candidate
interface events. It is a test design, not completed acceptance evidence.

The map separates automated observations, source/build checks and manual
validation. `not-covered` means no public test covers the requirement; it is not
a delivery commitment. `partial` identifies limited coverage and its omissions.
`manual` requires separate judgment. See [INTERFACE.md](INTERFACE.md) for the
interface versions and compatibility policy.

## Observation rules

- Compare rendered pixels and physical channel output with the original CPU
  running in SameBoy. A port's RAM or its chosen tile IDs cannot supply expected
  behavior.
- Drive menus, gameplay, resets and saved-score browsing through controller
  input. Compare every physical transition frame under explicit alignment and
  blank-frame bounds.
- Override randomness at semantic outcomes for replay. Test natural random
  distributions separately from forced replay; passing the same generator to
  both machines is not an independent distribution check.
- Prefer bounded, verified recordings for rare states. `scenario_candidate`
  marks an unresolved setup need, not permission to seed private RAM. The pilot
  must justify any abstract scenario API.
- Input identity, extraction provenance, reproducible builds and publication
  boundaries need build evidence or source review. Pixels alone cannot establish
  those properties; generated formats and storage organization are private choices.
- Internal routine budgets, codec tests, queue layouts and allocation aliases
  stay in the implementation's private tests. Public timing concerns frame
  progress, video safety and observable input/response behavior.

## Interface candidates

Supported events and binding fields are defined in [INTERFACE.md](INTERFACE.md).
The map's `interface_needs` labels also describe possible future extensions;
those labels do not require operators to add events or expose internal state.

`check_requirement_map.py` checks IDs, required descriptions and evidence-path
boundaries. It does not prove that an observation is sufficient or that a
linked test exercises the whole requirement. Semantic review remains required.

## Startup check

The [experimental ROM-only binding](INTERFACE.md) runs the original CPU in
SameBoy and compares complete rendered NES frames. It is one component of the
basic public acceptance gate. The startup adapter uses the public
controller/frame API; gameplay additionally observes CPU instruction entry
and overrides the accumulator for accepted semantic choices. Neither reads
or writes game RAM. Reports fingerprint the original ROM, boot ROM, library,
input artifacts and candidate ROM.

## Gameplay experiment

[gameplay.lua](tests/gameplay.lua) exercises accepted piece choices, movement,
rotation and gravity for all seven pieces, plus pause/preview/lock and line-clear
replays. Expectations are real original-CPU frames. Setup uses controllers;
there is no scenario injection. The [interface](INTERFACE.md#gameplay-replay-pilot)
defines the fixed initial alignment and two CPU events.

The test fails on transient pixel differences, even if a later frame converges.
Gameplay rows remain partial because bounded replays cannot cover every input
sequence or state.

## Basic gate

`make GAME=tetris acceptance` runs startup and the selected gameplay controls on both cores under
[acceptance.json](acceptance.json). A pass is scoped to `tetris-basic/0`:
startup and selected Type-A replays.
Menus/transitions beyond replay setup, attract mode, Type B, scores, endings,
audio conformance, random distributions and long play are not covered by this
gate.

Every invocation creates new evidence under `build/`, requires all configured
cases, both PPU cores and deliberate fault controls, and rechecks input
fingerprints after the suites. Missing, skipped, failed or stale results cannot
pass. Reports from earlier runs are never reused. Invalid bindings fail before
emulation; later failures produce a failed aggregate report. There are no
automatic retries.

`unpause-lock` remains a strict diagnostic outside the basic gate. Run it with:

```sh
python3 games/tetris/tools/gameplay_pilot.py --binding /path/to/candidate.json \
  --gb-rom /path/to/original.gb --fceux /path/to/patched/fceux --cases unpause-lock
```

The default `make GAME=tetris gameplay-pilot` includes it too. A mismatch returns failure;
it is not converted into a passing pixel comparison or an accepted adaptation.
The source can write locked cells during visible scanlines, so publishing every
lock before rendering is not necessarily equivalent.

The registered pause tapes do not cover every publication boundary. Additional
recordings are needed for source map switches partway through a visible frame
and repeated pauses within one line-clear animation. Those remain exact-output
requirements outside this gate's demonstrated coverage; a full-frame map switch
is not an accepted substitute for a torn source frame. Game-over presentation
also needs its own recording.
