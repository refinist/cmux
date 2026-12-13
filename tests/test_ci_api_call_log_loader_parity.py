#!/usr/bin/env python3
"""Every workflow's NODE_OPTIONS loader is the one env.sh strips, and no step hands it to a node outside bash.

cmux#81676 review F3: each workflow carries the same `--import=data:` loader in its top-level NODE_OPTIONS, and a
bash step's BASH_ENV (scripts/ci/api_call_log/env.sh) strips it by its leading text. If one workflow's string drifts
from that text, env.sh stops stripping it there, and the loader leaks into what a step's programs record as their own
environment again (the campfire and omp hook tests that failed on cmux#81676).

cmux#81676 review F1: a node older than 18.19 refuses `--import` at startup. Bash steps strip the loader (env.sh, or
the `.off.sh` the bootstrap writes when no log loads), and JavaScript actions run on the runner's own node, which takes
it. A step that never reads BASH_ENV (`shell: sh`, `python`, `pwsh`, or a job or workflow whose default shell is one
of those) keeps it, so such a step that starts node, npm, npx, yarn, pnpm or bun must set its own NODE_OPTIONS.

Leo, 2026-12-12: "maybe you guys can just tag/know about these token uses at the start/as they're paired up."

Run: python3 tests/test_ci_api_call_log_loader_parity.py
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"
ENV_SH = ROOT / "scripts" / "ci" / "api_call_log" / "env.sh"

# Workflows that carry no loader on purpose: pinned or trusted-context workflows whose own guards keep the
# api-call-log bootstrap out (nightly-sign.yml keeps its pinned form; the CLA and policy guards run untrusted events).
NO_LOADER = {
    "cla-policy-guard.yml",
    "cla.yml",
    "fast-checks.yml",
    "merge-group-policy-checks.yml",
    "nightly-sign.yml",
    "web-complexity-trusted.yml",
}
BASH_SHELLS = {"", "bash"}
NODE_WORD = re.compile(r"(?<![\w./-])(?:node|npm|npx|yarn|pnpm|bun|bunx)(?![\w./-])")


def strip_prefix() -> str:
    """The loader text env.sh's `case` matches on."""
    text = ENV_SH.read_text()
    # The `case` names the loader inline, or through a variable it sets first (ci-stable's env.sh, cmux-infra#7222).
    m = re.search(r'\*" (--import=data:text/javascript,[^"]*)"\*\)', text) or re.search(
        r'^_api_call_log_loader="(--import=data:text/javascript,[^"]*)"$', text, re.M)
    if not m:
        raise AssertionError("env.sh has no `case` pattern for the --import=data: loader")
    return m.group(1)


def workflows() -> dict[str, dict]:
    return {p.name: (yaml.safe_load(p.read_text()) or {}) for p in sorted(WORKFLOWS.glob("*.y*ml"))}


def pull_request_target(doc: object) -> bool:
    on = (doc.get(True, doc.get("on")) if isinstance(doc, dict) else None) or {}
    return "pull_request_target" in ([on] if isinstance(on, str) else list(on))


def loader_drift(docs: dict[str, dict], prefix: str) -> list[str]:
    """Each problem with the workflows' loaders, one line each; empty when all are one string env.sh strips."""
    problems = []
    values: dict[str, list[str]] = {}
    for name, doc in docs.items():
        value = (doc.get("env") or {}).get("NODE_OPTIONS")
        if name in NO_LOADER:
            if value is not None:
                problems.append(f"{name}: listed in NO_LOADER, but sets NODE_OPTIONS")
            continue
        if value is None and "BASH_ENV" not in (doc.get("env") or {}) and pull_request_target(doc):
            # The rule test_ci_api_call_log_bootstrap.py applies: a pull_request_target workflow that loads no
            # log (its jobs hold the base's secrets) has no bash step that strips the loader, so it carries none.
            continue
        if value is None:
            problems.append(f"{name}: no top-level NODE_OPTIONS loader (or list it in NO_LOADER with its reason)")
            continue
        value = str(value)
        if len(value.split()) != 1:
            problems.append(f"{name}: the loader must be one word (env.sh strips it word by word)")
        if not value.startswith(prefix):
            problems.append(f"{name}: NODE_OPTIONS does not start with the text env.sh strips")
        values.setdefault(value, []).append(name)
    if len(values) > 1:
        firsts = ", ".join(sorted(v[0] for v in values.values()))
        problems.append(f"{len(values)} different loaders across workflows (one of each: {firsts})")
    return problems


