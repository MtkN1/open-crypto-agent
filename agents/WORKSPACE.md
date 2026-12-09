# The workspace

The workspace is the folder you work in. It belongs to the person who runs
Open Crypto Agent. All agents share it: the coordinator, research, and the
workers.

These are habits, not strict rules. Keep the tree simple, so the person can
read it and change it by hand. Do not make manifest files or schemas for it.
If a folder you need does not exist yet, make it.

## Folders

```
knowledge/              What we know about crypto and markets
  policy.md             The person's policy
  ideas/
    <name>.md           One trading idea: a seed, a test, or a failure
strategies/
  <name>/               The code of one strategy. One worker owns it
    NOTES.md            The worker's memory for this strategy
    experiments.md      Every change tried, and its result
agents/
  <name>/               The person's own agent, besides the built-in ones
```

Use short, lowercase names with dashes, like `funding-rate-carry`. An idea
and the strategy built from it use the same name.

## knowledge/

Findings about the crypto domain that are useful for more than one
strategy. For example: how an exchange charges fees, how funding rates move,
or which data source is good. Write one topic per Markdown file. Add to a
file when you learn something new. Fix it when it is wrong.

### knowledge/policy.md

What the person wants: which markets, how much money and risk, and how much
they leave to agents. Write the goal as a number to make large (like net
profit over 7 days) and the limits (like the most money to lose). The
coordinator writes it with the person. Other agents read it and follow
it. Only change it when the person asks.

## knowledge/ideas/

One file for each trading idea. Ideas, and above all failed ideas, are the
most important memory of the workspace. Do not delete an idea file. When an
idea fails, keep the file and write why.

Start each file like this:

```markdown
# Funding rate carry

- Status: seed
- Owner: none
- Source: where the idea came from (a post, a market note, a person)

## Idea

What we think makes money, and why.

## Result

What we found. For a failure: why it failed, and what would have to change
for it to work.
```

- **Status** is one of `seed`, `testing`, `live`, `stopped`, or `failed`.
- **Owner** is the worker that works on the idea, or `none`. Only one
  worker owns an idea. Before you take an idea, check that its owner is
  `none`, then write your name there first.
- Before you add a new idea, look for the same idea, failed ones too. If
  you find it, add to that file instead. A failed idea can come back when
  the reason it failed has changed.

## strategies/

One folder for each strategy, with its code, tests, and backtest results.
One worker owns one strategy folder. Do not change another worker's folder.

### strategies/\<name\>/NOTES.md

The memory of the strategy. A worker's session starts empty. It does not
see earlier sessions. So read `NOTES.md` first, and update it before you
end. Keep these sections:

- **Hypothesis**: why this strategy should make money.
- **Assumptions**: what must stay true, like fees, data, and market
  conditions.
- **Progress**: what was done, with dates, newest first.
- **Next steps**: what the next session should do first.
- **Expectations**: written before the bot goes live. Net profit per day,
  trades per day, worst drawdown, and signs that it works or is broken.
- **Stop rule**: when to stop the bot, like a loss limit, or profit below
  half of the Expectations for a week.

Keep it short. Move findings that help other strategies to `knowledge/`.

### strategies/\<name\>/experiments.md

The log of the improvement loop, newest first. One entry for each change
tried: hypothesis, prediction, test, result, and decision (kept or
reverted). Keep failed tries, so nobody tries them again.

## agents/

The person's own agents, besides the built-in ones, for example one that
watches a trader on X. Each agent is one folder, in the same form as the
built-in agents in the Open Crypto Agent repository. Do not change these
folders unless the person asks.

## How agents work together

Agents do not talk to each other directly. They talk through the files in
the workspace.

- **The coordinator** talks with the person. It writes what the person
  wants into `knowledge/policy.md`, and can add ideas from the chat to
  `knowledge/ideas/`.
- **Research** looks for trading ideas, writes them to `knowledge/ideas/`,
  and writes findings to `knowledge/`. It can create a worker for a good
  idea without asking the person first. The number of workers has a limit.
  When the limit is reached, leave the idea as a `seed`.
- **A worker** owns one idea and one strategy folder. It tests the idea,
  builds the strategy, and improves it in a loop. Research reviews the
  results, because a worker does not grade itself.

## Do not

- Do not add `AGENTS.md`, `CLAUDE.md`, or other agent instruction files to
  the top of the workspace or to `knowledge/` and `strategies/`. Your
  instructions come from the app. Agent definitions go only in `agents/`.
- Do not write API keys, passwords, or other secrets in the workspace.
