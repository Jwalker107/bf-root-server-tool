---
description: Write BigFix relevance for a goal, check it, and report what was verified.
argument-hint: <goal>
allowed-tools: Bash(python:*)
---

Follow this workflow exactly, using the bf-root-server tool:

!`python "${CLAUDE_PLUGIN_ROOT}/scripts/bf-root-server.py" prompt get write_relevance --arg goal="$ARGUMENTS" --text`
