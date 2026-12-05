#!/bin/bash
# Runs the whole workflow with Docker, without MedPerf and without an API key:
# packing the task into a public dataset tarball, the Terminus-2 agent and the
# evaluation, as MedPerf runs them (as your user, with read-only inputs, on the
# extracted tarball's data/ and labels/). Both LLMs, the
# agent's and the judge's, are test/fake_llm.py, and the task is the synthetic
# test/fixture_task, whose judge calls that fake LLM.
#
# Usage: bash test/run_workflow.sh
set -euo pipefail

EXAMPLE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TASK=$EXAMPLE_DIR/test/fixture_task
PORT=${FAKE_LLM_PORT:-18911}
WORK=$(mktemp -d)
echo "Working folder: $WORK"

for name in terminus2:model_terminus2 metrics:metrics; do
  docker buildx build --builder default --load -q -t "biomni-bench-${name%%:*}:local" \
    -f "$EXAMPLE_DIR/${name#*:}/Dockerfile" "$EXAMPLE_DIR" > /dev/null
done

python3 "$EXAMPLE_DIR/test/fake_llm.py" "$PORT" > "$WORK/fake_llm.log" 2>&1 &
FAKE_LLM=$!
trap 'kill $FAKE_LLM' EXIT

mkdir -p "$WORK"/{dataset,predictions,results,tmp}
touch "$WORK/results/results.yaml"
printf 'model: openai/fake\napi_base: http://127.0.0.1:%s/v1\nmax_turns: 5\ntimeout_sec: 120\n' \
  "$PORT" > "$WORK/agent_parameters.yaml"
printf 'judge_env:\n  JUDGE_BASE_URL: http://127.0.0.1:%s/v1\n' "$PORT" > "$WORK/metrics_parameters.yaml"

V=/mlcommons/volumes
run() {
  # The containers reach the fake LLM on this machine's loopback
  docker run --rm -u "$(id -u):$(id -g)" --network host -v "$WORK/tmp:/tmp" "$@"
}

echo "=== pack"
python3 "$EXAMPLE_DIR/pack_task.py" "$TASK" "$WORK/task.tar.gz"
tar -xzf "$WORK/task.tar.gz" -C "$WORK/dataset"
echo "=== infer (Terminus-2)"
run -e OPENAI_API_KEY=fake -v "$WORK/dataset/data:$V/data:ro" \
  -v "$WORK/agent_parameters.yaml:$V/parameters/parameters_file.yaml:ro" \
  -v "$WORK/predictions:$V/predictions" biomni-bench-terminus2:local
echo "=== evaluate"
run \
  -v "$WORK/predictions:$V/predictions:ro" -v "$WORK/dataset/labels:$V/labels:ro" \
  -v "$WORK/metrics_parameters.yaml:$V/parameters/parameters_file.yaml:ro" \
  -v "$WORK/results/results.yaml:$V/results/results.yaml" biomni-bench-metrics:local > /dev/null
cat "$WORK/results/results.yaml"
