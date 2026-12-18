"""MCP config check: find MCP config files and run the mcp-config-audit rules on each."""

from __future__ import annotations

from ..core import CheckOutcome, Finding, read_text, walk_files
from ..vendored.mcp_config_audit import RULES, audit_text

CONFIG_FILENAMES = {
    ".mcp.json", "mcp.json", "mcp_config.json", "mcp-servers.json",
    "claude_desktop_config.json", ".claude.json",
}


def run(root, config):
    outcome = CheckOutcome("config")
    for path, relpath in walk_files(root, config, names=CONFIG_FILENAMES):
        text = read_text(path)
        if text is None:
            continue
        outcome.scanned += 1
        try:
            result = audit_text(text)
        except ValueError as error:
            outcome.findings.append(Finding(
                "config", "MCP000", "medium", relpath, 1,
                f"could not read this MCP config: {error}",
                "Fix the JSON so the servers in it can be checked.",
            ))
            continue
        for item in result.findings:
            outcome.findings.append(Finding(
                "config", item.rule, item.severity, relpath, 1,
                f"server '{item.server}' ({item.where}): {item.message}",
                item.fix,
            ))
    if outcome.scanned == 0:
        outcome.note = "no MCP config file found"
    return outcome


def rule_names():
    return {rule: name for rule, (name, _fix) in RULES.items()}
