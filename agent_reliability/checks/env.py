"""Environment check: variables the code reads that the example env file does not list.

Uses the env-check scanners on each file, with this tool's own file walk so that
ignore_dirs and ignore_paths apply the same way as in every other check.
"""

from __future__ import annotations

import os

from ..core import CheckOutcome, Finding, UsageError, read_text, walk_files
from ..vendored.envcheck.scan import JS_EXT, PY_EXT, SYSTEM_VARS, find_example, parse_example, scan_js, scan_python


def run(root, config):
    outcome = CheckOutcome("env")
    example = None
    if config.env_example:
        example = config.env_example if os.path.isabs(config.env_example) else os.path.join(root, config.env_example)
        if not os.path.isfile(example):
            raise UsageError(f"env check: example file not found: {example}")
    else:
        example = find_example(root)

    used = {}
    for path, relpath in walk_files(root, config, exts=PY_EXT | JS_EXT):
        text = read_text(path)
        if text is None:
            continue
        hits = scan_python(text) if path.lower().endswith(".py") else scan_js(text)
        for name, line in hits:
            used.setdefault(name, []).append((relpath, line))

    skip = set(SYSTEM_VARS) | set(config.env_ignore_vars)
    documented = parse_example(example) if example else {}
    where = os.path.relpath(example, root).replace(os.sep, "/") if example else ".env.example"
    reads = [name for name in used if name not in SYSTEM_VARS]
    outcome.scanned = len(reads)

    for name in sorted(used):
        if name in documented or name in skip:
            continue
        file, line = used[name][0]
        extra = "" if len(used[name]) == 1 else f" (and {len(used[name]) - 1} more read(s))"
        outcome.findings.append(Finding(
            "env", "ENV001", "medium", file, line,
            f"{name} is read here but not listed in {where}{extra}",
            f"Add {name}= to {where} so a new checkout knows it is needed.",
        ))
    if not reads:
        outcome.note = "the code reads no environment variables"
    return outcome
