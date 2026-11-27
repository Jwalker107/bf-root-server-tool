"""Error translation for the command line surface.

bigfix-root-mcp already turns besapi/requests failures into a ToolError with
a readable message, and its session-relevance hints ("that operator does not
exist, use --limit") are the most valuable part of its error handling. Rather
than restate any of it, this module reuses `bigfix_root_mcp.errors` and only
re-labels the outcome for a process exit.

ToolError is imported from `bigfix_root_mcp.errors` rather than from
`fastmcp.exceptions` directly: the MCP package re-exports it there, so this
tool names fastmcp nowhere.
"""

from bigfix_root_mcp.errors import (  # noqa: F401 - re-exported for commands.py
    ToolError,
    bes_errors,
    check_relevance_envelope,
    check_rest_result,
)

# Exit codes. Distinct so a caller can branch without parsing the message:
# an expected failure (a relevance error, content that does not exist, no
# credentials) is not the same event as a bug in this tool.
EXIT_OK = 0
EXIT_TOOL_ERROR = 2  # the command ran and BigFix (or validation) said no
EXIT_USAGE = 3  # argparse rejected the invocation
EXIT_UNEXPECTED = 70  # anything bes_errors did not expect


class UsageError(Exception):
    """A bad invocation that argparse could not catch itself."""
