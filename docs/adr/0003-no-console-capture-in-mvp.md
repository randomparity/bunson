# 0003 — Ship no console capture in MVP and record the diagnosis floor

## Status

Accepted (2026-08-22)

## Context

`BackendProvider` declares `console_url`, and the failure-handling table said an
install timeout should "collect console/log refs available". Bunson's own
architecture notes call opaque install timeouts the hardest failure class in the
system to diagnose.

There is no console support in hmc-mcp of any kind, and the gap is structural rather
than a missing wrapper: the SSH transport runs one-shot non-interactive commands
under a hard timeout, which cannot host `mkvterm` — a command that by design never
exits. Building capture means new transport primitives, not a new call.

That work carries hazards disproportionate to its size. The HMC allows one virtual
terminal per partition, so a capture can steal the session out from under an operator
mid-debug, or fail because they hold it. Release via `rmvterm` is mandatory and must
survive cancellation, timeout and transport failure, because a leaked terminal blocks
every future capture *and* the operator's own console. And a partition sitting at an
SMS or installer prompt will act on stray bytes written to its console.

## Decision

No console or vterm capture in MVP. `console_url` returns `None` for HmcProvider.
An install that fails before the agent enrolls is diagnosed from the HMC job status
and its reference codes, and nothing else. This is written into the non-goals and
into provisioning.md as a named "diagnosis floor" so it is a stated property rather
than an omission someone discovers.

When capture is built, it is prototyped inside Bunson against live hardware and a
real failed install before anything is proposed upstream, and it is a bounded
*capture* — duration, byte and idle limits, stdin closed by construction, honest
reporting of whether the terminal was released — never an interactive terminal.

## Consequences

The worst failure class in the system keeps its worst property through MVP. That is
the real cost and it is accepted knowingly: the alternative is putting a hazardous
transport primitive on the critical path of the milestone that must deliver dynamic
provisioning.

Recording the floor explicitly prevents the compounding error — a CLI command, a UI
affordance, or a runbook step written against a console that does not exist. It also
sets the bar for the eventual implementation: prototyped against hardware first,
because an upstream facade export is permanent and `mkvterm`'s real behaviour is not
something to guess at.

## Considered & rejected

- **Build console capture now, in Bunson or upstream.** verified: a case-insensitive
  sweep for `vterm|mkvterm|rmvterm|SOL` across hmc-mcp's `src/` returns nothing —
  matches appear only in `docs/hmc-cli-cheatsheet.md`. `ssh.run_hmc_command`
  (`ssh.py:19-62`) calls `connection.run(cmd, check=True, timeout=…)` inside
  `asyncio.timeout`, a one-shot exec that cannot host an interactive session.
  Rejected on sequencing, not merit: it is genuinely valuable and genuinely risky,
  and M3 is the wrong place to absorb both.
- **Promise `console_url` and implement it later.** judgment: a protocol method that
  returns a plausible-looking `None` invites callers to build around it. Declaring
  the floor is worth more than preserving the option.
- **Substitute the HMC's own reference codes as "console equivalent".** verified: the
  install job returns status and reference codes and nothing resembling installer
  output — `install_lpar_job` (`jobs.py:648`) submits six parameters and the job
  result carries no log channel. They are what Bunson records, but calling them a
  substitute would overstate what an operator gets.
