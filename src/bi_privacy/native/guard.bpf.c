// SPDX-License-Identifier: GPL-2.0-only
/*
 * Nobody films or listens without having been allowed to.
 *
 * Runs in the kernel, on the hooks that AppArmor uses too. A camera may be looked at by
 * anyone: apps go through the list of cameras all the time. What needs permission is the
 * moment a camera starts to film (VIDIOC_STREAMON, or reading from it, which some old
 * webcams allow), and opening a microphone directly.
 * Most apps reach the microphone through PipeWire instead; there, WirePlumber asks.
 */
#include <linux/bpf.h>
#include <linux/errno.h>
#include <bpf/bpf_helpers.h>
#include <bpf/bpf_core_read.h>
#include <bpf/bpf_tracing.h>
#include "guard.h"

char LICENSE[] SEC("license") = "GPL";

/* Only what is needed of the kernel's structures; the loader finds the real offsets. */
struct super_block { unsigned int s_dev; } __attribute__((preserve_access_index));
struct inode {
	unsigned short i_mode;
	unsigned int i_rdev;
	unsigned long i_ino;
	struct super_block *i_sb;
} __attribute__((preserve_access_index));
struct qstr { const unsigned char *name; } __attribute__((preserve_access_index));
struct dentry { struct qstr d_name; } __attribute__((preserve_access_index));
struct path { struct dentry *dentry; } __attribute__((preserve_access_index));
struct file { struct inode *f_inode; struct path f_path; } __attribute__((preserve_access_index));
struct mm_struct { struct file *exe_file; } __attribute__((preserve_access_index));
struct task_struct {
	struct mm_struct *mm;
	struct task_struct *group_leader;
	unsigned long long start_boottime;
} __attribute__((preserve_access_index));

#define S_IFMT 00170000
#define S_IFCHR 0020000
#define VIDEO_MAJOR 81
#define SOUND_MAJOR 116
#define VIDIOC_STREAMON 0x40045612
#define MAY_READ 4
#define FIRST_PERSON 1000	/* user numbers below belong to the system */

struct {
	__uint(type, BPF_MAP_TYPE_HASH);
	__uint(max_entries, 1024);
	__type(key, struct program);
	__type(value, __u32);		/* the kinds this program may use */
} programs SEC(".maps");

struct {
	__uint(type, BPF_MAP_TYPE_LRU_HASH);
	__uint(max_entries, 1024);
	__type(key, struct process);
	__type(value, __u32);		/* the same for one running process */
} processes SEC(".maps");

struct {
	__uint(type, BPF_MAP_TYPE_RINGBUF);
	__uint(max_entries, 64 * 1024);
} refusals SEC(".maps");

struct switches switches = { .watched = KIND_CAMERA | KIND_MICROPHONE };

static __always_inline int major_of(struct inode *inode)
{
	return BPF_CORE_READ(inode, i_rdev) >> 20;
}

static __always_inline struct program identity(struct inode *inode)
{
	struct program program = {};

	program.dev = BPF_CORE_READ(inode, i_sb, s_dev);
	program.ino = BPF_CORE_READ(inode, i_ino);
	return program;
}

static __always_inline int decide(__u32 kind)
{
	__u32 uid = bpf_get_current_uid_gid();
	struct task_struct *task = (void *)bpf_get_current_task();
	struct program program;
	struct process process = {};
	struct refusal *refusal;
	__u32 *may;

	if (!(switches.watched & kind) || uid < FIRST_PERSON)
		return 0;

	program = identity(BPF_CORE_READ(task, mm, exe_file, f_inode));
	may = bpf_map_lookup_elem(&programs, &program);
	if (may && *may & kind)
		return 0;

	process.pid = bpf_get_current_pid_tgid() >> 32;
	process.start = BPF_CORE_READ(task, group_leader, start_boottime);
	may = bpf_map_lookup_elem(&processes, &process);
	if (may && *may & kind)
		return 0;

	refusal = bpf_ringbuf_reserve(&refusals, sizeof(*refusal), 0);
	if (refusal) {
		refusal->kind = kind;
		refusal->uid = uid;
		refusal->process = process;
		refusal->program = program;
		bpf_ringbuf_submit(refusal, 0);
	}
	return -EACCES;
}

static __always_inline int film(struct file *file, unsigned int cmd)
{
	struct inode *inode;

	if (cmd != VIDIOC_STREAMON)
		return 0;
	inode = BPF_CORE_READ(file, f_inode);
	if ((BPF_CORE_READ(inode, i_mode) & S_IFMT) != S_IFCHR || major_of(inode) != VIDEO_MAJOR)
		return 0;
	return decide(KIND_CAMERA);
}

SEC("lsm/file_ioctl")
int BPF_PROG(camera, struct file *file, unsigned int cmd, unsigned long arg, int ret)
{
	return ret ? ret : film(file, cmd);
}

SEC("lsm/file_ioctl_compat")
int BPF_PROG(camera32, struct file *file, unsigned int cmd, unsigned long arg, int ret)
{
	return ret ? ret : film(file, cmd);
}

/* Runs at every read and write of everything, so it looks no further than it has to. */
SEC("lsm/file_permission")
int BPF_PROG(camera_read, struct file *file, int mask, int ret)
{
	struct inode *inode = file->f_inode;

	if (ret || !(mask & MAY_READ) || (inode->i_mode & S_IFMT) != S_IFCHR || inode->i_rdev >> 20 != VIDEO_MAJOR)
		return ret;
	return decide(KIND_CAMERA);
}

SEC("lsm/file_open")
int BPF_PROG(microphone, struct file *file, int ret)
{
	struct inode *inode;
	char name[16] = {};	/* pcmC0D0c: card 0, device 0, capture */
	long length;

	if (ret)
		return ret;
	inode = BPF_CORE_READ(file, f_inode);
	/*
	 * In a session that runs from RAM the files of the image show one number to
	 * programs and have another in here. So bi-privacyd opens a program's file, and
	 * reads off what it is called on this side. Such a file is made of two layers, which
	 * come by one after the other: the first is the one that programs are started from.
	 */
	if (switches.service && bpf_get_current_pid_tgid() >> 32 == switches.service) {
		if (!switches.opened.ino)
			switches.opened = identity(inode);
		return 0;
	}
	if ((BPF_CORE_READ(inode, i_mode) & S_IFMT) != S_IFCHR || major_of(inode) != SOUND_MAJOR)
		return 0;
	length = bpf_probe_read_kernel_str(name, sizeof(name), BPF_CORE_READ(file, f_path.dentry, d_name.name));
	if (length < 5 || length > (long)sizeof(name) || name[0] != 'p' || name[1] != 'c' || name[2] != 'm')
		return 0;
	if (name[(length - 2) & 15] != 'c')
		return 0;
	return decide(KIND_MICROPHONE);
}
