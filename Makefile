# GNU Make builds for GPLv2-compatible RustyRig workers.
# Upstreams live in ../ext and are never modified by this build.
# Missing sources are cloned once; existing checkouts are preserved.
.DEFAULT_GOAL := all

GIT ?= git
CC ?= cc
CXX ?= c++
AR ?= ar
EXT ?= ext
PREFIX ?= /usr
LIBEXECDIR ?= $(PREFIX)/libexec/rustyrig
MODEMDIR ?= $(LIBEXECDIR)/modems
BUILD_DIR ?= build

CPPFLAGS ?=
CFLAGS ?= -O2 -Wall -Wextra
CXXFLAGS ?= -O2 -Wall -Wextra -std=c++20
LDFLAGS ?=
LDLIBS ?= -lm

FT8_LIB ?= ext/ft8_lib
# Exact source revision previously recorded by rustyrig-fw's FT8 submodule.
FT8_REVISION ?= 9fec6ca39886edbf96f4f5e71edc76da5074e871
# sstv-ref is built by default as a separate, unmodified upstream checkout.
# It has no declared redistribution license: do NOT vendor its sources.
# Packagers must review their redistribution rights independently.
WITH_SSTV ?= yes
SSTV_SRC ?= $(EXT)/sstv-ref
# Worker selection supplied by rrpk or packagers; default preserves upstream builds.
# TX remains strictly default-denied by the host, independent of this list.
RR_MODEM_WORKERS ?= ft8 ft4 wefax aprs multimon rtty hell mfsk navtex thor cw time $(if $(filter yes true 1,$(WITH_SSTV)),sstv,)
RR_MODEM_WORKERS := $(strip $(RR_MODEM_WORKERS))
RR_MODEM_VALID := ft8 ft4 wefax aprs multimon rtty hell mfsk navtex thor cw time sstv fmlink acars hfdl vdl2
ifneq ($(strip $(filter-out $(RR_MODEM_VALID),$(RR_MODEM_WORKERS))),)
$(error Unknown modem worker(s): $(filter-out $(RR_MODEM_VALID),$(RR_MODEM_WORKERS)))
endif
SSTV_TARGET := $(if $(filter sstv,$(RR_MODEM_WORKERS)),rrmodem-sstv,)
SSTV_COMMON := waveform ppm wav vis color utils dsp sstv_decode
SSTV_SOURCES := $(addprefix $(SSTV_SRC)/src/,$(addsuffix .c,$(SSTV_COMMON)))


# A first native Win64 RX-only worker set. Build without MSYS POSIX emulation,
# leave GPL3/external-unlicensed workers and unsupported modes out of installer.
WIN64_WORKERS := cw rtty hell mfsk navtex thor time wefax
.PHONY: win64 win64-sstv
win64: fetch
	+$(MAKE) $(addprefix rrmodem-,$(WIN64_WORKERS)) WITH_SSTV=no CPPFLAGS="-Iwin32 -include win32/compat.h" LDFLAGS="-mwindows"
	+$(MAKE) -C ft8 win64 FT8_LIB="$(abspath $(FT8_LIB))" CPPFLAGS="-I$(abspath win32) -include $(abspath win32/compat.h)"
	@cp -f ft8/rrmodem-ft8.exe ft8/rrmodem-ft4.exe .
	@for mode in $(WIN64_WORKERS) ft8 ft4; do test -s "rrmodem-$$mode.exe" || { echo "Missing native Win64 worker: $$mode" >&2; exit 1; }; done

# Native macOS standalone C decoders. External third-party runtimes,
# unverified upstream builds and platform-specific FT8/APRS are opt-in
# follow-ups rather than falsely claiming a complete Darwin port.
MACOS_WORKERS ?= cw rtty hell mfsk navtex thor time wefax
.PHONY: macos macos-install
macos:
	+$(MAKE) $(addprefix rrmodem-,$(MACOS_WORKERS)) CC=clang WITH_SSTV=no
macos-install: macos
	+$(MAKE) install CC=clang WITH_SSTV=no RR_MODEM_WORKERS="$(MACOS_WORKERS)"

