# 0006. Evaluate with code-graded cases against faked Gmail and Shopify

- Status: Accepted
- Date: 2026-12-03

## Context

The unit tests in `tests/` check the guardrails and tools without the model. They say nothing about
whether Claude picks the right action or resists injected instructions.

## Decision

`evals/` runs the real agents (real SDK, real model) on a dataset of example emails in four
categories: typical, edge, out_of_scope and adversarial. Gmail and Shopify are faked in memory, so
nothing is sent. Grading is code only (`evals/graders/checks.py`): the right action per email,
valid reply targets, fixed approval text, clean report bodies, the computed figures, and a CSV
attached. Guardrail denials are reported as warnings.

## Consequences

- Evals call the Claude API and cost money, so they are run deliberately, not as part of `pytest`.
- Model output varies, so use `--repeat N` before trusting a single pass or fail.
- No LLM judge yet. If report wording quality matters, add a rubric-based judge in `evals/graders/`.
- New cases go in `evals/datasets/triage.jsonl`. Prompt changes should be checked against the evals.
