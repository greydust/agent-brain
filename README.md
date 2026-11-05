# Agent Brain

A shared memory workflow for coding agents. It helps Codex and Claude carry useful lessons between sessions and projects, while keeping your personal memory in your own private repository.

Agents read shared instructions and relevant memories, then record reusable findings in local worklogs. When the last distillation is at least 24 hours old, the instructions ask the agent to launch a fresh-context subagent to review those findings, update memories, and commit and push them to your private remote. This is agent-driven, not a background service.

## Get started

You need Git, Python 3.9+, PowerShell 7+, and an agent that supports subagents. On Windows, enable Developer Mode or run installation from an elevated PowerShell to create symbolic links.

1. Create an **empty private repository** for your brain, then clone this framework into a stable local directory:

   ```powershell
   git clone https://github.com/greydust/agent-brain.git brain
   cd brain
   git remote set-url origin <YOUR-PRIVATE-REPOSITORY-URL>
   ```

2. In your private copy, allow memories and distillation logs to be tracked, and create the initial memory guide:

   ```powershell
   (Get-Content .gitignore | Where-Object { $_ -notin '/memory/', '/distiller/' }) | Set-Content .gitignore
   New-Item -ItemType Directory -Force memory | Out-Null
   Set-Content memory/README.md 'Store general lessons in memory/general/ and project lessons in memory/project/<project>/. Follow distill/PROCEDURE.md to distill worklogs.'
   git add .gitignore memory/README.md
   git commit -m "Initialize private brain"
   git push -u origin main
   ```

   Configure your Git author and remote authentication first if needed. Keep worklogs, backups, archives, and station state ignored.

3. Install the shared instructions:

   ```powershell
   pwsh -File ./install/install.ps1
   ```

   This links `~/.brain` to your checkout and points Codex's `AGENTS.md` and Claude's `CLAUDE.md` at `BRAIN.md`, preserving existing instructions in local backups. Use `-Tool Codex` or `-Tool Claude` to install only one.

Start a new agent session and work normally. Memories live under `memory/`; pending findings stay local under `worklog/`. The distiller needs a clean checkout on `main` and push access to your private `origin/main`. Never use this public repository as the remote for your live brain.

See [installation and uninstall](install/README.md), the [distillation procedure](distill/PROCEDURE.md), and [helper operation and recovery](distill/README.md) for details.
