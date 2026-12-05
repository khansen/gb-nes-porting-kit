# Framework requirements

Each approved [game pack](README.md#games) owns its behavioral requirements.

The framework must accept independent implementations through documented
hardware observations and a versioned semantic interface. Each pack declares
one supported [NES target](docs/TARGETS.md); candidates must match it before
emulation. Tests must not require a particular RAM layout, assembly
organization, sprite allocation or instruction sequence. Observable pixels,
sound, input response and reset behavior are the acceptance targets;
implementation diagnostics are optional.

Original ROMs are supplied explicitly and verified by the pack's full identity.
No original ROM, extracted game assets or completed implementation is shipped.
Public pack approval is explicit; unknown packs are rejected by default.
Private implementation content and scan inputs stay off public branches.

Reproducible test results must identify inputs, tools, interface version and
run invocation. Missing prerequisites, skipped required cases or stale results
must not be reported as acceptance. A stub or host-test pass is not game
acceptance. Follow the selected pack's testing status and separate hardware,
independent-emulator and listening gates.