# Optional local-only SSTV build from an operator-supplied source checkout.
# Redistribution of external sstv-ref requires an explicit license grant.
win64-sstv:
	@test -f "$(SSTV_SRC)/src/sstv_decode.h" || { echo "Provide sstv-ref checkout as SSTV_SRC" >&2; exit 1; }
	+$(MAKE) rrmodem-sstv WITH_SSTV=yes CPPFLAGS="-Iwin32 -include win32/compat.h" LDFLAGS="-mwindows" SSTV_SRC="$(SSTV_SRC)"
	@test -s rrmodem-sstv.exe

.PHONY: all test test-snr ft8-snr test-ft8 test-ft4 test-sstv test-wefax test-aprs test-aprs-kiss test-aprs-real test-multimon test-rtty test-hell test-mfsk test-navtex test-thor test-cw test-time test-ft8-clock test-sstv-recovery install clean fetch fetch-sstv
all: $(addprefix rrmodem-,$(filter-out sstv,$(RR_MODEM_WORKERS))) $(SSTV_TARGET)
# Fetch once, before any parallel compile. CMake is not used by this build.
# Preserve existing files and user modifications; restore only *missing*
# files when the checkout's own HEAD tracks them.
fetch:
	@set -eu; \
	mkdir -p "$(EXT)"; \
	if test ! -f "$(FT8_LIB)/Makefile"; then \
		if test ! -e "$(FT8_LIB)"; then \
			$(GIT) clone https://github.com/kgoba/ft8_lib.git "$(FT8_LIB)"; \
			$(GIT) -C "$(FT8_LIB)" checkout --detach "$(FT8_REVISION)"; \
		else \
			echo "Incomplete existing FT8 source tree: $(FT8_LIB)" >&2; exit 1; \
		fi; \
	fi

rrmodem-ft8: fetch
	@if test ! -f "$(FT8_LIB)/Makefile"; then \
		if test ! -e "$(FT8_LIB)"; then \
			$(GIT) clone https://github.com/kgoba/ft8_lib.git "$(FT8_LIB)"; \
			$(GIT) -C "$(FT8_LIB)" checkout --detach "$(FT8_REVISION)"; \
		else \
			echo "Incomplete existing FT8 source tree: $(FT8_LIB)" >&2; exit 1; \
		fi; \
	fi
	$(MAKE) -C ft8 FT8_LIB="$(abspath $(FT8_LIB))"

rrmodem-ft4: rrmodem-ft8
	@test -x ft8/rrmodem-ft4

# Fetch the external SSTV decoder only when enabled. Preserve an existing
# checkout (including local changes) rather than replacing/updating it.
fetch-sstv:
ifneq ($(SSTV_TARGET),)
	@if test ! -f "$(SSTV_SRC)/src/sstv_decode.h"; then \
		if test -e "$(SSTV_SRC)"; then \
			echo "Incomplete SSTV checkout: $(SSTV_SRC)" >&2; exit 1; \
		fi; \
		echo "Fetching external SSTV decoder source (redistribution rights not granted)"; \
		mkdir -p "$(dir $(SSTV_SRC))"; \
		$(GIT) clone https://github.com/brainwagon/sstv-ref.git "$(SSTV_SRC)"; \
	fi
endif

rrmodem-wefax: wefax/rrmodem-wefax.c
	@echo "[compile] $@ <= $<"
	$(if $(filter 1,$(V)),,@)$(CC) $(CPPFLAGS) $(CFLAGS) -std=gnu11 $(LDFLAGS) -o "$@" "$<" -lm $(LDLIBS)

rrmodem-mfsk: mfsk/rrmodem-mfsk.c mfsk/mfsk16-protocol.h
	@echo "[compile] $@ <= $<"
	$(if $(filter 1,$(V)),,@)$(CC) $(CPPFLAGS) $(CFLAGS) -std=gnu11 $(LDFLAGS) -o "$@" "$<" -lm $(LDLIBS)

