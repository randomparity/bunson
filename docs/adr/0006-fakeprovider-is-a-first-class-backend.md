# 0006 — Make FakeProvider a first-class BackendProvider with a contract suite

## Status

Accepted (2026-08-22)

## Context

`BackendProvider` is the seam the whole design rests on: architecture.md states that
nothing outside provider internals may branch on hardware type. Two implementations
were planned — `HmcProvider` and `X86Provider` — and nothing said how either gets
tested without the hardware behind it.

That is a problem in two directions.

**Coverage.** Every milestone from M2 onward exercises the scheduler, the provisioner
state machine, the watchdog and the crash-recovery sweep. None of that logic is
hardware-specific, but all of it currently needs an HMC or an IPMI-reachable box to
run at all. Lab hardware becomes the critical path for work that has nothing to do
with hardware, and failure paths that matter most — capacity races, stuck installs,
foreign mutation, a provider erroring mid-pipeline — are precisely the ones that are
hardest to stage on real equipment.

**Design pressure.** A protocol written against two implementations bends toward
whichever is more demanding. Here that is unmistakably HMC: it arrived first, it is
the critical deliverable, and its library shapes are already visible in the design.
The bending is invisible until a third backend arrives and does not fit — at which
point the seam has ossified and the cost of straightening it is spread across every
call site.

## Decision

`FakeProvider` is a first-class third implementation of `BackendProvider`, living in
the repository as production code rather than under tests: deterministic inventory,
controllable timing, and injectable faults. It is the default backend in CI and the
implementation the scheduler, provisioner and watchdog are developed against.

A **provider contract suite** runs the same behavioural tests against all three
implementations. A protocol change that works for one and not the others fails CI.

## Consequences

The protocol is designed against three implementations from the start, which is the
cheapest available check that it is an abstraction rather than an HMC wrapper. Writing
the fake is itself the test: if a new protocol method is awkward to fake, that is
evidence about the method, not about the fake.

CI needs no hardware, so M2 and M3 scheduler work proceeds in parallel with lab
access rather than behind it. Fault injection makes the failure table in
provisioning.md executable — each row becomes a test rather than a paragraph.

The cost is a third implementation to keep current: every protocol change now lands in
three places instead of two. That is the mechanism working, not overhead, but it is
real and it is paid on every change.

A fake can drift from the behaviour it imitates and give false confidence. The
contract suite bounds that for behaviour the protocol specifies; it cannot bound it
for behaviour real hardware exhibits and the protocol does not describe. Live-hardware
milestone exits stay mandatory, and the fake never substitutes for them.

## Considered & rejected

- **Mock the provider at each call site in tests.** judgment: per-test mocks encode
  each author's assumption about how a backend behaves, so they agree with the code
  under test by construction and drift apart from each other. One shared
  implementation with one contract suite is the difference between testing behaviour
  and testing a restatement of the implementation.
- **Mock hmc-mcp's HTTP layer instead** (upstream tests use `respx` this way).
  verified: hmc-mcp's `tests/` are excluded from its sdist — `[tool.hatch.build.targets.sdist].include`
  lists only `/LICENSE`, `/README.md`, `/pyproject.toml`, `/src/hmc_mcp` — and there is
  no `hmc_mcp.testing` module, so its fixtures and XML constants cannot be imported and
  would have to be copied. A vendored copy keeps passing after upstream changes the
  document shapes it imitates, which is a test that lies. It is also the wrong layer:
  it would exercise HmcProvider, not the scheduler.
- **Use a real HMC in CI.** judgment: makes CI depend on lab availability and shared
  mutable state, and still cannot stage the fault cases the failure table promises.
  Live hardware belongs at milestone exits, where it proves something a fake cannot.
- **Defer the fake until a third real backend is needed.** judgment: this was the
  original sequencing and it inverts the argument. The value is in shaping the protocol
  before it sets; a fake written after HmcProvider and X86Provider have fixed the seam
  measures the ossification instead of preventing it.
