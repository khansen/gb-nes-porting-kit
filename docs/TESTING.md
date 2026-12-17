# Testing and emulator setup

`make check` runs host tests for the tooling, including publication hooks in
disposable repositories and source-archive checks. It needs no original ROM
or emulator.

[GitHub CI](../.github/workflows/ci.yml) runs the dependency check, host tests
and game stub builds on Linux and macOS. It builds a verified XORcyst release
without original ROMs or emulator inputs; it does not run game acceptance.

## How acceptance testing works

Acceptance testing checks whether a candidate NES ROM behaves like the original
Game Boy game in the situations a game pack defines. The candidate is a black
box: apart from any semantic events in the pack's interface, the harness needs
no knowledge of its source, symbols or RAM layout.

```text
    original ROM                  scenario:                 candidate ROM
          |                   controller input,                   |
          |                   semantic choices                    |
          v                           |                           v
       SameBoy <----------------------+-----------------------> FCEUX
  runs the original                                      runs the candidate
          |                                              |                |
          v                                              v                v
expected observations                           actual observations   hardware
          |                                              |             guards
          +----------------------> compare <-------------+                |
                         under the declared contract                      |
                                      |                                   |
                                      v                                   v
                  report: fingerprints, scenarios, fault controls, outcomes
```

1. **Inputs.** The operator supplies an original ROM and a candidate NES ROM.
   The harness verifies both identities before starting an emulator.
2. **Pack contract.** The game pack declares the supported original ROM, target
   hardware, observable requirements, test interface and each gate's coverage.
3. **Execution.** SameBoy runs the original game to obtain expected behavior.
   FCEUX runs the candidate.
4. **Scenarios.** Both machines receive corresponding controller input and,
   where the pack's interface supports it, the same semantic choices, such as
   outcomes normally left to a random generator, for deterministic replay.
   Scenarios are fixed before the candidate runs, so it cannot steer its input.
5. **Comparison.** Observations are compared under the pack's declared
   alignment, shade mapping, loading allowances and other adaptations. In the
   observations a gate compares, any other difference fails.
