# Architecture decision records

One file per decision: `NNNN-short-title.md`, with Status, Context, Decision, Consequences.
Add a new record instead of rewriting an old one. To reverse a decision, add a record that
supersedes it and change the old one's status.

| # | Decision | Status |
|---|---|---|
| [0001](0001-claude-agent-sdk.md) | Build on the Claude Agent SDK | Accepted |
| [0002](0002-agent-config-in-code.md) | Define agents in code; load nothing from disk | Accepted |
| [0003](0003-guardrails-in-code.md) | Enforce security in code, in layers, not in prompts | Accepted |
| [0004](0004-deterministic-work-outside-the-model.md) | Keep filtering and report figures out of the model | Accepted |
| [0005](0005-secrets-outside-agent-environment.md) | Keep tool secrets out of the agent's environment | Accepted |
| [0006](0006-code-graded-evals.md) | Evaluate with code-graded cases against faked Gmail and Shopify | Accepted |
