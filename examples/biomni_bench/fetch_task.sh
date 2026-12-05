#!/bin/bash
# Downloads one BiomniBench-DA task from Hugging Face into tasks/<task> and
# packs it into tasks/<task>.tar.gz, the public dataset tarball (see
# pack_task.py), which MedPerf registers as a public dataset from its URL (see
# README.md).
#
# The dataset is gated: request access on
# https://huggingface.co/datasets/phylobio/BiomniBench-DA (approved automatically),
# then log in with `hf auth login`. Only the tarball is committed, not the
# downloaded task (see .gitignore).
#
# Usage: bash fetch_task.sh [task id]    (default: da-4-6)
set -euo pipefail

EXAMPLE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TASK=${1:-da-4-6}
TASKS_DIR=$EXAMPLE_DIR/tasks

HF=(hf)
if ! command -v hf > /dev/null; then
  HF=(uvx --from huggingface_hub hf)
fi

TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
"${HF[@]}" download phylobio/BiomniBench-DA --repo-type dataset \
  --include "$TASK/*" --local-dir "$TMP"

rm -rf "${TASKS_DIR:?}/$TASK"
mkdir -p "$TASKS_DIR"
mv "$TMP/$TASK" "$TASKS_DIR/$TASK"
echo "Downloaded $TASK to $TASKS_DIR/$TASK"

python3 "$EXAMPLE_DIR/pack_task.py" "$TASKS_DIR/$TASK" "$TASKS_DIR/$TASK.tar.gz"
