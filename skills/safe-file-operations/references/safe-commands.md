# Safe versions of dangerous commands

Pattern for every operation: **list** what would change, **back up** or make it
reversible, **confirm**, **apply**, **verify**.

## rm

```bash
rm -rf -- "${dir:?}/"                     # :? aborts when dir is empty or unset
rm -ri -- old/                            # interactive
trash old/                                # recent macOS: /usr/bin/trash; Linux: trash-cli (trash-put) or gio trash
mv -- old/ ~/.Trash/ 2>/dev/null || mv -- old/ "${XDG_DATA_HOME:-$HOME/.local/share}/Trash/files/"
```

- `--` ends options, so a file named `-rf` is not an option.
- Never `rm -rf $dir/*` with an unquoted or unchecked variable; `set -u` in scripts.
- GNU rm refuses `/` (`--preserve-root` is the default); `rm -rf /*` is NOT protected.
- Glob preview: `printf '%s\n' ./*.tmp` shows exactly what `rm ./*.tmp` would get.

## find -delete and -exec rm

```bash
find /var/log/app -type f -name '*.log' -mtime +30 -print          # 1. preview
find /var/log/app -type f -name '*.log' -mtime +30 | wc -l         # 2. count
find /var/log/app -type f -name '*.log' -mtime +30 -delete         # 3. same command + -delete LAST
```

- `-delete` before the tests deletes everything: `find . -delete -name '*.log'`.
- `-mtime +30` means "more than 30 full days"; `-mmin +60` for minutes.
- Add `-xdev` to stay on one filesystem, `-maxdepth 1` for one level.
- `-delete` implies `-depth`; it cannot delete non-empty directories (good).

## rsync with --delete (mirroring)

```bash
rsync -a --delete --dry-run --itemize-changes src/ dest/ | grep '^\*deleting' | head   # what would be deleted
rsync -a --delete --backup --backup-dir="../dest-deleted-$(date +%F)" src/ dest/       # keep what it removes
```

- Trailing slash matters: `src/` copies the contents, `src` copies the folder itself.
- A wrong or empty `src` with `--delete` empties `dest`. Check `src` is mounted and not
  empty first: `[ -n "$(ls -A src)" ] || exit 1`.
- `--max-delete=100` aborts when more than 100 files would be deleted.

## mv and cp without overwriting

```bash
mv -n src dest            # never overwrite (GNU, BSD, BusyBox)
mv -i src dest            # ask
cp -n src dest            # never overwrite (exit status for skipped files differs between implementations)
cp -a src dest            # keep permissions, times, symlinks
set -o noclobber          # shell: '>' refuses to overwrite; '>|' forces
```

Moving between filesystems is copy + delete: if it is interrupted you may have partial
copies. Prefer `rsync -a src/ dest/` then delete the source after verifying
(`diff -r src dest` or `rsync -a --dry-run --checksum src/ dest/` shows nothing).

## In-place edits on many files

```bash
grep -rl 'old' --include='*.conf' .                     # which files
grep -rn 'old' --include='*.conf' . | head               # what lines
git stash / git commit                                    # or a backup copy:
tar czf conf-backup-$(date +%Y%m%d-%H%M%S).tgz $(grep -rl 'old' --include='*.conf' .)
grep -rlZ 'old' --include='*.conf' . | xargs -0 sed -i.bak 's/old/new/g'
git diff   # or: for f in $(find . -name '*.conf.bak'); do diff -u "$f" "${f%.bak}"; done
```

## chmod / chown -R

```bash
find dir -type d -exec chmod 755 {} +      # directories
find dir -type f -exec chmod 644 {} +      # files (chmod -R 644 would make dirs unusable)
stat -c '%a %U %n' dir/* | head            # GNU; BSD: stat -f '%Lp %Su %N'
getfacl -R dir > perms.acl                 # Linux backup; restore: setfacl --restore=perms.acl
```

Never `chmod -R 777`; never `chown -R` across `/` or a home directory with `..` in the path.

## Atomic file replacement

```bash
tmp=$(mktemp "${target}.XXXXXX") && generate > "$tmp" && mv -f -- "$tmp" "$target"
```

`mv` within one filesystem is atomic: readers see the old or the new file, never half.

## Disk space without deleting first

```bash
du -xh --max-depth=1 / 2>/dev/null | sort -h | tail     # GNU; macOS: du -xh -d 1
ncdu -x /                                               # interactive, if installed
docker system df ; journalctl --disk-usage              # common culprits
```

Free space safely: `journalctl --vacuum-time=14d`, `docker image prune` (shows what it
removes), package caches (`apt clean`, `brew cleanup -n` then `brew cleanup`).

## When something went wrong

1. **Stop writing to the disk** (deleted files can still be recovered until overwritten).
2. Check the trash, `.safe-ops/quarantine-*`, `*.bak`, editor backups, snapshots
   (Time Machine `tmutil listlocalsnapshots /`, btrfs/ZFS snapshots, cloud "previous versions").
3. A process that still has the file open: `lsof | grep deleted`, then copy
   `/proc/PID/fd/N` (Linux).
4. Git: `git reflog`, `git fsck --lost-found`.
5. Ext4: `extundelete`/`testdisk` from another system; success is not guaranteed.
