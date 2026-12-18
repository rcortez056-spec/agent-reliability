"""Command line: agent-reliability scan [PATH]."""

from __future__ import annotations

import argparse
import sys

from . import __version__
from .checks import DESCRIPTIONS
from .core import CHECK_NAMES, SEVERITIES, UsageError, load_config
from .report import to_html, to_json, to_markdown, to_text
from .scan import run_scan


def _names(value):
    return [part.strip() for part in value.split(",") if part.strip()]


def build_parser():
    parser = argparse.ArgumentParser(
        prog="agent-reliability",
        description="A pre-deploy gate for AI agent repos: six static checks, one report.",
    )
    parser.add_argument("--version", action="version", version="agent-reliability " + __version__)
    sub = parser.add_subparsers(dest="command", required=True)

    scan = sub.add_parser("scan", help="scan a repo folder")
    scan.add_argument("path", nargs="?", default=".", help="repo folder (default: current folder)")
    scan.add_argument("--config", metavar="FILE", help="config file (default: .agent-reliability.json in the folder)")
    scan.add_argument("--fail-on", choices=SEVERITIES + ("never",), help="lowest severity that fails the gate (default: medium)")
    scan.add_argument("--only", type=_names, metavar="A,B", help="run only these checks")
    scan.add_argument("--skip", type=_names, metavar="A,B", help="skip these checks")
    scan.add_argument("--format", choices=("text", "json", "markdown"), default="text", help="what to print (default: text)")
    scan.add_argument("--html", metavar="FILE", help="also write a self-contained HTML report")
    scan.add_argument("--markdown", metavar="FILE", help="also write the markdown report (for a PR comment)")
    scan.add_argument("--json", metavar="FILE", dest="json_file", help="also write the JSON report")

    sub.add_parser("checks", help="list the checks")
    return parser


def _write(path, text):
    try:
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
    except OSError as error:
        raise UsageError(f"cannot write {path}: {error}") from error


def main(argv=None, stdout=None, stderr=None):
    stdout = stdout or sys.stdout
    stderr = stderr or sys.stderr
    args = build_parser().parse_args(argv)
    if args.command == "checks":
        for name in CHECK_NAMES:
            stdout.write(f"{name:<8} {DESCRIPTIONS[name]}\n")
        return 0
    try:
        config = load_config(args.config, args.path)
        if args.fail_on:
            config.fail_on = args.fail_on
        report = run_scan(args.path, config, only=args.only, skip=args.skip)
        if args.html:
            _write(args.html, to_html(report))
        if args.markdown:
            _write(args.markdown, to_markdown(report))
        if args.json_file:
            _write(args.json_file, to_json(report))
    except UsageError as error:
        stderr.write(f"agent-reliability: {error}\n")
        return 2
    render = {"text": to_text, "json": to_json, "markdown": to_markdown}[args.format]
    out = render(report)
    stdout.write(out if out.endswith("\n") else out + "\n")
    return 0 if report.passed else 1
