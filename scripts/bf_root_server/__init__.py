"""bf-root-server: the bigfix-root-mcp tool surface as a command line tool.

Every command here is the body of one bigfix-root-mcp tool with the FastMCP
decorator taken off. The 11 fastmcp-free modules of `bigfix_root_mcp` do the
real work and are imported, not copied, so a fix there is a fix here.

Layering rule inherited from the MCP package: nothing below `cli` may write
to stdout. stdout carries exactly one JSON document per run - the result -
and anything else (progress, logging) goes to stderr.
"""

__version__ = "1.0.0"
