"""Compare two inferred schemas and describe how the shape drifted.

The result is a tree. Every node has:

    key       the property name, "[]" for array items, "$" for the root
    path      a readable path like  $.orders[].total
    status    "same", "added", "removed" or "changed"
    changes   list of change dicts that happened AT this node
    children  list of nodes below it that exist in either schema

A change dict is {"kind": ..., "breaking": bool, "message": str}.

"Breaking" is a heuristic from the point of view of someone who reads the NEW
data with code written for the OLD data:

    removed field          breaking   (code reads something that is gone), unless
                                      the old data already left it out sometimes
    type changed           breaking   (code expects the old type)
    became optional       breaking   (code assumes the field is always there)
    added field            not breaking
    became required        not breaking
    integer -> number      not breaking, but reported (precision may change)
"""

from .infer import is_optional

SAME, ADDED, REMOVED, CHANGED = "same", "added", "removed", "changed"

KIND_REMOVED = "removed"
KIND_ADDED = "added"
KIND_TYPE = "type_changed"
KIND_WIDENED = "widened"
KIND_OPTIONAL = "became_optional"
KIND_REQUIRED = "became_required"


def _types(node):
    return sorted(node["types"])


def _fmt(types):
    return " | ".join(types) if types else "unknown"


def _make(key, path, status):
    return {"key": key, "path": path, "status": status, "changes": [], "children": []}


def _change(kind, breaking, message):
    return {"kind": kind, "breaking": breaking, "message": message}


def _whole_subtree(node, key, path, status, was_optional=False):
    """Describe a subtree that exists on only one side.

    Removing a field that old data already left out sometimes is not breaking,
    because code written for the old data had to cope with it being absent.
    """
    out = _make(key, path, status)
    verb = "added" if status == ADDED else "removed"
    kind = KIND_ADDED if status == ADDED else KIND_REMOVED
    note = ", it was already optional" if (status == REMOVED and was_optional) else ""
    out["changes"].append(
        _change(
            kind,
            status == REMOVED and not was_optional,
            "%s (%s%s)" % (verb, _fmt(_types(node)), note),
        )
    )
    out["types"] = _types(node)
    if "object" in node["types"]:
        for name in sorted(node["props"]):
            child = node["props"][name]["node"]
            out["children"].append(
                _whole_subtree_quiet(child, name, path + "." + name, status)
            )
    if "array" in node["types"] and node["items"] is not None:
        out["children"].append(
            _whole_subtree_quiet(node["items"], "[]", path + "[]", status)
        )
    return out


def _whole_subtree_quiet(node, key, path, status):
    """Children of an added/removed field: shown, but not counted again."""
    out = _make(key, path, status)
    out["types"] = _types(node)
    if "object" in node["types"]:
        for name in sorted(node["props"]):
            out["children"].append(
                _whole_subtree_quiet(
                    node["props"][name]["node"], name, path + "." + name, status
                )
            )
    if "array" in node["types"] and node["items"] is not None:
        out["children"].append(
            _whole_subtree_quiet(node["items"], "[]", path + "[]", status)
        )
    return out


def _compare(old, new, key, path):
    out = _make(key, path, SAME)
    out["types"] = _types(new)

    old_t, new_t = old["types"], new["types"]
    if old_t != new_t:
        if old_t == {"integer"} and new_t == {"integer", "number"}:
            out["changes"].append(
                _change(KIND_WIDENED, False, "integer -> integer | number")
            )
        elif old_t == {"integer"} and new_t == {"number"}:
            out["changes"].append(_change(KIND_WIDENED, False, "integer -> number"))
        else:
            out["changes"].append(
                _change(
                    KIND_TYPE,
                    True,
                    "type %s -> %s" % (_fmt(sorted(old_t)), _fmt(sorted(new_t))),
                )
            )

    if "object" in old_t and "object" in new_t:
        names = sorted(set(old["props"]) | set(new["props"]))
        for name in names:
            child_path = path + "." + name
            if name in old["props"] and name not in new["props"]:
                out["children"].append(
                    _whole_subtree(
                        old["props"][name]["node"],
                        name,
                        child_path,
                        REMOVED,
                        was_optional=is_optional(old, name),
                    )
                )
            elif name in new["props"] and name not in old["props"]:
                out["children"].append(
                    _whole_subtree(new["props"][name]["node"], name, child_path, ADDED)
                )
            else:
                child = _compare(
                    old["props"][name]["node"],
                    new["props"][name]["node"],
                    name,
                    child_path,
                )
                was_optional = is_optional(old, name)
                now_optional = is_optional(new, name)
                if not was_optional and now_optional:
                    child["changes"].append(
                        _change(
                            KIND_OPTIONAL,
                            True,
                            "was always present, now missing from some objects",
                        )
                    )
                elif was_optional and not now_optional:
                    child["changes"].append(
                        _change(KIND_REQUIRED, False, "now present in every object")
                    )
                child["optional"] = now_optional
                _settle(child)
                out["children"].append(child)

    if "array" in old_t and "array" in new_t:
        a, b = old["items"], new["items"]
        if a is not None and b is not None:
            child = _compare(a, b, "[]", path + "[]")
            _settle(child)
            out["children"].append(child)

    _settle(out)
    return out


def _settle(node):
    """Mark a node 'changed' if it, or anything below it, changed."""
    if node["status"] in (ADDED, REMOVED):
        return
    if node["changes"] or any(c["status"] != SAME for c in node["children"]):
        node["status"] = CHANGED


def diff(old, new):
    """Compare two schema nodes. Returns the root of the drift tree."""
    root = _compare(old, new, "$", "$")
    root["summary"] = summarize(root)
    return root


def walk(node):
    yield node
    for child in node["children"]:
        for sub in walk(child):
            yield sub


def summarize(root):
    counts = {
        "added": 0,
        "removed": 0,
        "type_changed": 0,
        "widened": 0,
        "became_optional": 0,
        "became_required": 0,
        "breaking": 0,
    }
    for node in walk(root):
        for change in node["changes"]:
            kind = change["kind"]
            if kind in counts:
                counts[kind] += 1
            if change["breaking"]:
                counts["breaking"] += 1
    counts["total"] = sum(
        counts[k]
        for k in (
            "added",
            "removed",
            "type_changed",
            "widened",
            "became_optional",
            "became_required",
        )
    )
    return counts


def flat_changes(root):
    """Every change as (path, change) pairs, in tree order."""
    rows = []
    for node in walk(root):
        for change in node["changes"]:
            rows.append((node["path"], change))
    return rows
