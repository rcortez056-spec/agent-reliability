"""Run the selected checks and gather one report."""

from __future__ import annotations

import os
from dataclasses import dataclass, field

from . import __version__
from .checks import REGISTRY
from .checks.config import CONFIG_FILENAMES
from .core import CHECK_NAMES, RANK, SEVERITIES, Config, UsageError


@dataclass
class Report:
    root: str
    fail_on: str
    outcomes: list = field(default_factory=list)
    findings: list = field(default_factory=list)

    def counts(self):
        counts = {name: 0 for name in SEVERITIES}
        for item in self.findings:
            counts[item.severity] += 1
        return counts

    @property
    def failing(self):
        if self.fail_on == "never":
            return []
        limit = RANK[self.fail_on]
        return [item for item in self.findings if RANK[item.severity] >= limit]

    @property
    def passed(self):
        return not self.failing

    def to_dict(self):
        return {
            "tool": "agent-reliability",
            "version": __version__,
            "root": self.root,
            "fail_on": self.fail_on,
            "passed": self.passed,
            "counts": self.counts(),
            "checks": [
                {"name": o.name, "scanned": o.scanned, "findings": len(o.findings), "note": o.note}
                for o in self.outcomes
            ],
            "findings": [item.to_dict() for item in self.findings],
        }


def run_scan(root: str, config: Config, only=None, skip=None) -> Report:
    if not os.path.isdir(root):
        raise UsageError(f"not a folder: {root}")
    names = [n for n in CHECK_NAMES if n in config.checks]
    if only:
        bad = [n for n in only if n not in CHECK_NAMES]
        if bad:
            raise UsageError("unknown check(s): " + ", ".join(bad))
        names = [n for n in CHECK_NAMES if n in only]
    if skip:
        bad = [n for n in skip if n not in CHECK_NAMES]
        if bad:
            raise UsageError("unknown check(s): " + ", ".join(bad))
        names = [n for n in names if n not in skip]
    if not names:
        raise UsageError("no checks selected")

    report = Report(root=os.path.abspath(root), fail_on=config.fail_on)
    ignored_rules = set(config.ignore_rules)
    for name in names:
        outcome = REGISTRY[name](root, config)
        outcome.findings = [f for f in outcome.findings if f.rule not in ignored_rules]
        report.outcomes.append(outcome)
        report.findings.extend(outcome.findings)
    if "config" in names:
        # The config check already reports secrets in MCP config files, so skip the second report.
        report.findings = [
            f for f in report.findings
            if not (f.check == "secrets" and f.path.rsplit("/", 1)[-1] in CONFIG_FILENAMES)
        ]
        for outcome in report.outcomes:
            if outcome.name == "secrets":
                outcome.findings = [f for f in outcome.findings if f in report.findings]
    report.findings.sort(key=lambda f: (-RANK[f.severity], f.check, f.path, f.line, f.rule))
    return report
