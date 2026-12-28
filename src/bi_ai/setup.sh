# shellcheck shell=bash
# Runs once inside the new AI machine, as its administrator: bi-ai-root sends it in over ssh,
# with CLAUDE_KEY in front. What it prints is for the progress bar; the rest goes to the log.
set -euo pipefail
exec 3>&1 1>&2
export DEBIAN_FRONTEND=noninteractive

cloud-init status --wait

# A line that is cut for a moment must not cost what has been fetched already.
again() {
    local pause
    for pause in 5 20 60 120; do
        if "$@"; then return; fi
        sleep "$pause"
    done
    "$@"
}

# The daily updates would hold the package database just now. Later an AI that installs
# something waits for them, instead of finding it locked. They keep Claude Code new as well, and
# leave the kernel alone: 200 MB, again after every return to the clean state, and what keeps an
# AI in is not this kernel.
systemctl stop apt-daily.timer apt-daily-upgrade.timer apt-daily.service apt-daily-upgrade.service unattended-upgrades.service
cat >/etc/apt/apt.conf.d/90ai-machine <<'END'
DPkg::Lock::Timeout "300";
Acquire::Retries "5";
Unattended-Upgrade::Origins-Pattern { "origin=Anthropic"; };
Unattended-Upgrade::Package-Blacklist { "linux-"; };
END

base64 -d <<<"$CLAUDE_KEY" >/usr/share/keyrings/claude-code.gpg
echo 'deb [arch=amd64 signed-by=/usr/share/keyrings/claude-code.gpg] https://downloads.claude.ai/claude-code/apt/stable stable main' \
    >/etc/apt/sources.list.d/claude-code.list
again apt-get update -o APT::Update::Error-Mode=any
# Half done, the machine is thrown away anyway: no need to wait for the disk after every file.
quick=(-o Dpkg::Options::=--force-unsafe-io)
# The updates since Ubuntu made its image. A new kernel would be a new package, and this brings none.
echo part:0:10 >&3
again apt-get upgrade --yes "${quick[@]}" -o APT::Status-Fd=3
echo part:10:100 >&3
again apt-get install --yes --no-install-recommends "${quick[@]}" -o APT::Status-Fd=3 claude-code git gh tmux \
    build-essential python3-venv python3-pip nodejs npm jq ripgrep unzip zip rsync less nano bash-completion

# The session goes on when its window is closed, and can be opened again.
cat >/etc/tmux.conf <<'END'
set -g mouse on
set -g history-limit 50000
set -g default-terminal tmux-256color
set -as terminal-features ",xterm-256color:RGB:clipboard:extkeys"
set -s extended-keys on
set -s set-clipboard on
set -s escape-time 10
set -g focus-events on
set -g status-style bg=default,fg=colour245
set -g status-left ""
set -g status-right "AI machine: goes on when you close this window"
set -g status-right-length 60
END
cat >/usr/local/bin/ai-session <<'END'
#!/bin/sh
cd ~/work && exec tmux new-session -A -s ai ai-welcome
END
cat >/usr/local/bin/ai-welcome <<'END'
#!/bin/sh
cat <<'TEXT'

  This is the AI machine. It gets to the internet, but not to your files or your home network.

    claude                                    asks you now and then
    claude --permission-mode auto             works by itself, and a filter stops risky steps
    claude --dangerously-skip-permissions     never asks

  Put your projects here, in ~/work: git clone, or "Its files" when you right-click the AI machine
  in the menu. "Back to the clean state" is there too.

TEXT
exec bash -l
END
chmod 755 /usr/local/bin/ai-session /usr/local/bin/ai-welcome
install -d -o ai -g ai /home/ai/work

# Its screen, in Virtual Machine Manager, needs no password: nobody ever set one.
mkdir -p /etc/systemd/system/getty@tty1.service.d
cat >/etc/systemd/system/getty@tty1.service.d/ai.conf <<'END'
[Service]
ExecStart=
ExecStart=-/sbin/agetty --autologin ai --noclear %I $TERM
END

runuser -u ai -- claude --version
# Without its disc it would take the next start for that of another machine.
touch /etc/cloud/cloud-init.disabled
apt-get clean
fstrim / || true
sync
