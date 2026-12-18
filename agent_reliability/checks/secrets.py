"""Secrets check: a Python port of the paste-guard detectors, run over the files in a repo.

Findings never contain the secret itself, only its kind, its place and its length.
"""

from __future__ import annotations

import re

from ..core import CheckOutcome, Finding, read_text, walk_files

SEVERITY = {"high": 3, "medium": 2, "low": 1}

SKIP_NAMES = {
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock",
    "Pipfile.lock", "Cargo.lock", "composer.lock", "go.sum", "uv.lock",
}
SKIP_EXTS = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".zip", ".gz",
    ".tar", ".woff", ".woff2", ".ttf", ".eot", ".mp4", ".mov", ".mp3", ".wav",
    ".pyc", ".so", ".dll", ".exe", ".map", ".svg",
}

_PLACEHOLDER = re.compile(
    r"^(?:"
    r"[x*#.\-_]+|"
    r"change[_-]?me.*|your[_-].*|example.*|sample.*|dummy.*|placeholder.*|"
    r"redacted.*|\[redacted.*|password|secret|token|"
    r"<.*>|\$.*|%.*%|\{.*\}|"
    r"process\.env.*|os\.environ.*|os\.getenv.*|getenv.*|env\[.*"
    r")$",
    re.IGNORECASE,
)


_PLACEHOLDER_ANYWHERE = re.compile(r"your[_-]|[_-]here$|changeme|placeholder", re.IGNORECASE)


def is_placeholder(value):
    return bool(_PLACEHOLDER.match(value) or _PLACEHOLDER_ANYWHERE.search(value))


def luhn_ok(digits):
    total, alt = 0, False
    for char in reversed(digits):
        n = ord(char) - 48
        if alt:
            n *= 2
            if n > 9:
                n -= 9
        total += n
        alt = not alt
    return total % 10 == 0


def _accept_not_placeholder(value):
    return not is_placeholder(value)


def _accept_assignment(value):
    if is_placeholder(value) or re.search(r"[^A-Za-z]", value) is None:
        return False
    if re.match(r"^(?:https?|wss?|ftp)://", value, re.IGNORECASE):
        return False  # a URL assigned to TOKEN_URL or API_KEY_URL is an address, not a secret
    if re.match(r"^[A-Za-z_][\w.]*\(", value):
        return False  # a function call, like get_token(), is code, not a secret
    # lowercase words joined by - _ or . look like a name or slug, not a secret
    return re.match(r"^[a-z]+(?:[-_.][a-z]+)+$", value) is None


def _accept_ssn(value):
    a = value[:3]
    return a not in ("000", "666") and a[0] != "9" and value[4:6] != "00" and value[7:] != "0000"


def _issuer_ok(digits):
    """15 digits starting 34 or 37 (Amex), or 16 digits for Visa, Mastercard, Discover, JCB."""
    if len(digits) == 15:
        return digits[:2] in ("34", "37")
    if len(digits) == 16:
        two, four = int(digits[:2]), int(digits[:4])
        return (
            digits[0] == "4"
            or 51 <= two <= 55
            or 2221 <= four <= 2720
            or digits[:4] == "6011"
            or digits[:2] == "65"
            or 3528 <= four <= 3589
        )
    return False


def _accept_card(value):
    digits = re.sub(r"[ -]", "", value)
    return _issuer_ok(digits) and luhn_ok(digits)