rrmodem-hell: hell/rrmodem-hell.c
	@echo "[compile] $@ <= $<"
	$(if $(filter 1,$(V)),,@)$(CC) $(CPPFLAGS) $(CFLAGS) -std=gnu11 $(LDFLAGS) -o "$@" "$<" -lm $(LDLIBS)

rrmodem-time: time/rrmodem-time.c time/wwv-bcd.h
	@echo "[compile] $@ <= $<"
	$(if $(filter 1,$(V)),,@)$(CC) $(CPPFLAGS) $(CFLAGS) -std=gnu11 $(LDFLAGS) -o "$@" "$<" -lm $(LDLIBS)

rrmodem-cw: cw/rrmodem-cw.c
	@echo "[compile] $@ <= $<"
	$(if $(filter 1,$(V)),,@)$(CC) $(CPPFLAGS) $(CFLAGS) -std=gnu11 $(LDFLAGS) -o "$@" "$<" -lm $(LDLIBS)

rrmodem-thor: thor/rrmodem-thor.c mfsk/mfsk16-protocol.h
	@echo "[compile] $@ <= $<"
	$(if $(filter 1,$(V)),,@)$(CC) $(CPPFLAGS) $(CFLAGS) -std=gnu11 $(LDFLAGS) -o "$@" "$<" -lm $(LDLIBS)

rrmodem-navtex: navtex/rrmodem-navtex.c navtex/ccir476.h
	@echo "[compile] $@ <= $<"
	$(if $(filter 1,$(V)),,@)$(CC) $(CPPFLAGS) $(CFLAGS) -std=gnu11 $(LDFLAGS) -o "$@" "$<" -lm $(LDLIBS)

rrmodem-rtty: rtty/rrmodem-rtty.c rtty/ita2.h
	@echo "[compile] $@ <= $<"
	$(if $(filter 1,$(V)),,@)$(CC) $(CPPFLAGS) $(CFLAGS) -std=gnu11 $(LDFLAGS) -o "$@" "$<" -lm $(LDLIBS)

rrmodem-multimon: multimon/rrmodem-multimon.c
	@echo "[compile] $@ <= $<"
	$(if $(filter 1,$(V)),,@)$(CC) $(CPPFLAGS) $(CFLAGS) -std=gnu11 $(LDFLAGS) -o "$@" "$<" -lm $(LDLIBS)

# IQ workers use a distinct FD6 complex-sample route. No audio resampling
# or Python in the runtime/build; the external demods remain opt-in.
rrmodem-hfdl rrmodem-vdl2: iq/rrmodem-iq.c
	@echo "[compile] $@ <= $< (native C, external IQ decoder)"
	$(if $(filter 1,$(V)),,@)$(CC) $(CPPFLAGS) $(CFLAGS) -std=gnu11 $(LDFLAGS) -o "$@" "$<" $(LDLIBS)

# FMlink still depends on optional upstream Python DSP. Not installed by
# default; a native FMlink DSP interface is separate follow-up work.

rrmodem-acars: acars/rrmodem-acars.c
	@echo "[compile] $@ <= $< (native C, external acarsdec)"
	$(if $(filter 1,$(V)),,@)$(CC) $(CPPFLAGS) $(CFLAGS) -std=gnu11 $(LDFLAGS) -o "$@" "$<" $(LDLIBS)

rrmodem-fmlink: fmlink/rrmodem-fmlink.py
	cp "$<" "$@"
	chmod 0755 "$@"

rrmodem-aprs: aprs/rrmodem-aprs.c
	@echo "[compile] $@ <= $<"
	$(if $(filter 1,$(V)),,@)$(CC) $(CPPFLAGS) $(CFLAGS) -std=gnu11 $(LDFLAGS) -o "$@" aprs/rrmodem-aprs.c $(shell pkg-config --cflags --libs librustyrig) -lm $(LDLIBS)

test-aprs-kiss:
	@mkdir -p "$(BUILD_DIR)/tests"
	@echo "[compile] $@ <= $<"
	$(if $(filter 1,$(V)),,@)$(CC) $(CPPFLAGS) $(CFLAGS) -std=gnu11 -Wall -Wextra -Werror \
		-o "$(BUILD_DIR)/tests/aprs-kiss" tests/aprs_kiss.c $(shell pkg-config --cflags --libs librustyrig)
	@"$(BUILD_DIR)/tests/aprs-kiss"

