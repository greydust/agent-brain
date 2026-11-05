# Agent-operated distillation

Requires Python 3.9 or later, Git, a configured Git author, and push access to `origin/main`. Run from a clean checkout on `main`. Installation of this helper does not invoke an agent or schedule runs. The fresh-context subagent requested by `BRAIN.md` operates this session.

Start the following command in an interactive terminal session with stdin kept open. For tool-based execution, use a persistent PTY session and keep its session ID for subsequent input.

```sh
python -u distill/run.py
```

The helper acquires an operating-system lock, checks `last_update`, fetches and rebases, and returns a JSON response. `ready` includes pending filenames and hashes. `resumed` includes the saved run state. `locked`, `not_due`, and `complete` end the process. `--force` bypasses only the 24-hour check. `--root PATH` selects a different checkout.

1. Read the pending worklogs and applicable memories and previous distiller logs. Edit memories according to `distill/PROCEDURE.md`.
2. Send the following line to the session to capture the end cutoff and final worklog list. Review every listed worklog, including arrivals since the initial pass. The selection uses file modification times through the cutoff. New files after this snapshot remain pending for the next run, even if their timestamps are old.

```json
{"command":"cutoff"}
```

3. Replace the placeholder in the returned `log` path with concise reasons for each memory change and decisions about missing memories. Record a no-change pass when applicable. The helper appends a machine-readable receipt containing the cutoff and processed filenames and hashes during publication.
4. Send the following line after completing the review.

```json
{"command":"publish"}
```

The helper stages only memory changes and this run's log, commits, pushes, verifies the remote receipt, then archives the exact processed files and updates local `last_update`. Other working-tree changes cause an error. Files added after the snapshot stay pending. `complete` ends the process and releases the lock.

Use `{"command":"scan"}` to list currently pending logs without changing the snapshot. Use `{"command":"quit"}` to stop and retain recovery state. EOF or process death also releases the lock. Leave the lock file in place, since deleting a locked file could allow a second owner on some operating systems.

While reviewing, send `{"command":"heartbeat"}` at least once per minute and verify the `alive` response before continuing edits. The helper exits with `expired` after ten minutes waiting for input, preserving edits and recovery state and releasing its lock even if the abandoned terminal keeps stdin open. Any command restarts the wait. Set `--idle-timeout SECONDS` to change this interval. The timeout applies while waiting for agent input, after startup and between commands. It does not interrupt an executing Git operation. If the session expires, stop editing and restart the helper to reacquire the lock before continuing. Send heartbeats from the agent itself so they stop when the agent disappears.

## Recovery

Restart the same command. The ignored `.distill-state.json` preserves the final snapshot and log path. Before the cutoff, review pending worklogs again. After the cutoff, resume the saved review. If publication already succeeded, startup finishes any remaining archive moves and writes the original cutoff.

If a push failed, send `publish` again after fixing connectivity. If another station advanced main, the helper stops publication for agent review. Commit the current run's edits if needed, rebase onto `origin/main`, resolve conflicts, review that station's decisions, revise your memories and log, then retry. The helper never discards edits during recovery.

When a rebase conflicts, edit each conflicted memory based on both stations' evidence, stage the resolutions, and run `git rebase --continue`. Repeat until Git finishes the rebase, then update your distiller log with the reconciliation reason and retry `publish`. Publication is blocked throughout an unfinished rebase, including after conflicts have been staged. If the helper exits mid-rebase, restarting it reacquires the lock and resumes the saved run so the agent can finish or abort the rebase. Worklogs stay pending until successful publication.

Completed worklogs must remain immutable. A changed selected worklog stops publication or archiving. Preserve its changed contents under a new unique worklog filename and restore the selected file's reviewed contents before retrying. Archive collisions likewise stop recovery and preserve both copies for inspection. Retain the journal until the helper completes the run.

## Verification

```sh
python distill/test_run.py
```

The tests use disposable local repositories and a bare remote. They exercise real process locks, crash recovery, abandoned-agent expiration with stdin left open, heartbeat renewal, the 24-hour check, late arrivals, competing pushes, changed worklogs, and recovery after publication.
