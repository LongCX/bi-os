# shellcheck shell=bash
# The old commands, done by newer tools: ls by eza, cat by bat, grep by ripgrep, find by
# fd, man by tldr, cd by zoxide. They take the arguments you know; bi-cli translates them,
# and leaves what it cannot translate to the original.
#
# Only for what appears on the screen. In a pipe, into a file and in scripts the original
# runs, so that nothing that reads its output gets a surprise. A backslash in front, as
# in \ls, always gives you the original.

export BAT_THEME=ansi TEALDEER_CONFIG_DIR=/etc/tealdeer

_bi_cli() {
    if [ -t 1 ]; then
        /usr/lib/bi-os/bi-cli "$@"
    else
        command "$@"
    fi
}
alias ls='_bi_cli ls'
alias cat='_bi_cli cat'
alias grep='_bi_cli grep'
alias egrep='_bi_cli grep -E'
alias fgrep='_bi_cli grep -F'
alias find='_bi_cli find'
alias man='_bi_cli man'

# cd goes where it always went. When there is no such folder here, it goes to the one
# with that in its name that you use most.
command -v zoxide >/dev/null && eval "$(zoxide init --cmd cd bash)"