test-mfsk: rrmodem-mfsk
	@mkdir -p "$(BUILD_DIR)/tests"
	@echo "[compile] $@ <= $<"
	$(if $(filter 1,$(V)),,@)$(CC) $(CPPFLAGS) $(CFLAGS) -std=gnu11 -Wall -Wextra -Werror \
		-o "$(BUILD_DIR)/tests/mfsk-protocol" tests/mfsk_protocol.c
	@"$(BUILD_DIR)/tests/mfsk-protocol"
	@python3 tests/mfsk_worker.py ./rrmodem-mfsk

test-hell: rrmodem-hell
	@python3 tests/hell_worker.py ./rrmodem-hell

test-ft8-clock:
	@mkdir -p "$(BUILD_DIR)/tests"
	@echo "[compile] $@ <= $<"
	$(if $(filter 1,$(V)),,@)$(CC) $(CPPFLAGS) $(CFLAGS) -std=gnu11 -Wall -Wextra -Werror -o "$(BUILD_DIR)/tests/ft8-slot-time" tests/ft8_slot_time.c
	@"$(BUILD_DIR)/tests/ft8-slot-time"

test-time: rrmodem-time
	@mkdir -p "$(BUILD_DIR)/tests"
	@echo "[compile] $@ <= $<"
	$(if $(filter 1,$(V)),,@)$(CC) $(CPPFLAGS) $(CFLAGS) -std=gnu11 -Wall -Wextra -Werror -o "$(BUILD_DIR)/tests/wwv-bcd" tests/wwv_bcd.c
	@"$(BUILD_DIR)/tests/wwv-bcd"
	@python3 tests/time_worker.py ./rrmodem-time
	@python3 tests/wwv_pcm.py ./rrmodem-time

test-cw: rrmodem-cw
	@python3 tests/cw_worker.py ./rrmodem-cw

test-thor: rrmodem-thor
	@python3 tests/thor_worker.py ./rrmodem-thor

test-navtex: rrmodem-navtex
	@python3 tests/navtex_worker.py ./rrmodem-navtex

test-rtty: rrmodem-rtty
	@mkdir -p "$(BUILD_DIR)/tests"
	@echo "[compile] $@ <= $<"
	$(if $(filter 1,$(V)),,@)$(CC) $(CPPFLAGS) $(CFLAGS) -std=gnu11 -Wall -Wextra -Werror \
		-o "$(BUILD_DIR)/tests/ita2-mapping" tests/ita2_mapping.c
	@"$(BUILD_DIR)/tests/ita2-mapping"
	@python3 tests/rtty_worker.py ./rrmodem-rtty

test-multimon: rrmodem-multimon
	@python3 tests/multimon_worker.py ./rrmodem-multimon

test-aprs: rrmodem-aprs test-aprs-kiss
	@python3 tests/aprs_worker.py ./rrmodem-aprs

test-aprs-real: rrmodem-aprs
	@python3 tests/aprs_real.py ./rrmodem-aprs
	@APRS_REQUIRE_WAVE_TOOLS=1 python3 tests/aprs_wave.py ./rrmodem-aprs
	@python3 tests/aprs_kiss_wave.py ./rrmodem-aprs

test-wefax: rrmodem-wefax
	@python3 tests/wefax_lines.py ./rrmodem-wefax

rrmodem-sstv: sstv/rrmodem-sstv.c fetch-sstv
	@test -f "$(SSTV_SRC)/src/sstv_decode.h" || { \
		echo "Missing sstv-ref source at $(SSTV_SRC); clone https://github.com/brainwagon/sstv-ref.git there" >&2; exit 1; \
	}
	@echo "[compile] $@ <= $<"
	$(if $(filter 1,$(V)),,@)$(CC) $(CPPFLAGS) $(CFLAGS) -std=gnu11 -I"$(SSTV_SRC)/src" $(LDFLAGS) \
		-o "$@" sstv/rrmodem-sstv.c $(SSTV_SOURCES) $(LDLIBS)

