"""Retry check: loops that retry a failing call with no delay, no backoff or no limit.

This is a heuristic read of the code, not a proof. It looks for the usual shape of a
hand-written retry loop: a loop with a try/except inside it, where success leaves the loop
and a failure goes round again. Retries done by a library (tenacity, p-retry and so on) are
not looked at.
"""

from __future__ import annotations

import ast
import re

from ..core import CheckOutcome, Finding, read_text, walk_files

PY_EXT = {".py"}
JS_EXT = {".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx"}

FIX_DELAY = "Wait between tries, and grow the wait each time (exponential backoff)."
FIX_BACKOFF = "Grow the wait after each failure instead of sleeping the same time (exponential backoff)."
FIX_JITTER = "Add random jitter to the wait so many clients do not retry at the same moment."
FIX_LIMIT = "Give the loop a maximum number of tries or a deadline, and raise when it is reached."


# ---------------------------------------------------------------- Python


def _local_nodes(node):
    """Descendants of node, not crossing into nested functions, lambdas or classes."""
    stack = list(ast.iter_child_nodes(node))
    while stack:
        current = stack.pop()
        yield current
        if isinstance(current, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
            continue
        stack.extend(ast.iter_child_nodes(current))


def _nearest_loop(parents, node):
    current = parents.get(node)
    while current is not None:
        if isinstance(current, (ast.While, ast.For, ast.AsyncFor)):
            return current
        if isinstance(current, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
            return None
        current = parents.get(current)
    return None


def _is_range_for(loop):
    if not (
        isinstance(loop, (ast.For, ast.AsyncFor))
        and isinstance(loop.iter, ast.Call)
        and isinstance(loop.iter.func, ast.Name)
        and loop.iter.func.id in ("range", "xrange")
    ):
        return False
    # range(len(items)) walks items, it does not count attempts
    for node in ast.walk(loop.iter):
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "len":
            return False
    return True


def _leaves(handler):
    """True if a handler's top level ends the attempt (raise, return, break)."""
    return any(isinstance(stmt, (ast.Raise, ast.Return, ast.Break)) for stmt in handler.body)


def _success_exit(parents, loop, try_node):
    for stmt in try_node.body + try_node.orelse:
        for node in [stmt, *_local_nodes(stmt)]:
            if isinstance(node, ast.Return):
                return True
            if isinstance(node, ast.Break) and _nearest_loop(parents, node) is loop:
                return True
    return False


def _sleep_calls(loop):
    calls = []
    for node in _local_nodes(loop):
        if isinstance(node, ast.Call):
            func = node.func
            name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
            if name == "sleep":
                calls.append(node)
    return calls


def _has_jitter(loop):
    for node in _local_nodes(loop):
        name = getattr(node, "id", None) or getattr(node, "attr", None) or ""
        if any(word in name.lower() for word in ("random", "jitter", "uniform", "randint")):
            return True
    return False


def _has_give_up(loop):
    """An `if <comparison>:` inside the loop whose branch raises, breaks or returns."""
    for node in _local_nodes(loop):
        if isinstance(node, ast.If) and any(isinstance(n, ast.Compare) for n in ast.walk(node.test)):
            for stmt in node.body:
                if any(isinstance(n, (ast.Raise, ast.Break, ast.Return)) for n in [stmt, *_local_nodes(stmt)]):
                    return True
    return False


def _constant_true(test):
    return isinstance(test, ast.Constant) and bool(test.value) is True


def check_python(text, relpath):
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return []
    parents = {}
    for parent in ast.walk(tree):
        for child in ast.iter_child_nodes(parent):
            parents[child] = parent
    loops = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Try) or node.__class__.__name__ == "TryStar":
            loop = _nearest_loop(parents, node)
            if loop is None or not (isinstance(loop, ast.While) or _is_range_for(loop)):
                continue
            if not node.handlers or not _success_exit(parents, loop, node):
                continue
            if all(_leaves(handler) for handler in node.handlers):
                continue
            loops[loop] = True
    findings = []
    for loop in sorted(loops, key=lambda item: item.lineno):
        findings.extend(_judge_python(loop, relpath))
    return findings


def _judge_python(loop, relpath):
    out = []
    sleeps = _sleep_calls(loop)
    if not sleeps:
        out.append(Finding("retry", "RTY001", "high", relpath, loop.lineno,
                           "retry loop with no delay: a failing call is tried again at once", FIX_DELAY))
    else:
        constant = all(
            call.args and isinstance(call.args[0], ast.Constant) and isinstance(call.args[0].value, (int, float))
            for call in sleeps
        )
        if constant:
            out.append(Finding("retry", "RTY002", "medium", relpath, loop.lineno,
                               "retry loop waits the same time after every failure (no backoff)", FIX_BACKOFF))
        elif not _has_jitter(loop):
            out.append(Finding("retry", "RTY003", "low", relpath, loop.lineno,
                               "retry loop has no random jitter in its wait", FIX_JITTER))
    if isinstance(loop, ast.While) and _constant_true(loop.test) and not _has_give_up(loop):
        out.append(Finding("retry", "RTY004", "high", relpath, loop.lineno,
                           "retry loop with no limit: it can run forever if the call keeps failing", FIX_LIMIT))
    return out


# ------------------------------------------------------------ JavaScript


def _blank(text):
    """Replace string, template and comment contents with spaces, keeping offsets and newlines."""
    out, i, n = [], 0, len(text)
    while i < n:
        c = text[i]
        if c == "/" and text[i:i + 2] == "//":
            j = text.find("\n", i)
            j = n if j == -1 else j
            out.append(" " * (j - i))
            i = j
        elif c == "/" and text[i:i + 2] == "/*":
            j = text.find("*/", i + 2)
            j = n if j == -1 else j + 2
            out.append("".join(ch if ch == "\n" else " " for ch in text[i:j]))
            i = j
        elif c in "\"'`":
            j = i + 1
            while j < n and text[j] != c:
                j += 2 if text[j] == "\\" else 1
            j = min(j + 1, n)
            out.append(c + "".join(ch if ch == "\n" else " " for ch in text[i + 1:j - 1]) + (c if j - 1 > i else ""))
            i = j
        else:
            out.append(c)
            i += 1
    return "".join(out)


def _block(text, open_index):
    """Text from the { at open_index to its matching }, or None."""
    depth = 0
    for j in range(open_index, len(text)):
        if text[j] == "{":
            depth += 1
        elif text[j] == "}":
            depth -= 1
            if depth == 0:
                return text[open_index:j + 1]
    return None


_JS_LOOP = re.compile(
    r"\b(?P<head>while\s*\(\s*(?:true|1)\s*\)|for\s*\(\s*;\s*;\s*\)"
    r"|for\s*\([^;{}]*;[^;{}]*;[^;{}]*\)|while\s*\([^{};]*\))\s*\{"
)
_JS_RETRYISH = re.compile(r"attempt|retr(?:y|ies)|tries|\btry\b|backoff", re.IGNORECASE)
_JS_GIVE_UP = re.compile(r"\bif\s*\([^)]*[<>]=?[^)]*\)\s*\{?\s*(?:throw|break|return)\b")
_JS_SLEEP = re.compile(r"\b(?:setTimeout|sleep|delay|wait)\s*\(([^;]*)", re.S)


def _js_counts_attempts(head):
    """A counted loop is a retry loop only if it counts attempts, not items.

    `for (i = 0; i < 3; i++)` and `while (attempt < max)` count attempts. `i < items.length`
    walks items, and a bare `while (queue.length)` is not about retries.
    """
    if _JS_RETRYISH.search(head):
        return True
    bound = re.search(r"[<>]=?\s*([^;)]+)", head)
    if head.startswith("for") and bound:
        rhs = bound.group(1).strip()
        return bool(re.match(r"^\d+$", rhs))
    return False


def check_js(text, relpath):
    clean = _blank(text)
    findings = []
    for match in _JS_LOOP.finditer(clean):
        brace = match.end() - 1
        body = _block(clean, brace)
        if body is None:
            continue
        try_match = re.search(r"\btry\s*\{", body)
        catch_match = re.search(r"\bcatch\s*(?:\([^)]*\))?\s*\{", body)
        if not try_match or not catch_match:
            continue
        try_body = _block(body, try_match.end() - 1) or ""
        catch_body = _block(body, catch_match.end() - 1) or ""
        if not re.search(r"\b(?:break|return)\b", try_body):
            continue
        if re.search(r"\b(?:throw|break|return)\b", catch_body):
            continue
        line = clean.count("\n", 0, match.start()) + 1
        head = match.group("head")
        unbounded = bool(re.match(r"while\s*\(\s*(?:true|1)\s*\)|for\s*\(\s*;\s*;\s*\)", head))
        if not unbounded and not _js_counts_attempts(head):
            continue
        sleeps = _JS_SLEEP.findall(body)
        if not sleeps:
            findings.append(Finding("retry", "RTY001", "high", relpath, line,
                                    "retry loop with no delay: a failing call is tried again at once", FIX_DELAY))
        else:
            constant = all(re.search(r",\s*\d[\d_]*\s*\)", s) or re.match(r"\s*\d[\d_]*\s*\)", s) for s in sleeps)
            if constant:
                findings.append(Finding("retry", "RTY002", "medium", relpath, line,
                                        "retry loop waits the same time after every failure (no backoff)", FIX_BACKOFF))
            elif not re.search(r"Math\.random|jitter", body, re.I):
                findings.append(Finding("retry", "RTY003", "low", relpath, line,
                                        "retry loop has no random jitter in its wait", FIX_JITTER))
        if unbounded and not _JS_GIVE_UP.search(body):
            findings.append(Finding("retry", "RTY004", "high", relpath, line,
                                    "retry loop with no limit: it can run forever if the call keeps failing", FIX_LIMIT))
    return findings


def run(root, config):
    outcome = CheckOutcome("retry")
    for path, relpath in walk_files(root, config, exts=PY_EXT | JS_EXT):
        text = read_text(path)
        if text is None:
            continue
        outcome.scanned += 1
        if path.lower().endswith(".py"):
            outcome.findings.extend(check_python(text, relpath))
        else:
            outcome.findings.extend(check_js(text, relpath))
    return outcome
