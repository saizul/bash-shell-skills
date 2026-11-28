# jq recipes

`-r` prints raw strings (no quotes), `-c` one JSON value per line, `-s` slurps all input
values into one array, `-n` starts with null input, `--arg name value` passes a string,
`--argjson name 1` passes JSON.

## Select and project

```bash
jq '.name' f.json
jq -r '.items[].id' f.json
jq '.items[] | select(.status == "active")' f.json
jq '.items[] | select(.price > 10 and (.tags | index("sale")))' f.json
jq '.items | map({id, name})' f.json                     # keep two keys
jq '.items[] | {id, owner: .owner.login}' f.json
jq -r '.items[] | select(.name | test("^api-"; "i")) | .name' f.json
jq 'del(.metadata, .debug)' f.json
jq '.config.port = 8080' f.json > f.new && mv f.new f.json     # edit (jq has no in-place flag)
```

## Safe access

```bash
jq '.a?.b // "default"' f.json          # missing key -> default
jq '.items // [] | length' f.json       # null-safe length
jq -e '.ok == true' f.json >/dev/null   # exit status 1 when false or null (for scripts)
```

## Aggregate

```bash
jq '.items | length' f.json
jq '[.items[].price] | add' f.json
jq '.items | group_by(.status) | map({status: .[0].status, n: length})' f.json
jq '.items | sort_by(.created_at) | reverse | .[:5]' f.json
jq '.items | unique_by(.email) | length' f.json
jq '[.items[] | .tags[]] | unique' f.json
```

## JSON Lines (one object per line, e.g. logs)

```bash
jq -r 'select(.level == "error") | .msg' app.jsonl
jq -s 'group_by(.level) | map({level: .[0].level, n: length})' app.jsonl
jq -c 'select(.duration_ms > 1000)' app.jsonl > slow.jsonl
```

`-s` loads everything into memory; for huge files filter first without `-s`.

## To CSV / TSV

```bash
jq -r '.items[] | [.id, .name, .price] | @csv' f.json            # quoted CSV
jq -r '.items[] | [.id, .name, .price] | @tsv' f.json            # TSV for awk/sort/cut
jq -r '(.[0] | keys_unsorted) as $k | $k, (.[] | [.[$k[]]]) | @csv' f.json   # header from keys
```

## From shell variables

```bash
jq -n --arg name "$NAME" --argjson port "$PORT" '{name: $name, port: $port}'
jq --arg id "$ID" '.items[] | select(.id == $id)' f.json
```

Never splice shell variables into the jq program text (`".items[] | select(.id == \"$ID\")"`):
quotes in the value break it or change the program.

## Gotchas

- Numbers in `--arg` are strings: compare with `$id | tonumber`, or use `--argjson`.
- `.[]` on an object iterates values, on null errors: use `.[]?`.
- Output of `jq .` is pretty-printed; use `-c` when piping to line-based tools.
- Large integers above 2^53 lose precision in jq 1.6 (jq 1.7 keeps the literal when unchanged).
