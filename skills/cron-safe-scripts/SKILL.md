---
name: cron-safe-scripts
description: Make cron jobs reliable. A deterministic crontab checker validates schedules, prints a plain-English description and the next run times, and flags unescaped % (cron turns it into a newline), overlapping runs without flock, cron's minimal PATH, relative script paths, output thrown away with >/dev/null 2>&1 or empty MAILTO, bash syntax under /bin/sh, sudo, cd without &&, $VAR in environment lines, schedules that never run, day-of-month OR day-of-week surprises, duplicates and a missing final newline. Ships a POSIX cron-wrapper.sh that adds locking, PATH, timestamped logs and timeouts, plus systemd timer equivalents. Use when a cron job "works in the terminal but not in cron", runs twice, never runs, sends no email or too much, or when the user writes or reviews a crontab, /etc/cron.d file or scheduled maintenance script.
license: MIT
compatibility: Python 3.8+ standard library only for the checker. The wrapper is POSIX sh; flock(1) is used when present (Linux), with an mkdir lock fallback (macOS).
metadata:
  author: Saizul Amin
  version: "0.1.0"
---

# Cron-safe scripts

Cron runs commands with `/bin/sh`, a tiny `PATH` (`/usr/bin:/bin`), the home directory as
working directory, no terminal and no login environment. Most "works in my shell, fails in
cron" bugs come from that. Check the crontab, then make each job self-contained.

Paths below are relative to this skill's folder (in Claude Code: `${CLAUDE_SKILL_DIR}`).

## When to use

- "My cron job doesn't run / runs but does nothing / works manually"
- Jobs that overlap, run twice, or pile up when the previous run is slow
- Writing or reviewing `crontab -e` entries, `/etc/crontab`, `/etc/cron.d/*`
- "When will this run next?", "what does `*/15 9-17 * * 1-5` mean?"
- Moving a cron job to a systemd timer

## When not to use

- The script itself has bugs (quoting, rm -rf, errexit): `shell-script-lint` first
- Kubernetes CronJobs, GitHub Actions `schedule:`, cloud schedulers: the schedule syntax is
  the same, but locking and environment work differently (the checker still validates
  the 5 fields if you paste them into a file)

## Workflow

1. **Get the crontab as a file** (read-only):
   ```bash
   crontab -l > my.cron                        # current user
   sudo crontab -l -u www-data > www.cron      # another user
   cp /etc/cron.d/myapp myapp.cron             # system file: has a user field
   ```
2. **Run the checker.**
   ```bash
   python3 scripts/cron_check.py my.cron
   python3 scripts/cron_check.py /etc/cron.d/myapp            # system format auto-detected for /etc/cron*
   python3 scripts/cron_check.py app.cron --system --json
   python3 scripts/cron_check.py my.cron --next 5 --from "2026-12-31 23:00"
   crontab -l | python3 scripts/cron_check.py -
   ```
   Next run times use the machine's local time (cron uses the system time zone unless
   `CRON_TZ`/`TZ` is set). Exit 1 = findings at or above `--fail-on` (default `medium`).
3. **Fix in this order** (details: [references/cron-pitfalls.md](references/cron-pitfalls.md)):
   1. `CR001` invalid schedule, `CR012` never runs, `CR002` unescaped `%`: the job is broken.
   2. `CR004` no lock on frequent jobs: wrap with `flock -n` or the wrapper below.
   3. `CR003` output discarded / `MAILTO=""`: make failures visible (log file or `logger`).
   4. `CR005` PATH and relative paths, `CR006` bash syntax, `CR009` `cd dir;`, `CR014` `$VAR` in env lines.
   5. `CR007` sudo, `CR011` duplicates, `CR013` dom/dow OR semantics, `CR008` final newline.
4. **Wrap the job** with [assets/cron-wrapper.sh](assets/cron-wrapper.sh) when it needs a
   lock, a log and a timeout. Copy it next to the scripts (`chmod 755`) and use:
   ```cron
   */5 * * * * /home/app/bin/cron-wrapper.sh -n poll -t 240 -- /home/app/bin/poll.sh
   ```
   It sets `PATH` and `umask`, skips the run when the previous one still holds the lock,
   writes start/end lines and all output to `~/.local/state/cron/NAME.log` (`-l DIR`), and
   prints one line to stderr only on failure, so cron mail means "something broke".
5. **Make the script itself cron-safe:** absolute paths or `cd /abs/dir || exit 1` first,
   `set -eu`, no prompts (`read`, `sudo`, interactive `ssh`), no dependence on `.bashrc`
   (cron does not read it), secrets from a file with `chmod 600`, not from the crontab line.
6. **Test like cron does** before installing:
   ```bash
   env -i HOME="$HOME" PATH=/usr/bin:/bin SHELL=/bin/sh /bin/sh -c '/home/app/bin/poll.sh' </dev/null
   ```
   Then install with `crontab my.cron` (only after the user confirms; it replaces the
   whole crontab) and watch the first run: `grep CRON /var/log/syslog`, `journalctl -u cron`
   (Debian/Ubuntu), `journalctl -u crond` (RHEL), or the wrapper log.
7. **Consider a systemd timer** for jobs that need dependencies, resource limits or
   catch-up after downtime: [references/systemd-timers.md](references/systemd-timers.md).

## Output

```
my.cron: 6 jobs, 9 findings

line 5  */5 * * * *  cd /srv/app; php artisan schedule:run >/dev/null 2>&1
  when: every 5 minutes; next: 10:05, 10:10, 10:15
  MEDIUM CR004 no lock -> flock -n /tmp/artisan.lock ...
  MEDIUM CR003 errors discarded -> >> /var/log/artisan.log 2>&1
  MEDIUM CR009 cd ...; -> cd /srv/app && ...
line 6  0 3 * * *  tar czf /backup/site-$(date +%F).tgz ...
  HIGH   CR002 unescaped % -> date +\%F

Corrected crontab (diff) below; install with `crontab my.cron` after review.
```
