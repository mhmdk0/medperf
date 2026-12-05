# BiomniBench-DA on MedPerf

This example runs [BiomniBench-DA](https://huggingface.co/datasets/phylobio/BiomniBench-DA) tasks as a MedPerf evaluation experiment, with Harbor's Terminus-2 agent as the model under test and the task's own LLM judge as the metrics container. It is set up for JUPITER: the images are built for `linux/arm64` (GH200 nodes), and the commands use MedPerf's Singularity platform and Slurm launcher.

BiomniBench-DA tests agents on biomedical data analysis. Each task asks a research question about a real study's data. The agent writes an analysis report (`trace.md`) and an answer (`answer.txt`), and an LLM judge grades them against a rubric written by experts: a score from 0 to 100.

## How BiomniBench-DA maps onto MedPerf

BiomniBench-DA's tasks run with [Harbor](https://github.com/harbor-framework/harbor). For one task, Harbor builds the task's environment, runs the agent in it with the task's instruction, then runs the task's verifier, which gives the agent's two files to the LLM judge. Here:

| BiomniBench-DA (Harbor) | MedPerf | Folder |
| --- | --- | --- |
| the task folder on Hugging Face: what the agent sees (`instruction.md`, `environment/data/`) and what it doesn't (`tests/rubric.txt`, `tests/llm_judge.py`) | a public dataset: a tarball whose `data/` is the first and `labels/` the second, made by `pack_task.py` | `tasks/` |
| the Terminus-2 agent, with an LLM by API | a model | `model_terminus2/` |
| the verifier: `tests/llm_judge.py` grades `trace.md` and `answer.txt` against the rubric | a metrics container, running the task's own `llm_judge.py` | `metrics/` |
| none (there is no baseline agent) | a baseline model: hands in an empty analysis | `model_dummy/` |
| a run (`harbor run`) | an evaluation experiment run: a public dataset, a model and a metrics container | |

Public datasets have no preparation step: the task is split into data and labels once, when it is packed.

## Contents

| Path | Purpose |
| --- | --- |
| `tasks/<task>.tar.gz` | A task packed as a public dataset tarball |
| `fetch_task.sh` | Downloads a task from Hugging Face into `tasks/<task>/` (not in git) and packs it into `tasks/<task>.tar.gz` |
| `pack_task.py` | Packs a task into a public dataset tarball |
| `model_terminus2/` | Harbor's Terminus-2 agent. `configs/<LLM>/` holds its container config and parameters for each LLM |
| `metrics/` | Runs the task's LLM judge. `configs/<LLM>/` as above |
| `model_dummy/` | The baseline model |
| `common/check_platform.py` | Used by the image builds |
| `build.sh` | Builds the images for arm64 and pushes them |
| `test/run_workflow.sh` | Runs the whole workflow with Docker, without MedPerf and without an API key |
| `test/fake_llm.py`, `test/fixture_task/` | A scripted stand-in for the LLM APIs, and a synthetic task in BiomniBench-DA's layout, for that test |

## The task

`da-4-6` (survival analysis): *What proportion of non-MPR patients have high Texp cell levels that predict favorable recurrence-free survival despite lack of pathological response?* Its data is one table, `mmc5.csv` (134 KB): about 159 patients of a single-cell atlas of anti-PD-1-treated lung cancer (Cell 2024, GSE243013). The agent has 1 hour. The rubric has 7 criteria, worth 100 points in all.

`tasks/da-4-6.tar.gz` is the task packed by `pack_task.py`, and is registered from its URL in this repository. BiomniBench-DA is licensed CC BY 4.0, and the tarball's `README.txt` credits it.

To pack a task yourself, for instance another one:

1. Request access on [the dataset's Hugging Face page](https://huggingface.co/datasets/phylobio/BiomniBench-DA) (it is gated, and approved automatically).
2. Log in: `hf auth login` (or `uvx --from huggingface_hub hf auth login` without installing `hf`).
3. Run `bash fetch_task.sh <task id>`, then commit `tasks/<task id>.tar.gz`, or put it anywhere else MedPerf can download it without logging in.

The tarball is reproducible: packing the same task again gives the same file, and the same hash.

## The Terminus-2 agent

`model_terminus2/` runs Harbor's Terminus-2, the agent Harbor itself provides and one of those in the BiomniBench-DA paper, as `harbor run` runs one trial:

1. The container gets what the task's environment image has: the data in `/app/data`, empty `/app/trace.md` and `/app/answer.txt`, and a writable virtualenv (`/opt/venv`, first in `PATH`) to install packages into.
2. Terminus-2 gets `instruction.md` as its prompt. It works in a `tmux` terminal, sending commands and reading their output, until it says it is done or the task's time limit (1 hour) is reached.
3. `/app/trace.md` and `/app/answer.txt` become the predictions. As in Harbor, they are handed in even if the agent timed out or failed, and the judge scores what is there. The agent's trajectory, its other files and a status (`agent_status.json`: completed, timed out or failed, and the tokens used) are saved next to them.

The agent is Harbor's code, `harbor==0.27.0` from PyPI. In Harbor, the agent runs outside the task's container and sends its commands into it. Here, both are this container: a small class (`LocalEnvironment` in `run_agent.py`) runs the commands locally.

Differences from the task's own environment:

- **No R.** The task's environment has Python and R. Installing R for arm64 needs emulation, so this image only has Python, with pandas, SciPy, statsmodels, lifelines, scikit-learn, matplotlib and seaborn preinstalled (the virtualenv sees them). The instruction still says that R is installed.
- **Internet only through MedPerf's API relay.** The instruction says the agent may install packages from the internet. On JUPITER's compute nodes, that works with `--slurm-api-relay`: `pip install` goes through it.
- **The agent's commands don't see the API keys.** In Harbor, the agent's own process runs outside the task's container, so the commands it runs never see its key.

The parameters set the LLM, as a [LiteLLM](https://docs.litellm.ai/docs/providers) model name, Terminus-2's limit on LLM calls (`max_turns`; Harbor's default is no limit) and the time limit (the task's, by default).

## The judge

The metrics container runs the task's `tests/llm_judge.py`, unchanged, as the task's `tests/test.sh` does. The judge reads the rubric and the agent's two files, asks its LLM (through LiteLLM, pinned as in the task's verifier image) for a level (A, B or C) for each criterion, and maps the levels to the rubric's points. If both files are empty, it scores 0 without asking. If its LLM's reply can't be scored, it gives no score at all, and the evaluation fails, as Harbor records it.

The results are the score (0 to 100), Harbor's `reward` (the score / 100), the judge's settings, and each criterion's level, points and reason.

The judge is configured by `JUDGE_*` variables, listed in `[verifier.env]` of the task's `task.toml` with defaults: `${JUDGE_MODEL:-gpt-6.1-sol}` is `JUDGE_MODEL` if it is set, and OpenAI's `gpt-6.1-sol` otherwise. The metrics container resolves them as Harbor does. `judge_env` in the parameters sets such variables, as you would export them for Harbor.

## LLMs and API keys

The agent's LLM and the judge's are set when the model and the metrics container are registered, so each result records which ones were used. `configs/` has one folder per LLM, for both:

| Config | Agent | Judge | API key |
| --- | --- | --- | --- |
| `configs/gemini/` | `gemini/gemini-3.5-flash`, at most 15 turns, paced for the free tier | `gemini-3.5-flash` | `GEMINI_API_KEY` |
| `configs/openai/` | `openai/gpt-6.1-sol`, no turn limit | the task's own, `gpt-6.1-sol`: scores comparable with the published ones | `OPENAI_API_KEY` |

To use another LLM, copy a folder: change `model` (agent) or `judge_env` (judge) in `parameters.yaml`, and the key's name in `container_config.yaml`. An OpenAI-compatible server, e.g. vLLM, works with `model: openai/<name>` and `api_base`. Scores from a judge other than the task's are not comparable with the published ones.

The container configs take the key from your environment (`GEMINI_API_KEY: ${GEMINI_API_KEY}`), so it is never written to a file: export it in the shell where you start MedPerf. MedPerf only does this with `--launcher slurm`, and both LLMs need MedPerf's API relay (`--slurm-api-relay`) on JUPITER, whose compute nodes have no internet.

**Gemini's free tier.** A key from [Google AI Studio](https://aistudio.google.com/apikey) works with it. Google retires models for new keys (`gemini-2.5-flash` is), the Pro models have no free tier, and the limits change, sometimes sharply: check them on [the rate limits page](https://ai.google.dev/gemini-api/docs/rate-limits) before a run. On the free tier, `gemini-3.5-flash` allows 5 requests per minute and 20 per day, counted per Google project and model, and reset at midnight Pacific time. One run makes up to `max_turns` agent requests, plus one for the judge, so 20 a day is enough for one run; set `JUDGE_MODEL` to another free model to give the judge its own quota. The agent therefore waits at least `min_seconds_between_requests` (13 s) between two requests, and when the API still refuses one for its per-minute limit, the agent waits a minute and retries, up to 5 times (a daily limit ends the run at once); the metrics container does the same for the judge, up to 3 times. Without this, the first refusal ends the agent's run: Harbor retries only 3 times within 15 seconds.

## 1. Build and push the images

The container configs use `mhmdk0/biomni-bench-{metrics,dummy,terminus2}:0.0.1`, built for `linux/arm64`. To rebuild them:

```bash
cd examples/biomni_bench
docker login
bash build.sh
```

Set `REGISTRY` to push elsewhere, then change `image:` in the container configs.

Building needs no emulation: the Python packages are installed on your machine as wheels for arm64, and `tmux` comes from Debian's arm64 packages, checked against their SHA-256 hashes. Each tag holds one platform, as MedPerf's Singularity runner needs (see `build.sh`).

## 2. Check the workflow locally (optional)

On a machine with Docker:

```bash
bash test/run_workflow.sh
```

This builds the images for your machine (tagged `:local`), packs the synthetic task `test/fixture_task/`, then runs the Terminus-2 agent and the judge on the extracted tarball. Both LLMs are `test/fake_llm.py`, so it needs no API key: it checks the containers, not an LLM's answers.

## 3. Run the task on JUPITER

Set up MedPerf for Slurm (see `docs/concepts/slurm.md`), with the API relay, and export the key of the configs you use:

```bash
medperf profile set --platform singularity --launcher slurm \
    --slurm-account <budget> --slurm-partition <partition> \
    --slurm-time 02:00:00 --slurm-api-relay
export GEMINI_API_KEY=...
```

Register the task, the agent, the judge and the experiment, from `examples/biomni_bench`. A public dataset, model or metrics container registered once can be used by everyone: skip the ones already registered.

```bash
medperf dataset submit_public --name biomni-da-4-6 --description "BiomniBench-DA da-4-6" \
    --location "BiomniBench-DA" \
    --url https://raw.githubusercontent.com/mhmdk0/medperf/biomni-evaluation/examples/biomni_bench/tasks/da-4-6.tar.gz
medperf model submit -n biomni-terminus2-gemini --operational \
    --container-config-file model_terminus2/configs/gemini/container_config.yaml \
    --parameters-file model_terminus2/configs/gemini/parameters.yaml
medperf container submit -n biomni-judge-gemini --operational \
    --container-config-file metrics/configs/gemini/container_config.yaml \
    --parameters-file metrics/configs/gemini/parameters.yaml
medperf evaluation_experiment submit -n biomni-bench-da -d "BiomniBench-DA tasks"
```

The baseline needs no key: `medperf model submit -n biomni-dummy --operational --container-config-file model_dummy/container_config.yaml`.

Then run an evaluation, with the IDs `medperf dataset ls`, `medperf model ls`, `medperf container ls` and `medperf evaluation_experiment ls` show:

```bash
medperf evaluation_experiment run -e <experiment> -d <dataset> -m <model> -c <metrics container>
medperf evaluation_experiment results -e <experiment>
```

The agent and the judge each run as a Slurm job. The agent's job needs no GPU: the LLM runs at the provider. It takes at most the task's hour, plus a few minutes to start. The first run downloads the task and checks it against the registered hash. The results are also on the experiment's page in the web UI (Evaluations).
