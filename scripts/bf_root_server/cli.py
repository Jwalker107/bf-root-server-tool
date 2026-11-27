"""The argparse surface: this is what replaces server.py.

Mapping decisions, so the next person does not have to rediscover them:

  * One MCP tool becomes one subcommand, named with dashes. A parameter
    becomes a `--flag`, and the `Field(description=...)` text becomes its
    help, because that text is what made the tools usable.
  * A `list[...]` parameter becomes a repeatable flag (`--computer-id 1
    --computer-id 2`), not a comma string: computer names can contain commas.
  * A `bool` parameter that defaults false becomes a plain `--flag`. The
    write commands' `dry_run=True` becomes a `--no-dry-run` opt-out, so the
    safe value is still what you get by typing nothing.
  * A long text parameter (`--bes-xml`, `--relevance`, `--query-text`) also
    accepts `@path` to read a file and `-` to read stdin, because BES XML does
    not belong on a command line.
  * stdout carries exactly one JSON document: the result, or
    `{"error": ...}`. Progress and logging go to stderr, and progress is off
    unless `--progress` is passed, so a caller can parse stdout blind.
  * Gated commands (writes, qna) are added to the parser only when their gate
    is on, exactly as the MCP registers them only when the gate is on. The
    epilog names the gates that are off, so absence is explained rather than
    mysterious.
"""

import argparse
import asyncio
import json
import logging
import sys

from bf_root_server import __version__, commands, promptlib, resources
from bf_root_server.errors import (
    EXIT_OK,
    EXIT_TOOL_ERROR,
    EXIT_UNEXPECTED,
    EXIT_USAGE,
    ToolError,
)

DESCRIPTION = """\
Read-only access to a HCL BigFix root server REST API.

Use session-relevance-query for data already reported to the server (fast, no
client round-trip). Use the client-query commands to ask live questions of
BigFix agents; those results accumulate over seconds to minutes as clients
report in. Use analyze-relevance, search-inspectors and search-relevance-docs
to get an expression right before spending a round-trip on it.

SCOPE: every result is limited to what the configured operator can see. Only a
master operator has full visibility; a non-master operator can never be
certain its view of BigFix is complete, and cannot distinguish 'does not
exist' from 'outside my scope'. Check `whoami` (is_main_operator) before
describing any result as the state of BigFix overall, and otherwise report
results as visible to this operator.
"""

TARGETING_HELP = (
    "Targeting: set exactly one of --target-all, --target-computer-id, "
    "--target-computer-name or --target-relevance (client relevance evaluated "
    "on each agent to decide applicability). Targeting is limited to the "
    "configured operator's scope, so --target-all means all computers this "
    "operator can see, not necessarily all computers in BigFix."
)

USE_CLIENT_CONTEXT_HELP = (
    "Evaluate the query in agent (client) context. Set it when an inspector "
    "answers 'No inspector context.' in a plain client query, e.g. 'version of "
    "registration server'. Much slower (118 s observed against 2 s), so allow "
    "--timeout-seconds 180 or more."
)

LIMIT_HELP = (
    "Max rows to return (default 500). The response reports total_available "
    "and truncated."
)
OFFSET_HELP = "Row offset, for paging through results."
SITE_PATH_HELP = "Site path, e.g. 'master', 'custom/MySite', 'operator/SomeOperator'."
CONTENT_KINDS = ("fixlet", "task", "analysis", "baseline")

# argparse's own exit code for a usage error, which this tool remaps to
# EXIT_USAGE. It happens to equal EXIT_TOOL_ERROR, which is exactly why it
# cannot be allowed through unchanged.
ARGPARSE_USAGE_EXIT = 2


# --------------------------------------------------------------------------
# Long-text arguments: @file and - (stdin).
# --------------------------------------------------------------------------


