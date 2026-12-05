PRIVATE = $(GAME_DIR)/reference

.PHONY: game-build stub acceptance private-check private-acceptance startup-pilot gameplay-pilot
game-build:
	@if test -f $(PRIVATE)/tetris.asm; then $(MAKE) -C $(PRIVATE) port; else $(MAKE) stub; fi
	$(PYTHON) $(GAME_DIR)/tools/publish_build.py

stub: build/stub/tetris.nes
build/stub/tetris.nes: $(GAME_DIR)/tetris.asm $(GAME_DIR)/pack.json core/tools/build_stub.py core/tools/nes_target.py
	mkdir -p build/stub
	$(XASM) --pure-binary -o build/stub/tetris.payload $(GAME_DIR)/tetris.asm
	$(PYTHON) core/tools/build_stub.py --pack $(GAME_DIR)/pack.json build/stub/tetris.payload $@

acceptance:
	@test -n "$(BINDING)" || { echo "Set BINDING to the candidate replay JSON; see $(GAME_DIR)/INTERFACE.md. The stub is not a game." >&2; exit 1; }
	$(PYTHON) $(GAME_DIR)/tools/acceptance.py --binding "$(BINDING)" $(if $(GB_ROM),--gb-rom "$(GB_ROM)") --fceux "$(if $(FCEUX_BIN),$(FCEUX_BIN),fceux)"

private-check private-acceptance:
	@test -f $(PRIVATE)/tetris.asm || { echo "Private implementation checkout required." >&2; exit 1; }
	$(MAKE) -C $(PRIVATE) $(if $(filter private-check,$@),check,acceptance)

startup-pilot:
	@test -n "$(BINDING)" || { echo "Set BINDING to the candidate JSON; see $(GAME_DIR)/INTERFACE.md" >&2; exit 1; }
	$(PYTHON) $(GAME_DIR)/tools/startup_pilot.py --binding "$(BINDING)" $(if $(GB_ROM),--gb-rom "$(GB_ROM)") --fceux "$(if $(FCEUX_BIN),$(FCEUX_BIN),fceux)"

gameplay-pilot:
	@test -n "$(BINDING)" || { echo "Set BINDING to the replay JSON; see $(GAME_DIR)/INTERFACE.md" >&2; exit 1; }
	$(PYTHON) $(GAME_DIR)/tools/gameplay_pilot.py --binding "$(BINDING)" $(if $(GB_ROM),--gb-rom "$(GB_ROM)") --fceux "$(if $(FCEUX_BIN),$(FCEUX_BIN),fceux)"
