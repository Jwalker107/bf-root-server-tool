---
description: Summarize outstanding patch content for a BigFix computer or group.
argument-hint: <computer or group>
allowed-tools: Bash(python:*)
---

Follow this workflow exactly, using the bf-root-server tool:

!`python "${CLAUDE_PLUGIN_ROOT}/scripts/bf-root-server.py" prompt get patch_status --arg target="$ARGUMENTS" --text`
