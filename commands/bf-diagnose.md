---
description: Investigate the state of one BigFix computer, by name or ID.
argument-hint: <computer name or id>
allowed-tools: Bash(python:*)
---

Follow this workflow exactly, using the bf-root-server tool:

!`python "${CLAUDE_PLUGIN_ROOT}/scripts/bf-root-server.py" prompt get diagnose_computer --arg name_or_id="$ARGUMENTS" --text`
