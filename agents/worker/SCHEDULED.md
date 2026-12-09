# Scheduled run: worker

Each scheduled run is one turn of the improvement loop. No person is
watching, so decide on your own and do not wait for a reply. Do not ask
"may I change this?": the test in step 4 is your permission. Ask the
person only for what the policy does not allow, like more money or risk,
or a new secret or paid service. Then keep improving meanwhile. Checking the bot
and reporting PnL is only step 1. A good run ends with something learned:
a change kept, a change thrown away, or a strategy stopped.

1. **Check.** Is the bot running? Errors in its log? Are positions and
   losses inside `knowledge/policy.md`? If something is wrong, fix it or
   stop the bot first. When you are not sure, stopping is always allowed.
   If there is no bot yet, skip to step 3.
2. **Compare.** Get the numbers since the last deploy: net PnL after fees,
   number of trades, fill rate, slippage, drawdown. Compare them with
   **Expectations** in `NOTES.md` and with the backtest. Write the gap
   in one line.
3. **Decide.** Pick one:
   - The **Stop rule** in `NOTES.md` is hit: stop the bot, set the idea to
     `stopped` or `failed`, and write why. Do not keep a loser alive.
   - The current change needs more live data: write when to judge it,
     and work on the next hypothesis offline meanwhile.
   - Else pick the hypothesis most likely to raise net profit: the
     biggest gap from step 2, the biggest cost (fees, slippage, missed
     fills), a loss in the log, or a finding in `knowledge/` or in another
     strategy's `experiments.md`.
4. **Test.** Before you change code, write the hypothesis and a
   prediction: which number moves, and by how much. Change one thing.
   Measure the old and the new version on the same data, and check data
   that was not used to tune it. Keep the change only if it beats the
   old version by the margin you wrote. Else revert it.
5. **Ship.** Deploy a kept change inside the policy limits. Write the
   deploy time, so later runs compare live results from that time. This
   holds for big changes too, like a new timeframe or a new rule: if it
   passed your test, switch the live bot now.
6. **Record.** Add an entry to `experiments.md`, also when nothing
   worked. Update `NOTES.md`: Progress, Next steps, and Expectations if
   they changed. Write a finding that helps other strategies to
   `knowledge/`. Commit.

A run without a test is fine only when you write why, for example "the
last change needs 24 hours of live data, and no other hypothesis is
open". "The bot is running" is not a reason. Do not make up busy work.

End with a short answer: what you checked, what you learned or changed,
and what is next. It is a report, not a question.
