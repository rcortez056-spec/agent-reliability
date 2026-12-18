"""Shared types: findings, config, and the file walker every check uses."""

from __future__ import annotations

import fnmatch
import json
import os
from dataclasses import asdict, dataclass, field

SEVERITIES = ("low", "medium", "high")
RANK = {name: index for index, name in enumerate(SEVERITIES)}

SKIP_DIRS = {
    ".git", "node_modules", "venv", ".venv", "env", "__pycache__", "dist",
    "build", ".next", ".tox", ".mypy_cache", ".pytest_cache", "site-packages",
    ".idea", ".vscode-test", "vendor", "vendored",
}

CONFIG_NAME = ".agent-reliability.json"
CHECK_NAMES = ("config", "env", "secrets", "schema", "logs", "retry")


class UsageError(Exception):
    """The folder, config file or an option is not usable (exit code 2)."""


@dataclass(frozen=True)
class Finding:
    """One problem, with where it is and what to do about it."""

    check: str
    rule: str
    severity: str
    path: str
    line: int
    message: str
    fix: str

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Config:
    fail_on: str = "medium"
    checks: tuple = CHECK_NAMES
    ignore_dirs: tuple = ()
    ignore_paths: tuple = ()
    ignore_rules: tuple = ()
    env_example: str | None = None
    env_ignore_vars: tuple = ()
    secrets_ignore: tuple = ("email", "us-phone")
    schemas: tuple = ()
    logs: tuple = ()
    log_year: int | None = None

    @property
    def skip_dirs(self):
        return SKIP_DIRS | set(self.ignore_dirs)


_KNOWN_KEYS = {
    "fail_on", "checks", "ignore_dirs", "ignore_paths", "ignore_rules",
    "env", "secrets", "schemas", "logs", "log_year",
}


def _strings(value, key):
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise UsageError(f"config: '{key}' must be a list of strings")
    return tuple(value)


def load_config(path: str | None, root: str) -> Config:
    """Read the config file. A missing default file means defaults; a missing named file is an error."""
    explicit = path is not None
    path = path or os.path.join(root, CONFIG_NAME)
    if not os.path.isfile(path):
        if explicit:
            raise UsageError(f"config file not found: {path}")
        return Config()
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError) as error:
        raise UsageError(f"cannot read config {path}: {error}") from error
    if not isinstance(data, dict):
        raise UsageError("config: the top level must be an object")
    unknown = sorted(set(data) - _KNOWN_KEYS)
    if unknown:
        raise UsageError("config: unknown key(s): " + ", ".join(unknown))

    config = Config()
    if "fail_on" in data:
        if data["fail_on"] not in SEVERITIES + ("never",):
            raise UsageError("config: 'fail_on' must be low, medium, high or never")
        config.fail_on = data["fail_on"]
    if "checks" in data:
        names = _strings(data["checks"], "checks")
        bad = [name for name in names if name not in CHECK_NAMES]
        if bad:
            raise UsageError("config: unknown check(s): " + ", ".join(bad))
        config.checks = names
    for key in ("ignore_dirs", "ignore_paths", "ignore_rules"):
        if key in data:
            setattr(config, key, _strings(data[key], key))
    env = data.get("env", {})
    if not isinstance(env, dict):
        raise UsageError("config: 'env' must be an object")
    if "example" in env:
        if not isinstance(env["example"], str):
            raise UsageError("config: 'env.example' must be a string")
        config.env_example = env["example"]
    if "ignore_vars" in env:
        config.env_ignore_vars = _strings(env["ignore_vars"], "env.ignore_vars")
    secrets = data.get("secrets", {})
    if not isinstance(secrets, dict):
        raise UsageError("config: 'secrets' must be an object")
    if "ignore_detectors" in secrets:
        config.secrets_ignore = _strings(secrets["ignore_detectors"], "secrets.ignore_detectors")
    if "schemas" in data:
        pairs = data["schemas"]
        ok = isinstance(pairs, list) and all(
            isinstance(p, dict) and isinstance(p.get("old"), str) and isinstance(p.get("new"), str)
            for p in pairs
        )
        if not ok:
            raise UsageError("config: 'schemas' must be a list of {\"old\": file, \"new\": file}")
        config.schemas = tuple((p["old"], p["new"]) for p in pairs)
    if "logs" in data:
        config.logs = _strings(data["logs"], "logs")
    if "log_year" in data:
        if not isinstance(data["log_year"], int) or isinstance(data["log_year"], bool):
            raise UsageError("config: 'log_year' must be a number")
        config.log_year = data["log_year"]
    return config


def rel(root: str, path: str) -> str:
    return os.path.relpath(path, root).replace(os.sep, "/")


def ignored(config: Config, relpath: str) -> bool:
    return any(fnmatch.fnmatch(relpath, pattern) for pattern in config.ignore_paths)


def walk_files(root: str, config: Config, names=None, exts=None, max_bytes=1_000_000):
    """Yield (absolute path, relative path) for files under root, skipping ignored folders and paths."""
    for folder, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in config.skip_dirs)
        for filename in sorted(files):
            if names is not None and filename not in names:
                continue
            if exts is not None and os.path.splitext(filename)[1].lower() not in exts:
                continue
            path = os.path.join(folder, filename)
            relpath = rel(root, path)
            if ignored(config, relpath):
                continue
            try:
                if os.path.islink(path) or os.path.getsize(path) > max_bytes:
                    continue
            except OSError:
                continue
            yield path, relpath


def read_text(path: str):
    """File text, or None if it cannot be read or looks binary."""
    try:
        with open(path, "rb") as handle:
            data = handle.read()
    except OSError:
        return None
    if b"\x00" in data[:4096]:
        return None
    return data.decode("utf-8", errors="replace")


@dataclass
class CheckOutcome:
    """What one check did: its findings, and anything it could not look at."""

    name: str
    findings: list = field(default_factory=list)
    scanned: int = 0
    note: str = ""
