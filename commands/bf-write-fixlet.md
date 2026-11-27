---
description: Write a BigFix Fixlet or Task: applicability relevance and action script together.
argument-hint: <goal>
allowed-tools: Bash(python:*)
---

Follow this workflow exactly, using the bf-root-server tool:

!`python "${CLAUDE_PLUGIN_ROOT}/scripts/bf-root-server.py" prompt get write_fixlet --arg goal="$ARGUMENTS" --text`
