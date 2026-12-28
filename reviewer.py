"""Opt-in CLI review. No secrets, trading accounts or balances in the prompt."""
import json
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

LIMIT = 6
SCHEMA = {"type":"object", "additionalProperties":False,
          "properties":{"decision":{"type":"string","enum":["Accept","Reject"]},
                        "note":{"type":"string"}}, "required":["decision","note"]}
PROMPT = """You are reviewing one historical-style simulated breakout in a paper experiment.
Use only the supplied market numbers. Do not call tools, read files or access any services.
A positive side means long and -1 means short. High and low define the prior 15-minute range.
Volume is a multiple of the prior 30-minute mean. BTC is the 15-minute fractional return.
Bar values are open, high, low, close and volume. The proposed paper entry is delayed by 5m.
The simulated stop and target are 1.5% and 2.5%. Accept a decisive close near the candle
extreme with clear BTC support. Reject marginal breaks, strong reversals, and unusually wide
bars relative to the stop. Provide a short, plain English reason under 140 characters.
No forecasts or trading advice. Return only the required JSON.
"""


def judge(pick):
    exe = shutil.which("codex.cmd") or shutil.which("codex")
    if not exe:
        return "Skip", "Codex CLI is unavailable"
    with tempfile.TemporaryDirectory(prefix="paper-review-") as folder:
        schema = Path(folder, "vote.json")
        schema.write_text(json.dumps(SCHEMA), encoding="utf8")
        try:
            result = subprocess.run([exe, "exec", "--sandbox", "read-only", "--ephemeral",
                                     "--skip-git-repo-check", "--ignore-user-config",
                                     "--output-schema", "vote.json", "-"],
                                    cwd=folder, input=PROMPT + json.dumps(pick, allow_nan=False),
                                    capture_output=True, text=True, encoding="utf8", timeout=90,
                                    creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            if result.returncode:
                return "Skip", "CLI failed. Check CLI sign-in and availability."
            data = json.loads(result.stdout)
            if (not isinstance(data, dict) or set(data) != {"decision","note"} or
                    data["decision"] not in ("Accept","Reject") or
                    not isinstance(data["note"], str) or not data["note"].strip()):
                raise ValueError("Invalid verdict")
            return data["decision"], data["note"].strip()[:180]
        except (OSError, subprocess.SubprocessError, ValueError):
            return "Skip", "Review unavailable or invalid"


def gate(state, pick):
    day = pick["t"]//86400
    if state.get("reviewDay") != day:
        state.update(reviewDay=day, calls=0)
    if state["calls"] >= LIMIT:
        return "Skip", "Daily review budget reached"
    if time.time() > pick["t"]+120:
        return "Skip", "Late signal"
    state["calls"] += 1
    vote = judge(pick)
    if (vote[0]=="Skip" and state["calls"]<LIMIT and time.time()<pick["t"]+155
            and vote[1].startswith("CLI failed")):
        time.sleep(3)
        state["calls"]+=1
        vote=judge(pick)
    if time.time() >= pick["t"]+300:
        return "Skip", "Review arrived after the entry deadline"
    return vote
