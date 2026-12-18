"""Infer a structural schema from JSON values.

A schema node looks like this:

    {
      "types": {"object"},           # every JSON type seen at this spot
      "count": 3,                    # how many values were seen here
      "props": {                     # only if an object was seen
          "id": {"node": <node>, "seen": 3},
      },
      "objects": 3,                  # how many of the values were objects
      "items": <node> or None,       # only if an array was seen
    }

Several samples merge into one node, which is how a field becomes
"optional": it was present in some objects and missing from others.
"""

import json

JSON_TYPES = ("null", "boolean", "integer", "number", "string", "array", "object")


def type_name(value):
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    raise TypeError("not a JSON value: %r" % (type(value).__name__,))


def new_node():
    return {"types": set(), "count": 0, "props": {}, "objects": 0, "items": None}


def add_value(node, value):
    """Fold one JSON value into a schema node (in place) and return it."""
    t = type_name(value)
    node["types"].add(t)
    node["count"] += 1
    if t == "object":
        node["objects"] += 1
        for key, child in value.items():
            entry = node["props"].get(key)
            if entry is None:
                entry = {"node": new_node(), "seen": 0}
                node["props"][key] = entry
            entry["seen"] += 1
            add_value(entry["node"], child)
    elif t == "array":
        if node["items"] is None:
            node["items"] = new_node()
        for element in value:
            add_value(node["items"], element)
    return node


def infer(values):
    """Infer one schema node from an iterable of JSON values."""
    node = new_node()
    for value in values:
        add_value(node, value)
    return node


def is_optional(parent, key):
    """A property is optional when some objects at the parent lacked it."""
    return parent["props"][key]["seen"] < parent["objects"]


def load_documents(path):
    """Read a .json file (one document) or a .jsonl/.ndjson file (one per line).

    Returns a list of JSON values.
    """
    with open(path, "r", encoding="utf-8") as handle:
        text = handle.read()
    lowered = path.lower()
    if lowered.endswith(".jsonl") or lowered.endswith(".ndjson"):
        docs = []
        for number, line in enumerate(text.splitlines(), 1):
            line = line.strip()
            if not line:
                continue
            try:
                docs.append(json.loads(line))
            except ValueError as err:
                raise ValueError("%s line %d: %s" % (path, number, err))
        if not docs:
            raise ValueError("%s: no JSON documents found" % path)
        return docs
    try:
        return [json.loads(text)]
    except ValueError as err:
        raise ValueError("%s: %s" % (path, err))
