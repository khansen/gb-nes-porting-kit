.PHONY: game-build stub acceptance startup-pilot
game-build: stub

stub: build/stub/supermarioland.nes

build/stub/supermarioland.nes: $(GAME_DIR)/supermarioland.asm $(GAME_DIR)/pack.json core/tools/build_stub.py core/tools/nes_target.py
	mkdir -p build/stub
	$(XASM) --pure-binary -o build/stub/supermarioland.payload $<
	$(PYTHON) core/tools/build_stub.py --pack $(GAME_DIR)/pack.json build/stub/supermarioland.payload $@

.PHONY: attract-pilot gameplay-pilot

startup-pilot:
	@test -n "$(BINDING)" || { echo "Specify BINDING as described in $(GAME_DIR)/INTERFACE.md" >&2; exit 1; }
	$(PYTHON) $(GAME_DIR)/tools/startup.py --binding "$(BINDING)" \
	    $(if $(GB_ROM),--gb-rom "$(GB_ROM)") $(if $(FCEUX_BIN),--fceux "$(FCEUX_BIN)") \
	    $(if $(STARTUP_DIR),--output "$(STARTUP_DIR)")

acceptance attract-pilot gameplay-pilot:
	@test -n "$(BINDING)" || { echo "Specify BINDING as described in $(GAME_DIR)/INTERFACE.md" >&2; exit 1; }
	$(PYTHON) $(GAME_DIR)/tools/replay.py $(patsubst %-pilot,%,$@) --binding "$(BINDING)" \
	    $(if $(GB_ROM),--gb-rom "$(GB_ROM)") $(if $(FCEUX_BIN),--fceux "$(FCEUX_BIN)") \
	    $(if $(REPLAY_DIR),--output "$(REPLAY_DIR)")
