"""Runs Harbor's Terminus-2 agent on a BiomniBench-DA task, as `harbor run` runs
one trial of it:

1. The container gets what the task's environment image has: the task's data
   in /app/data, empty /app/trace.md and /app/answer.txt, and a writable
   virtualenv (/opt/venv, first in PATH) to install packages into.
2. Terminus-2 gets the task's instruction.md as its prompt, and works in a tmux
   terminal until it says it is done, or the task's time limit is reached.
3. /app/trace.md and /app/answer.txt, the two files the instruction asks for,
   become the predictions. Like Harbor, they are handed in even when the agent
   timed out or failed: the judge then scores what is there.

Harbor runs the agent outside the task's container and sends its commands into
it. Here both are this container: LocalEnvironment runs the commands locally.
"""

import asyncio
import json
import os
import shutil
import subprocess
import sys
import time
import tomllib
import traceback
from pathlib import Path

import litellm
import yaml
from harbor.agents.terminus_2 import Terminus2
from harbor.environments.base import ExecResult
from harbor.models.agent.context import AgentContext
from harbor.models.trial.paths import EnvironmentPaths

DATA_PATH = Path("/mlcommons/volumes/data")
PARAMETERS_PATH = Path("/mlcommons/volumes/parameters/parameters_file.yaml")
PREDICTIONS_PATH = Path("/mlcommons/volumes/predictions")

# The task environment's working folder (its Dockerfile's WORKDIR). In the image,
# /app and /logs link to /tmp, the only writable folder MedPerf gives a container
APP_DIR = Path("/app")
VENV_DIR = Path("/opt/venv")
OUTPUTS = ["trace.md", "answer.txt"]
AGENT_LOGS_DIR = Path("/tmp/agent_logs")
# How long to wait after the provider refuses a request for its rate limit,
# and how many times. Harbor itself only retries 3 times, within 15 seconds
RATE_LIMIT_WAIT_SEC = 60
RATE_LIMIT_RETRIES = 5


def agent_env() -> dict:
    # The commands the agent runs don't get the LLM's API keys, as in Harbor,
    # where the agent's process runs outside the task's container
    return {k: v for k, v in os.environ.items() if not k.endswith("_API_KEY")}


def pace_llm_requests(min_seconds_between: float):
    # Free API tiers allow a few requests per minute. Terminus-2 calls its LLM
    # through litellm.acompletion: spread the calls out, and wait out the
    # provider's rate limit instead of failing the run
    acompletion = litellm.acompletion
    lock = asyncio.Lock()
    last_start = -float("inf")

    async def paced_acompletion(*args, **kwargs):
        nonlocal last_start
        for attempt in range(RATE_LIMIT_RETRIES + 1):
            async with lock:
                await asyncio.sleep(max(0.0, last_start + min_seconds_between - time.monotonic()))
                last_start = time.monotonic()
            try:
                return await acompletion(*args, **kwargs)
            except litellm.RateLimitError as e:
                # A daily quota only resets the next day: waiting can't help
                if attempt == RATE_LIMIT_RETRIES or "PerDay" in str(e):
                    raise
                print(f"The LLM's rate limit was reached: waiting {RATE_LIMIT_WAIT_SEC} s", flush=True)
                await asyncio.sleep(RATE_LIMIT_WAIT_SEC)

    litellm.acompletion = paced_acompletion


