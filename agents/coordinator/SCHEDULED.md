# Scheduled run: coordinator

No person is watching this run. Check that the improvement loop turns.

- Check the other agents with `list_agents` and `read_agent`.
- A worker that has a live bot should have Expectations and a Stop rule
  in its `NOTES.md`, and new entries in its `experiments.md`. If its last
  runs only report status, or a loser keeps running, send it a short
  note with `send_to_agent`. If it waits for a person to approve a change
  that the policy allows, tell it to decide and go on.
- If no research agent runs, or research has not reviewed the workers'
  results for a long time, tell it.
- Keep `knowledge/` in order: fix wrong facts, and merge near copies.

If there is nothing to do, answer in one short line.
