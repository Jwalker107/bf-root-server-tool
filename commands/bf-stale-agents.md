---
description: Find BigFix agents that have stopped reporting.
argument-hint: [days, default 7]
allowed-tools: Bash(python:*)
---

Follow this workflow exactly, using the bf-root-server tool:

!`python "${CLAUDE_PLUGIN_ROOT}/scripts/bf-root-server.py" prompt get find_stale_agents --arg days="${ARGUMENTS:-7}" --text`
