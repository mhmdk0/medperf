"""A scripted stand-in for an LLM API, to test the containers without an API key
or network access. It answers OpenAI-style chat completion requests:

- Terminus-2 (the agent) first gets commands that write /app/trace.md and
  /app/answer.txt, then confirms that the task is complete.
- The judge gets level "A" for every criterion of the rubric in its prompt.

Usage: python3 fake_llm.py <port>     (then use model openai/fake, api_base
http://127.0.0.1:<port>/v1, and any API key)
"""

import json
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

AGENT_COMMANDS = [
    "ls -la /app/data\n",
    "python3 -c \"import pandas as pd; df = pd.read_csv('/app/data/samples.csv'); "
    "open('/app/trace.md', 'w').write(f'# Trace\\n\\nLoaded samples.csv: {df.shape}\\n'); "
    "open('/app/answer.txt', 'w').write(str(len(df)))\"\n",
    "cat /app/answer.txt\n",
]


def agent_reply(first_turn: bool) -> dict:
    return {
        "analysis": "Test run." if first_turn else "The files are written.",
        "plan": "Write the outputs." if first_turn else "Done.",
        "commands": (
            [{"keystrokes": c, "duration": 2.0} for c in AGENT_COMMANDS] if first_turn else []
        ),
        "task_complete": True,
    }


def judge_reply(prompt: str) -> dict:
    numbers = sorted(set(re.findall(r"^Criterion\s+(\d+)\s*:", prompt, re.MULTILINE)), key=int)
    return {
        "criteria": {f"criterion_{n}": {"level": "A", "reason": "fake judge"} for n in numbers},
        "overall_reasoning": "fake judge",
    }


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        messages = request["messages"]
        prompt = "\n".join(str(m.get("content")) for m in messages)
        if "evaluator" in prompt and "rubric" in prompt:
            reply = judge_reply(prompt)
        else:
            reply = agent_reply(first_turn=sum(m["role"] == "assistant" for m in messages) == 0)
        body = json.dumps(
            {
                "id": "fake",
                "object": "chat.completion",
                "created": 0,
                "model": request.get("model", "fake"),
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": json.dumps(reply)},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 10, "completion_tokens": 10, "total_tokens": 20},
            }
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        print(f"fake LLM: {self.path}", flush=True)


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), Handler).serve_forever()
