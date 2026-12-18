import io
import json
import os
import unittest

from agent_reliability.cli import main
from agent_reliability.core import Finding
from agent_reliability.report import MARKER, to_html, to_markdown, to_text
from agent_reliability.scan import Report

from .helpers import TempRepo

HERE = os.path.dirname(os.path.abspath(__file__))
EXAMPLES = os.path.join(os.path.dirname(HERE), "examples")
RISKY = os.path.join(EXAMPLES, "risky-agent")
CLEAN = os.path.join(EXAMPLES, "clean-agent")


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    code = main(list(argv), stdout=out, stderr=err)
    return code, out.getvalue(), err.getvalue()


class Examples(unittest.TestCase):
    def test_risky_example_fails_with_every_check_firing(self):
        code, out, _ = run("scan", RISKY, "--format", "json")
        self.assertEqual(code, 1)
        data = json.loads(out)
        self.assertFalse(data["passed"])
        by_check = {c["name"]: c["findings"] for c in data["checks"]}
        self.assertTrue(all(count > 0 for count in by_check.values()), by_check)
        found = {f["rule"] for f in data["findings"]}
        for rule in ("MCP001", "MCP005", "ENV001", "SEC-url-password", "SCH001", "LOG001", "LOG002",
                     "RTY001", "RTY002", "RTY004"):
            self.assertIn(rule, found)

    def test_clean_example_passes(self):
        code, out, _ = run("scan", CLEAN)
        self.assertEqual(code, 0)
        self.assertIn("No findings.", out)
        self.assertIn("PASS", out)

    def test_findings_never_contain_secret_values(self):
        _, out, _ = run("scan", RISKY, "--format", "json")
        for value in ("Sup3rS3cretPw", "hunter2hunter2", "not-a-real-token-0123456789", "fake-demo-credential-value"):
            self.assertNotIn(value, out)
        _, text, _ = run("scan", RISKY)
        _, md, _ = run("scan", RISKY, "--format", "markdown")
        for value in ("Sup3rS3cretPw", "hunter2hunter2"):
            self.assertNotIn(value, text + md)


class Options(unittest.TestCase):
    def test_fail_on_levels(self):
        self.assertEqual(run("scan", RISKY, "--fail-on", "never")[0], 0)
        self.assertEqual(run("scan", RISKY, "--fail-on", "high")[0], 1)
        # only the low-severity LOG002 is left when we run only the logs check with a silent gap
        self.assertEqual(run("scan", RISKY, "--only", "logs", "--fail-on", "high")[0], 0)

    def test_only_and_skip(self):
        _, out, _ = run("scan", RISKY, "--only", "retry,env", "--format", "json")
        names = [c["name"] for c in json.loads(out)["checks"]]
        self.assertEqual(names, ["env", "retry"])
        _, out, _ = run("scan", RISKY, "--skip", "retry,env,secrets", "--format", "json")
        self.assertEqual([c["name"] for c in json.loads(out)["checks"]], ["config", "schema", "logs"])

    def test_checks_command(self):
        code, out, _ = run("checks")
        self.assertEqual(code, 0)
        for name in ("config", "env", "secrets", "schema", "logs", "retry"):
            self.assertIn(name, out)

    def test_usage_errors_exit_2(self):
        self.assertEqual(run("scan", "no-such-folder")[0], 2)
        self.assertEqual(run("scan", RISKY, "--only", "nope")[0], 2)
        self.assertEqual(run("scan", RISKY, "--skip", "config,env,secrets,schema,logs,retry")[0], 2)
        self.assertEqual(run("scan", RISKY, "--config", "missing.json")[0], 2)


class Files(TempRepo):
    def test_writes_html_markdown_and_json_files(self):
        html_path = os.path.join(self.root, "r.html")
        md_path = os.path.join(self.root, "r.md")
        json_path = os.path.join(self.root, "r.json")
        code, _, _ = run("scan", RISKY, "--html", html_path, "--markdown", md_path, "--json", json_path)
        self.assertEqual(code, 1)
        with open(html_path, encoding="utf-8") as handle:
            self.assertTrue(handle.read().startswith("<!doctype html>"))
        with open(md_path, encoding="utf-8") as handle:
            self.assertTrue(handle.read().startswith(MARKER))
        with open(json_path, encoding="utf-8") as handle:
            self.assertEqual(json.load(handle)["tool"], "agent-reliability")

    def test_unwritable_output_is_a_usage_error(self):
        code, _, err = run("scan", CLEAN, "--html", os.path.join(self.root, "no", "such", "r.html"))
        self.assertEqual(code, 2)
        self.assertIn("cannot write", err)

    def test_config_in_scanned_folder_is_used(self):
        self.write("a.py", "import os\nos.environ['NEEDED']\n")
        self.assertEqual(run("scan", self.root)[0], 1)
        self.write_json(".agent-reliability.json", {"fail_on": "never"})
        self.assertEqual(run("scan", self.root)[0], 0)
        self.write_json(".agent-reliability.json", {"ignore_rules": ["ENV001"]})
        self.assertEqual(run("scan", self.root)[0], 0)

    def test_ignore_paths_and_dirs(self):
        self.write("keep/a.py", "import os\nos.environ['NEEDED']\n")
        self.write("skip/b.py", "import os\nos.environ['OTHER']\n")
        self.write_json(".agent-reliability.json", {"ignore_paths": ["skip/*"]})
        _, out, _ = run("scan", self.root, "--format", "json")
        paths = {f["path"] for f in json.loads(out)["findings"]}
        self.assertEqual(paths, {"keep/a.py"})

    def test_mcp_secrets_are_reported_once(self):
        self.write_json(".mcp.json", {"mcpServers": {"x": {
            "command": "npx", "args": ["-y", "srv@1.0.0"], "env": {"API_TOKEN": "abcdefgh12345678"}}}})
        _, out, _ = run("scan", self.root, "--format", "json")
        checks = [f["check"] for f in json.loads(out)["findings"]]
        self.assertEqual(checks.count("secrets"), 0)
        self.assertEqual(checks.count("config"), 1)


class Reports(unittest.TestCase):
    def _report(self, message="x"):
        report = Report(root="/tmp/proj", fail_on="medium")
        report.findings = [Finding("env", "ENV001", "medium", "a<b>.py", 3, message, "fix it")]
        return report

    def test_html_escapes_everything(self):
        page = to_html(self._report("<script>alert(1)</script>"))
        self.assertNotIn("<script>alert(1)</script>", page)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", page)
        self.assertIn("a&lt;b&gt;.py", page)

    def test_html_is_one_file_with_no_network_calls(self):
        page = to_html(self._report())
        for needle in ("http://", "https://", "<link ", "src="):
            self.assertNotIn(needle, page)

    def test_markdown_has_marker_and_escapes_pipes(self):
        text = to_markdown(self._report("a | b"))
        self.assertTrue(text.startswith(MARKER))
        self.assertIn("a \\| b", text)

    def test_markdown_caps_long_lists(self):
        report = Report(root="/tmp/p", fail_on="medium")
        report.findings = [Finding("env", "ENV001", "medium", f"f{i}.py", 1, "m", "x") for i in range(80)]
        text = to_markdown(report)
        self.assertIn("and 30 more", text)

    def test_empty_report_passes(self):
        report = Report(root="/tmp/p", fail_on="medium")
        self.assertTrue(report.passed)
        self.assertIn("PASS", to_text(report))
        self.assertIn("No findings", to_html(report))


if __name__ == "__main__":
    unittest.main()
