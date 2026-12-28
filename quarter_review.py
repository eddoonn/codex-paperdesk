"""Batched, blinded historical Codex opinions. Do not run unless requesting new model usage."""
import argparse
import json
from pathlib import Path
import random
import shutil
import subprocess
import tempfile
import time

from engine import choose, metrics, replay, scan
from market import DATA, STEP, save
from quarter_data import START, END, data

VOTES = DATA / "quarter_votes.json"
REASONS = {"A":"Decisive close and BTC support","M":"Marginal breakout",
           "B":"Limited BTC confirmation","R":"Reversal or weak close","W":"Wide candle"}
PROMPT = """Classify independent simulated breakout snapshots for a paper research comparison.
Do not call tools or read files. Use only these anonymized numerical rows. Each snapshot
is independent. Directions have been normalized so positive is favorable for either side.
The planned simulated fill follows a five-minute delay. Stop distance 150 basis points,
target 250. Each row already broke the prior 15-minute range with at least 2.5x volume
and a non-opposing 15-minute BTC return. Accept a decisive close near the candle extreme
with clear BTC support. Reject marginal breaks, strong reversals, and unusually wide bars
relative to the stop. No forecasts. Evaluate each row independently.
Numbers per row: breakout beyond prior range in bp, favorable BTC change in bp,
distance from favorable candle extreme in bp, full candle span in bp, favorable candle
body in bp, volume ratio. One bp is 0.01 percent.
Use one letter per row: A accept, M marginal breakout, B weak BTC, R reversal/weak close,
W wide candle. For each group return just a string of letters in input order,
no separators or explanations. There are 10 letters per group except a shorter final group.
"""


def features(p):
    d = p["side"]
    o,h,l,c,_ = p["bar"]
    edge = p["high"] if d==1 else p["low"]
    wick = h-c if d==1 else c-l
    return [round(n,1) for n in (d*(c-edge)*10000/edge,d*p["btc"]*10000,
                                 wick*10000/c,(h-l)*10000/c,d*(c-o)*10000/c,p["volume"])]


def batch(picks):
    # No raw price, coin, timestamp, adjacent chronological ordering, or outcome.
    shuffled=list(picks)
    random.Random(1051).shuffle(shuffled)
    groups={f"g{i//10+1:02}":shuffled[i:i+10] for i in range(0,len(shuffled),10)}
    numbers={k:[features(p) for p in v] for k,v in groups.items()}
    schema={"type":"object","additionalProperties":False,"required":list(groups),
            "properties":{k:{"type":"string","pattern":"^[AMBWR]{"+str(len(v))+"}$"} for k,v in groups.items()}}
    cli=shutil.which("codex.cmd") or shutil.which("codex")
    if not cli:
        raise RuntimeError("Codex CLI required")
    with tempfile.TemporaryDirectory(prefix="paper-history-") as folder:
        Path(folder,"schema.json").write_text(json.dumps(schema),encoding="utf8")
        p=subprocess.run([cli,"exec","--ephemeral","--sandbox","read-only","--skip-git-repo-check",
                          "--ignore-user-config","-c","model_reasoning_effort=low",
                          "--output-schema","schema.json","-"],input=PROMPT+json.dumps(numbers,separators=(",",":")),
                         cwd=folder,capture_output=True,text=True,encoding="utf8",timeout=240,
                         creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        if p.returncode:
            for word in ["rate_limit", "quota","unauthorized","auth","schema","timeout","usage limit","overloaded","connection"]:
                if word in p.stderr.lower():
                    print("CLI status:",word,flush=True)
            raise RuntimeError(f"Review exited with {p.returncode}. No fallback decisions made.")
    votes=json.loads(p.stdout)
    if set(votes)!=set(groups):
        raise ValueError("Missing response groups")
    result={}
    for key, group in groups.items():
        codes=votes[key]
        if len(codes)!=len(group) or set(codes)-set(REASONS):
            raise ValueError("Incomplete review")
        for pick,code in zip(group,codes):
            result[str(pick["t"])]=code
    return result


def reviewed(rows, votes, end=END):
    used={}
    def evaluate(pick):
        day=pick["t"]//86400
        if used.get(day,0)>=6:
            return "Skip","Daily review budget reached"
        used[day]=used.get(day,0)+1
        code=votes[str(pick["t"])]
        return ("Accept" if code=="A" else "Reject",REASONS[code])
    return replay(rows,START,end,evaluate)


def prepare(rows):
    picks=[p for i in range(6,len(rows)-1) if (p:=choose(scan(rows[i-6:i+1])))]
    votes=json.loads(VOTES.read_text()) if VOTES.exists() else {}
    missing=[p for p in picks if str(p["t"]) not in votes]
    while missing:
        portion=missing[:180]
        started=time.monotonic()
        ans=batch(portion)
        votes.update(ans)
        save(VOTES,votes)
        missing=missing[len(portion):]
        print("Saved",len(votes),"votes.",list(ans.values()).count("A"),"accepts in batch,",
              round(time.monotonic()-started,1),"seconds",flush=True)
        if missing:
            # Stop spending quota once the permanent drawdown brake has engaged.
            partial=reviewed(rows,votes,missing[0]["t"])
            if partial["paused"] and not partial["position"] and partial["dd"]>=.10:
                try:
                    return reviewed(rows,votes)
                except KeyError:
                    pass
    return reviewed(rows,votes)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--collect",action="store_true",help="Use Codex CLI quota to fill missing review batches")
    opts=parser.parse_args()
    rows=data()
    r=prepare(rows) if opts.collect else reviewed(rows,json.loads(VOTES.read_text()))
    print(metrics(r))
