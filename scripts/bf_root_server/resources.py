"""The MCP resource surface, as two commands instead of a resource list.

An MCP client reads `bigfix://relevance/session-cookbook` by URI. A tool has
no resource protocol, so the same documents are served by `resource list` and
`resource get <uri>`, keeping the URIs as stable names.

The markdown itself is never copied here: the package files are read through
importlib.resources from the installed bigfix_root_mcp, and the analyzer's
reference documents through its own `reference` module. One source of truth,
as in the MCP.
"""

import importlib.resources

from bf_root_server import names
from bf_root_server.errors import ToolError

# Markdown shipped inside bigfix_root_mcp/resources/. Mirrors server.py's
# _RESOURCES, including the titles and summaries.
PACKAGE_RESOURCES = {
    "bigfix://relevance/session-cookbook": (
        "session-cookbook.md",
        "Session relevance cookbook",
        (
            "Working session relevance expressions, verified against a live root "
            "server, plus the operators that do not exist."
        ),
    ),
    "bigfix://relevance/client-cookbook": (
        "client-cookbook.md",
        "Client relevance cookbook",
        "Client (fast query) relevance, targeting forms, and how to read cumulative results.",
    ),
    "bigfix://relevance/authoring-guide": (
        "authoring-guide.md",
        "Relevance authoring guide",
        (
            "Rules that prevent most relevance errors (plurals, existence, `it`, "
            "strings), the common error messages with their usual causes, and how "
            "applicability clauses combine."
        ),
    ),
    "bigfix://relevance/client-idioms": (
        "client-idioms.md",
        "Client relevance idioms",
        (
            "Documented client-relevance patterns for files, registry, applications, "
            "services, operating system, versions, text and WMI."
        ),
    ),
    "bigfix://guide/tools": (
        "tool-guide.md",
        "Tool selection guide",
        (
            "Which command answers which question, how to read bounded responses, "
            "and what operator scope means for any answer."
        ),
    ),
}

# Reference documents shipped inside bigfix-relevance-analyzer. Titles and
# summaries are hardcoded (matching PACKAGE_RESOURCES) so listing stays
# import-free; the lazy import below keeps the analyzer's `reference` module
# unloaded until a caller actually reads one.
ANALYZER_RESOURCES = {
    "bigfix://relevance/reference/dialects": (
        "dialects",
        "BigFix relevance: client versus session",
        "The two relevance dialects, where each is evaluated, and which one a command expects.",
    ),
    "bigfix://relevance/reference/client-relevance": (
        "client-relevance",
        "BigFix client relevance: language reference",
        "Writing relevance evaluated on the endpoint: inspectors, types, and idioms.",
    ),
    "bigfix://relevance/reference/session-relevance": (
        "session-relevance",
        "BigFix session relevance: language reference",
        "Writing relevance evaluated on the server against the BigFix object model.",
    ),
}


def list_resources() -> dict:
    """Every readable document, with its URI, title and one-line summary."""
    rows = [
        {"uri": uri, "title": title, "description": description, "source": "bigfix-root-mcp"}
        for uri, (_, title, description) in PACKAGE_RESOURCES.items()
    ]
    rows += [
        {
            "uri": uri,
            "title": title,
            "description": description,
            "source": "bigfix-relevance-analyzer",
        }
        for uri, (_, title, description) in ANALYZER_RESOURCES.items()
    ]
    return {"resources": rows, "count": len(rows)}


def _read_package_resource(filename: str) -> str:
    return (
        importlib.resources.files("bigfix_root_mcp")
        .joinpath("resources", filename)
        .read_text(encoding="utf-8")
    )


def _read_analyzer_resource(slug: str) -> str:
    from bigfix_relevance_analyzer import reference  # noqa: PLC0415 - lazy on purpose

    for document in reference.documents():
        if document.slug == slug:
            return document.read()
    raise ToolError(f"analyzer reference document {slug!r} not found")


def get_resource(uri: str, raw: bool = False) -> dict:
    """Read one document by URI. Returns the markdown as `text`.

    The markdown names MCP tools; unless `raw`, those names are rewritten
    into this tool's command names (see names.py) so the document describes
    commands that exist.
    """
    uri = uri.strip()
    if uri in PACKAGE_RESOURCES:
        filename, title, description = PACKAGE_RESOURCES[uri]
        text = _read_package_resource(filename)
    elif uri in ANALYZER_RESOURCES:
        slug, title, description = ANALYZER_RESOURCES[uri]
        text = _read_analyzer_resource(slug)
    else:
        known = ", ".join(sorted([*PACKAGE_RESOURCES, *ANALYZER_RESOURCES]))
        raise ToolError(f"unknown resource {uri!r}. Known URIs: {known}")
    return {
        "uri": uri,
        "title": title,
        "description": description,
        "mime_type": "text/markdown",
        "names_translated": not raw,
        "text": text if raw else names.translate(text),
    }