def _shell(value: object) -> str:
    words = str(value or "").split()
    return Path(words[0]).name if words else ""


def non_bash_node_steps(docs: dict[str, dict]) -> list[str]:
    """Steps that keep the loader (they never read BASH_ENV) and start a node, with no NODE_OPTIONS of their own."""
    found = []
    for name, doc in docs.items():
        if (doc.get("env") or {}).get("NODE_OPTIONS") is None:
            continue
        wf_shell = ((doc.get("defaults") or {}).get("run") or {}).get("shell")
        for job_id, job in (doc.get("jobs") or {}).items():
            if not isinstance(job, dict):
                continue
            job_shell = ((job.get("defaults") or {}).get("run") or {}).get("shell") or wf_shell
            if "NODE_OPTIONS" in (job.get("env") or {}):
                continue
            for i, step in enumerate(job.get("steps") or []):
                if not isinstance(step, dict) or "run" not in step:
                    continue
                shell = _shell(step.get("shell") or job_shell)
                if shell in BASH_SHELLS or "NODE_OPTIONS" in (step.get("env") or {}):
                    continue
                if NODE_WORD.search(str(step["run"])):
                    found.append(f"{name}: jobs.{job_id}.steps[{i}] (shell {shell}) starts node with the loader")
    return found


class LoaderParity(unittest.TestCase):
    def test_every_workflow_carries_the_loader_env_sh_strips(self) -> None:
        self.assertEqual(loader_drift(workflows(), strip_prefix()), [])

    def test_a_drifted_loader_is_caught(self) -> None:
        prefix = strip_prefix()
        good = prefix + "rest"
        docs = {"a.yml": {"env": {"NODE_OPTIONS": good}}, "b.yml": {"env": {"NODE_OPTIONS": good}}}
        self.assertEqual(loader_drift(docs, prefix), [])
        docs["b.yml"]["env"]["NODE_OPTIONS"] = good + "X"
        self.assertTrue(any("different loaders" in p for p in loader_drift(docs, prefix)))
        docs["b.yml"]["env"]["NODE_OPTIONS"] = "--import=data:text/javascript,other"
        self.assertTrue(any("does not start" in p for p in loader_drift(docs, prefix)))
        docs["b.yml"]["env"]["NODE_OPTIONS"] = good + " --no-warnings"
        self.assertTrue(any("one word" in p for p in loader_drift(docs, prefix)))
        del docs["b.yml"]["env"]
        self.assertTrue(any("no top-level" in p for p in loader_drift(docs, prefix)))
        docs["b.yml"][True] = {"pull_request_target": {}}
        self.assertEqual(loader_drift(docs, prefix), [])
        docs["b.yml"]["env"] = {"BASH_ENV": "x"}
        self.assertTrue(any("no top-level" in p for p in loader_drift(docs, prefix)))

    def test_no_step_hands_the_loader_to_a_node_outside_bash(self) -> None:
        self.assertEqual(non_bash_node_steps(workflows()), [])

    def test_a_non_bash_node_step_is_caught(self) -> None:
        step: dict = {"run": "node scripts/x.js", "shell": "sh"}
        job: dict = {"steps": [step]}
        docs = {"a.yml": {"env": {"NODE_OPTIONS": strip_prefix() + "x"}, "jobs": {"j": job}}}
        self.assertEqual(len(non_bash_node_steps(docs)), 1)
        step["env"] = {"NODE_OPTIONS": ""}
        self.assertEqual(non_bash_node_steps(docs), [])
        del step["env"]
        step["shell"] = "bash"
        self.assertEqual(non_bash_node_steps(docs), [])
        del step["shell"]
        job["defaults"] = {"run": {"shell": "sh -e {0}"}}
        self.assertEqual(len(non_bash_node_steps(docs)), 1)
        step["run"] = "echo nodejs; ./node_modules/.bin/x; scripts/node.sh"
        self.assertEqual(non_bash_node_steps(docs), [])


if __name__ == "__main__":
    unittest.main()
