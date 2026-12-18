"""Report formats: terminal text, JSON, markdown (PR comment) and one self-contained HTML page."""

from __future__ import annotations

import html
import json
import os

from . import __version__
from .core import SEVERITIES
from .scan import Report

MARKER = "<!-- agent-reliability -->"
MAX_ROWS = 50


def _fixes(report):
    seen = {}
    for item in report.findings:
        seen.setdefault(item.rule, item.fix)
    return seen


def to_json(report: Report) -> str:
    return json.dumps(report.to_dict(), indent=2)


def to_text(report: Report) -> str:
    counts = report.counts()
    lines = [f"agent-reliability {__version__}: {os.path.basename(report.root) or report.root}", ""]
    for outcome in report.outcomes:
        detail = f"{outcome.scanned} scanned"
        if outcome.note:
            detail = outcome.note
        lines.append(f"  {outcome.name:<8} {len(outcome.findings):>3} finding(s)   ({detail})")
    lines.append("")
    if not report.findings:
        lines.append("No findings.")
    for item in report.findings:
        lines.append(f"{item.severity.upper():<6} {item.path}:{item.line}  {item.rule}  {item.message}")
    fixes = _fixes(report)
    if fixes:
        lines += ["", "How to fix:"]
        for rule, fix in fixes.items():
            lines.append(f"  {rule}: {fix}")
    lines.append("")
    lines.append(
        f"{counts['high']} high, {counts['medium']} medium, {counts['low']} low"
        f"  |  fail on: {report.fail_on}  |  {'PASS' if report.passed else 'FAIL'}"
    )
    return "\n".join(lines) + "\n"


def _cell(text):
    return str(text).replace("|", "\\|").replace("\n", " ")


def to_markdown(report: Report) -> str:
    counts = report.counts()
    verdict = "PASS" if report.passed else "FAIL"
    out = [MARKER, f"## Agent reliability gate: {verdict}", ""]
    out.append(
        f"{counts['high']} high, {counts['medium']} medium, {counts['low']} low. "
        f"The gate fails on **{report.fail_on}** and above."
    )
    out += ["", "| Check | Findings | Scanned |", "| --- | ---: | --- |"]
    for outcome in report.outcomes:
        scanned = outcome.note or f"{outcome.scanned} file(s)"
        out.append(f"| {outcome.name} | {len(outcome.findings)} | {_cell(scanned)} |")
    if report.findings:
        out += ["", "| Severity | Where | Rule | Problem |", "| --- | --- | --- | --- |"]
        for item in report.findings[:MAX_ROWS]:
            out.append(
                f"| {item.severity} | `{_cell(item.path)}:{item.line}` | {item.rule} | {_cell(item.message)} |"
            )
        if len(report.findings) > MAX_ROWS:
            out.append("")
            out.append(f"...and {len(report.findings) - MAX_ROWS} more. Run the scan locally for the full list.")
        out += ["", "<details><summary>How to fix</summary>", ""]
        for rule, fix in _fixes(report).items():
            out.append(f"- **{rule}**: {fix}")
        out += ["", "</details>"]
    out += ["", f"<sub>agent-reliability {__version__}. Static checks read your files; they do not run your agent.</sub>"]
    return "\n".join(out) + "\n"


_CSS = """
:root{--bg:#fafaf7;--fg:#1c1b19;--muted:#6b675f;--card:#fff;--line:#e4e1d8;--high:#b42318;--med:#b54708;--low:#475467;--ok:#067647;--accent:#1d4ed8}
@media (prefers-color-scheme:dark){:root{--bg:#14130f;--fg:#f1efe8;--muted:#a09b8e;--card:#1d1c17;--line:#34322a;--high:#f97066;--med:#fdb022;--low:#98a2b3;--ok:#47cd89;--accent:#7aa2ff}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,-apple-system,Segoe UI,sans-serif;padding:24px max(16px,env(safe-area-inset-left))}
main{max-width:980px;margin:0 auto}h1{font-size:22px;margin:0 0 4px}.sub{color:var(--muted);margin:0 0 20px}
.verdict{display:inline-block;padding:3px 12px;border-radius:999px;font-weight:700;font-size:14px;border:1px solid currentColor}
.pass{color:var(--ok)}.fail{color:var(--high)}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin:18px 0}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 14px;min-width:0}
.card b{display:block;font-size:12px;text-transform:uppercase;letter-spacing:.05em;color:var(--muted)}
.card span{font-size:26px;font-weight:700}.card small{display:block;color:var(--muted);font-size:12px}
.bar{display:flex;gap:8px;flex-wrap:wrap;margin:16px 0 8px}
.bar button{background:var(--card);color:var(--fg);border:1px solid var(--line);border-radius:999px;padding:5px 12px;cursor:pointer;font:inherit}
.bar button[aria-pressed=true]{border-color:var(--accent);color:var(--accent);font-weight:600}
table{width:100%;border-collapse:collapse;background:var(--card);border:1px solid var(--line);border-radius:10px;overflow:hidden}
.wrap{overflow-x:auto}th,td{text-align:left;padding:8px 10px;border-bottom:1px solid var(--line);vertical-align:top}
th{font-size:12px;text-transform:uppercase;letter-spacing:.05em;color:var(--muted)}
.sev{font-weight:700;font-size:12px;text-transform:uppercase}.sev.high{color:var(--high)}.sev.medium{color:var(--med)}.sev.low{color:var(--low)}
code{font:13px ui-monospace,Menlo,Consolas,monospace;word-break:break-all}
.fix{color:var(--muted);font-size:13px;margin-top:2px}footer{color:var(--muted);font-size:12px;margin-top:24px}
.none{padding:18px;background:var(--card);border:1px solid var(--line);border-radius:10px}
"""

