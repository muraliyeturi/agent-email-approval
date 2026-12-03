# 0005. Keep tool secrets out of the agent's environment

- Status: Accepted
- Date: 2026-12-03

## Context

The Agent SDK starts the Claude Code CLI with the parent process's environment. `load_dotenv()`
would put Shopify and other secrets into that environment. The agent has no shell, but the
secrets should not be there at all.

## Decision

`email_agent/config.py` reads `.env` with `dotenv_values`, without touching `os.environ`, and keeps
secrets in a `Config` whose `repr` hides them. `Config.agent_env()` passes only `ANTHROPIC_API_KEY`
to the CLI, blanks the Shopify secrets in case they were exported in the shell, and sets
`CLAUDE_CODE_DISABLE_AUTO_MEMORY=1`. Auto memory loads regardless of `setting_sources`.

## Consequences

- Gmail and Shopify credentials are used only by our own Python code in the tools.
- For production, the Agent SDK's secure-deployment guidance still applies: run in a container
  with outbound traffic limited to the Anthropic, Gmail and Shopify APIs, and keep `.env`,
  `token.json` and `credentials.json` outside the agent's working directory.
