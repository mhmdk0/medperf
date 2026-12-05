# Stands in for a BiomniBench-DA task's tests/llm_judge.py, for testing. It is
# configured, and reads and writes files, as that judge is, but asks an
# OpenAI-style API at $JUDGE_BASE_URL (test/fake_llm.py) without LiteLLM.
import json
import os
import re
import urllib.request
from pathlib import Path

rubric = Path("/tests/rubric.txt").read_text()
trace = Path("/logs/verifier/trace.md").read_text()
answer = Path("/logs/verifier/answer.txt").read_text()
prompt = f"You are an expert evaluator. Use this rubric:\n{rubric}\n<trace>{trace}</trace>\n<answer>{answer}</answer>"
judge = {"provider": os.environ["JUDGE_PROVIDER"], "model": os.environ["JUDGE_MODEL"]}
request = urllib.request.Request(
    os.environ["JUDGE_BASE_URL"] + "/chat/completions",
    data=json.dumps({"model": judge["model"], "messages": [{"role": "user", "content": prompt}]}).encode(),
    headers={"Content-Type": "application/json"},
)
result = json.loads(json.loads(urllib.request.urlopen(request).read())["choices"][0]["message"]["content"])
points = {
    f"criterion_{n}": dict(re.findall(r"([A-Z])=(\d+)", levels))
    for n, levels in re.findall(r"^Criterion\s+(\d+)\s*:.*?Levels:\s*((?:[A-Z]=\d+\s*)+)", rubric, re.M | re.S)
}
criteria = result["criteria"]
for name, criterion in criteria.items():
    criterion["score"] = int(points[name][criterion["level"]])
total = sum(c["score"] for c in criteria.values())
Path("/logs/verifier/reward.json").write_text(json.dumps({"reward": total / 100}))
Path("/logs/verifier/evaluation.json").write_text(
    json.dumps(
        {
            "status": "scored",
            "total_score": total,
            "criteria": criteria,
            "reasoning": result["overall_reasoning"],
            "judge": judge,
        }
    )
)
print(f"Total Score: {total}/100")