class LocalEnvironment:
    """The part of a Harbor environment that Terminus-2 uses, for this container."""

    default_user = None
    session_id = "medperf"

    async def exec(self, command, cwd=None, env=None, timeout_sec=None, user=None):
        # `user` is ignored: everything runs as the user MedPerf runs the container as
        process = await asyncio.create_subprocess_exec(
            "bash",
            "-c",
            command,
            cwd=cwd or APP_DIR,
            env={**agent_env(), **(env or {})},
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout, stderr = await asyncio.wait_for(process.communicate(), timeout_sec)
        except asyncio.TimeoutError:
            process.kill()
            await process.wait()
            return ExecResult(stderr=f"timed out after {timeout_sec} s", return_code=124)
        return ExecResult(
            stdout=stdout.decode(errors="replace"),
            stderr=stderr.decode(errors="replace"),
            return_code=process.returncode,
        )

    async def is_dir(self, path, user=None):
        return Path(path).is_dir()


async def run_agent(instruction: str, parameters: dict, timeout_sec: float) -> dict:
    agent = Terminus2(
        logs_dir=AGENT_LOGS_DIR,
        model_name=parameters["model"],
        api_base=parameters.get("api_base"),
        temperature=parameters.get("temperature"),
        max_turns=parameters.get("max_turns"),
        # needs asciinema, which the task's environment doesn't have either
        record_terminal_session=False,
    )
    environment = LocalEnvironment()
    context = AgentContext()
    status = {"model": parameters["model"], "timeout_sec": timeout_sec}
    try:
        await agent.setup(environment)
        await asyncio.wait_for(agent.run(instruction, environment, context), timeout_sec)
        status["status"] = "completed"
    except asyncio.TimeoutError:
        status["status"] = "timed out"
    except Exception as e:
        traceback.print_exc()
        status["status"] = "failed"
        status["error"] = f"{type(e).__name__}: {e}"
    finally:
        await environment.exec("tmux kill-server")
    status["usage"] = context.model_dump(mode="json", exclude_none=True)
    return status


def hand_in(status: dict):
    # Both start empty; an agent may also have deleted one
    status["empty_outputs"] = []
    for name in OUTPUTS:
        if (APP_DIR / name).is_file():
            shutil.copy(APP_DIR / name, PREDICTIONS_PATH / name)
        if not (APP_DIR / name).is_file() or (APP_DIR / name).stat().st_size == 0:
            status["empty_outputs"].append(name)
    # Kept for inspection; the judge only reads the two outputs
    if AGENT_LOGS_DIR.exists():
        shutil.copytree(AGENT_LOGS_DIR, PREDICTIONS_PATH / "agent_logs", dirs_exist_ok=True)
    workdir = PREDICTIONS_PATH / "agent_workdir"
    shutil.copytree(
        APP_DIR, workdir, ignore=shutil.ignore_patterns("data", *OUTPUTS), dirs_exist_ok=True
    )
    (PREDICTIONS_PATH / "agent_status.json").write_text(json.dumps(status, indent=2))


def main():
    parameters = yaml.safe_load(PARAMETERS_PATH.read_text())
    with open(DATA_PATH / "task.toml", "rb") as f:
        task = tomllib.load(f)
    timeout_sec = parameters.get("timeout_sec") or task["agent"]["timeout_sec"]
    instruction = (DATA_PATH / "instruction.md").read_text()

    # /app, /logs and /opt/venv are links to folders that don't exist yet
    Path(os.path.realpath(APP_DIR)).mkdir(parents=True, exist_ok=True)
    Path(os.path.realpath(EnvironmentPaths.agent_dir)).mkdir(parents=True, exist_ok=True)
    AGENT_LOGS_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copytree(DATA_PATH / "environment" / "data", APP_DIR / "data", dirs_exist_ok=True)
    for name in OUTPUTS:
        (APP_DIR / name).touch()
    # It also sees the packages preinstalled in this image
    subprocess.run(
        [sys.executable, "-m", "venv", "--system-site-packages", os.path.realpath(VENV_DIR)],
        check=True,
    )

    pace_llm_requests(parameters.get("min_seconds_between_requests") or 0)
    status = asyncio.run(run_agent(instruction, parameters, timeout_sec))
    hand_in(status)
    print(json.dumps(status, indent=2))
    if status["status"] != "completed":
        print(f"The agent {status['status']}: its outputs are handed in as they are")


if __name__ == "__main__":
    main()
