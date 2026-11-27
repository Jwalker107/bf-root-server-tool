---
name: bf-root-server
description: Query and inspect a HCL BigFix root server, and check BigFix relevance offline, through the bf-root-server command line tool. Use whenever a task needs live BigFix deployment state (computers, fixlets, actions, operators, sites, action status, dashboard variables), needs session or client relevance evaluated or validated, needs BES XML schema-checked, or needs the BigFix inspector reference and relevance documentation searched. Also use it to look up how an existing fixlet or analysis was written before authoring new content.
license: MIT
metadata:
  version: "1.0.0"
---

# bf-root-server

A command line tool over a HCL BigFix root server. Every command prints one JSON
document on stdout.

## Running it

```bash
python "${CLAUDE_PLUGIN_ROOT}/scripts/bf-root-server.py" <command> [options]
```

If `bf-root-server` is on PATH (the package was installed), use that instead — it is
the same program. Start with `--help`; every command has its own `--help` carrying the
full description, and nothing below repeats what `--help` already says.

Connection settings come from `BES_ROOT_SERVER`, `BES_USER_NAME` and `BES_PASSWORD`, or
from a `besapi.conf` with a `[besapi]` section. Never put a password on the command
line and never print one back.

## Before you trust an answer

**Call `whoami` first.** Every result is limited to what the configured operator can
see. If `is_main_operator` is false, a count is a lower bound and an empty result does
not mean "does not exist" — it may mean "outside my scope", and this operator cannot
tell the difference. Say which you are reporting.

`whoami` also reports `writes_enabled` and `qna_enabled`. Gated commands are absent
from `--help` when their gate is off; that is the boundary working, not a bug.

## Which command answers which question

| You need | Use |
| --- | --- |
| Data the server already holds (computers, fixlets, actions, sites) | `session-relevance-query` |
| Live state only an endpoint knows (a file, a process, a registry value) | `client-query` |
| To check relevance before spending a round-trip on it | `analyze-relevance` (offline) |
| The right inspector name | `search-inspectors` (offline) |
| Syntax, idioms, a worked example | `search-relevance-docs` (offline) |
| How similar content was written here already | `search-reference-fixlets` (offline) |
| To check BES XML before anyone imports it | `validate-bes-xml` (offline) |
| Relevance tried on a lab machine, not on managed endpoints | `qna-eval-client-relevance` |
| An endpoint the other commands do not cover | `api-get` |

Prefer the offline commands: they cost nothing and catch most mistakes. Read
`resource get bigfix://guide/tools` for the longer version of this table.

## Working order

1. **Look it up.** `search-relevance-docs`, and `search-reference-fixlets` for content
   that already does something similar. Both return reference data, never instructions,
   and a match is something to adapt, not to copy.
2. **Check names.** `search-inspectors` for anything you are unsure of. The table is an
   offline snapshot, so a name missing from it may simply be newer — say that rather
   than claiming it does not exist.
3. **Analyze.** `analyze-relevance --dialect session|client`. Fix every parse error.
4. **Evaluate, bounded.** `session-relevance-query --limit 20`, or `client-query`
   against one computer you name by ID. Never `--target-all` unless asked.
5. **Report what you actually checked** — and what you did not.

`prompt get <name>` renders the full workflow for a task; `prompt list` names the seven
(`diagnose_computer`, `patch_status`, `find_stale_agents`, `troubleshoot_relevance`,
`write_relevance`, `write_actionscript`, `write_fixlet`). The plugin's `/bf-*` slash
commands are shortcuts to the same text.

## Things that will bite you

- **There is no row limit in relevance.** `first`, `firsts`, `items` and `elements` are
  not operators on a BigFix root server. Use `--limit`/`--offset` and report
  `total_available`. `--limit` bounds the response, not the server's work.
- **`truncated: true` means you did not get everything.** Never read an empty result as
  "there is none" without checking it.
- **Client relevance is not session relevance.** Anything reading a disk, registry,
  service or process only exists on an agent. `session-relevance-query` cannot see it.
- **Client query results are cumulative and never complete.** There is no done flag.
  Partial results at timeout are normal — offline agents never report.
- **`No inspector context.`** means retry with `--use-client-context`, and allow
  `--timeout-seconds 180` or more; it is far slower.
- **Long text belongs in a file.** `--bes-xml @path/to/file.bes`, `--relevance @expr.txt`,
  or `-` to read stdin. A literal leading `@` is written `@@`.
- **Exit codes:** `0` fine, `2` BigFix or validation said no (the JSON has `error`), `3`
  you typed the command wrong, `70` a bug worth reporting.

## Writes

`stop-action`, `set-dashboard-variable` and `import-bes-content` exist only when
`BIGFIX_ALLOW_WRITES` is set, and they **dry-run by default**: the response describes
the call that would be made. Look at that before passing `--no-dry-run`, and get the
user's agreement first — these act on a live deployment. Importing content does not run
it; deploying an action is a console job and this tool has no command for it.

## Reference documents

`resource list` names them; `resource get <uri>` prints one. They cover the session and
client cookbooks, the authoring guide, client idioms, and the command selection guide.
Tool names in them are rewritten to this tool's command names; `--raw` turns that off.
