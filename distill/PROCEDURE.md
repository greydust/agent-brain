# Memory and distillation

Store general learning in `memory/general/` and project-specific learning and conventions in `memory/project/<project>/`. Create project directories as needed.

Use the session helper in `distill/run.py` for the mechanical steps below. Follow `distill/README.md` to keep its process alive while you review and edit memory. The agent decides which lessons to retain and writes the reasons. The helper handles the lock, Git operations, final worklog snapshot, publication verification, archiving, and timestamp.

1. Acquire an exclusive station-local lock for the run, then recheck `last_update`. Exit if another distiller holds the lock or the timestamp is current. Use a lock whose ownership ends when the process exits.
2. Fetch and rebase onto the current remote main before reviewing pending worklogs. Preserve unrelated edits and local-only files throughout recovery.
3. Read pending entries in `worklog/`, excluding its README. Merge, revise, retire, or create memories as the evidence warrants. Discard redundant candidate lessons. If a report refers to guidance another station changed or removed, consult the current memory and committed distiller logs before deciding whether to reintroduce it.
4. After the initial pass, capture the UTC end cutoff and sweep again for pending entries created through that instant. Leave later arrivals for the next run. Record the exact filenames processed.
5. Write one UTC timestamp-named Markdown log in `distiller/`. Add a random suffix only on collision. List processed filenames and briefly explain each memory change or decision to leave a missing memory retired. Record a no-change pass too.
6. Commit and push the memory edits and distiller log together. On a concurrent push, fetch and reassess overlapping decisions before retrying. Only after publication, move the processed files to `archive/worklog/` and write the UTC cutoff to local `last_update`. Release the lock.
7. On interruption, preserve pending files and retry any unpublished commit. If the run was already published, use its log to finish archiving and restore its cutoff before starting another pass. Include the cutoff in the log for this purpose.
