# shellcheck shell=bash
# What account.sh accepts, checked again by the build. The full name goes into a file that the
# start scripts run as a program, so nothing that means something to a shell gets in.
good_name() { local LC_ALL=C; [[ $1 =~ ^[a-z][a-z0-9_-]{0,30}$ && $1 != root ]]; }
good_full_name() { [[ -n $1 && $1 != *[\"\'\`\$\\:,]* && $1 != *[[:cntrl:]]* ]]; }
good_hash() { local LC_ALL=C; [[ $1 =~ ^\$y\$[./A-Za-z0-9]+\$[./A-Za-z0-9]+\$[./A-Za-z0-9]+$ ]]; }