_JS = """
(function(){var on={high:true,medium:true,low:true};var rows=[].slice.call(document.querySelectorAll('tbody tr'));
var q=document.getElementById('q');function apply(){var t=(q.value||'').toLowerCase();rows.forEach(function(r){
var ok=on[r.dataset.sev]&&(!t||r.textContent.toLowerCase().indexOf(t)>-1);r.hidden=!ok;});}
[].forEach.call(document.querySelectorAll('.bar button'),function(b){b.addEventListener('click',function(){
on[b.dataset.sev]=!on[b.dataset.sev];b.setAttribute('aria-pressed',on[b.dataset.sev]);apply();});});
q.addEventListener('input',apply);})();
"""


def to_html(report: Report) -> str:
    esc = html.escape
    counts = report.counts()
    verdict = "PASS" if report.passed else "FAIL"
    name = os.path.basename(report.root) or report.root
    parts = [
        "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">",
        "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">",
        f"<title>Agent reliability report: {esc(name)}</title><style>{_CSS}</style></head><body><main>",
        f"<h1>Agent reliability report <span class=\"verdict {verdict.lower()}\">{verdict}</span></h1>",
        f"<p class=\"sub\">{esc(name)} &middot; agent-reliability {esc(__version__)} &middot; gate fails on {esc(report.fail_on)} and above</p>",
        "<div class=\"cards\">",
    ]
    for level in reversed(SEVERITIES):
        parts.append(f"<div class=\"card\"><b>{level}</b><span>{counts[level]}</span></div>")
    for outcome in report.outcomes:
        detail = outcome.note or f"{outcome.scanned} scanned"
        parts.append(
            f"<div class=\"card\"><b>{esc(outcome.name)}</b><span>{len(outcome.findings)}</span>"
            f"<small>{esc(detail)}</small></div>"
        )
    parts.append("</div>")
    if not report.findings:
        parts.append("<p class=\"none\">No findings. Every selected check came back clean.</p>")
    else:
        parts.append("<div class=\"bar\">")
        for level in reversed(SEVERITIES):
            parts.append(f"<button type=\"button\" data-sev=\"{level}\" aria-pressed=\"true\">{level} ({counts[level]})</button>")
        parts.append("<input id=\"q\" type=\"search\" placeholder=\"Filter\" aria-label=\"Filter findings\" "
                     "style=\"flex:1;min-width:140px;padding:5px 10px;border:1px solid var(--line);border-radius:999px;"
                     "background:var(--card);color:var(--fg);font:inherit\"></div>")
        parts.append("<div class=\"wrap\"><table><thead><tr><th>Severity</th><th>Where</th><th>Rule</th><th>Problem</th></tr></thead><tbody>")
        for item in report.findings:
            parts.append(
                f"<tr data-sev=\"{item.severity}\"><td class=\"sev {item.severity}\">{item.severity}</td>"
                f"<td><code>{esc(item.path)}:{item.line}</code></td><td>{esc(item.rule)}</td>"
                f"<td>{esc(item.message)}<div class=\"fix\">{esc(item.fix)}</div></td></tr>"
            )
        parts.append("</tbody></table></div>")
    parts.append(
        "<footer>Static checks read your files; they do not run your agent. "
        "This page is one file with no network calls.</footer>"
    )
    parts.append(f"<script>{_JS}</script></main></body></html>")
    return "".join(parts)
