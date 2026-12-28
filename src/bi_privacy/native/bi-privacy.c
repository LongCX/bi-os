// SPDX-License-Identifier: GPL-2.0-only
/*
 * Starts the window that asks. This file belongs to the group bi-privacy and runs as it,
 * which does two things: only that window may tell bi-privacyd what is allowed, and other
 * programs of the same user can not reach into it. So nothing they could prepare, such as
 * LD_PRELOAD, may come along.
 */
#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

int main(int argc, char **argv)
{
	static const char *keep[] = { "HOME", "USER", "LOGNAME", "LANG", "WAYLAND_DISPLAY", "XDG_RUNTIME_DIR", "XDG_SESSION_ID", "XDG_CURRENT_DESKTOP",
		"XDG_SESSION_TYPE", "DBUS_SESSION_BUS_ADDRESS", "KDE_FULL_SESSION", "KDE_SESSION_VERSION" };
	char *environment[32], *python[16] = { "python3", "-I", "/usr/lib/bi-os/bi-privacy-agent" };
	gid_t group = getegid();
	int count = 0, words = 3;

	for (size_t i = 0; i < sizeof(keep) / sizeof(*keep); i++) {
		const char *value = getenv(keep[i]);

		if (value && asprintf(&environment[count], "%s=%s", keep[i], value) > 0)
			count++;
	}
	/* Where Plasma keeps the look that is in use. */
	if (getenv("HOME") && asprintf(&environment[count], "XDG_CONFIG_DIRS=%s/.config/kdedefaults:/etc/xdg", getenv("HOME")) > 0)
		count++;
	environment[count++] = "PATH=/usr/bin:/bin";
	environment[count++] = "QT_QPA_PLATFORM=wayland";
	environment[count] = NULL;
	for (int i = 1; i < argc && words < 15; i++)
		python[words++] = argv[i];
	if (setresgid(group, group, group)) {
		perror("bi-privacy");
		return 1;
	}
	execve("/usr/bin/python3", python, environment);
	perror("bi-privacy: cannot start Python");
	return 1;
}
