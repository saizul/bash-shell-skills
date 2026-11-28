---
name: task-runner-review
description: Review Makefiles and justfiles used as project task runners with a read-only linter - spaces instead of tabs ("missing separator"), common targets not declared .PHONY, cd on its own recipe line, $VAR that make reads as $(V)AR (needs $$), bash syntax under make's /bin/sh, .ONESHELL without -e, rm -rf $(DIR) with an empty variable, plain make instead of $(MAKE), recursive = with $(shell), destructive default goals, missing help target and .DELETE_ON_ERROR, curl | sh and sudo in recipes; for just, mixed indentation, shebang recipes without set -e, bash syntax under sh -cu, rm -rf {{var}}, dotenv-load, no default recipe. Ships safe Makefile and justfile starters with self-documenting help. Use when the user shares a Makefile, *.mk or justfile, asks why a target "does nothing" or fails only in CI, wants a make help target, or wants to add or clean up project tasks.
license: MIT
compatibility: Python 3.8+ standard library only. Targets GNU make 3.81+ (macOS ships 3.81) and just 1.x.
metadata:
  author: Saizul Amin
  version: "0.1.0"
---

# Task runner review

Makefiles and justfiles are shell scripts in disguise, with extra rules about tabs,
`$` escaping and one shell per line. Lint them, then fix them with the user.

Paths below are relative to this skill's folder (in Claude Code: `${CLAUDE_SKILL_DIR}`).

## When to use

- A Makefile, `*.mk`, `justfile` or `.justfile` is shared or open
- "make: *** missing separator", "make test does nothing", "works locally, fails in CI"
- "Add a help target", "clean up our Makefile", "should we move to just?"
- Adding deploy/release tasks that must be safe to run

## When not to use

- C/C++ build systems with generated dependency files (autotools, CMake output): the
  checks target hand-written task runners
- Shell scripts called by the recipes: `shell-script-lint`
- npm scripts, Taskfile.yml (go-task), Rake: same ideas apply, but the linter does not parse them

## Workflow

1. **Run the linter (read-only).** It does not run make or just.
   ```bash
   python3 scripts/taskfile_lint.py Makefile
   python3 scripts/taskfile_lint.py .                       # every Makefile/*.mk/justfile below .
   python3 scripts/taskfile_lint.py build/rules.inc --type make --json
   ```
   Exit 1 = findings at or above `--fail-on` (default `medium`).
2. **Confirm with the real tool** when available (both are dry runs):
   ```bash
   make -n target          # print commands without running them
   make -p -f /dev/null    # built-in rules, if a target behaves oddly
   just --dry-run recipe
   just --evaluate         # variable values
   ```
3. **Fix in this order** (meaning and fix for each id:
   [references/checks.md](references/checks.md)):
   1. `MK001`/`JF008` indentation, `MK009` `$VAR` escaping: the file is broken.
   2. `MK005`/`JF003` `rm -rf` on variables, `MK010`/`JF005` curl | sh, `MK008`/`JF006`
      destructive default goal: dangerous.
   3. `MK003`/`JF007` lone `cd`, `MK006`/`JF001` bash syntax under sh, `MK014` .ONESHELL
      without -e, `JF002` shebang recipe without set -e: silently wrong.
   4. `MK002` .PHONY, `MK004` $(MAKE), `MK015` `=` with $(shell), `MK007`
      .DELETE_ON_ERROR, `MK011` sudo, help targets.
4. **Propose a diff.** For new or heavily broken files, start from the starters
   [assets/Makefile](assets/Makefile) or [assets/justfile](assets/justfile): strict shell
   flags, `.PHONY`, a self-documenting `help` as the default goal, and guarded `clean`.
   Keep target names the team already uses; CI scripts call them.
5. **Verify** with `make -n <target>` / `just --dry-run <recipe>` for each changed target and
   re-run the linter. Do not run deploy/release/clean targets without the user's OK.

## make vs just

Recommend `just` only if the team wants it: it has no tab rule, no `$$`, recipe arguments
and `just --list`, but it is an extra dependency. `make` is preinstalled almost everywhere.
Never convert the build of a real C project to just.

## Output

```
Makefile: 2 high, 5 medium, 2 info

HIGH  line 14  recipe indented with spaces -> make stops with "missing separator"
HIGH  line 11  "$USER" in a recipe is $(U)SER -> $$USER
MED   line 5   clean is the default goal (plain `make` deletes build/) -> .DEFAULT_GOAL := help
MED   line 6   rm -rf $(BUILD_DIR)/ -> rm -rf -- ./$(BUILD_DIR) with a guard
MED   line 9   cd src on its own line -> cd src && go build ...
MED   lines 5-24  clean build test deps lint not .PHONY
...
Diff below; checked with make -n build test.
```
