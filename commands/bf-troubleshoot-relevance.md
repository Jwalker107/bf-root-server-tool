---
description: Fix a BigFix relevance expression the server rejected.
argument-hint: <expression>
allowed-tools: Bash(python:*)
---

Follow this workflow exactly, using the bf-root-server tool. If the user quoted the server's error message, use it; otherwise re-run the expression to get one.

!`python "${CLAUDE_PLUGIN_ROOT}/scripts/bf-root-server.py" prompt get troubleshoot_relevance --arg expression="$ARGUMENTS" --text`
