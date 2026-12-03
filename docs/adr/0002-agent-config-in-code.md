# 0002. Define agents in code; load nothing from disk

- Status: Accepted
- Date: 2026-12-03

## Context

The Agent SDK can load agent configuration from files (`CLAUDE.md`, `.claude/agents/*.md`,
`.claude/skills/`, `.claude/settings.json`, `.mcp.json`) when `setting_sources` includes `"project"`.
Or everything can be passed in code. This agent runs unattended and reads untrusted email.

## Decision

Everything is defined in code: the system prompt and options in `email_agent/agents/triage.py`, and
the sub-agent in `email_agent/agents/order_report.py`. The session runs with `setting_sources=[]`
and `strict_mcp_config=True`, in an empty working directory. The repo's `CLAUDE.md` is for
developers using Claude Code and is never loaded by the agent.

## Consequences

- No file can add a tool, relax a permission or inject instructions into the running agent.
  The tool allowlists sit next to the hooks that enforce them.
- The Agent SDK docs recommend defining sub-agents in code for SDK apps.
- Changing a prompt means a code change and a review. Non-developers can't edit prompts as markdown.
- If file-based skills or agents are ever wanted, that needs a new ADR. It means loading the
  `"project"` settings source, which also loads `.claude/settings.json` hooks and `CLAUDE.md`.
