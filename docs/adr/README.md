# Architecture Decision Records

One decision per file, `NNNN-slug.md`, numbered one above the highest present.
**The directory listing is the index** — there is deliberately no table here, so a
change that makes a decision touches its own file and nothing else.

Records are immutable once merged. Append detail freely; never rewrite or remove what
a section already said. Retire a decision by adding a banner beneath its status line
rather than editing the decision:

```markdown
> **Superseded by [NNNN](NNNN-slug.md)** (YYYY-MM-DD)
```

Each record carries Status, Context, Decision, Consequences, and Considered &
rejected. In that last section every ground opens with `verified:` — the command run
and what it produced — or `judgment:` for fit, cost, or taste. A rejected alternative
is the road nobody drives and nobody re-tests, so the evidence for rejecting it has to
survive without anyone revisiting it.

`.github/workflows/records.yml` gates this directory on every pull request. It checks
shape and resists erasure; it cannot tell whether a decision was right. That part is
the reader's job, which is why records land in the diff.

## Relationship to the D-numbered decisions

`docs/design/overview.md` carries a table of settled decisions D1–D9 that predate this
directory. Those stay frozen at their numbers — more than twenty places across the design docs
reference them — and the table's `Record` column links here for everything decided
since. New decisions are ADRs, not new D-numbers.
