# Operator workflow

## Starting a new game

Record these decisions in the private port plan before the first milestone.

- Draw the original viewport inside the NES picture. Mark the status bar and
  bezel. For a wider view, specify where the camera stops, which objects appear
  beyond the original edges and where the player can interact with them.
- Identify the original revision and set a [glitch policy](DOCUMENTATION.md#glitch-policy).
- Check what keeps moving, counting or playing during pause, loading or
  a slow update. If you examine the original code, identify which decisions
  depend on video memory, the current scanline, the divider, VBlank
  counters, timer interrupts or the audio clock.
  Use those observations to [choose timing goals](TESTING.md#timing-goals)
  and record costly tradeoffs in an [architecture decision record](DOCUMENTATION.md#architecture-decision-records).
- Compare power, console Reset, a tapped or held restart chord, game over,
  continue and return to title. Note what survives and when input resumes.
- Schedule a console playtest and a [listening pair](LISTENING.md) from the
  first milestone. Use the [testing checklist](TESTING.md#before-calling-a-port-complete)
  to track what each comparison covers as features land.
- Follow the [documentation guide](DOCUMENTATION.md) as code lands. Store
  evidence outside tracked source and link to it with relative paths. Record
  the build hash and command alongside each result.
- Give each stop rule a measurement, a unit and an explicit tolerance. For
  example, stop if a checkpoint differs by even one completed update. Count
  video frames separately.

### Researching the original

You can infer game rules from controller inputs, displayed pixels and
recorded sound alone. You can also study the Game Boy code, either from
the start or to resolve specific questions. Either way, you can choose
your own NES algorithms. The [game pack](../README.md#games) defines the
required behavior, permitted adaptations, hardware limits and test interface.

For a clean-room approach, decide what the implementer can see. For example,
one person can study the original and pass along a behavioral specification
and test cases. Another writes the NES code without seeing the original
code or disassembly. Record what crossed that boundary, including which
parts of the game pack the implementer saw. Its documentation and test
tools can reveal code addresses and other details of the original program.

| Method | What to investigate |
| --- | --- |
| Black-box experiments | Vary one input or its timing and compare the resulting pictures, sound or response. |
| Selective disassembly | Disassemble relevant routines on demand to understand a rule, a boundary condition or a data format. |
| Execution tracing | Follow a specific input to see which paths run, when hardware is read and how an unidentified region is used. |

Two movement rules can produce the same full jump and disagree on an early
release. With the camera still, hold the jump button for different durations
and measure the character's height in each frame. [Reserve some inputs](TESTING.md#choosing-the-cases)
before fitting your rule. Use them to compare the arc, the landing frame
and the earliest press that starts another jump. In the [recorded audio](LISTENING.md#listen),
compare when the jump sound begins relative to takeoff and how long it lasts.

An existing Game Boy disassembly is optional. If you use one, record its
revision and verify which ROM it describes. Even if it rebuilds the ROM
byte for byte, labels and comments can be wrong and entire regions can
remain unexplained binary data.

Use the original ROM as the authority for game behavior. Record confirmed
findings, evidence and open questions in the private port notes. Keep
external research checkouts and generated disassemblies local and
untracked. The build should work without them.

## Implement a game privately

Use a Git clone and follow the selected [game's instructions](../README.md#games).
Install the hooks and create your private branch:

```sh
make install-hooks
git switch -c implementation
```

Keep authored game code, conversion tools, private tests and implementation notes
under `games/<game>/reference/`. That directory is ignored by default: add only
intended source files explicitly with `git add -f`, never the entire generated
build tree. Leave the public stub unchanged.

The installed hooks block **all pushes** of `implementation` and `private/*`,
including pushes to a private backup repository. This kit provides no backup
push exception; keep a local or filesystem backup of private work. For isolated
work, use a `private/*` branch and worktree, then integrate it into
`implementation` locally. Merge incoming updates from `main` into the private
branch to preserve commit IDs used by reviews and evidence. Never merge
private work into a public branch.

Select a game explicitly with `make GAME=<name>`; there is no default game.
`make check` and `make install-hooks` need no selection.

Verify cached assets against the original, converter, settings and generated
files even when the build appears up to date. The game README defines its
build commands and outputs. Run its public acceptance command against your
candidate and interpret the result within its stated coverage. Private tests
supplement that check.

## Contribute public changes

Start from `main`, not from a private branch. Keep reusable tooling in `core/`
and game-specific requirements, tests and instructions under `games/<game>/`.
Follow [AGENTS.md](../AGENTS.md) and run `make check` before committing.

`publication.json` lists approved public game directories and the exact stub
hashes. Adding a game or changing an approval requires explicit operator
instruction. The hooks inspect the staged content and outgoing history, so
renaming a branch or deleting a private file at its tip does not make that
history publishable.

Hooks are local accident barriers, not a complete copied-code or secrets
scanner. Review the exact content and history before publication. They do not inspect arbitrary source for copied game code.

Source archives support builds and host checks, including path and stub
checks, but contain no Git history to inspect. Use a clone for private development.
