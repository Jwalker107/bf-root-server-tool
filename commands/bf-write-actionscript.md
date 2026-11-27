---
description: Write a BigFix action script, check what can be checked, and say what was not.
argument-hint: <goal>
allowed-tools: Bash(python:*)
---

Follow this workflow exactly, using the bf-root-server tool:

!`python "${CLAUDE_PLUGIN_ROOT}/scripts/bf-root-server.py" prompt get write_actionscript --arg goal="$ARGUMENTS" --text`
