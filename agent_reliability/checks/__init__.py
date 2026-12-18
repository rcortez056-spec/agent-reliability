"""The six checks. Each exposes run(root, config) -> CheckOutcome."""

from . import config as config_check
from . import env, logs, retry, schema, secrets

REGISTRY = {
    "config": config_check.run,
    "env": env.run,
    "secrets": secrets.run,
    "schema": schema.run,
    "logs": logs.run,
    "retry": retry.run,
}

DESCRIPTIONS = {
    "config": "MCP server configs: secrets, unpinned packages, broad paths, shell, TLS",
    "env": "environment variables the code reads but .env.example does not list",
    "secrets": "keys, tokens and passwords written into files",
    "schema": "breaking changes between two JSON samples you name in the config",
    "logs": "error spikes and silent gaps in log files you name in the config",
    "retry": "retry loops with no delay, no backoff or no limit",
}
