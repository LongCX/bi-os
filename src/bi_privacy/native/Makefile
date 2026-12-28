CFLAGS ?= -O2 -g0 -Wall -Wextra -Wno-unused-parameter -D_FORTIFY_SOURCE=3 -fstack-protector-strong -fPIE
LDFLAGS ?= -pie -Wl,-z,relro,-z,now
OUT ?= .

all: $(OUT)/guard.bpf.o $(OUT)/bi-privacyd $(OUT)/bi-privacy

$(OUT)/guard.bpf.o: guard.bpf.c guard.h
	clang -g -O2 -target bpf -D__TARGET_ARCH_x86 -I/usr/include/x86_64-linux-gnu -Wall -c $< -o $@
	llvm-strip -g $@

$(OUT)/bi-privacyd: bi-privacyd.c guard.h
	$(CC) $(CFLAGS) $< -o $@ $(LDFLAGS) -lbpf -lsystemd

$(OUT)/bi-privacy: bi-privacy.c
	$(CC) $(CFLAGS) $< -o $@ $(LDFLAGS)
