# Receive-only FT8 worker built with the standard RustyRig modem set.
# ft8_lib is pinned as a git submodule in ext/ft8_lib. No CMake needed.
FT8_LIB ?= ../ext/ft8_lib
CC ?= cc
CFLAGS ?= -O2 -g
override CPPFLAGS += -I$(FT8_LIB)
LIBS = $(FT8_LIB)/libft8.a $(FT8_LIB)/.build/fft/kiss_fft.o $(FT8_LIB)/.build/fft/kiss_fftr.o -lm

.PHONY: all clean ft8-upstream
all: rrmodem-ft8 rrmodem-ft4

# One recursive make owns all upstream outputs, including under make -j.
# Force a rebuild once when migrating from the old racing recipes.
FT8_TARGETS := libft8.a .build/fft/kiss_fft.o .build/fft/kiss_fftr.o
FT8_STAMP := $(FT8_LIB)/.build/.rustyrig-serialized-v1

ft8-upstream:
	@test -f "$(FT8_LIB)/Makefile" || { echo "Missing ft8_lib; run git submodule update --init ext/ft8_lib"; exit 1; }
	+$(MAKE) -C "$(FT8_LIB)" $(if $(wildcard $(FT8_STAMP)),,-B) $(FT8_TARGETS) $(if $(filter UCRT64,$(MSYSTEM)),CFLAGS="-O3 -I. -include $(abspath ../win32/ft8-compat.h)",)
	@touch "$(FT8_STAMP)"

rrmodem-ft8: ft8-worker.c slot-time.h ft8-upstream
	@echo "[compile] ft8-worker.c => $@"
	$(if $(filter 1,$(V)),,@)$(CC) $(CPPFLAGS) $(CFLAGS) -std=c11 -Wall -Wextra -o $@ ft8-worker.c $(LIBS)

# Native UCRT64 executables; keep Win64 products distinct from the
# POSIX binaries so neither build confuses the other's artifact names.
# Caller supplies -Iwin32 -include win32/compat.h in CPPFLAGS.
.PHONY: win64
win64: ft8-upstream
	$(CC) $(CPPFLAGS) $(CFLAGS) -std=c11 -Wall -Wextra -mwindows -o rrmodem-ft8.exe ft8-worker.c $(LIBS)
	cp -f rrmodem-ft8.exe rrmodem-ft4.exe
	@test -s rrmodem-ft8.exe && test -s rrmodem-ft4.exe

# One binary, two identities chosen by argv[0]; no duplicate upstream builds.
rrmodem-ft4: rrmodem-ft8
	cp -f rrmodem-ft8 rrmodem-ft4

clean:
	rm -f rrmodem-ft8 rrmodem-ft4