def text_arg(value: str) -> str:
    """Resolve '@path' to a file's contents and '-' to stdin; else literal.

    A literal '@' at the start of real text is written '@@'. BES XML and long
    relevance belong in a file, not in a shell argument where quoting rules
    and a 32k Windows command line get in the way.
    """
    if value == "-":
        return sys.stdin.read()
    if value.startswith("@@"):
        return value[1:]
    if value.startswith("@"):
        path = value[1:]
        try:
            with open(path, encoding="utf-8-sig") as handle:
                return handle.read()
        except OSError as err:
            raise argparse.ArgumentTypeError(f"cannot read {path}: {err}") from err
    return value


def key_value(value: str) -> tuple[str, str]:
    """Parse 'name=value' for prompt arguments."""
    name, separator, text = value.partition("=")
    if not separator or not name.strip():
        raise argparse.ArgumentTypeError(f"expected name=value, got {value!r}")
    return name.strip(), text


# --------------------------------------------------------------------------
# Parser construction.
# --------------------------------------------------------------------------


def _add_global_flags(parser: argparse.ArgumentParser, *, top_level: bool) -> None:
    """Add --compact/--progress/--verbose to the top parser and every subparser.

    argparse only accepts an option where it is defined, so a flag declared
    only on the top parser must be typed before the subcommand. Nobody types
    it there, so every subparser gets the same flags; on a subparser they
    default to SUPPRESS, which leaves the top-level value in the namespace
    untouched when the flag is not given on either side.
    """
    kwargs = {} if top_level else {"default": argparse.SUPPRESS}
    group = parser.add_argument_group("output options")
    group.add_argument(
        "--compact",
        action="store_true",
        help="Emit the JSON result on one line instead of indented.",
        **kwargs,
    )
    group.add_argument(
        "--progress",
        action="store_true",
        help=(
            "Write progress lines to stderr during the long-running commands "
            "(client-query, qna-eval-client-relevance, qna-discover-targets)."
        ),
        **kwargs,
    )
    group.add_argument(
        "--verbose",
        action="store_true",
        help="Log to stderr at INFO level, including the write and qna audit lines.",
        **kwargs,
    )


def _add_text_only(parser: argparse.ArgumentParser, what: str) -> None:
    """The one documented exception to "stdout is a single JSON document".

    `prompt get` and `resource get` exist to hand a human-readable document
    to a reader. JSON-escaping a page of markdown into a `text` field serves
    nobody, so these two can print the document itself. Everything else, and
    these two without the flag, stay JSON.
    """
    parser.add_argument(
        "--text",
        action="store_true",
        help=f"Print {what} on its own, instead of a JSON document wrapping it.",
    )


