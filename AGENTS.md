# AGENTS.md

## Canonical code style

Before writing, reviewing, or modifying code, read the current `code_style.md` directly from the `master` branch of `apodgorny/Knowledge`:

https://github.com/apodgorny/Knowledge/blob/master/code_style.md

This file is the sole authority for code style. Do not rely on copies in chats, project attachments, memory, or local directories: they may be outdated.

If the canonical file cannot be retrieved, report that limitation and do not claim compliance. Re-read the canonical file for each new code task rather than assuming previously retrieved rules are still current.

## Shared CI runner and job names

Follow the canonical [Almasi CI and shared runner economy](https://github.com/apodgorny/Knowledge/blob/master/code_style.md#almasi-ci-and-shared-runner-economy) rules. Use descriptive repository-qualified job names and avoid unnecessary work on shared runners. Preserve any stricter repository-specific CI and benchmark requirements.
