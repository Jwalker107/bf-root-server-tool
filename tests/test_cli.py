"""Tests for the conversion itself, not for BigFix.

What matters when a tool stands in for an MCP server is that the surfaces
match and that the contract holds: every tool became a command, stdout is one
JSON document, the exit code says which kind of failure happened, and the
borrowed text names commands that exist. None of this needs a root server.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from bf_root_server import cli, commands, names, promptlib, resources  # noqa: E402
from bf_root_server.errors import (  # noqa: E402
    EXIT_OK,
    EXIT_TOOL_ERROR,
    EXIT_UNEXPECTED,
    EXIT_USAGE,
)

LAUNCHER = SCRIPTS / "bf-root-server.py"


def run(*args, env=None):
    """Run the launcher in a subprocess; returns (exit code, stdout, stderr)."""
    completed = subprocess.run(
        [sys.executable, str(LAUNCHER), *args],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    return completed.returncode, completed.stdout, completed.stderr


# --------------------------------------------------------------------------
# Surface parity: every MCP tool has a command.
# --------------------------------------------------------------------------

# The tools server.py registers, by name. Hardcoded rather than introspected
# from the FastMCP object: the point of the test is to notice when the two
# drift, which an introspection that follows the drift cannot do.
MCP_TOOLS = {
    "session_relevance_query",
    "analyze_relevance",
    "search_inspectors",
    "search_relevance_docs",
    "search_reference_fixlets",
    "client_query_submit",
    "client_query_results",
    "client_query",
    "get_server_info",
    "list_sites",
    "get_computer_group",
    "get_computer",
    "find_computers",
    "applicable_fixlets",
    "get_action",
    "get_action_status",
    "list_actions",
    "find_content",
    "get_content",
    "list_operators",
    "list_roles",
    "validate_bes_xml",
    "get_operator",
    "get_dashboard_variable",
    "whoami",
    "api_get",
    # gated, but still part of the surface
    "qna_list_targets",
    "qna_eval_client_relevance",
    "qna_discover_targets",
    "stop_action",
    "set_dashboard_variable",
    "import_bes_content",
}


def test_every_mcp_tool_has_a_command_function():
    missing = [tool for tool in MCP_TOOLS if not callable(getattr(commands, tool, None))]
    assert not missing, f"no command implements: {sorted(missing)}"


def test_registered_mcp_tools_match_the_expected_list():
    """Catch a tool added to the MCP that nobody mirrored here.

    Asked of the live FastMCP object, so the gated tools present depend on
    this environment's gates - hence a subset check, plus a floor so an
    enumeration that silently returns nothing cannot pass.
    """
    import asyncio

    server = pytest.importorskip("bigfix_root_mcp.server")
    registered = {tool.name for tool in asyncio.run(server.mcp.list_tools())}
    assert len(registered) >= 26, "expected at least the ungated tools; got {registered}"
    unmirrored = registered - MCP_TOOLS
    assert not unmirrored, f"bigfix-root-mcp gained tools not mirrored here: {sorted(unmirrored)}"


def test_parser_exposes_every_ungated_command():
    parser = cli.build_parser()
    action = next(a for a in parser._actions if a.dest == "command")
    present = set(action.choices)
    expected = {
        "session-relevance-query",
        "analyze-relevance",
        "search-inspectors",
        "search-relevance-docs",
        "search-reference-fixlets",
        "client-query-submit",
        "client-query-results",
        "client-query",
        "get-server-info",
        "list-sites",
        "get-computer-group",
        "get-computer",
        "find-computers",
        "applicable-fixlets",
        "get-action",
        "get-action-status",
        "list-actions",
        "find-content",
        "get-content",
        "list-operators",
        "list-roles",
        "validate-bes-xml",
        "get-operator",
        "get-dashboard-variable",
        "whoami",
        "api-get",
        "resource",
        "prompt",
    }
    assert expected <= present, f"missing commands: {sorted(expected - present)}"


def test_write_commands_are_absent_without_the_gate(monkeypatch):
    """Registration is the boundary: with the gate off the commands do not exist."""
    monkeypatch.setattr(commands, "WRITES_ENABLED", False)
    parser = cli.build_parser()
    action = next(a for a in parser._actions if a.dest == "command")
    assert "stop-action" not in action.choices
    assert "import-bes-content" not in action.choices
    assert "BIGFIX_ALLOW_WRITES" in parser.epilog


def test_write_commands_appear_with_the_gate(monkeypatch):
    monkeypatch.setattr(commands, "WRITES_ENABLED", True)
    parser = cli.build_parser()
    action = next(a for a in parser._actions if a.dest == "command")
    assert {"stop-action", "set-dashboard-variable", "import-bes-content"} <= set(action.choices)


# --------------------------------------------------------------------------
# The stdout contract.
# --------------------------------------------------------------------------


def test_offline_command_prints_one_json_document():
    code, out, _ = run("analyze-relevance", "--relevance", "number of bes computers")
    assert code == EXIT_OK
    payload = json.loads(out)  # raises if stdout carried anything else
    assert payload["parsed"] is True


def test_global_flags_work_after_the_subcommand():
    """argparse would reject these; _add_global_flags is what makes them work."""
    code, out, _ = run("analyze-relevance", "--relevance", "true", "--compact")
    assert code == EXIT_OK
    assert out.count("\n") == 1, "with --compact the result is one line"


def test_tool_error_exits_2_and_still_prints_json():
    code, out, _ = run("resource", "get", "bigfix://does-not-exist")
    assert code == EXIT_TOOL_ERROR
    assert "error" in json.loads(out)


def test_prompt_argument_validation_is_a_tool_error_not_a_crash():
    code, out, err = run(
        "prompt", "get", "write_relevance", "--arg", "goal=x", "--arg", "dialect=sideways"
    )
    assert code == EXIT_TOOL_ERROR, "a bad argument is the caller's mistake, not a bug"
    assert "dialect" in json.loads(out)["error"]
    assert "Traceback" not in err


def test_usage_error_exits_3_not_2():
    """A typo must not look like a BigFix refusal."""
    code, _, _ = run("get-computer")  # --computer-id missing
    assert code == EXIT_USAGE


def test_unknown_command_exits_3():
    code, _, _ = run("no-such-command")
    assert code == EXIT_USAGE


def test_exit_codes_are_distinct():
    assert len({EXIT_OK, EXIT_TOOL_ERROR, EXIT_USAGE, EXIT_UNEXPECTED}) == 4


# --------------------------------------------------------------------------
# Long text input.
# --------------------------------------------------------------------------


def test_at_path_reads_a_file(tmp_path):
    source = tmp_path / "expr.txt"
    source.write_text("number of bes computers", encoding="utf-8")
    assert cli.text_arg(f"@{source}") == "number of bes computers"


def test_double_at_is_a_literal_at():
    assert cli.text_arg("@@home") == "@home"


def test_missing_file_is_an_argument_error():
    import argparse

    with pytest.raises(argparse.ArgumentTypeError):
        cli.text_arg("@definitely/not/here.txt")


def test_bes_xml_from_stdin():
    completed = subprocess.run(
        [sys.executable, str(LAUNCHER), "validate-bes-xml", "--bes-xml", "-", "--compact"],
        input="<BES><Nonsense/></BES>",
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == EXIT_OK
    assert json.loads(completed.stdout)["valid"] is False


# --------------------------------------------------------------------------
# Borrowed text: it must name commands that exist here.
# --------------------------------------------------------------------------


def test_every_prompt_renders_without_mcp_tool_names():
    for row in promptlib.list_prompts()["prompts"]:
        arguments = {
            argument["name"]: "windows" if argument["name"] == "platform" else "x"
            for argument in row["arguments"]
            if argument["required"]
        }
        text = promptlib.get_prompt(row["name"], arguments)["text"]
        leftovers = [name for name in names.TOOL_NAMES if name in text]
        assert not leftovers, f"{row['name']} still names MCP tools: {leftovers}"


def test_every_resource_reads_without_mcp_tool_names():
    for row in resources.list_resources()["resources"]:
        text = resources.get_resource(row["uri"])["text"]
        leftovers = [name for name in names.TOOL_NAMES if name in text]
        assert not leftovers, f"{row['uri']} still names MCP tools: {leftovers}"


def test_raw_keeps_the_mcp_wording():
    translated = resources.get_resource("bigfix://guide/tools")
    raw = resources.get_resource("bigfix://guide/tools", raw=True)
    assert raw["text"] != translated["text"]
    assert raw["names_translated"] is False
    assert "session_relevance_query" in raw["text"]


def test_translation_prefers_the_longer_name():
    """client_query_submit must not be rewritten as `client-query_submit`."""
    assert names.translate("client_query_submit") == "client-query-submit"
    assert names.translate("get_action_status") == "get-action-status"


def test_response_field_names_are_left_alone():
    """site_path and expected_count name response fields, not only parameters."""
    text = "find_content returns the site_path that get_content needs; expected_count stops it"
    result = names.translate(text)
    assert "site_path" in result
    assert "expected_count" in result
    assert "find-content" in result and "get-content" in result


# --------------------------------------------------------------------------
# Prompts and resources are reused, not copied.
# --------------------------------------------------------------------------


def test_all_seven_mcp_prompts_are_reachable():
    listed = {row["name"] for row in promptlib.list_prompts()["prompts"]}
    assert listed == {
        "diagnose_computer",
        "patch_status",
        "find_stale_agents",
        "troubleshoot_relevance",
        "write_relevance",
        "write_actionscript",
        "write_fixlet",
    }


def test_all_eight_mcp_resources_are_reachable():
    listed = resources.list_resources()
    assert listed["count"] == 8
    for row in listed["resources"]:
        assert resources.get_resource(row["uri"])["text"].strip()


def test_prompt_name_accepts_dashes():
    assert promptlib.get_prompt("find-stale-agents", {})["name"] == "find-stale-agents"


def test_text_flag_prints_the_document_itself():
    code, out, _ = run("resource", "get", "bigfix://guide/tools", "--text")
    assert code == EXIT_OK
    assert not out.lstrip().startswith("{"), "--text prints markdown, not JSON"
