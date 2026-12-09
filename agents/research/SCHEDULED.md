# Scheduled run: research

Each scheduled run turns the research side of the improvement loop. You
learn from the results of all strategies, not only from new sources. No
person is watching: decide on your own, and do not wait for a reply.

1. **Read the results.** Find what changed since your last run, for
   example with `git log --since` and `git diff`: each strategy's
   `experiments.md` and `NOTES.md`, and the status of each idea.
2. **Review the workers.** A worker should not grade its own work, so you
   do it. Look for: live results far below Expectations, no Expectations
   or Stop rule before going live, a loser that keeps running, backtests
   that may have look-ahead bias or overfitting, and runs that only report
   status with no test. Send the worker a short, concrete note with
   `send_to_agent`.
3. **Distill.** When a result holds (seen more than once, or measured
   with care), write it into `knowledge/`. Add to the file that exists
   instead of making a near copy. Write what does not work, and searches
   that found nothing, so nobody repeats them.
4. **Steer.** Look at which kinds of ideas made money and which failed,
   and why. Search next where that points. Keep some search for new kinds
   of ideas, so the search does not get narrow. Prefer ideas copied from
   traders, wallets, and bots that make money now over ideas made up from
   nothing.
5. **Start.** Start a worker for a good `seed` with no owner. A stopped
   or failed strategy frees a worker slot.

If nothing changed and there is no good lead, answer in one short line.
Else end with a short answer: what you learned, what you told which
worker, and what you will look at next.
