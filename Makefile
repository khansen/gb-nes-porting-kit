PYTHON ?= python3
XASM ?= xasm
DOCTOR_SCOPE ?= tools
.DEFAULT_GOAL := all

AVAILABLE_GAMES := $(patsubst games/%/build.mk,%,$(wildcard games/*/build.mk))
SHARED_GOALS := doctor check install-hooks check-publication check-checkout-publication bezel verify-bezel
REQUESTED_GOALS := $(if $(MAKECMDGOALS),$(MAKECMDGOALS),all)

ifneq ($(filter-out $(SHARED_GOALS),$(REQUESTED_GOALS)),)
ifeq ($(strip $(GAME)),)
$(error Select a game with GAME=<name>. Available games: $(AVAILABLE_GAMES))
endif
endif

FOOTAGE ?= all

ifneq ($(strip $(GAME)),)
ifneq ($(filter $(strip $(GAME)),$(AVAILABLE_GAMES)),$(strip $(GAME)))
$(error Unknown GAME '$(GAME)'. Available games: $(AVAILABLE_GAMES))
endif
ifneq ($(words $(GAME)),1)
$(error GAME must name exactly one game)
endif
GAME_DIR = games/$(strip $(GAME))
include $(GAME_DIR)/build.mk
endif

.PHONY: all doctor check install-hooks check-publication check-checkout-publication bezel verify-bezel
all:
	$(MAKE) game-build

doctor:
	$(PYTHON) core/tools/doctor.py --game "$(GAME)" --xasm "$(XASM)" --scope "$(DOCTOR_SCOPE)"

check-publication:
	$(PYTHON) core/tools/check_publication.py
	$(PYTHON) core/tools/check_reference_boundary.py

check-checkout-publication:
	$(PYTHON) core/tools/check_publication.py --allow-source-archive
	$(PYTHON) core/tools/check_reference_boundary.py --allow-source-archive

check: check-checkout-publication verify-bezel
	PYTHONPATH=core/tools:core/tests $(PYTHON) -m unittest discover -s core/tests -p 'test_*.py'
	@for game in games/*; do \
	  test ! -f "$$game/requirements.json" || $(PYTHON) core/tools/check_requirement_map.py "$$game/requirements.json" || exit 1; \
	  test ! -d "$$game/tests" || PYTHONPATH="core/tools:core/tests:$$game/tools:$$game/tests" $(PYTHON) -m unittest discover -s "$$game/tests" -p 'test_*.py' || exit 1; \
	done

install-hooks:
	$(PYTHON) core/tools/install_hooks.py

bezel:
	$(PYTHON) core/tools/generate_bezel.py

verify-bezel:
	$(PYTHON) core/tools/generate_bezel.py --verify

# Comparison footage for the selected game; see docs/FOOTAGE.md. FOOTAGE is the
# record.py command and its names, for example FOOTAGE=tools or FOOTAGE="check boot".
.PHONY: footage
footage:
	$(foreach v,GB_ROM FCEUX_BIN SAMEBOY_LIB SAMEBOY_BOOT FOOTAGE_DIR,$(if $($(v)),$(v)="$($(v))")) $(PYTHON) \
	  core/tools/footage/record.py --game "$(GAME)" $(if $(BINDING),--binding "$(BINDING)") \
	  $(if $(RECIPES),--recipes "$(RECIPES)") $(FOOTAGE)
