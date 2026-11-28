# Cron pitfalls and fixes

Applies to Vixie cron / cronie (Debian, Ubuntu, RHEL, Fedora) and macOS cron. BusyBox
crond and systemd timers differ in places; noted below.

## Schedule syntax

```
┌ minute (0-59)
│ ┌ hour (0-23)
│ │ ┌ day of month (1-31)
│ │ │ ┌ month (1-12 or jan-dec)
│ │ │ │ ┌ day of week (0-7 or sun-sat; 0 and 7 are Sunday)
* * * * * command
```

- Lists `1,15`, ranges `9-17`, steps `*/10`, `0-30/5`. Names are case-insensitive.
- `@reboot @yearly @monthly @weekly @daily @hourly` replace the five fields.
- **CR013**: when both day-of-month and day-of-week are restricted, the job runs when
  EITHER matches. `0 9 1-7 * 1` is "9:00 on each of days 1-7, and also on every Monday", not "first Monday".
  First Monday: `0 9 1-7 * * [ "$(date +\%u)" = 1 ] && /path/job.sh`.
- **CR012**: `0 0 30 2 *` never runs. `0 0 31 * *` runs only in 7 months; for "last day of
  the month" use `0 0 28-31 * * [ "$(date -d tomorrow +\%d)" = 01 ] && job` (GNU date) or
  handle it inside the script.

## % is special (CR002)

Cron turns an unescaped `%` into a newline and sends everything after the first one to the
command's stdin. `date +%F` becomes `date +` plus stdin `F`. Escape as `\%`, or move the
command into a script (the cleanest fix).

## Environment (CR005, CR006, CR014)

- `PATH` is minimal, usually `/usr/bin:/bin`.
  Commands in `/usr/local/bin`, `~/.local/bin`, `/opt/homebrew/bin`, nvm, pyenv are not found.
  Use absolute paths or set `PATH=` at the top of the crontab.
- Environment lines are literal: `PATH=$PATH:/x` sets PATH to the text `$PATH:/x`.
  `~` is not expanded there either.
- `SHELL` is `/bin/sh` (dash on Debian/Ubuntu). `[[`, `source`, `&>`, `{a,b}` fail. Set
  `SHELL=/bin/bash` or put the logic in a script with a bash shebang.
- The working directory is the user's home. Relative paths like `./backup.sh` or
  `scripts/x.sh` fail (CR005); `cd /dir; cmd` runs `cmd` in `$HOME` when `cd` fails (CR009).
- `.bashrc`, `.profile`, `nvm`, `conda`: not loaded. Source what you need explicitly in the
  script, or set the variables in the crontab.
- `CRON_TZ=Asia/Dhaka` sets the time zone for the following lines in cronie; not every cron
  supports it (check `man 5 crontab`). Otherwise schedule in the system time zone.

## Output and mail (CR003)

- Anything printed is mailed to `MAILTO` (default: the crontab owner). Without a working
  MTA it ends up in `/var/mail/user` or is dropped.
- `MAILTO=""` disables mail: errors vanish.
- `>/dev/null 2>&1` discards errors too. Prefer:
  ```cron
  0 3 * * * /usr/local/bin/backup.sh >> /var/log/backup.log 2>&1
  0 3 * * * /usr/local/bin/backup.sh 2>&1 | logger -t backup     # journalctl -t backup
  ```
  With a log file, add a logrotate rule or use the wrapper's per-job log.
- `chronic` (moreutils) prints output only on failure, a good fit for cron mail.

## Overlapping runs (CR004)

A job every 5 minutes that sometimes takes 7 minutes runs twice in parallel: double emails,
corrupted files, deadlocks. Linux:

```cron
*/5 * * * * flock -n /run/lock/poll.lock /usr/local/bin/poll.sh >> /var/log/poll.log 2>&1
```

`-n` skips when locked (use `-w 60` to wait up to 60 s). `flock` is in util-linux; macOS
has no `flock(1)`: use the wrapper (mkdir lock) or `lockf -t 0 /tmp/x.lock cmd` on FreeBSD.

## sudo (CR007)

No terminal means no password prompt: the job hangs or fails. Put root jobs in root's
crontab (`sudo crontab -e`) or in `/etc/cron.d/name` with the user field:

```cron
# /etc/cron.d/certbot (mode 644, owned by root, no dots in the file name on Debian)
0 4 * * 0 root /usr/bin/certbot renew -q >> /var/log/certbot-cron.log 2>&1
```

Debian's `run-parts` ignores `/etc/cron.d` files whose names contain dots.

## File format (CR008)

The last line must end with a newline, or some cron versions silently ignore it.
`crontab -e` adds it; files written by scripts or `echo -n` may not.

## Debugging checklist

1. Is cron running? `systemctl status cron` (Debian) / `crond` (RHEL); `pgrep cron`.
2. Did it fire? `grep CRON /var/log/syslog`, `journalctl -u cron --since today`.
3. Run it with cron's environment:
   `env -i HOME="$HOME" PATH=/usr/bin:/bin SHELL=/bin/sh /bin/sh -c 'COMMAND' </dev/null`.
4. Temporarily log everything: `* * * * * env > /tmp/cron-env.txt` (remove afterwards).
5. macOS: cron needs Full Disk Access for many folders (System Settings > Privacy &
   Security); launchd agents are the native alternative.