# (id, label, severity, regex, uses_prefix_group, accept function or None)
DETECTORS = [
    ("private-key", "Private key", "high",
     r"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY(?: BLOCK)?-----[\s\S]*?(?:-----END (?:[A-Z]+ )*PRIVATE KEY(?: BLOCK)?-----|$)",
     False, None, 0),
    ("aws-access-key", "AWS access key ID", "high",
     r"\b(?:AKIA|ASIA|AGPA|AIDA|AROA)[0-9A-Z]{16}\b", False, None, 0),
    ("github-token", "GitHub token", "high",
     r"\b(?:gh[pousr]_[A-Za-z0-9]{36,255}|github_pat_[A-Za-z0-9_]{22,255})(?![A-Za-z0-9_])", False, None, 0),
    ("anthropic-key", "Anthropic API key", "high", r"\bsk-ant-[A-Za-z0-9_-]{20,}", False, None, 0),
    ("openai-key", "OpenAI-style API key", "high",
     r"\bsk-(?!ant-)(?:proj-|svcacct-)?[A-Za-z0-9_-]{32,}", False, None, 0),
    ("stripe-key", "Stripe live key", "high", r"\b[sr]k_live_[A-Za-z0-9]{16,}(?![A-Za-z0-9])", False, None, 0),
    ("slack-token", "Slack token", "high", r"\bxox[baprs]-[A-Za-z0-9-]{10,}", False, None, 0),
    ("google-api-key", "Google API key", "high", r"\bAIza[0-9A-Za-z_-]{35}(?![0-9A-Za-z_-])", False, None, 0),
    ("jwt", "JSON Web Token", "medium",
     r"\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}", False, None, 0),
    ("bearer-token", "Bearer token", "high",
     r"(\bBearer\s+)([A-Za-z0-9._~+/=-]{20,})", True, _accept_not_placeholder, 0),
    ("url-password", "Password in URL", "high",
     r"(\b[a-z][a-z0-9+.-]{0,19}://[^\s:@/]{1,64}:)([^\s@/]{3,128})(?=@)", True, _accept_not_placeholder, re.IGNORECASE),
    ("secret-assignment", "Secret in an assignment", "medium",
     r"(\b[\w.-]{0,40}(?:password|passwd|pwd|secret|api[_-]?key|apikey|access[_-]?token|auth[_-]?token|token|private[_-]?key|client[_-]?secret)[\w.-]{0,20}[\"']?\s*[:=]\s*[\"']?)([^\s\"'`,;]{8,})",
     True, _accept_assignment, re.IGNORECASE),
    ("ssn", "US Social Security number", "high",
     r"(^|[^\d-])(\d{3}-\d{2}-\d{4})(?![\d-])", True, _accept_ssn, 0),
    ("credit-card", "Payment card number", "high",
     r"(^|[^\d])((?:\d[ -]?){12,18}\d)(?!\d)", True, _accept_card, 0),
    ("email", "Email address", "low",
     r"\b[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9-]{1,63}(?:\.[A-Za-z0-9-]{1,63}){0,6}\.[A-Za-z]{2,24}\b", False, None, 0),
    ("us-phone", "US phone number", "medium",
     r"(^|[^\d-])((?:\+?1[\s.-]?)?(?:\(\d{3}\)\s?|\d{3}[\s.-])\d{3}[\s.-]\d{4})(?![\d-])", True, None, 0),
]

_COMPILED = [
    (did, label, sev, re.compile(pattern, flags), prefix, accept, order)
    for order, (did, label, sev, pattern, prefix, accept, flags) in enumerate(DETECTORS)
]

DETECTOR_IDS = tuple(d[0] for d in DETECTORS)


CODE_EXTS = {
    ".py", ".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".go", ".java", ".rb",
    ".rs", ".php", ".cs", ".kt", ".swift", ".c", ".cc", ".cpp", ".h", ".sh",
}


def scan(text, ignore=(), code=False):
    """Return findings as dicts: id, label, severity, start, end, line. Overlaps keep the more severe one.

    With code=True the file is source code, where `token = get_token()` is not a secret. A
    secret-assignment is then only reported when the value is a quoted string.
    """
    skip = set(ignore)
    found = []
    for order, (did, label, sev, regex, prefix, accept, _o) in enumerate(_COMPILED):
        if did in skip:
            continue
        for match in regex.finditer(text):
            if match.end() == match.start():
                continue
            if prefix:
                value, start = match.group(2), match.start(1) + len(match.group(1))
            else:
                value, start = match.group(0), match.start()
            if accept is not None and not accept(value):
                continue
            if code and did == "secret-assignment":
                if start == 0 or text[start - 1] not in "\"'" or any(c in value for c in "()"):
                    continue
            found.append({"id": did, "label": label, "severity": sev,
                          "start": start, "end": start + len(value), "order": order})
    found.sort(key=lambda f: (-SEVERITY[f["severity"]], -(f["end"] - f["start"]), f["order"]))
    kept = []
    for item in found:
        if any(item["start"] < k["end"] and k["start"] < item["end"] for k in kept):
            continue
        kept.append(item)
    kept.sort(key=lambda f: f["start"])
    for item in kept:
        item["line"] = text.count("\n", 0, item["start"]) + 1
        item["length"] = item["end"] - item["start"]
    return kept


def run(root, config):
    outcome = CheckOutcome("secrets")
    for path, relpath in walk_files(root, config):
        name = relpath.rsplit("/", 1)[-1]
        if name in SKIP_NAMES or any(name.lower().endswith(ext) for ext in SKIP_EXTS) or ".min." in name:
            continue
        text = read_text(path)
        if text is None:
            continue
        outcome.scanned += 1
        code = "." + name.rsplit(".", 1)[-1].lower() in CODE_EXTS if "." in name else False
        for item in scan(text, config.secrets_ignore, code=code):
            outcome.findings.append(Finding(
                "secrets", "SEC-" + item["id"], item["severity"], relpath, item["line"],
                f"{item['label']} ({item['length']} characters; the value is not shown)",
                "Remove it from the file, rotate it if it was ever real, and load it from the environment.",
            ))
    return outcome
