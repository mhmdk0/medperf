"""Scores a BiomniBench-DA submission with the task's own LLM judge, as Harbor's
verifier does: tests/test.sh copies /app/trace.md and /app/answer.txt to
/logs/verifier and runs tests/llm_judge.py, which grades them against
/tests/rubric.txt. It writes the reward (the rubric total / 100) to
/logs/verifier/reward.json, and the details to evaluation.json.

The judge is configured by the variables of the task's [verifier.env] in
task.toml (JUDGE_PROVIDER, JUDGE_MODEL, ...), resolved as Harbor resolves them:
"${NAME:-default}" is NAME from the environment, or else the default. The
parameters' judge_env sets such variables, as you would export them for Harbor.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import time
import tomllib
from pathlib import Path

import yaml

LABELS_PATH = Path("/mlcommons/volumes/labels")
PREDICTIONS_PATH = Path("/mlcommons/volumes/predictions")
PARAMETERS_PATH = Path("/mlcommons/volumes/parameters/parameters_file.yaml")
RESULTS_PATH = Path("/mlcommons/volumes/results/results.yaml")

# Where Harbor puts the task's tests and the files to grade. In the image, /tests
# and /logs link to /tmp, the only writable folder MedPerf gives a container
TESTS_DIR = Path("/tests")
VERIFIER_DIR = Path("/logs/verifier")
OUTPUTS = ["trace.md", "answer.txt"]
# The judge leaves a judgment it couldn't score to the grading job to retry.
# This one retries when the judge's LLM refused the request for its rate limit
RATE_LIMIT_WAIT_SEC = 60
RATE_LIMIT_RETRIES = 3


def resolve(value: str, source: dict) -> str:
    # Harbor's syntax: ${NAME} and ${NAME:-default}
    def substitute(match):
        name, default = match.group(1), match.group(3) or ""
        return source.get(name) or default

    return re.sub(r"\$\{(\w+)(:-([^}]*))?\}", substitute, str(value))


def judge_env(verifier_env: dict, parameters: dict) -> dict:
    source = {**os.environ, **{k: str(v) for k, v in (parameters.get("judge_env") or {}).items()}}
    return {**source, **{name: resolve(value, source) for name, value in verifier_env.items()}}


def main():
    parameters = yaml.safe_load(PARAMETERS_PATH.read_text()) or {}
    with open(LABELS_PATH / "task.toml", "rb") as f:
        verifier = tomllib.load(f)["verifier"]
    env = judge_env(verifier.get("env", {}), parameters)

    for folder in (TESTS_DIR, VERIFIER_DIR):
        Path(os.path.realpath(folder)).mkdir(parents=True, exist_ok=True)
    shutil.copytree(LABELS_PATH / "tests", TESTS_DIR, dirs_exist_ok=True)
    for name in OUTPUTS:
        # A missing output is graded as missing, as in Harbor
        if (PREDICTIONS_PATH / name).is_file():
            shutil.copy(PREDICTIONS_PATH / name, VERIFIER_DIR / name)
        else:
            print(f"Warning: the predictions have no {name}")

    reward_path = VERIFIER_DIR / "reward.json"
    evaluation_path = VERIFIER_DIR / "evaluation.json"
    for attempt in range(RATE_LIMIT_RETRIES + 1):
        judge = subprocess.run(
            [sys.executable, str(TESTS_DIR / "llm_judge.py")],
            cwd=TESTS_DIR,
            env=env,
            timeout=verifier.get("timeout_sec"),
        )
        evaluation = json.loads(evaluation_path.read_text()) if evaluation_path.exists() else {}
        # A daily quota only resets the next day: waiting can't help
        rate_limited = "RateLimit" in evaluation.get("error_type", "") and "PerDay" not in evaluation.get("error", "")
        if reward_path.exists() or not rate_limited or attempt == RATE_LIMIT_RETRIES:
            break
        print(f"The judge's rate limit was reached: retrying in {RATE_LIMIT_WAIT_SEC} s", flush=True)
        time.sleep(RATE_LIMIT_WAIT_SEC)
    if not reward_path.exists():
        # The judge's "unscored": no score at all, which is not a score of 0
        error = evaluation.get("error") or f"exit code {judge.returncode}"
        sys.exit(f"The judge could not score the submission: {error}")

    reward = json.loads(reward_path.read_text())["reward"]
    results = {
        "score": round(reward * 100, 2),
        "reward": reward,
        "judge": evaluation.get("judge"),
        "criteria": evaluation.get("criteria", {}),
        "reasoning": evaluation.get("reasoning"),
    }
    with open(RESULTS_PATH, "w") as f:
        yaml.safe_dump(results, f, sort_keys=False, allow_unicode=True)
    print(yaml.safe_dump(results, sort_keys=False, allow_unicode=True))


if __name__ == "__main__":
    main()
