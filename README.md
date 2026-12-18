# agent-reliability

![CI](https://github.com/rcortez056-spec/agent-reliability/actions/workflows/ci.yml/badge.svg)

A pre-deploy gate for AI agent repos. One command (or one GitHub Action step) runs six static checks and fails the build when something is unsafe to ship.

Standard library only. It reads your files. It never runs your agent and never calls the network.

## The problem

Agent repos break in boring ways before they break in clever ones. An MCP config with a token written into it. A tool that reads an environment variable nobody documented. A retry loop that hammers a failing API with no delay and no limit. A data feed that changed shape last week. Each of these has a good small tool. Nobody runs six tools on every pull request, so the problems ship.

agent-reliability runs them together, writes one report, and gives CI one exit code.

## The six checks

| Check | Finds | Rules |
|-------|-------|-------|
| `config` | Problems in MCP server configs: secrets, unpinned packages, root or home folders, shell pipes, plain http, certificate checks turned off | MCP001 to MCP007 |
| `env` | Environment variables the code reads that `.env.example` does not list | ENV001 |
| `secrets` | Keys, tokens, passwords in URLs, private keys, card and SSN numbers written into files | SEC-* |
| `schema` | Breaking changes between two JSON samples you name in the config | SCH001 |
| `logs` | Error spikes and silent gaps in log files you name in the config | LOG001, LOG002 |
| `retry` | Hand-written retry loops with no delay, a fixed delay, no jitter, or no limit | RTY001 to RTY004 |

Severity is `low`, `medium` or `high`. The gate fails at `medium` and above by default.

## Use it

### In GitHub Actions

```yaml
name: Agent gate
on: pull_request
permissions:
  contents: read
  pull-requests: write   # only needed for the PR comment
jobs:
  gate:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: rcortez056-spec/agent-reliability@main
        with:
          comment: "true"
```

The report goes to the job summary and, with `comment: "true"`, into one pull request comment that is updated on each push. The build fails when the gate fails. The runner needs Python 3.11 or newer (`ubuntu-latest` has it).

Inputs: `path`, `config`, `fail-on`, `only`, `skip`, `comment`, `html-report`. Output: `passed`.

### On the command line

```bash
git clone https://github.com/rcortez056-spec/agent-reliability
cd agent-reliability
python -m agent_reliability scan path/to/your/repo
```

Or `pip install .` and run `agent-reliability scan`. Python 3.11 or newer.

```
agent-reliability scan [PATH] [--config FILE] [--fail-on low|medium|high|never]
                       [--only a,b] [--skip a,b]
                       [--format text|json|markdown]
                       [--html FILE] [--markdown FILE] [--json FILE]
agent-reliability checks
```

Exit code 0 means the gate passed, 1 means it failed, 2 means a folder, option or config file could not be used.

## Real output

`examples/risky-agent` is a small made-up agent project with one of each problem. `examples/clean-agent` is the same project with each problem fixed. Every value in both is fake.

```
$ agent-reliability scan examples/risky-agent
agent-reliability 0.1.0: risky-agent

  config    11 finding(s)   (1 scanned)
  env        2 finding(s)   (3 scanned)
  secrets    2 finding(s)   (9 scanned)
  schema     3 finding(s)   (1 scanned)
  logs       2 finding(s)   (1 scanned)
  retry      5 finding(s)   (3 scanned)

HIGH   .mcp.json:1  MCP005  server 'installer' (args): Downloads a script and pipes it straight into a shell.
HIGH   agent/tools.py:7  RTY001  retry loop with no delay: a failing call is tried again at once
HIGH   agent/tools.py:7  RTY004  retry loop with no limit: it can run forever if the call keeps failing
HIGH   samples/orders_v2.json:1  SCH001  $.order_id: type integer -> string (compared with samples/orders_v1.json)
HIGH   agent/settings.py:8  SEC-url-password  Password in URL (13 characters; the value is not shown)
MEDIUM agent/settings.py:4  ENV001  SEARCH_API_URL is read here but not listed in .env.example
MEDIUM logs/agent.log:1  LOG001  error spike 2026-12-12 10:30 to 2026-12-12 10:40 UTC: 107 errors, peak 14 per 1 min, ...
LOW    logs/agent.log:1  LOG002  no log lines for 46 min, 2026-12-12 11:19 to 2026-12-12 12:05 UTC
...
15 high, 9 medium, 1 low  |  fail on: medium  |  FAIL
```

That is a trimmed copy: the real run lists all 25 findings, then a "How to fix" section. It exits 1.

```
$ agent-reliability scan examples/clean-agent
...
No findings.

0 high, 0 medium, 0 low  |  fail on: medium  |  PASS
```

It exits 0. Findings never contain the secret itself, only its kind, its place and its length.

`--html report.html` writes one self-contained page (no network calls, filter by severity, search) and `--format markdown` writes the pull request comment.

## Config

Put `.agent-reliability.json` in the folder you scan, or pass `--config`. Everything is optional.

```json
{
  "fail_on": "medium",
  "checks": ["config", "env", "secrets", "schema", "logs", "retry"],
  "ignore_dirs": ["generated"],
  "ignore_paths": ["examples/*", "tests/*"],
  "ignore_rules": ["RTY003"],
  "env": { "example": ".env.example", "ignore_vars": ["CI"] },
  "secrets": { "ignore_detectors": ["email", "us-phone"] },
  "schemas": [{ "old": "samples/orders_v1.json", "new": "samples/orders_v2.json" }],
  "logs": ["logs/agent.log"],
  "log_year": 2026
}
```

- `ignore_paths` are glob patterns on paths relative to the scanned folder. `*` also matches `/`.
- `secrets.ignore_detectors` defaults to `email` and `us-phone`, which are noisy in a repo. The other detector ids are `private-key`, `aws-access-key`, `github-token`, `anthropic-key`, `openai-key`, `stripe-key`, `slack-token`, `google-api-key`, `jwt`, `bearer-token`, `url-password`, `secret-assignment`, `ssn` and `credit-card`.
- `schema` and `logs` do nothing until you name files. A schema pair is an older and a newer sample of the same data (`.json`, `.jsonl` or `.ndjson`).
- Unknown keys are an error (exit 2), so a typo does not silently turn a check off.

## How the checks work

- **config** finds files named `.mcp.json`, `mcp.json`, `mcp_config.json`, `mcp-servers.json`, `claude_desktop_config.json` or `.claude.json`, then runs the seven mcp-config-audit rules on every server entry. Secrets in these files are reported once, here, not again by `secrets`.
- **env** reads Python with the `ast` module and JavaScript or TypeScript with patterns, finds `os.environ[...]`, `os.getenv(...)` and `process.env.NAME`, and compares them with `.env.example`, `.env.sample` or `.env.template`.
- **secrets** runs the paste-guard patterns over every text file up to 1 MB. In source code, an assignment like `token = get_token()` is not reported; only a quoted value is.
- **schema** infers the shape of each sample and reports the changes schema-drift calls breaking: a removed field, a type change, a field that became optional.
- **logs** parses timestamps, finds buckets of errors far above the log's own normal, and reports stretches with no lines at all. Times are UTC.
- **retry** looks for a loop (`while`, or `for ... in range` in Python; `while` and `for` in JavaScript) with a try/except inside it where success leaves the loop and failure goes round again. It then asks four questions: is there a delay (RTY001), is the delay the same every time (RTY002), is there random jitter (RTY003), is there a way out when it keeps failing (RTY004).

## Honest limits

- **It reads text, not behavior.** It does not run your agent, test a server, or prove anything is reliable. A clean report means these six checks found nothing, not that the agent is safe.
- **The retry check is a heuristic.** It sees hand-written loops only. Retries inside a library (tenacity, p-retry, an HTTP client's own retry setting), recursive retries and callback-style retries are not seen. The JavaScript side uses patterns, not a parser, so unusual formatting can be missed or misread, and it only treats a loop as a retry when it counts attempts (a name like `attempt` or `retries`, a fixed number of tries) or runs forever. Python `for ... in range(len(items))` loops are treated as walking items, not retrying. A loop that looks like a retry but is not will be flagged.
- **retry-storm is not what this scans with.** retry-storm is a JavaScript runtime library plus a simulator, not a scanner. The retry check here is new code that borrows its ideas (backoff, jitter, a limit).
- **The secrets check is pattern matching.** It has no entropy scoring, does not read git history (only the files at the checkout), and misses encoded or split secrets. It is not a replacement for a dedicated scanner such as gitleaks or trufflehog. Placeholders like `changeme` and `${VAR}` are skipped on purpose. Card numbers are only recognized at 15 digits (Amex) or 16 digits (Visa, Mastercard, Discover, JCB) with a valid check digit, so a long number in a JSON file is not mistaken for one, and a card number with extra digits stuck to it is not recognized.
- **Only the listed MCP file names are read**, and only the layouts mcp-config-audit knows (`mcpServers`, `servers`, `mcp.servers`, `projects.*.mcpServers`).
- **env** sees literal names only. `os.environ[name]` with a variable name, or a variable read in another language, is not seen. With no example file found, every variable the code reads is reported.
- **schema "breaking" is a heuristic.** The tool cannot know what your code depends on. You must supply two samples of the same data.
- **logs** needs a log file in the checkout or on the runner, a readable timestamp on each line, and a file under 50 MB. A spike is measured against that log's own normal, so a log that is always noisy shows few spikes.
- **Line numbers** are exact for env, secrets and retry findings. Config, schema and log findings point at the file (line 1) and name the place inside it in the message.
- **Tested on Linux only**: Python 3.11, 3.12 and 3.13 in CI, and the Action on `ubuntu-latest`. Windows and macOS paths are not tested. The pull request comment is tested on same-repo pull requests; a pull request from a fork has a read-only token and cannot comment (the build still gets the job summary).
- Not affiliated with the Model Context Protocol or any provider named in the detectors.

## Where the code comes from

Four of the checks are copies of the author's own small tools, vendored so that nothing needs installing. `agent_reliability/vendored/NOTICE.md` lists the source repo and commit for each.

| Check | Built on |
|-------|----------|
| config | [mcp-config-audit](https://github.com/rcortez056-spec/mcp-config-audit) |
| env | [env-check](https://github.com/rcortez056-spec/env-check) |
| schema | [schema-drift](https://github.com/rcortez056-spec/schema-drift) |
| logs | [log-lens](https://github.com/rcortez056-spec/log-lens) |
| secrets | a Python port of the detectors in [paste-guard](https://github.com/rcortez056-spec/paste-guard) |
| retry | new code |

## Tests

```bash
python -m unittest discover -s tests -t .
```

75 tests. Token-shaped strings in the tests are built at run time, so no token-like text sits in this repo.

## License

MIT. Copyright (c) 2026 Ramon Cortez.
