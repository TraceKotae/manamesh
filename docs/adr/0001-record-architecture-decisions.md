# 1. Record architecture decisions

- Status: Accepted
- Date: 2026-06-06
- Deciders: Daniel

## Context

manamesh is a declaratively-managed, security-focused self-hosting platform (NixOS + Docker + a NetBird mesh). The choices made up front — trust boundaries, network topology, the deploy model — are load-bearing and costly to reverse. We want a durable, reviewable record of *why* each significant choice was made, so the reasoning survives, onboarding isn't archaeology, and revisiting a decision is deliberate rather than accidental drift.

## Decision

Record every architecturally-significant decision as an Architecture Decision Record (ADR): a numbered Markdown file in `docs/adr/`, using the template below.

- **Naming:** `docs/adr/NNNN-kebab-case-title.md`, zero-padded sequential numbers from 0001.
- **Status lifecycle:** `Proposed` → `Accepted` → later `Deprecated` or `Superseded by ADR-NNNN`. ADRs are immutable once accepted — we don't rewrite history, we supersede; the old ADR keeps its text and gains a pointer to its replacement.
- **One decision per ADR.** A choice that is merely *implied* by another decision (not independently debatable) lives in that decision's ADR rather than getting its own.
- **What qualifies:** anything affecting security posture, trust boundaries, network topology, data flow, or the deploy/GitOps model — or anything we'd otherwise have to re-derive from the code. Routine implementation details do not.

### Template

```
# N. <title>

- Status: <Proposed | Accepted | Deprecated | Superseded by ADR-NNNN>
- Date: <YYYY-MM-DD>
- Deciders: <who>

## Context
<the forces at play — requirements, constraints, the problem. Stated neutrally.>

## Decision
<what we decided, in active voice: "Use ...", "We will ...">

## Consequences
<the resulting context — what becomes easier, what becomes harder, what we now live with. Positive, negative, and neutral.>

## Alternatives considered
<options weighed and why they lost. Omit if genuinely none.>
```

## Consequences

- Decisions and rationale are version-controlled beside the code that implements them; history shows when and why the architecture changed.
- Significant work starts by writing or amending an ADR, forcing the reasoning to be explicit before implementation — matching the project's "decide deliberately, then build something testable" philosophy.
- A small, deliberate overhead per decision, which we accept for load-bearing choices and skip for routine ones.

## Alternatives considered

- **No formal record (commit messages / memory only).** Rejected: rationale is lost, decisions drift silently, and onboarding becomes archaeology.
- **One living design document.** Rejected: it conflates current state with the *why*-history and creates merge contention on a single file; per-decision files keep each rationale immutable and reviewable in isolation.
