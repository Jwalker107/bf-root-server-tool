# bf-root-server-tool

The `bigfix-root-mcp` surface as a command line tool, packaged as a Claude Code plugin.
Same commands, same payloads, same safety gates — reached through Bash instead of
through an MCP server.

## Why this conversion is small

`bigfix-root-mcp` is already layered for it. Only two of its thirteen modules touch
FastMCP: `server.py`, which is the tool registration veneer, and `errors.py`, which
imports `ToolError`. The other eleven — `connection`, `sessionrelevance`, `clientquery`,
`content`, `actions`, `besxml`, `response`, `analysis`, `knowledge`, `reference`, `qna`
— are deliberately fastmcp-free, each one saying so in its own docstring.

So the conversion is not a rewrite. It replaces `server.py` with an argparse dispatcher
and imports everything else:

| bigfix-root-mcp | bf-root-server-tool |
| --- | --- |
| `server.py` — `@mcp.tool` registration | `cli.py` — argparse subcommands |
| tool body | `commands.py`, same body, decorator removed |
| `Annotated[..., Field(description=...)]` | argparse `help=` on each flag |
| `Context.report_progress` | `progress_cb` writing to stderr, behind `--progress` |
| MCP resources (`bigfix://...`) | `resource list` / `resource get <uri>` |
| MCP prompts | `prompt list` / `prompt get <name>`, and `/bf-*` slash commands |
| `ToolError` to the client | `{"error": ...}` on stdout, exit code 2 |
| registration gated on `BIGFIX_ALLOW_WRITES` | subcommand gated on the same variable |
| the 11 fastmcp-free modules | imported unchanged |

Nothing from those eleven modules is copied here. A fix upstream is a fix here.

## Install

```bash
pip install -e <repo>/mcp/bigfix-root-mcp   # the dependency that does the work
pip install -e <repo>/tools/bf-root-server-tool
bf-root-server whoami
```

Without installing this package, run it straight from the checkout — the launcher puts
itself on `sys.path`:

```bash
python tools/bf-root-server-tool/scripts/bf-root-server.py whoami
```

Connection settings are read exactly as the MCP reads them: `BES_ROOT_SERVER`,
`BES_USER_NAME`, `BES_PASSWORD`, `BES_SSL_VERIFY`, or a `besapi.conf` with a `[besapi]`
section.

## Using it

```bash
bf-root-server --help                       # every command
bf-root-server session-relevance-query --help

bf-root-server whoami
bf-root-server session-relevance-query --relevance 'number of bes computers'
bf-root-server find-computers --name-contains lab --limit 20
bf-root-server analyze-relevance --relevance @draft.txt --dialect client
bf-root-server validate-bes-xml --bes-xml @content/1012-collect.bes
bf-root-server client-query --query-text 'name of operating system' \
    --target-computer-id 12345678 --timeout-seconds 90 --progress
```

### The contract

- **stdout is one JSON document.** The result, or `{"error": ..., "command": ...}`.
  Logging and progress go to stderr, so stdout parses blind. The two exceptions are
  `prompt get --text` and `resource get --text`, which print the document itself.
- **Exit codes.** `0` success; `2` BigFix or validation said no; `3` the invocation was
  wrong; `70` an unexpected failure.
- **Long text takes `@path` or `-`.** `--bes-xml @file.bes`, `--relevance -` for stdin.
  A literal leading `@` is written `@@`.
- **Repeatable flags, not comma lists.** `--target-computer-id 1 --target-computer-id 2`,
  because computer names can contain commas.
- **Global flags work anywhere.** `--compact`, `--progress` and `--verbose` are accepted
  before or after the subcommand.

### Gates

Gated commands are added to the parser only when their gate is on, exactly as the MCP
registers them only when the gate is on — the command list is the boundary. `--help`
names any group that is missing and how to enable it, and `whoami` reports
`writes_enabled` and `qna_enabled`.

- **Writes** (`stop-action`, `set-dashboard-variable`, `import-bes-content`) need
  `BIGFIX_ALLOW_WRITES=1`, and dry-run by default. `--no-dry-run` is the opt-in.
- **qna** (`qna-list-targets`, `qna-eval-client-relevance`, `qna-discover-targets`) need
  `bigfix-remote-client-relevance` and a permitted target source.
  `qna-discover-targets` additionally disappears when `BIGFIX_QNA_INVENTORY` pins an
  inventory file.

## Borrowed text

The workflow prompts and the reference markdown are read from the installed
`bigfix-root-mcp`, never copied. `promptlib.py` hands `register_prompts()` a collector
that stands in for a FastMCP server, so the prompt bodies stay in one place.

They were written for an MCP client, so they name MCP tools. On the way out, those
names are rewritten into this tool's command names (`names.py`, a closed set matched
whole-word). `site_path` and `expected_count` are deliberately left alone — both also
name fields in a response, and rewriting those into flags would make the documentation
wrong. `--raw` returns the text exactly as the MCP serves it.

## Plugin contents

```
.claude-plugin/plugin.json
commands/            7 slash commands, one per MCP prompt (/bf-diagnose, /bf-write-fixlet, ...)
skills/bf-root-server/SKILL.md
scripts/bf-root-server.py          launcher, no install needed
scripts/bf_root_server/            cli, commands, errors, names, promptlib, resources
tests/test_cli.py
```

## Tests

```bash
pytest tests -q
```

They test the conversion, not BigFix: that every MCP tool has a command, that gated
commands vanish with their gate, that stdout stays one JSON document, that the exit
codes stay distinct, and that no borrowed text still names a tool that does not exist
here. No root server needed.

## What did not come across

- **MCP progress notifications** become stderr lines behind `--progress`. A CLI has no
  channel to push them to a client mid-call.
- **The HTTP transport** (`BIGFIX_MCP_TRANSPORT=http`). A process invocation is the
  transport now.
- **The connection cache.** The MCP server logs in once and reuses the connection for
  its lifetime; each CLI invocation is a new process and logs in again. For a loop of
  many calls, prefer one `session-relevance-query` that returns the rows over a command
  per row.
