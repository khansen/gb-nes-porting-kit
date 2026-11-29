# Implementing and testing a game

- Read the selected pack's requirements in `games/<game>/REQUIREMENTS.md`.
  Follow the shared [assembly style guide](docs/ASSEMBLY_STYLE.md) while writing code.
- Work on `implementation` or an isolated `private/*` branch for game code. Keep it under
  `games/<game>/reference/`, including private tests and implementation notes.
  Never merge private work into `main`. The installed hooks block all pushes
  of implementation branches; see the workflow for the exact policy.
- Start framework contributions from `main`. Public tests may depend only on
  documented hardware/CPU observations and the published pack interface.
  Do not expose implementation variables, RAM layouts or instruction bytes.
- Write public documentation for an operator starting here. Keep game-specific
  details under `games/<game>/`, give each shared topic one owner and crosslink
  it. Omit development history and redundant explanations. Keep uncertain
  material private until it is needed and reviewed. Describe the present and
  support claims with shipped checks or operator-supplied inputs. State test limits clearly;
  a starting kit is not a complete implementation recipe.
- Install `.githooks` with `make install-hooks` in every clone/worktree. Do not
  bypass them. Pack approvals and exact public stubs are in `publication.json`.
  Adding or changing a pack approval requires explicit operator instruction;
  a task to implement a game does not authorize publishing its pack.
- Supply original ROMs explicitly. Keep original ROMs, extracted assets,
  captures, downloaded references and review reports outside tracked source.
- Run `make check` before committing framework changes. A stub build or host
  test pass is not behavioral game acceptance. Read the pack's status before
  claiming an implementation satisfies its requirements.
- Commits are local. Publishing or configuring a remote requires an explicit
  operator instruction.

See [the operator workflow](docs/WORKFLOW.md) and [testing](docs/TESTING.md).
