#!/usr/bin/env bash
# Well-behaved backup script (test fixture)
set -euo pipefail

readonly SRC="${1:?usage: backup.sh SRC DEST}"
readonly DEST="${2:?usage: backup.sh SRC DEST}"
tmpdir=$(mktemp -d)
trap 'rm -rf -- "$tmpdir"' EXIT

log() { printf '%s %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*" >&2; }

cd "$SRC" || exit 1
archive="$tmpdir/backup-$(date +%Y%m%d).tar.gz"
tar czf "$archive" .
if [[ -n $DEST && -d $DEST ]]; then
  mv -- "$archive" "$DEST/"
fi
count=$(( 1 + 2 ))
case $DEST in
  /*) log "absolute destination" ;;
esac
cat <<MSG
Backup of $SRC written to $DEST
rm -rf $SRC
MSG
while IFS= read -r line; do
  log "$line"
done < <(find "$DEST" -maxdepth 1 -name '*.tar.gz' -print)
rm -rf -- "${tmpdir:?}/"*
echo "# not a comment $count"
log "done: $(basename -- "$archive")"
