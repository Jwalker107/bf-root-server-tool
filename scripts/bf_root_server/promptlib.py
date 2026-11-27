"""The MCP prompt surface, reached without a FastMCP server.

`bigfix_root_mcp.prompts.register_prompts(mcp)` defines its seven workflow
prompts as closures and attaches them with `@mcp.prompt`. The text is long,
carefully worded and carries the house conventions appendix, so copying it
into slash-command markdown would mean maintaining two versions of it.

Instead this module passes `register_prompts` a collector that looks enough
like a FastMCP server to satisfy the one attribute it uses. The prompt bodies
stay in the MCP package; the plugin's slash commands just render them.
"""

import inspect

from bigfix_root_mcp import prompts as mcp_prompts

from bf_root_server import names
from bf_root_server.errors import ToolError


class _PromptCollector:
    """Stands in for a FastMCP server, capturing what @mcp.prompt decorates.

    register_prompts uses `@mcp.prompt` bare, so `prompt` is handed the
    function itself. Returning it unchanged keeps the decorator transparent.
    """

    def __init__(self) -> None:
        self.prompts: dict[str, object] = {}

    def prompt(self, func):
        self.prompts[func.__name__] = func
        return func


def _collect() -> dict:
    collector = _PromptCollector()
    mcp_prompts.register_prompts(collector)
    return collector.prompts


def list_prompts() -> dict:
    """Every workflow prompt, with its arguments and one-line summary."""
    rows = []
    for name, func in sorted(_collect().items()):
        signature = inspect.signature(func)
        rows.append(
            {
                "name": name,
                "description": (func.__doc__ or "").strip(),
                "arguments": [
                    {
                        "name": parameter.name,
                        "required": parameter.default is inspect.Parameter.empty,
                        "default": (
                            None
                            if parameter.default is inspect.Parameter.empty
                            else parameter.default
                        ),
                    }
                    for parameter in signature.parameters.values()
                ],
            }
        )
    return {"prompts": rows, "count": len(rows)}


def get_prompt(name: str, arguments: dict[str, str], raw: bool = False) -> dict:
    """Render one workflow prompt. Returns the instruction text as `text`.

    The prompt text names MCP tools; unless `raw`, those names are rewritten
    into this tool's command names (see names.py), so a workflow that says
    "call X" names something the reader can actually run.
    """
    collected = _collect()
    func = collected.get(name.strip().replace("-", "_"))
    if func is None:
        raise ToolError(f"unknown prompt {name!r}. Known prompts: {', '.join(sorted(collected))}")

    signature = inspect.signature(func)
    unknown = set(arguments) - set(signature.parameters)
    if unknown:
        raise ToolError(
            f"prompt {name!r} takes {', '.join(signature.parameters)}; "
            f"got unknown argument(s): {', '.join(sorted(unknown))}"
        )
    missing = [
        parameter.name
        for parameter in signature.parameters.values()
        if parameter.default is inspect.Parameter.empty and parameter.name not in arguments
    ]
    if missing:
        raise ToolError(f"prompt {name!r} needs: {', '.join(missing)}")

    # A prompt validates its own arguments (dialect, platform) and raises
    # ValueError. That is a caller mistake, not a bug here, so it becomes a
    # ToolError - the same translation bes_errors applies to every command.
    try:
        text = func(**arguments)
    except ValueError as err:
        raise ToolError(f"prompt {name!r}: {err}") from None
    return {
        "name": name,
        "description": (func.__doc__ or "").strip(),
        "arguments": arguments,
        "names_translated": not raw,
        "text": text if raw else names.translate(text),
    }
