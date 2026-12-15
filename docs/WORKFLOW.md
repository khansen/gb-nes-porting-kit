# Operator workflow

## Starting a new game

Record these decisions in the private port plan before the first milestone.

- Draw the original viewport inside the NES picture. Mark the status bar and
  bezel. For a wider view, specify where the camera stops, which objects appear
  beyond the original edges and where the player can interact with them.
- Identify the original revision and set a glitch policy. Distinguish logic
  quirks, crashes, sound hardware effects and slowdown.
- Schedule a console playtest and a [listening pair](LISTENING.md) from the
  first milestone. Use the [testing checklist](TESTING.md#before-calling-a-port-complete)
  to track what each comparison covers as features land.
- Follow the [documentation guide](DOCUMENTATION.md) as code lands. Store
  evidence outside tracked source and link to it with relative paths. Record
  the build hash and command alongside each result.
- Give each stop rule a measurement, a unit and an explicit tolerance. For
  example, stop if a checkpoint differs by even one completed update. Count
  video frames separately.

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
`implementation` locally. Rebase private work onto public updates; never merge
it into a public branch.

Select a game explicitly with `make GAME=<name>`; there is no default game.
`make check` and `make install-hooks` need no selection.

The game README defines its build commands and outputs. Run its public
acceptance command against your candidate and interpret the result within its
stated coverage. Private tests supplement that check; they do not replace it.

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
