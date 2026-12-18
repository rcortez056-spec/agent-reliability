import json
import os
import tempfile
import unittest


class TempRepo(unittest.TestCase):
    """A throwaway folder the test can fill with files."""

    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.root = self._dir.name
        self.addCleanup(self._dir.cleanup)

    def write(self, relpath, text):
        path = os.path.join(self.root, relpath)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        return path

    def write_json(self, relpath, data):
        return self.write(relpath, json.dumps(data))


def rules(findings):
    return sorted(item.rule for item in findings)
