"""Rewrite MCP tool names in borrowed text into this tool's command names.

The workflow prompts and the reference markdown are reused verbatim from
bigfix-root-mcp (see promptlib.py and resources.py). They were written for an
MCP client, so they say "call session_relevance_query" and
"use_client_context=true" - names that do not exist here. Text that tells a
reader to call something that is not there is worse than no text, so the
borrowed text is rewritten on the way out.

Two rules keep this honest rather than clever:

  * Only the closed sets below are touched, matched whole-word. No pattern
    guesses at what might be an identifier.
  * A name is rewritten only where it is unambiguously a tool or a parameter.
    `site_path` and `expected_count` are deliberately absent: both also name
    a *field in a response* (`find_content` returns `site_path`;
    `expected_count_reached` is a stop_reason), and rewriting those into
    flags would make the documentation wrong. They read fine untouched.

`--raw` on the CLI skips all of this and returns the text as the MCP serves
it, which is what you want when comparing the two surfaces.
"""

import re

# MCP tool name -> CLI command. Every tool the MCP registers, including the
# gated ones, so the text stays consistent whatever gate is on.
TOOL_NAMES = {
    "session_relevance_query": "session-relevance-query",
    "analyze_relevance": "analyze-relevance",
    "search_inspectors": "search-inspectors",
    "search_relevance_docs": "search-relevance-docs",
    "search_reference_fixlets": "search-reference-fixlets",
    "client_query_submit": "client-query-submit",
    "client_query_results": "client-query-results",
    "client_query": "client-query",
    "get_server_info": "get-server-info",
    "list_sites": "list-sites",
    "get_computer_group": "get-computer-group",
    "get_computer": "get-computer",
    "find_computers": "find-computers",
    "applicable_fixlets": "applicable-fixlets",
    "get_action_status": "get-action-status",
    "get_action": "get-action",
    "list_actions": "list-actions",
    "find_content": "find-content",
    "get_content": "get-content",
    "list_operators": "list-operators",
    "list_roles": "list-roles",
    "validate_bes_xml": "validate-bes-xml",
    "get_operator": "get-operator",
    "get_dashboard_variable": "get-dashboard-variable",
    "api_get": "api-get",
    "qna_list_targets": "qna-list-targets",
    "qna_eval_client_relevance": "qna-eval-client-relevance",
    "qna_discover_targets": "qna-discover-targets",
    "stop_action": "stop-action",
    "set_dashboard_variable": "set-dashboard-variable",
    "import_bes_content": "import-bes-content",
    # whoami is spelled the same either way and is left out on purpose.
}

# Parameter mentions, as whole phrases where the value matters. Listed
# longest-first within each name so `dry_run=false` is not half-rewritten by
# a `dry_run` rule.
PARAMETER_NAMES = {
    "use_client_context=true": "--use-client-context",
    "use_client_context": "--use-client-context",
    "dry_run=false": "--no-dry-run",
    "dry_run=true": "--dry-run (the default)",
    "target_computer_names": "--target-computer-name",
    "target_computer_ids": "--target-computer-id",
    "target_relevance": "--target-relevance",
    "target_all": "--target-all",
    "timeout_seconds": "--timeout-seconds",
    "name_contains": "--name-contains",
    "include_sexpr": "--include-sexpr",
    "qna_version": "--qna-version",
}

# Sorted longest-first: Python alternation takes the first branch that
# matches, so `client_query_submit` has to precede `client_query`.
_REPLACEMENTS = {**TOOL_NAMES, **PARAMETER_NAMES}
_ALTERNATIVES = "|".join(
    re.escape(name) for name in sorted(_REPLACEMENTS, key=len, reverse=True)
)
_PATTERN = re.compile(r"\b(?:" + _ALTERNATIVES + r")")


def translate(text: str) -> str:
    """Rewrite MCP tool and parameter names into CLI command and flag names."""
    return _PATTERN.sub(lambda match: _REPLACEMENTS[match.group(0)], text)


def remaining_mcp_names(text: str) -> list[str]:
    """Names from the closed sets still present. Used by the tests."""
    return sorted({match.group(0) for match in _PATTERN.finditer(text)})