def _add_bounds(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--limit", type=int, default=None, help=LIMIT_HELP)
    parser.add_argument("--offset", type=int, default=0, help=OFFSET_HELP)


def _add_targeting(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--target-all", action="store_true", help="Target all computers.")
    parser.add_argument(
        "--target-computer-id",
        type=int,
        action="append",
        dest="target_computer_ids",
        metavar="ID",
        help="Target this BigFix computer ID. Repeatable.",
    )
    parser.add_argument(
        "--target-computer-name",
        action="append",
        dest="target_computer_names",
        metavar="NAME",
        help="Target this computer name. Repeatable.",
    )
    parser.add_argument(
        "--target-relevance",
        type=text_arg,
        help="Client relevance targeting expression. @file or - for stdin.",
    )


class _Subcommands:
    """`add_subparsers()` wrapper that gives every subcommand the global flags.

    Thin on purpose: it exists only so `_add_global_flags` cannot be
    forgotten at one of the thirty-odd add_parser call sites.
    """

    def __init__(self, action) -> None:
        self._action = action

    def add_parser(self, *args, **kwargs) -> argparse.ArgumentParser:
        parser = self._action.add_parser(*args, **kwargs)
        _add_global_flags(parser, top_level=False)
        return parser


def _subcommands(parser: argparse.ArgumentParser, **kwargs) -> _Subcommands:
    kwargs.setdefault("metavar", "COMMAND")
    kwargs.setdefault("required", True)
    return _Subcommands(parser.add_subparsers(**kwargs))


def _gate_epilog() -> str:
    """Explain any command group missing from --help, rather than leave a hole."""
    notes = []
    if not commands.WRITES_ENABLED:
        notes.append(
            "The write commands (stop-action, set-dashboard-variable, "
            "import-bes-content) are not listed: set BIGFIX_ALLOW_WRITES=1 to "
            "enable them. They default to --dry-run even then."
        )
    if not commands.QNA_ENABLED:
        notes.append(
            "The qna commands (qna-list-targets, qna-eval-client-relevance, "
            "qna-discover-targets) are not listed: they need "
            "bigfix-remote-client-relevance installed and a permitted target "
            "source. See `whoami` for the gate state."
        )
    elif not __import__("bigfix_root_mcp.qna", fromlist=["qna"]).discovery_enabled():
        notes.append(
            "qna-discover-targets is not listed: auto-discovery is off because "
            "BIGFIX_QNA_INVENTORY names an explicit inventory file."
        )
    if not notes:
        return ""
    return "\n\n".join(["Gated commands:", *notes])


def build_parser() -> argparse.ArgumentParser:
    """Build the full parser. Gated commands are added only when enabled."""
    parser = argparse.ArgumentParser(
        prog="bf-root-server",
        description=DESCRIPTION,
        epilog=_gate_epilog(),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=f"bf-root-server {__version__}")
    _add_global_flags(parser, top_level=True)
    sub = _subcommands(parser, dest="command")

    _add_relevance_commands(sub)
    _add_client_query_commands(sub)
    _add_deployment_commands(sub)
    _add_docs_commands(sub)
    if commands.QNA_ENABLED:
        _add_qna_commands(sub)
    if commands.WRITES_ENABLED:
        _add_write_commands(sub)
    return parser


def _add_relevance_commands(sub) -> None:
    p = sub.add_parser(
        "session-relevance-query",
        help="Evaluate session relevance on the root server.",
        description=commands.session_relevance_query.__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument(
        "--relevance",
        required=True,
        type=text_arg,
        help="A BigFix session relevance expression to evaluate. @file or - for stdin.",
    )
    _add_bounds(p)
    p.set_defaults(
        handler=lambda a: commands.session_relevance_query(a.relevance, a.limit, a.offset)
    )

    p = sub.add_parser(
        "analyze-relevance",
        help="Statically analyze relevance without evaluating it.",
        description=commands.analyze_relevance.__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument(
        "--relevance",
        required=True,
        type=text_arg,
        help="Relevance expression to analyze. It is never evaluated. @file or - for stdin.",
    )
    p.add_argument(
        "--dialect",
        choices=("session", "client"),
        help="Pin the dialect. Default: classify automatically from the text.",
    )
    p.add_argument(
        "--platform",
        help="Narrow client inspector lookups to one platform, e.g. 'windows', 'macos', 'ubuntu'.",
    )
    p.add_argument(
        "--include-sexpr",
        action="store_true",
        help="Include the parsed tree as an S-expression.",
    )
    p.set_defaults(
        handler=lambda a: commands.analyze_relevance(
            a.relevance, a.dialect, a.platform, a.include_sexpr
        )
    )

    p = sub.add_parser(
        "search-inspectors",
        help="Search the BigFix inspector reference (offline).",
        description=commands.search_inspectors.__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument(
        "--query",
        required=True,
        help="Inspector name or phrase, e.g. 'registry key', 'bes computers'.",
    )
    p.add_argument(
        "--dialect",
        choices=("session", "client"),
        help="Filter by dialect; default searches both.",
    )
    p.add_argument(
        "--kind",
        choices=("property", "cast", "binary-operator", "unary-operator"),
        help="Filter by inspector kind.",
    )
    p.add_argument("--limit", type=int, default=10, help="Max matches to return (1-25).")
    p.set_defaults(
        handler=lambda a: commands.search_inspectors(a.query, a.dialect, a.kind, a.limit)
    )


def _add_docs_commands(sub) -> None:
    p = sub.add_parser(
        "search-relevance-docs",
        help="Search local relevance documentation and worked examples (offline).",
        description=commands.search_relevance_docs.__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument(
        "--query",
        required=True,
        help=(
            "Words to look for, e.g. 'files of folder'. Put a phrase in double "
            "quotes to require the words together."
        ),
    )
    p.add_argument(
        "--dialect",
        choices=("session", "client"),
        help="Keep items for that dialect, plus those that apply to both or do not say.",
    )
    p.add_argument(
        "--kind",
        choices=("explanation", "inspector", "example"),
        help="Default: documentation and examples.",
    )
    p.add_argument("--limit", type=int, default=None, help="Max results in each list (1-25).")
    p.set_defaults(
        handler=lambda a: commands.search_relevance_docs(
            a.query, a.dialect, a.kind, a.limit if a.limit is not None else 5
        )
    )

    p = sub.add_parser(
        "search-reference-fixlets",
        help="Find existing fixlets and analyses that do something similar (offline).",
        description=commands.search_reference_fixlets.__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument(
        "--query",
        required=True,
        help=(
            "What the content does, in words, e.g. 'defender exclusion'. Put a "
            "phrase in double quotes to require the words together."
        ),
    )
    p.add_argument(
        "--role",
        choices=("applicability", "property", "actionscript"),
        help="Default: all three.",
    )
    p.add_argument(
        "--platform",
        choices=("windows", "mac", "unix"),
        help="Keep that platform plus items whose platform is unclear.",
    )
    p.add_argument("--group", help="One group of sources, as listed in the response's `groups`.")
    p.add_argument("--limit", type=int, default=None, help="Max results (1-15).")
    p.add_argument(
        "--no-conventions",
        action="store_true",
        help="Leave out the counted habits for the groups and role found.",
    )
    p.set_defaults(
        handler=lambda a: commands.search_reference_fixlets(
            a.query,
            a.role,
            a.platform,
            a.group,
            a.limit if a.limit is not None else 5,
            not a.no_conventions,
        )
    )

    p = sub.add_parser(
        "resource",
        help="List or read the bundled relevance reference documents.",
        description=resources.get_resource.__doc__,
    )
    rsub = _subcommands(p, dest="resource_command", metavar="ACTION")
    rlist = rsub.add_parser("list", help="List every readable document with its URI.")
    rlist.set_defaults(handler=lambda a: resources.list_resources())
    rget = rsub.add_parser("get", help="Read one document by URI.")
    rget.add_argument("uri", help="A URI from `resource list`, e.g. bigfix://guide/tools.")
    rget.add_argument(
        "--raw",
        action="store_true",
        help=(
            "Return the document exactly as the MCP serves it, keeping the MCP "
            "tool names. By default those names are rewritten into this tool's "
            "command names."
        ),
    )
    _add_text_only(rget, "the markdown")
    rget.set_defaults(handler=lambda a: resources.get_resource(a.uri, a.raw))

    p = sub.add_parser(
        "prompt",
        help="List or render the workflow prompts (diagnose, write-relevance, ...).",
        description=promptlib.get_prompt.__doc__,
    )
    psub = _subcommands(p, dest="prompt_command", metavar="ACTION")
    plist = psub.add_parser("list", help="List every workflow prompt and its arguments.")
    plist.set_defaults(handler=lambda a: promptlib.list_prompts())
    pget = psub.add_parser("get", help="Render one workflow prompt.")
    pget.add_argument("name", help="Prompt name from `prompt list`, e.g. write_relevance.")
    pget.add_argument(
        "--arg",
        action="append",
        default=[],
        type=key_value,
        metavar="NAME=VALUE",
        help="An argument for the prompt, e.g. --arg goal='find stale agents'. Repeatable.",
    )
    pget.add_argument(
        "--raw",
        action="store_true",
        help=(
            "Render the prompt exactly as the MCP serves it, keeping the MCP "
            "tool names. By default those names are rewritten into this tool's "
            "command names."
        ),
    )
    _add_text_only(pget, "the workflow text")
    pget.set_defaults(handler=lambda a: promptlib.get_prompt(a.name, dict(a.arg), a.raw))


def _add_client_query_commands(sub) -> None:
    p = sub.add_parser(
        "client-query-submit",
        help="Submit a client (fast) query and return its ID immediately.",
        description=f"{commands.client_query_submit.__doc__}\n{TARGETING_HELP}",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument(
        "--query-text",
        required=True,
        type=text_arg,
        help="Client relevance to evaluate on each targeted agent. @file or - for stdin.",
    )
    _add_targeting(p)
    p.add_argument("--use-client-context", action="store_true", help=USE_CLIENT_CONTEXT_HELP)
    p.set_defaults(
        handler=lambda a: commands.client_query_submit(
            a.query_text,
            a.target_all,
            a.target_computer_ids,
            a.target_computer_names,
            a.target_relevance,
            a.use_client_context,
        )
    )

    p = sub.add_parser(
        "client-query-results",
        help="Fetch current results for a submitted client query.",
        description=commands.client_query_results.__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument(
        "--query-id",
        required=True,
        type=int,
        help="Query ID returned by client-query-submit.",
    )
    _add_bounds(p)
    p.set_defaults(handler=lambda a: commands.client_query_results(a.query_id, a.limit, a.offset))

    p = sub.add_parser(
        "client-query",
        help="Submit a client (fast) query and wait for results.",
        description=f"{commands.client_query.__doc__}\n{TARGETING_HELP}",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument(
        "--query-text",
        required=True,
        type=text_arg,
        help="Client relevance to evaluate on each targeted agent. @file or - for stdin.",
    )
    _add_targeting(p)
    p.add_argument(
        "--timeout-seconds",
        type=float,
        default=60,
        help=f"Max seconds to wait (1-{commands.MAX_TIMEOUT_SECONDS}). Default 60.",
    )
    p.add_argument(
        "--poll-interval-seconds",
        type=float,
        default=5,
        help=f"Seconds between polls (min {commands.MIN_POLL_INTERVAL_SECONDS}). Default 5.",
    )
    p.add_argument(
        "--stable-polls",
        type=int,
        default=2,
        help=(
            "Stop after this many consecutive polls with no new computers "
            "reporting (once at least one has). Default 2."
        ),
    )
    p.add_argument(
        "--expected-count",
        type=int,
        default=None,
        help=(
            "Stop once this many computers reported. Defaults to the targeted "
            "computer count when knowable."
        ),
    )
    _add_bounds(p)
    p.add_argument("--use-client-context", action="store_true", help=USE_CLIENT_CONTEXT_HELP)
    p.set_defaults(
        is_async=True,
        handler=lambda a: commands.client_query(
            a.query_text,
            a.target_all,
            a.target_computer_ids,
            a.target_computer_names,
            a.target_relevance,
            a.timeout_seconds,
            a.poll_interval_seconds,
            a.stable_polls,
            a.expected_count,
            a.limit,
            a.offset,
            a.use_client_context,
            progress_cb=a.progress_cb,
        ),
    )


def _add_deployment_commands(sub) -> None:
    p = sub.add_parser("whoami", help="Show the configured connection and operator scope.",
                       description=commands.whoami.__doc__,
                       formatter_class=argparse.RawDescriptionHelpFormatter)
    p.set_defaults(handler=lambda a: commands.whoami())

    p = sub.add_parser("get-server-info", help="Root server info from /api/serverinfo.")
    p.set_defaults(handler=lambda a: commands.get_server_info())

    p = sub.add_parser(
        "list-sites",
        help="List all sites visible to the configured operator.",
        description=commands.list_sites.__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.set_defaults(handler=lambda a: commands.list_sites())

    p = sub.add_parser(
        "get-computer-group",
        help="Look up a computer group by name within a site path.",
        description=commands.get_computer_group.__doc__,
    )
    p.add_argument("--group-name", required=True, help="Name of the computer group.")
    p.add_argument("--site-path", required=True, help=SITE_PATH_HELP)
    p.set_defaults(handler=lambda a: commands.get_computer_group(a.group_name, a.site_path))

    p = sub.add_parser(
        "get-computer",
        help="Get one computer's full record.",
        description=commands.get_computer.__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--computer-id", required=True, type=int, help="BigFix computer ID.")
    p.set_defaults(handler=lambda a: commands.get_computer(a.computer_id))

    p = sub.add_parser(
        "find-computers",
        help="Find computers whose name contains a substring.",
        description=commands.find_computers.__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument(
        "--name-contains",
        required=True,
        help="Case-insensitive substring of the computer name. No double quotes.",
    )
    _add_bounds(p)
    p.set_defaults(handler=lambda a: commands.find_computers(a.name_contains, a.limit, a.offset))

    p = sub.add_parser(
        "applicable-fixlets",
        help="Content currently relevant to one computer.",
        description=commands.applicable_fixlets.__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--computer-id", required=True, type=int, help="BigFix computer ID.")
    p.set_defaults(handler=lambda a: commands.applicable_fixlets(a.computer_id))

    p = sub.add_parser("get-action", help="Get an action's definition.")
    p.add_argument("--action-id", required=True, type=int, help="BigFix action ID.")
    p.set_defaults(handler=lambda a: commands.get_action(a.action_id))

    p = sub.add_parser(
        "get-action-status",
        help="Get an action's per-computer execution state.",
        description=commands.get_action_status.__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--action-id", required=True, type=int, help="BigFix action ID.")
    p.set_defaults(handler=lambda a: commands.get_action_status(a.action_id))

    p = sub.add_parser("list-actions", help="List actions visible to the configured operator.")
    p.set_defaults(handler=lambda a: commands.list_actions())

    p = sub.add_parser(
        "find-content",
        help="Search fixlets, tasks, analyses and baselines by name.",
        description=commands.find_content.__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--kind", required=True, choices=CONTENT_KINDS)
    p.add_argument(
        "--name-contains",
        required=True,
        help="Case-insensitive substring of the content name. No double quotes.",
    )
    _add_bounds(p)
    p.set_defaults(
        handler=lambda a: commands.find_content(a.kind, a.name_contains, a.limit, a.offset)
    )

    p = sub.add_parser("get-content", help="Get one content item by site path and ID.")
    p.add_argument("--kind", required=True, choices=CONTENT_KINDS)
    p.add_argument("--site-path", required=True, help=SITE_PATH_HELP)
    p.add_argument("--content-id", required=True, type=int, help="Content ID within the site.")
    p.set_defaults(handler=lambda a: commands.get_content(a.kind, a.site_path, a.content_id))

    p = sub.add_parser("list-operators", help="List console operators visible to this operator.")
    p.set_defaults(handler=lambda a: commands.list_operators())

    p = sub.add_parser("list-roles", help="List BigFix roles visible to this operator.")
    p.set_defaults(handler=lambda a: commands.list_roles())

    p = sub.add_parser("get-operator", help="Look up a BigFix operator (console user) by name.")
    p.add_argument("--user-name", required=True, help="BigFix operator user name.")
    p.set_defaults(handler=lambda a: commands.get_operator(a.user_name))

    p = sub.add_parser(
        "get-dashboard-variable", help="Read a dashboard datastore variable value."
    )
    p.add_argument("--dashboard-name", required=True, help="Dashboard name.")
    p.add_argument("--var-name", required=True, help="Dashboard variable name.")
    p.set_defaults(
        handler=lambda a: commands.get_dashboard_variable(a.dashboard_name, a.var_name)
    )

    p = sub.add_parser(
        "validate-bes-xml",
        help="Validate BES XML against the BigFix schemas (offline).",
        description=commands.validate_bes_xml.__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument(
        "--bes-xml",
        required=True,
        type=text_arg,
        help="BES XML document to check. Use @path for a .bes file, or - for stdin.",
    )
    p.set_defaults(handler=lambda a: commands.validate_bes_xml(a.bes_xml))

    p = sub.add_parser(
        "api-get",
        help="GET any read-only BigFix REST API path under /api/.",
        description=commands.api_get.__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument(
        "--path",
        required=True,
        help="Relative path under /api/, e.g. 'help', 'computers', 'computer/123'.",
    )
    p.add_argument(
        "--max-chars",
        type=int,
        default=None,
        help="Max characters of response text (default 50000).",
    )
    p.set_defaults(handler=lambda a: commands.api_get(a.path, a.max_chars))


def _add_qna_commands(sub) -> None:
    from bigfix_root_mcp import qna  # noqa: PLC0415 - only reached behind the gate

    p = sub.add_parser(
        "qna-list-targets",
        help="List lab targets available to qna-eval-client-relevance.",
        description=commands.qna_list_targets.__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.set_defaults(handler=lambda a: commands.qna_list_targets())

    p = sub.add_parser(
        "qna-eval-client-relevance",
        help="Evaluate client relevance with qna on lab targets (not on managed endpoints).",
        description=commands.qna_eval_client_relevance.__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument(
        "--relevance",
        required=True,
        type=text_arg,
        help="Client relevance to evaluate with qna on each target. @file or - for stdin.",
    )
    p.add_argument(
        "--inventory-target",
        action="append",
        dest="inventory_targets",
        metavar="NAME",
        help=(
            "A name from the qna inventory (see qna-list-targets). Repeatable. "
            "Leave this and --container-image empty to run on every inventory host."
        ),
    )
    p.add_argument(
        "--container-image",
        action="append",
        dest="container_images",
        metavar="IMAGE",
        help=(
            "Container image to evaluate in, e.g. 'ubuntu:22.04'. Repeatable. The "
            "first use of an image is slow; later runs are about a second."
        ),
    )
    p.add_argument(
        "--qna-version",
        help=(
            "BigFix agent/qna version to provision on targets, e.g. '11.0'. Required "
            "for plain container images."
        ),
    )
    p.add_argument(
        "--timeout-seconds",
        type=float,
        default=30,
        help=f"Per-target timeout (1-{qna.MAX_QNA_TIMEOUT_SECONDS}). Default 30.",
    )
    _add_bounds(p)
    p.set_defaults(
        is_async=True,
        handler=lambda a: commands.qna_eval_client_relevance(
            a.relevance,
            a.inventory_targets,
            a.container_images,
            a.qna_version,
            a.timeout_seconds,
            a.limit,
            a.offset,
            progress_cb=a.progress_cb,
        ),
    )

    # registered only where discovery may run, as the MCP does: with a
    # BIGFIX_QNA_INVENTORY path the command does not exist
    if qna.discovery_enabled():
        p = sub.add_parser(
            "qna-discover-targets",
            help="Probe this host for working qna targets and add them to the inventory.",
            description=commands.qna_discover_targets.__doc__,
            formatter_class=argparse.RawDescriptionHelpFormatter,
        )
        p.set_defaults(
            is_async=True,
            handler=lambda a: commands.qna_discover_targets(progress_cb=a.progress_cb),
        )


def _add_write_commands(sub) -> None:
    def add_dry_run(parser):
        parser.add_argument(
            "--no-dry-run",
            dest="dry_run",
            action="store_false",
            default=True,
            help=(
                "Actually perform the write. Without this nothing is sent: the "
                "response describes the call that would be made."
            ),
        )

    p = sub.add_parser(
        "stop-action",
        help="[write] Stop an in-flight BigFix action.",
        description=commands.stop_action.__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--action-id", required=True, type=int, help="BigFix action ID to stop.")
    add_dry_run(p)
    p.set_defaults(handler=lambda a: commands.stop_action(a.action_id, a.dry_run))

    p = sub.add_parser(
        "set-dashboard-variable",
        help="[write] Set a dashboard datastore variable.",
        description=commands.set_dashboard_variable.__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--dashboard-name", required=True, help="Dashboard name.")
    p.add_argument("--var-name", required=True, help="Dashboard variable name.")
    p.add_argument("--var-value", required=True, type=text_arg, help="Value to store.")
    p.add_argument("--private", action="store_true", help="Store as a private variable.")
    add_dry_run(p)
    p.set_defaults(
        handler=lambda a: commands.set_dashboard_variable(
            a.dashboard_name, a.var_name, a.var_value, a.private, a.dry_run
        )
    )

    p = sub.add_parser(
        "import-bes-content",
        help="[write] Create or update custom content in a site.",
        description=commands.import_bes_content.__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument(
        "--site-path",
        required=True,
        help="Target site path, e.g. 'custom/MySite'. Import targets a custom site you own.",
    )
    p.add_argument(
        "--bes-xml",
        required=True,
        type=text_arg,
        help="BES XML document to import. Use @path for a .bes file, or - for stdin.",
    )
    add_dry_run(p)
    p.set_defaults(
        handler=lambda a: commands.import_bes_content(a.site_path, a.bes_xml, a.dry_run)
    )


# --------------------------------------------------------------------------
# Dispatch.
# --------------------------------------------------------------------------


def _make_progress_cb(enabled: bool):
    """Progress to stderr, or nothing. stdout stays a single JSON document."""
    if not enabled:
        return commands._noop_progress

    async def _report(reported, expected, message) -> None:
        total = "?" if expected is None else expected
        print(f"[{reported}/{total}] {message}", file=sys.stderr, flush=True)

    return _report


def _emit(payload: dict, compact: bool, text_only: bool = False) -> None:
    if text_only and isinstance(payload, dict) and "text" in payload:
        print(payload["text"])
        return
    print(json.dumps(payload, default=str, **({} if compact else {"indent": 2})))


def main(argv: list[str] | None = None) -> int:
    """Parse, run one command, print one JSON document, return an exit code."""
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exit_err:
        # argparse exits ARGPARSE_USAGE_EXIT for a usage error and 0 for
        # --help/--version. Remapped so a usage mistake is never mistaken for
        # a BigFix refusal, which is what EXIT_TOOL_ERROR (also 2) means
        # everywhere else here.
        if exit_err.code == ARGPARSE_USAGE_EXIT:
            return EXIT_USAGE
        return int(exit_err.code or 0)

    # besapi logs through the root logger; stderr keeps stdout parseable
    logging.basicConfig(
        stream=sys.stderr,
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(asctime)s %(name)s %(levelname)s: %(message)s",
    )
    args.progress_cb = _make_progress_cb(args.progress)

    try:
        result = args.handler(args)
        if getattr(args, "is_async", False):
            result = asyncio.run(result)
    except ToolError as err:
        _emit({"error": str(err), "command": args.command}, args.compact)
        return EXIT_TOOL_ERROR
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        return EXIT_UNEXPECTED
    except Exception as err:  # noqa: BLE001 - the process boundary; never traceback to stdout
        logging.getLogger(__name__).exception("unexpected failure in %s", args.command)
        _emit(
            {
                "error": f"unexpected error: {type(err).__name__}: {err}",
                "command": args.command,
            },
            args.compact,
        )
        return EXIT_UNEXPECTED

    # --text exists only on `prompt get` and `resource get`; an error payload
    # has no `text` field, so a failure still prints JSON either way.
    _emit(result, args.compact, getattr(args, "text", False))
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