# Generates a 16-kHz Martin M1 waveform using the same external C
# encoder, then exercises the worker's fd4 streaming and image output.
test-sstv-recovery: test-sstv

test-sstv: rrmodem-sstv
	$(MAKE) -C "$(SSTV_SRC)" sstv_encode
	@mkdir -p "$(BUILD_DIR)/tests"
	"$(SSTV_SRC)/sstv_encode" --mode m1 -s 16000 \
		"$(SSTV_SRC)/inputs/test_320x256.ppm" "$(BUILD_DIR)/tests/sstv-m1.wav"
	python3 tests/sstv_roundtrip.py ./rrmodem-sstv "$(BUILD_DIR)/tests/sstv-m1.wav"
	python3 tests/sstv_recovery.py ./rrmodem-sstv "$(BUILD_DIR)/tests/sstv-m1.wav"
	python3 tests/sstv_stall.py ./rrmodem-sstv "$(BUILD_DIR)/tests/sstv-m1.wav"

test-ft8: rrmodem-ft8
	@echo "FT8 worker built successfully"

# The pinned FT8 library is also the FT4 modem implementation. Exercise the
# full 4-FSK waveform/decoder path using a generated WAV, never RF/PTT.
test-ft4: rrmodem-ft4
	$(MAKE) -C "$(FT8_LIB)" gen_ft8 decode_ft8
	python3 tests/ft4_roundtrip.py "$(FT8_LIB)"

test: all
	@python3 tests/wefax_lines.py ./rrmodem-wefax
	@python3 tests/aprs_worker.py ./rrmodem-aprs
	@python3 tests/multimon_worker.py ./rrmodem-multimon
	@python3 tests/rtty_worker.py ./rrmodem-rtty
	@python3 tests/hell_worker.py ./rrmodem-hell
	@python3 tests/mfsk_worker.py ./rrmodem-mfsk
	@$(MAKE) test-navtex
	@$(MAKE) test-thor
	@$(MAKE) test-cw
	@$(MAKE) test-time
	@$(MAKE) test-ft8-clock
	@$(MAKE) test-ft4
	@$(MAKE) test-aprs-kiss
ifneq ($(SSTV_TARGET),)
	@./rrmodem-sstv 4</dev/null >/dev/null
endif

# The independent GPLv3 package owns libpsk/Olivia benchmarks.
test-snr: ft8-snr

# Optional FT8 benchmark. ft8_lib is already a git submodule in ext/.
# The target initializes it if missing; does not reset existing checkouts.
ft8-snr:
	@if test ! -f "$(FT8_LIB)/Makefile"; then $(GIT) clone https://github.com/kgoba/ft8_lib.git "$(FT8_LIB)"; fi
	$(MAKE) -C "$(FT8_LIB)" gen_ft8 decode_ft8
	python3 tests/ft8_snr.py --ft8-lib "$(FT8_LIB)"

install: all
	install -d "$(DESTDIR)$(MODEMDIR)"
	@set -e; for worker in $(RR_MODEM_WORKERS); do \
	  case "$$worker" in \
	    ft8|ft4) source="ft8/rrmodem-$$worker" ;; \
	    *) source="rrmodem-$$worker" ;; \
	  esac; \
	  install -m 0755 "$$source" "$(DESTDIR)$(MODEMDIR)/"; \
	done

clean:
	rm -rf "$(BUILD_DIR)" rrmodem-sstv rrmodem-wefax rrmodem-aprs rrmodem-multimon rrmodem-rtty rrmodem-hell rrmodem-mfsk rrmodem-navtex rrmodem-thor rrmodem-cw rrmodem-time rrmodem-fmlink rrmodem-acars rrmodem-hfdl rrmodem-vdl2
	$(MAKE) -C ft8 clean

# rrpk builds every source repository through the same entry points.
.PHONY: world deb
world: all

deb:
	dpkg-buildpackage -us -uc -b -j$(or $(DEB_BUILD_JOBS),4)
