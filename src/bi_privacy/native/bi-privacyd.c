// SPDX-License-Identifier: GPL-2.0-only
/*
 * Loads guard.bpf.o, and carries messages between it and the window that asks the user.
 *
 * One bi-privacy may be connected at a time, on /run/bi-privacy.sock. It says
 *	watch KINDS			which kinds need permission at all
 *	program KINDS PATH		what a program may use, from now on (0: nothing)
 *	process KINDS PID		the same for one running process
 *	who PID				which program is that?
 * and hears
 *	program PID PATH		the answer; no path if it is gone
 *	refused KIND PID PATH		somebody was just turned away
 *
 * While nobody is connected, everything that needs permission is refused, and what the last
 * one allowed is forgotten when it leaves.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <grp.h>
#include <poll.h>
#include <signal.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/inotify.h>
#include <sys/mman.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <unistd.h>

#include <bpf/bpf.h>
#include <bpf/libbpf.h>
#include <systemd/sd-daemon.h>

#include "guard.h"

#define SOCKET "/run/bi-privacy.sock"

static int programs, processes, client = -1;
static struct switches *switches;
static volatile sig_atomic_t stopping;

static void stop(int signal) { stopping = signal; }

static __attribute__((format(printf, 1, 2), noreturn)) void die(const char *format, ...)
{
	va_list args;

	va_start(args, format);
	vfprintf(stderr, format, args);
	va_end(args);
	fprintf(stderr, ": %s\n", strerror(errno));
	exit(1);
}

static int allow_program(const char *path, __u32 kinds)
{
	volatile struct program *opened = &switches->opened;
	struct program key;
	struct stat status;
	char link[64];
	int found, file;

	/* The path comes from the user: look what it is before touching it. Opening some
	 * devices does something. */
	found = open(path, O_PATH | O_CLOEXEC);
	if (found < 0)
		return -1;
	if (fstat(found, &status) || !S_ISREG(status.st_mode)) {
		close(found);
		return -1;
	}
	snprintf(link, sizeof(link), "/proc/self/fd/%d", found);
	opened->ino = 0;
	file = open(link, O_RDONLY | O_CLOEXEC | O_NOCTTY | O_NONBLOCK);
	close(found);
	if (file < 0)
		return -1;
	key.dev = opened->dev;
	key.ino = opened->ino;
	close(file);
	if (!kinds) {
		bpf_map_delete_elem(programs, &key);
		return 0;
	}
	return bpf_map_update_elem(programs, &key, &kinds, BPF_ANY);
}

/* When a process started, so that a later one with the same number gets nothing. */
static int started(unsigned long long pid, unsigned long long *when)
{
	char path[64], line[1024], *rest;
	unsigned long long ticks;
	FILE *file;
	int ok = 0;

	snprintf(path, sizeof(path), "/proc/%llu/stat", pid);
	file = fopen(path, "re");
	if (!file)
		return -1;
	if (fgets(line, sizeof(line), file) && (rest = strrchr(line, ')')) &&
	    sscanf(rest + 1, " %*c %*d %*d %*d %*d %*d %*u %*u %*u %*u %*u %*u %*u %*d %*d %*d %*d %*d %*d %llu", &ticks) == 1) {
		*when = ticks;
		ok = 1;
	}
	fclose(file);
	return ok ? 0 : -1;
}

/* The last refusals, with the exact starting time that /proc does not show. */
static struct process recent[64];
static unsigned int count;

static void allow_process(unsigned long long pid, __u32 kinds)
{
	unsigned long long ticks, hertz = sysconf(_SC_CLK_TCK);

	for (unsigned int i = 0; i < 64; i++) {
		if (recent[i].pid != pid || started(pid, &ticks))
			continue;
		if (recent[i].start / (1000000000ULL / hertz) != ticks)
			continue;
		if (kinds)
			bpf_map_update_elem(processes, &recent[i], &kinds, BPF_ANY);
		else
			bpf_map_delete_elem(processes, &recent[i]);
	}
}

static __attribute__((format(printf, 1, 2))) void say(const char *format, ...)
{
	char message[4200];
	va_list args;

	va_start(args, format);
	vsnprintf(message, sizeof(message), format, args);
	va_end(args);
	if (client >= 0)
		send(client, message, strlen(message), MSG_DONTWAIT | MSG_NOSIGNAL);
}

static const char *path_of(unsigned long long pid)
{
	static char path[4097];
	char link[64];
	ssize_t length;

	snprintf(link, sizeof(link), "/proc/%llu/exe", pid);
	length = readlink(link, path, sizeof(path) - 1);
	path[length > 0 ? length : 0] = 0;
	return path;
}

static int refused(void *context, void *data, size_t size)
{
	const struct refusal *refusal = data;
	const char *path;

	if (size < sizeof(*refusal))
		return 0;
	recent[count++ % 64] = refusal->process;
	path = path_of(refusal->process.pid);
	fprintf(stderr, "refused %s to %s\n", refusal->kind == KIND_CAMERA ? "the camera" : "the microphone", path);
	say("refused %u %llu %s", refusal->kind, (unsigned long long)refusal->process.pid, path);
	return 0;
}

/* PipeWire and WirePlumber serve everyone else; WirePlumber asks before it connects a
 * microphone. An update gives them new files, so this is done again when one appears. */
static void allow_sound(void)
{
	static const char *sound[] = { "/usr/bin/pipewire", "/usr/bin/wireplumber" };

	for (size_t i = 0; i < sizeof(sound) / sizeof(*sound); i++)
		if (allow_program(sound[i], KIND_CAMERA | KIND_MICROPHONE))
			fprintf(stderr, "cannot allow %s\n", sound[i]);
}

