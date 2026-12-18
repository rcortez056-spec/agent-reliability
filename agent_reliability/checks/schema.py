"""Schema check: breaking changes between two JSON samples named in the config."""

from __future__ import annotations

import os

from ..core import CheckOutcome, Finding
from ..vendored.schemadrift import diff, infer, load_documents
from ..vendored.schemadrift.diff import flat_changes


def _resolve(root, name):
    return name if os.path.isabs(name) else os.path.join(root, name)


def run(root, config):
    outcome = CheckOutcome("schema")
    if not config.schemas:
        outcome.note = "no schema pairs in the config"
        return outcome
    for old_name, new_name in config.schemas:
        outcome.scanned += 1
        try:
            old = infer(load_documents(_resolve(root, old_name)))
            new = infer(load_documents(_resolve(root, new_name)))
        except (OSError, ValueError) as error:
            outcome.findings.append(Finding(
                "schema", "SCH900", "medium", new_name, 1,
                f"could not compare {old_name} with {new_name}: {error}",
                "Check that both sample files exist and contain valid JSON.",
            ))
            continue
        for path, change in flat_changes(diff(old, new)):
            if not change["breaking"]:
                continue
            outcome.findings.append(Finding(
                "schema", "SCH001", "high", new_name, 1,
                f"{path}: {change['message']} (compared with {old_name})",
                "Update the code that reads this field, or restore the old shape.",
            ))
    return outcome
