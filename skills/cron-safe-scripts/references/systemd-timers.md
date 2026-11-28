# systemd timers instead of cron

Use a timer when the job needs: catch-up after the machine was off (`Persistent=true`),
dependencies (network, mounts, database), resource limits, a clean environment that is
the same every time, `journalctl` logs, or "never run twice" for free (a service unit
cannot start again while it is running).

## Example: nightly backup

`/etc/systemd/system/backup.service`

```ini
[Unit]
Description=Nightly backup
Wants=network-online.target
After=network-online.target

[Service]
Type=oneshot
User=backup
ExecStart=/usr/local/bin/backup.sh
# Limits and hardening (adjust):
Nice=10
IOSchedulingClass=idle
TimeoutStartSec=2h
NoNewPrivileges=true
PrivateTmp=true
```

`/etc/systemd/system/backup.timer`

```ini
[Unit]
Description=Run backup.service nightly

[Timer]
OnCalendar=*-*-* 03:00:00
RandomizedDelaySec=15m
Persistent=true

[Install]
WantedBy=timers.target
```

Enable and inspect (show these commands to the user; they change the system):

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now backup.timer
systemctl list-timers backup.timer
sudo systemctl start backup.service        # run once now
journalctl -u backup.service -n 50
systemd-analyze calendar '*-*-* 03:00:00'  # check a schedule, prints the next elapse
```

## Cron to OnCalendar

| Cron | OnCalendar |
| --- | --- |
| `*/5 * * * *` | `*:0/5` |
| `0 * * * *` | `hourly` (= `*-*-* *:00:00`) |
| `30 2 * * *` | `*-*-* 02:30:00` |
| `0 9 * * 1-5` | `Mon..Fri *-*-* 09:00:00` |
| `0 0 1 * *` | `monthly` |
| `0 4 * * 0` | `Sun *-*-* 04:00:00` |
| `@reboot` | `OnBootSec=2min` (in `[Timer]`) |

User timers (no root): put units in `~/.config/systemd/user/`, use `systemctl --user`,
and run `loginctl enable-linger USER` so they run without a login session.

## Failure alerts

Add `OnFailure=notify-failure@%n.service` to `[Unit]` and a template unit that sends mail
or a webhook. Without it, failures are only in the journal.

## macOS

macOS uses launchd: a plist in `~/Library/LaunchAgents/` with `StartCalendarInterval`,
loaded with `launchctl bootstrap gui/$(id -u) file.plist`. launchd runs missed jobs after
wake, similar to `Persistent=true`.
