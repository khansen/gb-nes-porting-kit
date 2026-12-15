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
- Native frame-index agreement, elapsed time, hardware-register behavior and
  recorded audio are different observations. The consoles' frame rates differ,
  so matching frame numbers do not mean equal elapsed time. Correct register
  writes do not show the sound produced, and a matching picture says nothing
  about audio. Audio conformance is not generally implemented.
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

To extend coverage, apply the same method: take expectations from the original,
fix the scenario, declare the comparison contract and its allowances, add
relevant guards and fault controls, and state the new check's coverage and
omissions in the pack.

Each [game](../README.md#games) documents its acceptance command, input binding,
coverage and evidence format. Follow that contract before interpreting a pass.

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
For any impossible combination, record the rule that excludes it.

When fitting to observations, reserve untouched inputs first. Record hashes
for the inputs and freeze the candidate and comparison before opening them.
Keep raw failures. A case used to tune a fix becomes a regression test and
needs a new independent holdout. Change one known observation at a time
to prove that a control fails for the intended reason.

### Hardware playtest

Record the candidate hash, console and region, cartridge, display or capture
path and features that can intercept input or reset. Play through to the
title return. Try reset during play and transitions. Note split stability,
crowded sprite lines and audio balance along with any steps left untried.

## Before calling a port complete

- [ ] Inventory [outputs and gaps](#choosing-the-cases) for state, pixels and audio against the original.
- [ ] Exercise [reachable maxima](#choosing-the-cases), including the last valid value and its neighbors.
- [ ] Take game-wide modes through [every reachable ending](#choosing-the-cases).
- [ ] [Seal holdouts before fitting](#choosing-the-cases) and prove each new comparison catches a deliberate fault.
- [ ] Play the identified build on a [physical console](#hardware-playtest).
- [ ] Compare both drivers with a [listening pair](LISTENING.md).
- [ ] Write a [revision-specific glitch policy](DOCUMENTATION.md#reading-map). Preserve logic quirks, exclude crashes and decide how to handle sound-hardware effects and slowdown.
- [ ] Check [behind-background sprite pixels](#choosing-the-cases), especially with inverted bitplanes.
- [ ] Inspect both [edges of any wider view](FOOTAGE.md#wide-views) for pop-in, early removal and invisible limits.

## Dependency check

Run `make doctor` before setup. It reports installed paths and available versions,
with separate groups for:

- Build/host tools: the running Python, Make, Git and XORcyst's `xasm`. Git is
  needed by the host tests even when the source was downloaded as an archive.
- Acceptance inputs: FCEUX, a loadable SameBoy library with the required exports,
  a DMG boot ROM and, when a game is selected, the original ROM's size and hash.
- Comparison footage: NumPy, `ffmpeg`, `ffprobe` and `zstd`; see
  [comparison footage](FOOTAGE.md).
- Optional source-build tools for the SameBoy recipe below: Clang, RGBDS
  (`rgbasm`, `rgblink`, `rgbgfx`) and `cppp`.

Supply `GAME=<name>` to check the selected pack's original ROM.
- With `DOCTOR_SCOPE=acceptance`, that selection and all acceptance inputs are
  required.
- With `DOCTOR_SCOPE=footage`, the footage tools are required as well.
- Otherwise, missing acceptance, footage and source-build dependencies are
  reported without failing the build-tool check. `XASM`, `FCEUX_BIN`, `SAMEBOY_LIB`, `SAMEBOY_BOOT`
and `GB_ROM` select custom executables and inputs.

Doctor does not install anything or launch emulators. Executable presence and C
exports do not prove Lua support, ABI compatibility, callback behavior or game
correctness; run the selected pack's setup and acceptance checks afterward.
The commands assume a POSIX shell and its basic file utilities.

## Shared hardware observations

`core/tests/hardware_guards.lua` supplies CPU-stack, controller, cartridge-RAM
and OAM observations for game harnesses. It is a library, not a standalone test
suite, and no shipped test runs it. Callers pass the pack target's cartridge
RAM size ([NES targets](TARGETS.md#checks-and-limits)) and use the game's
declared hardware contract; internal queue layouts, DMA page choices and
sprite-layer assignments are not generic requirements.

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
