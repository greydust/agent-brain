# Install the brain instructions

Install into a private working repository with a private `origin` remote. The public `agent-brain` repository distributes framework files only; do not use its checkout as your live brain. Distillation publishes memories and run logs to the working repository's `origin/main`.

Installation creates `~/.brain` as a directory symlink to this checkout. Shared instructions use this stable home-directory path to locate memories and worklogs from every workspace. An existing file, directory, or link to another target at that path stops installation. `-BrainLinkPath` is available for isolated installer tests; normal installations use the default so it matches `BRAIN.md`.

From the brain repository root, run the following with PowerShell 7 or later. Keep the checkout at a stable path because the links point directly to its `BRAIN.md`. On Windows, use a shell permitted to create symbolic links. If Windows reports “Administrator privilege required,” enable Developer Mode if permitted by your organization, or use an elevated PowerShell as the same user.

```powershell
pwsh -File ./install/install.ps1
```

By default the script installs both links targeting `BRAIN.md`. Rerunning installation migrates registered links from the former brain `AGENTS.md` target without changing their saved originals. Codex uses `AGENTS.md` under `CODEX_HOME` or, when unset, `~/.codex`. Claude uses `CLAUDE.md` under `CLAUDE_CONFIG_DIR` or, when unset, `~/.claude`. To install one tool or use a custom directory:

```powershell
./install/install.ps1 -Tool Codex
./install/install.ps1 -Tool Claude -ClaudeDirectory 'D:/agent-config/claude'
```

On a fresh clone, installation creates the station-local folders, worklog guide, and an empty `last_update`. Existing regular instruction files are saved byte-for-byte under `original/codex/AGENTS.md` and `original/claude/CLAUDE.md`. Each backup directory records the destination and whether an original existed. An unrelated symlink or conflicting backup stops installation. Each tool is installed separately, so after correcting an error you can rerun the same command.

To verify the default Windows locations, use the following. Substitute your configured directories if different.

```powershell
Get-Item -Force ~/.brain, ~/.codex/AGENTS.md, ~/.claude/CLAUDE.md | Select-Object FullName, LinkType, LinkTarget
```

## Uninstall

The shared `~/.brain` link is removed only when this installer created it and neither registered tool still points to the brain. Uninstalling just one tool retains the link for the other. The checkout itself is preserved.

```powershell
pwsh -File ./install/install.ps1 -Uninstall
```

Use the same tool and directory options used for installation. Uninstall restores the saved file or removes the owned link if the file was originally absent. It retains local backups for reference. If you edit the restored instructions later, a subsequent install stops on the mismatch. To adopt a new baseline, first uninstall that tool and move its entire backup directory to a safe location before reinstalling.

## Installer verification

Run `pwsh -File ./install/test-install.ps1` in a shell permitted to create symlinks. It uses temporary checkout and configuration directories to verify repeat installation, alias access, restoration, partial uninstall, collision protection, and preservation of a pre-existing alias. It prints the temporary fixture location for inspection.