static void updated(int watch)
{
	char events[8192] __attribute__((aligned(__alignof__(struct inotify_event))));
	ssize_t length = read(watch, events, sizeof(events));
	int again = 0;

	for (char *at = events; length > 0 && at < events + length; at += sizeof(struct inotify_event) + ((struct inotify_event *)at)->len) {
		const struct inotify_event *event = (struct inotify_event *)at;

		again |= event->len && (!strcmp(event->name, "pipewire") || !strcmp(event->name, "wireplumber"));
	}
	if (again)
		allow_sound();
}

static void forget_everything(void)
{
	struct program program;
	struct process process;

	while (!bpf_map_get_next_key(programs, NULL, &program) && !bpf_map_delete_elem(programs, &program))
		;
	while (!bpf_map_get_next_key(processes, NULL, &process) && !bpf_map_delete_elem(processes, &process))
		;
	switches->watched = KIND_CAMERA | KIND_MICROPHONE;
	allow_sound();
}

static void obey(char *message)
{
	unsigned long long pid;
	unsigned int kinds;
	int at = 0;

	if (sscanf(message, "watch %u", &kinds) == 1)
		switches->watched = kinds;
	else if (sscanf(message, "process %u %llu", &kinds, &pid) == 2)
		allow_process(pid, kinds);
	else if (sscanf(message, "who %llu", &pid) == 1)
		say("program %llu %s", pid, path_of(pid));
	else if (sscanf(message, "program %u %n", &kinds, &at) == 1 && at && message[at] == '/')
		allow_program(message + at, kinds);
	else
		fprintf(stderr, "not understood: %s\n", message);
}

static int listen_for_window(void)
{
	struct sockaddr_un address = { .sun_family = AF_UNIX, .sun_path = SOCKET };
	int listener = socket(AF_UNIX, SOCK_SEQPACKET | SOCK_CLOEXEC | SOCK_NONBLOCK, 0);

	unlink(SOCKET);
	umask(0177);
	if (listener < 0 || bind(listener, (struct sockaddr *)&address, sizeof(address)) || chmod(SOCKET, 0666) || listen(listener, 4))
		die("cannot listen on " SOCKET);
	return listener;
}

int main(int argc, char **argv)
{
	const char *guard = argc > 1 ? argv[1] : "/usr/lib/bi-os/guard.bpf.o";
	struct sigaction action = { .sa_handler = stop };
	struct group *group = getgrnam("bi-privacy");
	struct ring_buffer *refusals;
	struct bpf_object *object;
	struct bpf_program *hook;
	int listener, watch;

	if (!group)
		die("there is no group bi-privacy");
	sigaction(SIGTERM, &action, NULL);
	sigaction(SIGINT, &action, NULL);

	object = bpf_object__open_file(guard, NULL);
	if (!object || bpf_object__load(object))
		die("cannot load %s", guard);
	programs = bpf_object__find_map_fd_by_name(object, "programs");
	processes = bpf_object__find_map_fd_by_name(object, "processes");
	switches = mmap(NULL, sizeof(*switches), PROT_READ | PROT_WRITE, MAP_SHARED, bpf_object__find_map_fd_by_name(object, ".data"), 0);
	if (switches == MAP_FAILED)
		die("cannot reach the switches in %s", guard);
	switches->service = getpid();
	refusals = ring_buffer__new(bpf_object__find_map_fd_by_name(object, "refusals"), refused, NULL, NULL);
	if (!refusals)
		die("cannot hear about refusals");
	bpf_object__for_each_program(hook, object)
		if (!bpf_program__attach(hook))
			die("cannot attach %s", bpf_program__name(hook));
	watch = inotify_init1(IN_CLOEXEC | IN_NONBLOCK);
	if (watch < 0 || inotify_add_watch(watch, "/usr/bin", IN_MOVED_TO | IN_CLOSE_WRITE) < 0)
		die("cannot watch /usr/bin");
	allow_sound();

	listener = listen_for_window();
	sd_notify(0, "READY=1\nSTATUS=Watching the camera and the microphone");

	while (!stopping) {
		struct pollfd wait[] = { { listener, POLLIN, 0 }, { ring_buffer__epoll_fd(refusals), POLLIN, 0 }, { client, POLLIN, 0 }, { watch, POLLIN, 0 } };

		if (poll(wait, 4, -1) < 0)
			continue;
		if (wait[1].revents)
			ring_buffer__consume(refusals);
		if (wait[3].revents)
			updated(watch);
		if (wait[2].revents) {
			char message[4200];
			ssize_t length = recv(client, message, sizeof(message) - 1, MSG_DONTWAIT);

			if (length > 0) {
				message[length] = 0;
				obey(message);
			} else if (length == 0 || errno != EAGAIN) {
				close(client);
				client = -1;
				forget_everything();
			}
		}
		if (wait[0].revents) {
			int next = accept4(listener, NULL, NULL, SOCK_CLOEXEC);
			struct ucred peer = { .gid = -1 };
			socklen_t length = sizeof(peer);

			getsockopt(next, SOL_SOCKET, SO_PEERCRED, &peer, &length);
			/* Only the window runs as this group, see bi-privacy.c. */
			if (client >= 0 || peer.gid != group->gr_gid)
				close(next);
			else
				client = next;
		}
	}
	unlink(SOCKET);
	return 0;
}
