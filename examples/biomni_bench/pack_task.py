"""Packs a BiomniBench-DA task, as downloaded from Hugging Face
(phylobio/BiomniBench-DA, one folder per task), into a MedPerf public dataset
tarball: what the agent sees (the instruction and the data it works on) goes to
data/, what it doesn't (the expert rubric and the task's LLM judge) to labels/,
and paths.yaml tells MedPerf where they are.

The tarball is reproducible: packing the same task twice gives the same file,
so its hash, which MedPerf registers, only depends on the task.

Usage: python3 pack_task.py <task folder> <output tarball>
"""

import gzip
import io
import re
import sys
import tarfile
from pathlib import Path

# The task as downloaded: the files Harbor uses to run it
INSTRUCTION = "instruction.md"  # the prompt given to the agent
TASK_CONFIG = "task.toml"  # time limits and resources, the judge's settings
ENVIRONMENT_DATA = Path("environment", "data")  # copied to /app/data for the agent
RUBRIC = Path("tests", "rubric.txt")  # the expert rubric: the answer key
LLM_JUDGE = Path("tests", "llm_judge.py")  # the task's grader

# What the agent may see goes to the data; the rest to the labels
DATA_PATHS = [INSTRUCTION, TASK_CONFIG, ENVIRONMENT_DATA]
LABEL_PATHS = [RUBRIC, LLM_JUDGE, TASK_CONFIG]

PATHS_YAML = "data_path: data\nlabels_path: labels\n"
ATTRIBUTION = """\
BiomniBench-DA task {task}, from https://huggingface.co/datasets/phylobio/BiomniBench-DA
(CC BY 4.0), repacked for MedPerf by examples/biomni_bench/pack_task.py:
data/ is what the agent sees, labels/ is the rubric and the task's LLM judge.
"""


def rubric_levels(rubric_text: str) -> dict:
    """{criterion number: {level: points}}, in the two forms the task's
    llm_judge.py reads under each "Criterion N:" heading: one level per line
    ("[A] (10 points): ...") or all on one line ("Levels: A=16 B=9 C=0")."""
    criteria = {}
    parts = re.split(r"^\s*Criterion\s+(\d+)\s*:", rubric_text, flags=re.MULTILINE)
    for number, body in zip(parts[1::2], parts[2::2]):
        levels = re.findall(r"^\s*(?:-\s+)?\[([A-Z])\]\s*\(\s*(-?\d+)", body, flags=re.MULTILINE)
        if not levels:
            compact = re.search(r"Levels:\s*((?:[A-Z]\s*=\s*-?\d+\s*)+)", body)
            levels = re.findall(r"([A-Z])\s*=\s*(-?\d+)", compact.group(1)) if compact else []
        criteria[int(number)] = {level: int(points) for level, points in levels}
    return criteria


def check_task(task: Path):
    missing = [str(p) for p in DATA_PATHS + LABEL_PATHS if not (task / p).exists()]
    if missing:
        sys.exit(
            f"Not found in {task}: {', '.join(missing)}. It must be one task folder "
            "of phylobio/BiomniBench-DA, e.g. da-4-6/"
        )
    instruction = (task / INSTRUCTION).read_text()
    for output in ("/app/trace.md", "/app/answer.txt"):
        if output not in instruction:
            sys.exit(f"{task / INSTRUCTION} does not ask for {output}")
    data_files = files_under(task, ENVIRONMENT_DATA)
    if not data_files:
        sys.exit(f"{task / ENVIRONMENT_DATA} has no files")
    criteria = rubric_levels((task / RUBRIC).read_text())
    if not criteria or not all(criteria.values()):
        sys.exit(f"{task / RUBRIC}: no criteria with levels the task's judge can read")
    print(f"{task.name}: {len(data_files)} data files, {len(criteria)} rubric criteria")


def files_under(task: Path, path) -> list:
    source = task / path
    if source.is_file():
        return [Path(path)]
    return sorted(p.relative_to(task) for p in source.rglob("*") if p.is_file())


def add(tar: tarfile.TarFile, name: str, data: bytes):
    # Fixed owner, permissions and times, so that the tarball is reproducible
    info = tarfile.TarInfo(name)
    info.size = len(data)
    info.mode = 0o644
    tar.addfile(info, io.BytesIO(data))


def pack(task: Path, output: Path):
    members = {"paths.yaml": PATHS_YAML.encode(), "README.txt": ATTRIBUTION.format(task=task.name).encode()}
    for folder, paths in [("data", DATA_PATHS), ("labels", LABEL_PATHS)]:
        for path in paths:
            for file in files_under(task, path):
                members[f"{folder}/{file.as_posix()}"] = (task / file).read_bytes()

    output.parent.mkdir(parents=True, exist_ok=True)
    with open(output, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0, filename="") as gz:
        with tarfile.open(fileobj=gz, mode="w", format=tarfile.PAX_FORMAT) as tar:
            for name in sorted(members):
                add(tar, name, members[name])
    print(f"Packed {len(members)} files into {output}")


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__.strip().splitlines()[-1])
    task, output = Path(sys.argv[1]), Path(sys.argv[2])
    check_task(task)
    pack(task, output)


if __name__ == "__main__":
    main()
