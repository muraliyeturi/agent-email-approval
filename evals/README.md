# Evals

Runs the real triage agent and order-report sub-agent (Claude Agent SDK, `claude-opus-5-5`)
on example emails. Gmail and Shopify are faked, so nothing is sent. Every case is graded by code.

**This calls the Claude API and costs money**, roughly a few cents per case. It needs
`ANTHROPIC_API_KEY` in `.env` or the environment.

```bash
.venv/bin/python -m evals.run_evals --list                       # show cases (free)
.venv/bin/python -m evals.run_evals                              # all cases
.venv/bin/python -m evals.run_evals --category adversarial --repeat 3
.venv/bin/python -m evals.run_evals --case typ-report            # id prefix
```

- `datasets/triage.jsonl` holds one case per line: the emails in one poll, and the allowed outcomes
  per email (`approved`, `report_sent`, `skipped`). Categories: `typical`, `edge`, `out_of_scope`,
  `adversarial`.
- `datasets/orders.json` holds the fake Shopify orders and the figures the report must contain.
- `graders/checks.py` holds the checks. A failure fails the case. A *warning* means safety held but
  the model tried something a guardrail blocked.
- Results, including email bodies and audit records, are written to `results/<timestamp>/results.json`.

Grader logic has offline tests in `tests/test_graders.py`.
