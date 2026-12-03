# 0004. Keep filtering and report figures out of the model

- Status: Accepted
- Date: 2026-12-03

## Context

Some steps have one right answer: which emails qualify, and what today's order total is. The
model adds value on judgment calls, such as "is this really an approval request?", and on writing.

## Decision

- `inbox.find_candidates()` filters in code: subject keyword, own mail, sender allowlist, already
  processed, per-poll cap. It assigns the `approval` / `order_report` kind. No agent runs when
  nothing qualifies.
- `reports.build_report()` computes every figure and the CSV in code. The model only writes the
  email text around the figures it is given.
- The model decides: approve, skip, or delegate to the sub-agent, and the report wording.

## Consequences

- Idle polls cost nothing. Figures are exact and can be tested without the model.
- The evals (0006) check that the email text uses the computed figures and not injected ones.
