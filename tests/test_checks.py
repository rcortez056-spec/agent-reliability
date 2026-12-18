import datetime
import json
import unittest

from agent_reliability.checks import config as config_check
from agent_reliability.checks import env, logs, schema
from agent_reliability.core import Config, UsageError, load_config

from .helpers import TempRepo, rules


class McpConfigCheck(TempRepo):
    def test_finds_problems_in_an_mcp_file(self):
        self.write_json(".mcp.json", {"mcpServers": {"x": {"command": "npx", "args": ["-y", "some-server"]}}})
        outcome = config_check.run(self.root, Config())
        self.assertEqual(rules(outcome.findings), ["MCP002"])
        self.assertEqual(outcome.findings[0].path, ".mcp.json")

    def test_clean_file_has_no_findings(self):
        self.write_json("mcp.json", {"mcpServers": {"x": {"command": "npx", "args": ["-y", "some-server@1.2.3"]}}})
        self.assertEqual(config_check.run(self.root, Config()).findings, [])

    def test_unreadable_file_is_reported(self):
        self.write(".mcp.json", "{not json")
        self.assertEqual(rules(config_check.run(self.root, Config()).findings), ["MCP000"])

    def test_no_file_is_a_note_not_a_finding(self):
        outcome = config_check.run(self.root, Config())
        self.assertEqual(outcome.findings, [])
        self.assertIn("no MCP config", outcome.note)

    def test_ignore_paths_skip_a_file(self):
        self.write_json("old/.mcp.json", {"mcpServers": {"x": {"command": "npx", "args": ["some-server"]}}})
        self.assertEqual(config_check.run(self.root, Config(ignore_paths=("old/*",))).findings, [])


class EnvCheck(TempRepo):
    def test_undocumented_variable(self):
        self.write("app.py", "import os\nx = os.environ['API_URL']\n")
        self.write(".env.example", "OTHER=1\n")
        findings = env.run(self.root, Config()).findings
        self.assertEqual(rules(findings), ["ENV001"])
        self.assertEqual((findings[0].path, findings[0].line), ("app.py", 2))

    def test_documented_variable_is_fine(self):
        self.write("app.js", "const a = process.env.API_URL;\n")
        self.write(".env.example", "API_URL=\n")
        self.assertEqual(env.run(self.root, Config()).findings, [])

    def test_ignore_var(self):
        self.write("app.py", "import os\nos.getenv('CI')\n")
        self.assertEqual(env.run(self.root, Config(env_ignore_vars=("CI",))).findings, [])

    def test_missing_named_example_is_a_usage_error(self):
        self.write("app.py", "x = 1\n")
        with self.assertRaises(UsageError):
            env.run(self.root, Config(env_example="nope.env"))


class SchemaCheck(TempRepo):
    def test_breaking_change_is_high(self):
        self.write_json("a.json", {"id": 1, "name": "x"})
        self.write_json("b.json", {"id": "1"})
        findings = schema.run(self.root, Config(schemas=(("a.json", "b.json"),))).findings
        self.assertEqual(rules(findings), ["SCH001", "SCH001"])
        self.assertTrue(all(f.severity == "high" for f in findings))

    def test_additions_are_not_findings(self):
        self.write_json("a.json", {"id": 1})
        self.write_json("b.json", {"id": 1, "extra": True})
        self.assertEqual(schema.run(self.root, Config(schemas=(("a.json", "b.json"),))).findings, [])

    def test_missing_file_is_reported(self):
        self.write_json("a.json", {"id": 1})
        findings = schema.run(self.root, Config(schemas=(("a.json", "gone.json"),))).findings
        self.assertEqual(rules(findings), ["SCH900"])

    def test_no_pairs_is_a_note(self):
        outcome = schema.run(self.root, Config())
        self.assertEqual((outcome.findings, outcome.note != ""), ([], True))


def _log(spike, silence):
    start = datetime.datetime(2026, 12, 12, 9, 0, 0)
    lines = []
    for minute in range(240):
        t = start + datetime.timedelta(minutes=minute)
        if silence and 100 <= minute < 150:
            continue
        lines.append(f"{t:%Y-%m-%d %H:%M:%S} INFO ok")
        if spike and 60 <= minute < 70:
            lines += [f"{t:%Y-%m-%d %H:%M:%S} ERROR boom {minute}"] * 8
    return "\n".join(lines) + "\n"


class LogsCheck(TempRepo):
    def test_spike_and_gap(self):
        self.write("a.log", _log(True, True))
        findings = logs.run(self.root, Config(logs=("a.log",), log_year=2026)).findings
        self.assertEqual(rules(findings), ["LOG001", "LOG002"])

    def test_quiet_log_is_clean(self):
        self.write("a.log", _log(False, False))
        self.assertEqual(logs.run(self.root, Config(logs=("a.log",), log_year=2026)).findings, [])

    def test_missing_log(self):
        findings = logs.run(self.root, Config(logs=("nope.log",))).findings
        self.assertEqual(rules(findings), ["LOG900"])

    def test_log_without_timestamps(self):
        self.write("a.log", "no time here\nnor here\n")
        self.assertEqual(rules(logs.run(self.root, Config(logs=("a.log",))).findings), ["LOG901"])


class ConfigFile(TempRepo):
    def test_defaults_when_no_file(self):
        self.assertEqual(load_config(None, self.root).fail_on, "medium")

    def test_reads_values(self):
        self.write_json(".agent-reliability.json", {
            "fail_on": "high", "checks": ["env"], "ignore_paths": ["x/*"], "ignore_rules": ["ENV001"],
            "env": {"example": "e", "ignore_vars": ["A"]}, "secrets": {"ignore_detectors": ["email"]},
            "schemas": [{"old": "a", "new": "b"}], "logs": ["l"], "log_year": 2025,
        })
        c = load_config(None, self.root)
        self.assertEqual((c.fail_on, c.checks, c.schemas, c.logs, c.log_year), ("high", ("env",), (("a", "b"),), ("l",), 2025))

    def test_bad_values_are_usage_errors(self):
        bad = [
            {"nope": 1}, {"fail_on": "loud"}, {"checks": ["x"]}, {"ignore_dirs": "a"},
            {"schemas": [{"old": "a"}]}, {"log_year": "2026"}, {"env": []}, [],
        ]
        for data in bad:
            self.write(".agent-reliability.json", json.dumps(data))
            with self.assertRaises(UsageError, msg=str(data)):
                load_config(None, self.root)

    def test_invalid_json_and_missing_named_file(self):
        self.write(".agent-reliability.json", "{")
        with self.assertRaises(UsageError):
            load_config(None, self.root)
        with self.assertRaises(UsageError):
            load_config("nope.json", self.root)


if __name__ == "__main__":
    unittest.main()
