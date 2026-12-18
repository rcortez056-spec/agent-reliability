# Vendored code

These four folders are copies of the author's own MIT-licensed tools, so that
agent-reliability needs no installs. Each file is unchanged from its source repo
at the commit shown. Only the modules the scan uses are copied (no command
line or report code; for env-check only `scan.py`, whose file readers are used
with this tool's own file walk).

| Folder | Source repo | Commit |
|--------|-------------|--------|
| `envcheck/` | rcortez056-spec/env-check | a0f8932 |
| `schemadrift/` | rcortez056-spec/schema-drift | e86b27c |
| `loglens/` | rcortez056-spec/log-lens | d91de43 |
| `mcp_config_audit/` | rcortez056-spec/mcp-config-audit | ed87fd2 |

The secret patterns in `agent_reliability/checks/secrets.py` are a Python port
of rcortez056-spec/paste-guard (a JavaScript tool).
