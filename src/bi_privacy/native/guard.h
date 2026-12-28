/* SPDX-License-Identifier: GPL-2.0-only */
/* What the part in the kernel and the service tell each other. */
#pragma once
#include <linux/types.h>

#define KIND_CAMERA 1
#define KIND_MICROPHONE 2

struct program { __u64 dev, ino; };	/* the file it was started from */
struct process { __u64 pid, start; };
struct switches {			/* shared memory */
	__u32 watched;			/* the kinds that need permission */
	__u32 service;			/* bi-privacyd's process number */
	struct program opened;		/* what bi-privacyd opened, once it has cleared this */
};
struct refusal {
	__u32 kind, uid;
	struct process process;
	struct program program;
};