6. **Hardware guards.** Guards watch bus activity, such as video-memory writes
   during rendering or access to memory the target lacks, independently of the
   picture: an emulator can show a correct frame from code that breaks a
   hardware rule. See the [shared observations](#shared-hardware-observations)
   and the pack's interface for the guards each gate applies.
7. **Fault controls.** Where a gate defines them, deliberately faulty runs,
   such as a changed choice, a dropped input or a shifted expectation, test
   whether the checks detect the errors they claim to detect. A control counts
   only when the targeted comparison fails.
8. **Reports.** Each run writes new evidence that fingerprints its inputs and
   tools, names its scenarios and records each outcome, so results can be
   reproduced. Missing cases, inputs that change during the run and earlier
   reports cannot count as a new pass; see the
   [framework requirements](../REQUIREMENTS.md). Reports, screenshots and
   recordings stay local.

### What a pass establishes

- Host tests, CI and stub builds validate the tooling. They do not establish
  game correctness.
- Expected behavior must be independent of the candidate. A converter and a
  test renderer built on the same misunderstanding can agree on the same wrong
  coordinate or palette, and their comparison passes. Expectations therefore
  come from the original program's actual output, not from the candidate's
  data, RAM or assumptions.
- Deterministic replay checks how the candidate responds to a given outcome.
  Whether its own random choices are suitably distributed needs separate,
  unforced runs; feeding one generator to both machines is not an independent
  distribution check.
- Read frame counts against the [timing goal](#timing-goals). Matching
  pictures say nothing about audio. Check the pack for audio coverage.
- Initial alignment and allowed loading differences are explicit contracts,
  declared with their bounds before the run. They are not permission to search
  for a matching frame after a failure.
- A timeout or emulator launch failure is an infrastructure failure. The run
  fails, but nothing has detected a behavioral fault.
- A pass covers the scenarios and assertions actually run, at that interface
  version. It is not proof of whole-game equivalence.
- Two PPU cores in one emulator are not independent emulator validation.
  Listening and physical-hardware checks remain separate.

### Division of responsibility

- `core/` holds reusable emulator adapters, tools and hardware observations.
- `games/<game>/` holds one game's requirements, bindings, scenarios,
  comparisons and acceptance rules. Runners belong to the pack, which has only
  the kinds of tests it documents; there is no universal pipeline.
- The operator's implementation chooses its own architecture. Optional private
  tests under `games/<game>/reference/` supplement the public gate but do not
  replace it; see the [workflow](WORKFLOW.md).

Each [game](../README.md#games) documents its acceptance command, input binding,
coverage and evidence format. Follow that contract before interpreting a pass.

### Reading a coverage map

Use `covered` only when public checks exercise the full stated requirement
and a deliberate fault tests each comparison. Use `partial` when a part
remains unverified and name the gap in `observation`. `not-covered` means
there is no public check. `manual` needs separate judgment. To compare
packs, read the setups and observations. Row counts depend on how each
pack divides its requirements.

### Oracles and observations

An oracle supplies the expected result. State, pixels and sound are ways
to observe a result. Use the original for game behavior and the pack's
rules for deliberate adaptations. Pair a decision with its consequence
on the same input wherever possible.

| Observation | What to check | What can still go wrong |
|---|---|---|
| Game state in a private test | Position, contact, timer or score after an update | A solid object can be invisible. |
| Controller input and declared events | Button edges, accepted choices and update counts | A supplied button may go unread. A counted update may do the wrong thing. |
| Displayed pixels | Visibility, overlap and the first changed picture | A queued press or timer can differ behind the same picture. |
| Hardware activity | Video writes and DMA against hardware deadlines | A safe transfer can draw the wrong picture. |
| Audio registers and recorded sound | Trigger, audible onset, pitch and release | A correct request can sound wrong. Listen for balance and timbre. |

Combine observations where a failure could pass one check. For example,
pair a private collision check with a pixel comparison showing the object
at contact. Public checks use the published interface and hardware
observations. If a decision is hidden, try a follow-up action that reveals it.

### Timing goals

The CPUs take different amounts of time to do the same work. A timer can
tick between two reads in one update, or a write can miss the row being
drawn. The displays also refresh at different rates. Decide which outcomes
matter for each scene before choosing whether to reproduce slowdown.

| Match | Useful for | Tradeoff |
|---|---|---|
| Completed updates | Movement, collisions and score | Skipping a stall can shorten the time available to press a button. |
| Displayed frames, including repeats | Input latency and animation | Equal frame counts can take different amounts of real time. |
| Elapsed time | Countdowns, music and scrolling speed | Rate corrections can introduce uneven motion. |
| Intra-frame timing | A scanline split or a decision across a timer tick | Reproducing the order can use CPU time and constrain interrupt handling. |

State the anchor, unit and tolerance before the run. Try the same action
just before and after the boundary in both quiet and busy scenes. Keep
the input timeline and repeated pictures when comparing completed updates.
The port can use a different instruction schedule while meeting the required
outcomes and NES hardware deadlines.

### Choosing the cases

For each output, record what the original supplies, what is compared and
what remains unobserved. A position trace can miss an invisible sprite.
The NES [priority decision](https://www.nesdev.org/wiki/PPU_rendering)
uses the background pattern's zero value. Inverting both bitplanes can
exchange zero and three even if a palette change restores the visible
colors. Compare a rear-priority sprite over both transparent and opaque
pixels after conversion.

Find the highest reachable jump or busiest frame from the rules and
inputs. Check both sides of each boundary, including wraparound. Test
each persistent mode at victory, timeout, death and return to title.
For any impossible combination, record the rule that excludes it. Label
synthetic stress cases separately from states reached through play.

When fitting to observations, reserve untouched inputs first. Record hashes
for the inputs and freeze the candidate and comparison before opening them.
Keep raw failures. A case used to tune a fix becomes a regression test and
needs a new independent holdout. Change one known observation at a time
to prove that a control fails for the intended reason. Test valid variants
at both ends of an allowed range as well as cases just outside it.

Check what sorting, filtering or collapsing repeats could hide. Preserve
order and duration where they matter. Declare the last input, any neutral
tail and the success condition. Running out of input does not establish
completion. Keep the first mismatch even if the endpoint agrees.

### Reviewing a pack

Record evidence or an open item for each question before describing an
interface as stable.

- [ ] Does the setup check reach the expected behavioral failure on the stub?
- [ ] Which hardware guards run during startup, play and Reset from play?
- [ ] Which comparisons catch faults in emulation? Which rely on altered recordings?
- [ ] Do valid alternatives pass at both ends of every allowed range?
- [ ] Can another operator reproduce the run from its invocation, inputs and tool versions?
- [ ] Do [coverage labels](#reading-a-coverage-map) reflect omissions? Are strict diagnostics reported alongside the gate?
- [ ] Can a new implementer reach startup and one playable route using only the public kit and their own original ROM?

For the last check, record any step that needed private knowledge or ruled
out a valid design. Before expanding a gate, measure the cost of generating
expectations and running each case. If a change allows new alignment points,
review the replay interface version as well as the gate version.

### Hardware playtest

Record the candidate hash, console and region, cartridge, display or capture
path and features that can intercept input or reset. Play through to the
title return. Try reset during play and transitions. Note split stability,
crowded sprite lines and audio balance along with any steps left untried.

## Before calling a port complete

- [ ] Inventory [outputs and gaps](#oracles-and-observations) for state, pixels and audio against the original.
- [ ] Exercise [reachable maxima](#choosing-the-cases), including the last valid value and its neighbors.
- [ ] Take game-wide modes through [every reachable ending](#choosing-the-cases).
- [ ] [Seal holdouts before fitting](#choosing-the-cases) and prove each new comparison catches a deliberate fault.
- [ ] Play the identified build on a [physical console](#hardware-playtest).
- [ ] Record the result on an independent emulator for the same build, or mark it open.
- [ ] Compare both drivers with a [listening pair](LISTENING.md).
- [ ] Check the [glitch policy](DOCUMENTATION.md#glitch-policy) against the selected revision.
- [ ] Check [behind-background sprite pixels](#choosing-the-cases), especially with inverted bitplanes.
- [ ] Inspect both [edges of any wider view](FOOTAGE.md#wide-views) for pop-in, early removal and invisible limits.

## Dependency check

Run `make doctor` before setup. It reports installed paths and available versions,
with separate groups for:

- Build/host tools: the running Python, Make, Git and XORcyst's `xasm`. Git is
  needed by the host tests even when the source was downloaded as an archive.
- Acceptance needs FCEUX, a loadable SameBoy library with the shared exports,
  a DMG boot ROM and the selected original ROM's size and hash. The doctor
  also checks `GB_set_execution_callback` when the selected pack sets
  `requires_execution_callback` in `acceptance.json`.
- Comparison footage: NumPy, `ffmpeg`, `ffprobe` and `zstd`; see
  [comparison footage](FOOTAGE.md).
- Optional source-build tools for the SameBoy recipe below: Clang, RGBDS
  (`rgbasm`, `rgblink`, `rgbgfx`) and `cppp`.

Supply `GAME=<name>` to check the selected pack's original ROM.
- With `DOCTOR_SCOPE=acceptance`, that selection and all acceptance inputs are
  required.
- With `DOCTOR_SCOPE=footage`, the footage tools are required as well.
- Otherwise, missing acceptance, footage and source-build dependencies are
  reported without failing the build-tool check.

`XASM`, `FCEUX_BIN`, `SAMEBOY_LIB`, `SAMEBOY_BOOT` and `GB_ROM` select custom
executables and inputs. Check the selected game's README for additional
callbacks. Doctor does not install anything or launch emulators.
Executable presence and C exports do not prove Lua support, ABI compatibility,
callback behavior or game correctness. Run the selected pack's setup and
acceptance checks afterward.
The commands assume a POSIX shell and its basic file utilities.

## Shared hardware observations

`core/tests/hardware_guards.lua` supplies CPU-stack, controller, cartridge-RAM
and OAM observations for game harnesses. It is a library, not a standalone test
suite, and no shipped test runs it. Callers pass the pack target's cartridge
RAM size ([NES targets](TARGETS.md#checks-and-limits)) and use the game's
declared hardware contract; internal queue layouts, DMA page choices and
sprite-layer assignments are not generic requirements.

### Replay hardware guards

For the two NTSC packs without cartridge RAM, [replay_guards.lua](../core/tests/replay_guards.lua)
observes accesses to $6000–$7FFF, writes to PPUMASK and PPUDATA including
mirrors, and OAM DMA. With either rendering plane enabled, PPUDATA writes
must occur in VBlank and DMA must fit there. FCEUX calls the $4014 write
hook after charging 512 CPU cycles for the transfer. The guard subtracts
those cycles to estimate the start of DMA, then reserves 514 CPU
cycles for DMA and an eight-cycle margin before rendering.

Both startup and replay checks use [the NTSC clock](../core/tests/ntsc_vblank.lua).
It accounts for the different frame callback positions on the two PPU cores.
If a transfer delays the callback, the clock uses the preceding frame to
bound the delay and shortens the remaining window. Without a reliable
preceding timestamp it reserves the full 512 cycles. This estimate can
reject transfers close to the deadline.

Load the guard before registering driver hooks. FCEUX keeps one callback
per address and access type. The guard rejects later registrations or
clears that overlap its observations, including ranges and aliases. It
also reserves the before-frame callback. Use integer addresses and
lengths within the CPU address space. Register other observations
through the functions available after the guard loads.

A successful replay logs `GUARDS` with its core, frame callback count,
PPUDATA writes and DMA count. Replays from power must observe at least
one frame callback and one PPUDATA write. A game can update OAM without
DMA. With `FCEUX_BIN` set, `make check` exercises mirrored writes, DMA,
cartridge RAM and conflicting hooks on a synthetic NROM program on both
cores.

Forced blank permits transfers. These checks leave scroll and mask changes
available for split screens. They do not validate every PPU register write,
exercise Reset during play or prove safety outside the recorded paths.

## SameBoy setup

The harness has been tested with SameBoy v1.0.3 at
[`208ba4afabffab9edde416f2dbb8ae459e34adb8`](https://github.com/LIJI32/SameBoy/tree/208ba4afabffab9edde416f2dbb8ae459e34adb8).
This is a tested baseline, not an exact-version requirement. Other builds may
work if their C API and callback behavior remain compatible with the adapters.

The harness calls SameBoy in-process through Python's `ctypes`, so it needs a
shared library exporting the required C functions and a DMG boot ROM. A GUI
executable alone is insufficient. Set `SAMEBOY_LIB` and `SAMEBOY_BOOT` to an
existing compatible build, or use the macOS recipe below. The export check
(`python3 core/tools/check_sameboy.py`) is preliminary, not a compatibility test.

For this source-build recipe, install **Xcode Command Line Tools** (Clang and
the macOS SDK), Make, Git and **RGBDS**; see the
[upstream build dependencies](https://github.com/LIJI32/SameBoy/tree/208ba4afabffab9edde416f2dbb8ae459e34adb8#compilation).
RGBDS builds the boot ROMs. **cppp** is only needed to generate correct C headers;
the harness loads the library directly and does not use those headers. These
source-build tools are unnecessary when supplying an existing library and boot
ROM. The NES stub uses XORcyst.

The relink command exports the C API from the upstream static library. It changes
library packaging, not SameBoy's emulation code; it addresses missing exports
observed with the tested macOS shared-library target.

```sh
git clone --depth 1 --branch v1.0.3 https://github.com/LIJI32/SameBoy.git build/sameboy-src
make -C build/sameboy-src -j4 lib bootroms CONF=release
clang -dynamiclib -flto build/sameboy-src/build/lib/libsameboy.a \
  -Wl,-all_load -o build/sameboy-src/build/lib/libsameboy-capture.dylib
export SAMEBOY_LIB="$PWD/build/sameboy-src/build/lib/libsameboy-capture.dylib"
export SAMEBOY_BOOT="$PWD/build/sameboy-src/build/bin/BootROMs/dmg_boot.bin"
python3 core/tools/check_sameboy.py
```

For other platforms, use the upstream platform-specific library build and set
the same environment variables. An export check passing does not establish
that an untested emulator build produces equivalent results. Acceptance reports
fingerprint the actual library and boot ROM supplied to each run.

## FCEUX for automation

The tested emulator is FCEUX 2.8.0 with the patches in `core/fceux/`, on macOS
ARM64. Build it with:

```sh
python3 core/tools/build_fceux.py
export FCEUX_BIN="$PWD/build/fceux/build/src/fceux.app/Contents/MacOS/fceux"
```

**What the script does:**
- clones upstream FCEUX into `build/fceux/source`;
- checks out commit `c40fcf6319cf5e03cf39e4295e553045e695c22c` (release 2.8.0).
  It uses the commit rather than the tag, because release tags have moved;
- applies each patch once, and refuses another commit or unrelated local changes;
- builds with CMake;
- prints the executable's path and SHA-256, and records both in
  `build/fceux/build/kit-build.json`.

The script builds under `build/`; it never installs FCEUX or replaces another
installation.

**Prerequisites:** Git, CMake, a C++ compiler, Qt 6 and SDL2.
- On macOS, install them with Homebrew; the script passes Homebrew's prefix to CMake.
- `--cmake`, `--prefix-path`, `--source` and `--build` change the defaults.
- Other platforms are untested.

| Patch | Purpose |
| --- | --- |
| `0001-lua-wav-recording.patch` | Adds `sound.recordwav(path)` and `sound.stopwav()` to Lua. They start and stop FCEUX's existing WAV writer; emulation is unchanged. Recording footage needs them. |
| `0002-qt-emulation-thread-identity.patch` | Fixes a start-up race in the Qt front end. The emulator thread now identifies itself before it takes its first lock. Unpatched, a lock taken before the window is published leaves a pending request that is never released, and emulation stalls after the first frame. This happens most often on an executable's first launch. |

**Selecting a build.** Select the executable with `FCEUX_BIN`. FCEUX embeds
its build time, so every build has its own SHA-256. Reports fingerprint the
executable each run uses. Stock FCEUX and other versions are
untested for these automated checks. A launch failure or timeout is an error,
not a passing or skipped case; the runners do not retry silently.

**Isolation.** Candidate ROMs run in disposable directories. Each directory has
its own home folder, FCEUX configuration directory and Qt settings, with the
language preset. FCEUX 2.8.0 still writes `fceux.cfg` there despite
`--no-config 1`. It is this isolation that keeps the operator's own
configuration untouched.
