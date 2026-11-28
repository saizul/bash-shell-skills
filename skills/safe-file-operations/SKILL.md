---
name: safe-file-operations
description: Do bulk file changes without losing data - dry run first, back up, never overwrite, quarantine instead of delete, and keep an undo log. A tested helper renames files by regex (with collision detection), prunes files older than N days into a quarantine folder (permanent delete only with --apply --delete), makes timestamped backups of files or folders, and undoes renames and prunes; it refuses /, $HOME and system folders. A reference covers safe rm, find -delete ordering, rsync --dry-run with --delete, mv -n / cp -n, noclobber, atomic writes, trash commands and recovering from mistakes. Use when the user asks to bulk rename, clean up or delete old files, free disk space, move or sync folders, rotate logs or backups, or run any rm -rf / find -delete / rsync --delete / sed -i over many files.
license: MIT
compatibility: Python 3.8+ standard library only. Works on Linux, macOS and Windows paths; no network.
metadata:
  author: Saizul Amin
  version: "0.1.0"
---

# Safe file operations

Rule: show exactly what will change, get a yes, make it reversible, then do it.
Deleting is the last resort; moving to a quarantine folder is almost always enough.

Paths below are relative to this skill's folder (in Claude Code: `${CLAUDE_SKILL_DIR}`).

## When to use

- "Rename all IMG_*.JPG to photo-*.jpg", "lowercase these file names", "strip spaces"
- "Delete logs older than 30 days", "free up disk space", "clean the downloads folder"
- "Sync this folder to the backup drive" (rsync with `--delete`)
- Any plan that involves `rm -rf`, `find -delete`, `mv` over existing files or `sed -i` on many files

## When not to use

- Reviewing a script that does this: `shell-script-lint` (then apply the patterns here)
- Backups as a system (schedules, retention, offsite copies): use restic, borg or the
  platform's backup tool; this skill is about one-off operations
- Git-tracked files: `git mv` / `git rm` and a commit are already reversible

## Workflow

1. **Scope it.** Confirm the exact folder, the pattern and whether subfolders count. Check
   free space and whether the files are in git (`git status`), synced (Dropbox, iCloud,
   OneDrive propagate deletes), or on a shared drive (others are affected).
2. **Dry run with the helper** (default mode; nothing changes):
   ```bash
   python3 scripts/safe_ops.py rename ~/Pictures/trip --match '^IMG_(\d+)\.JPG$' --replace 'photo-\1.jpg'
   python3 scripts/safe_ops.py rename ./docs -r --match ' ' --replace '-'
   python3 scripts/safe_ops.py prune /var/log/myapp --older-than 30 --glob '*.log' --glob '*.gz' -r
   python3 scripts/safe_ops.py backup ./config
   ```
   Show the plan to the user: counts, the first lines, total size, and any CONFLICT lines.
   Rename exits 1 and changes nothing when two files would get the same name or a target
   exists. Exit 2 = refused path (/, home, system folders) or bad input.
3. **Ask for confirmation** with the numbers: "Rename 214 files in ~/Pictures/trip; undo
   log kept. Proceed?" Do not continue on a vague yes to a different plan.
4. **Apply** the same command with `--apply`:
   ```bash
   python3 scripts/safe_ops.py rename ~/Pictures/trip --match '^IMG_(\d+)\.JPG$' --replace 'photo-\1.jpg' --apply
   python3 scripts/safe_ops.py prune /var/log/myapp --older-than 30 --glob '*.log' -r --apply
   ```
   Renames and prunes write an undo log to `ROOT/.safe-ops/undo-*.json`; pruned files go
   to `ROOT/.safe-ops/quarantine-TIMESTAMP/` with their relative paths (`--quarantine DIR`
   to put them elsewhere, e.g. on another disk when freeing space).
   Permanent deletion needs `--apply --delete` and an explicit "delete permanently" from
   the user, after they saw the dry-run list.
5. **Verify** (`ls`, `du -sh`, the app still works) and tell the user how to undo:
   ```bash
   python3 scripts/safe_ops.py undo ROOT/.safe-ops/undo-rename-20261128-101500.json           # dry run
   python3 scripts/safe_ops.py undo ROOT/.safe-ops/undo-rename-20261128-101500.json --apply
   ```
   Suggest deleting the quarantine folder only after a few days.
6. **For operations the helper does not cover** (rsync, sed -i, chmod -R, moving between
   disks) follow the same dry-run, backup, confirm, apply, verify steps with the commands
   in [references/safe-commands.md](references/safe-commands.md).

## Output

```
[DRY RUN] rename in /Users/me/Pictures/trip: 214 changes, 0 conflicts
  IMG_0001.JPG -> photo-0001.jpg
  IMG_0002.JPG -> photo-0002.jpg
  ... (212 more)
Proceed with --apply? An undo log will be written to /Users/me/Pictures/trip/.safe-ops/.

[APPLY] renamed 214; undo with:
  python3 scripts/safe_ops.py undo /Users/me/Pictures/trip/.safe-ops/undo-rename-20261128-101500.json --apply
```
