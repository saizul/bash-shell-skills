#!/bin/sh
# cron-wrapper.sh: run one command from cron safely.
#
#   - single instance: flock(1) when available, atomic mkdir lock otherwise (macOS)
#   - a known PATH and umask, independent of cron's minimal environment
#   - timestamped start/end lines and all output in LOG_DIR/NAME.log
#   - optional timeout (needs timeout(1), GNU coreutils)
#   - stays quiet on success; prints one line to stderr on failure, so cron mails only failures
#
# Usage: cron-wrapper.sh [-n NAME] [-l LOG_DIR] [-t SECONDS] [-k LOCK_DIR] -- command [args...]
# Crontab example:
#   */5 * * * * /home/app/bin/cron-wrapper.sh -n poll -t 240 -- /home/app/bin/poll.sh
#
# Exit status: the command's status; 0 when skipped because a previous run holds the lock;
# 2 for usage errors.
set -eu

PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
export PATH
umask 027

name=""
log_dir="${CRON_LOG_DIR:-${HOME:-/tmp}/.local/state/cron}"
lock_dir="${CRON_LOCK_DIR:-${TMPDIR:-/tmp}}"
timeout_s=""

usage() {
  sed -n '2,17s/^# \{0,1\}//p' "$0"
}

while getopts n:l:t:k:h opt; do
  case $opt in
    n) name=$OPTARG ;;
    l) log_dir=$OPTARG ;;
    t) timeout_s=$OPTARG ;;
    k) lock_dir=$OPTARG ;;
    h) usage; exit 0 ;;
    *) usage >&2; exit 2 ;;
  esac
done
shift $((OPTIND - 1))
if [ "${1:-}" = "--" ]; then shift; fi
if [ $# -eq 0 ]; then usage >&2; exit 2; fi

[ -n "$name" ] || name=$(basename -- "$1")
case $name in
  *[!A-Za-z0-9._-]*|'') printf 'cron-wrapper: invalid name: %s\n' "$name" >&2; exit 2 ;;
esac
case $timeout_s in
  *[!0-9]*) printf 'cron-wrapper: -t needs whole seconds\n' >&2; exit 2 ;;
esac

mkdir -p -- "$log_dir" "$lock_dir"
log="$log_dir/$name.log"

note() {
  printf '%s [%s] %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$name" "$*" >>"$log"
}

if command -v flock >/dev/null 2>&1; then
  exec 9>"$lock_dir/$name.lock"
  if ! flock -n 9; then
    note "skipped: previous run still holds $lock_dir/$name.lock"
    exit 0
  fi
else
  if ! mkdir -- "$lock_dir/$name.lock.d" 2>/dev/null; then
    note "skipped: previous run still holds $lock_dir/$name.lock.d (remove it if no run is active)"
    exit 0
  fi
  trap 'rmdir -- "$lock_dir/$name.lock.d" 2>/dev/null || true' EXIT
  trap 'exit 143' TERM
  trap 'exit 130' INT
fi

note "start: $*"
start=$(date +%s)
status=0
if [ -n "$timeout_s" ] && command -v timeout >/dev/null 2>&1; then
  timeout "$timeout_s" "$@" >>"$log" 2>&1 || status=$?
else
  "$@" >>"$log" 2>&1 || status=$?
fi
end=$(date +%s)
note "end: exit $status after $((end - start))s"

if [ "$status" -ne 0 ]; then
  printf 'cron-wrapper: %s failed with exit %s, see %s\n' "$name" "$status" "$log" >&2
fi
exit "$status"
