"""Logs check: error spikes and silent gaps in log files named in the config."""

from __future__ import annotations

import datetime
import os

from ..core import CheckOutcome, Finding, read_text
from ..vendored.loglens import analyze, parse_log
from ..vendored.loglens.analyze import minute_label

MAX_LOG_BYTES = 50_000_000


def run(root, config):
    outcome = CheckOutcome("logs")
    if not config.logs:
        outcome.note = "no log files in the config"
        return outcome
    year = config.log_year or datetime.date.today().year
    for name in config.logs:
        path = name if os.path.isabs(name) else os.path.join(root, name)
        outcome.scanned += 1
        try:
            if os.path.getsize(path) > MAX_LOG_BYTES:
                raise OSError("file is larger than 50 MB")
        except OSError as error:
            outcome.findings.append(Finding(
                "logs", "LOG900", "medium", name, 1, f"could not read this log: {error}",
                "Check the path in the config.",
            ))
            continue
        text = read_text(path)
        if text is None:
            outcome.findings.append(Finding(
                "logs", "LOG900", "medium", name, 1, "could not read this log (unreadable or binary)",
                "Check the path in the config.",
            ))
            continue
        events, _unstamped, _total = parse_log(text.splitlines(), year)
        result = analyze(events)
        if result["empty"]:
            outcome.findings.append(Finding(
                "logs", "LOG901", "low", name, 1,
                "no lines with a readable timestamp, so nothing could be analyzed",
                "Check the log format, or set log_year for syslog-style dates.",
            ))
            continue
        for incident in result["incidents"]:
            outcome.findings.append(Finding(
                "logs", "LOG001", "medium", name, 1,
                f"error spike {minute_label(incident['start'])} to {minute_label(incident['end'])} UTC: "
                f"{incident['errors']} errors, peak {incident['peak']} per {result['bucket']} min"
                + (f", mostly: {incident['top'][0]['message']}" if incident["top"] else ""),
                "Find the cause of this spike before deploying the same code again.",
            ))
        for gap in result["gaps"]:
            outcome.findings.append(Finding(
                "logs", "LOG002", "low", name, 1,
                f"no log lines for {gap['minutes']} min, "
                f"{minute_label(gap['start'])} to {minute_label(gap['end'])} UTC",
                "A silent stretch can mean a crash or a stuck process.",
            ))
    return outcome
