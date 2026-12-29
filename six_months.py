"""Matched six-month paper replays. Run with --fetch to restore public candle caches."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import csv
import gzip
import json
from math import isclose

import engine as e
from market import COINS, DATA, MARKETS, STEP
from quarter_data import START as SPLIT, END, data as quarter, series
from quarter_review import REASONS
from replays import stamp, utc
from strategy import DAY, LOOKBACK, ADAPTIVE, direction, held

BEGIN=stamp(2026,6,28,0)
HISTORY=DATA/"prior.json.gz"
ARCHIVE=DATA/"six.json.gz"
WINDOWS={"full":(BEGIN,END),"bull":(BEGIN,SPLIT),"bear":(SPLIT,END)}
MODES=("Rules","Codex")
VARIANTS=("original","short","all","adaptive")
MONTHS=[stamp(2026,i,28,0) for i in range(6,13)]


def load():
    return json.loads(gzip.decompress(ARCHIVE.read_bytes()))


def save_archive(path,obj):
    temp=path.with_suffix(".tmp")
    temp.write_bytes(gzip.compress(json.dumps(obj,separators=(",",":"),allow_nan=False).encode(),mtime=0))
    temp.replace(path)


def download(path,start,end):
    with ThreadPoolExecutor(3) as pool:
        jobs={s:pool.submit(series,s,start,end) for s in MARKETS}
    seq={s:f.result() for s,f in jobs.items()}
    bars=[]
    for t in range(start,end,STEP):
        row={"t":t,"bars":{s:seq[s][0][t] for s in MARKETS}}
        if t>=BEGIN:
            row["rates"]={s:seq[s][1].get(t,0.) for s in COINS} if t%3600==0 else {}
        bars.append(row)
    save_archive(path,bars)


def inputs(fetch=False,shift=DAY):
    recent=DATA/"recent.json.gz"
    if not fetch and (not HISTORY.exists() or not (DATA/"quarter.json.gz").exists()
                      or (shift and not recent.exists())):
        raise FileNotFoundError("Use python six_months.py --fetch for public Binance history")
    if not HISTORY.exists():
        download(HISTORY,BEGIN-LOOKBACK*STEP,SPLIT)
    first=json.loads(gzip.decompress(HISTORY.read_bytes()))
    second=quarter()
    assert [r["bars"] for r in first[-6:]]==[r["bars"] for r in second[:6]]
    rows=first+second[6:]
    files=["prior_votes.json","quarter_votes.json"]
    if shift:
        if not recent.exists():
            download(recent,END,END+DAY)
        rows.extend(json.loads(gzip.decompress(recent.read_bytes())))
        files.append("recent_votes.json")
    assert len(rows)==LOOKBACK+52704+shift//STEP
    assert all(r["t"]==BEGIN+(i-LOOKBACK)*STEP for i,r in enumerate(rows))
    assert all(row['t']%3600 or set(row["rates"])==set(COINS) for row in rows[LOOKBACK:])
    votes={}
    for filename in files:
        part=json.loads((DATA/filename).read_text(encoding="utf8"))
        assert not set(votes).intersection(part) and set(part.values())<=set(REASONS)
        votes.update(part)
    times={str(p['t']) for i in range(LOOKBACK,len(rows)-1) if (p:=e.choose(e.scan(rows[i-6:i+1])))}
    if times!=set(votes):
        raise ValueError("Archived decisions do not cover exactly the original top-ranked signals")
    return rows,{k:v for k,v in votes.items() if int(k)>BEGIN+shift}


class Veto:
    def __init__(self,votes):
        self.votes=votes
        self.days=Counter()

    def __call__(self,p):
        day=p['t']//DAY
        if self.days[day]>=6:
            return "Skip","Daily review budget reached"
        self.days[day]+=1
        code=self.votes[str(p["t"])]
        return ("Accept" if code=="A" else "Reject"),REASONS[code]


@contextmanager
def stress():
    fee,slip=e.FEE,e.SLIP
    try:
        e.FEE,e.SLIP=fee*2,slip*2
        yield
    finally:
        e.FEE,e.SLIP=fee,slip


def check(b,rows,votes,mode):
    seen=Counter()
    prev=None
    bal=150.
    for t in b["trades"]:
        i=(t['signal']-BEGIN)//STEP+LOOKBACK
        assert rows[i]["t"]==t["signal"]==t["opened"]-STEP
        p=e.choose(e.scan(rows[i-7:i]))
        assert (p["symbol"],p["side"])==(t["symbol"],t["side"])
        if mode=="Codex":
            assert votes[str(t["signal"])]=="A"
        if b["strategy"] in ADAPTIVE:
            assert b["strategy"]=="all" or t["symbol"]!="HYPE"
            assert held(p,rows[i])
            ctx=direction(rows,i-1)
            assert ctx["btc7"]*t["side"]>=.02 and ctx["daily"][t["symbol"]]*t["side"]>0
            assert not prev or t["signal"]-prev["closed"]>=6*3600
            seen[t['opened']//DAY]+=1
            assert max(seen.values())<=2
        assert not prev or t["signal"]>=prev["closed"]
        assert t["plannedLoss"]<=bal*.005+1e-9
        bal+=(t["exit"]-t["entry"])*t["size"]*t["side"]+t["funding"]-t["fees"]
        assert isclose(bal,t["balance"],abs_tol=1e-8)
        prev=t
    assert isclose(bal,b["equity"],abs_tol=1e-8) and not b["pending"] and not b["position"]


def describe(trades):
    return dict(count=len(trades),wins=sum(t["net"]>0 for t in trades),net=sum(t["net"] for t in trades))


def summarize(b,review):
    stats=e.metrics(b)
    stats.update(losses=stats['closed']-stats['wins'],paused=b['paused'],reviews=sum(review.days.values()),
                 gross=sum(t["gross"] for t in b["trades"]))
    hours=[(t,round(value,7)) for t,value in b["curve"] if t%3600==0]
    peak=150
    for t,value in b['curve']:
        peak=max(peak,value)
        if 1-value/peak>=.1:
            stats["brakeAt"]=t
            break
    return {"stats":stats,"series":hours,
            "assets":{s:describe([t for t in b["trades"] if t["symbol"]==s]) for s in COINS},
            "sides":{k:describe([t for t in b["trades"] if t["side"]==d]) for k,d in (("Long",1),("Short",-1))},
            "filters":dict(Counter(s["note"] for s in b["signals"] if s["decision"]=="Filter")),
            "decisions":dict(Counter(s["decision"] for s in b["signals"]))}


def market(rows,a,b):
    section=rows[LOOKBACK+(a-BEGIN)//STEP:LOOKBACK+(b-BEGIN)//STEP]
    assert section[0]['t']==a and section[-1]['t']+300==b
    return {s:section[-1]["bars"][s][3]/section[0]["bars"][s][0]-1 for s in MARKETS}


def main(fetch=False,as_of=29):
    shift=DAY if as_of==29 else 0
    archive=ARCHIVE if shift else DATA/"six28.json.gz"
    journal=DATA/("six_trades.csv" if shift else "six28_trades.csv")
    rows,votes=inputs(fetch,shift)
    print("Verified",len(votes),"decisions and",len(rows)-LOOKBACK-shift//STEP,"bars per market",flush=True)
    output=dict(votes=len(votes),periods={},replays={},stress={},months=[])
    fields="symbol side signal opened closed entry size stop target exit result gross fees funding net balance".split()
    with journal.open("w",encoding="utf8",newline="") as f:
        w=csv.writer(f)
        w.writerow(["period","strategy","account",*fields])
        for key,(a,b) in WINDOWS.items():
            a+=shift
            b+=shift
            out=output["periods"][key]=dict(start=a,end=b,market=market(rows,a,b),runs={})
            for variant in VARIANTS:
                pair=out["runs"][variant]={}
                for mode in MODES:
                    vote=Veto(votes)
                    run=e.replay(rows,a,b,vote if mode=="Codex" else None,strategy=variant)
                    assert max(vote.days.values(),default=0)<=6
                    check(run,rows,votes,mode)
                    pair[mode]=case=summarize(run,vote)
                    x=case["stats"]
                    print(key,variant,mode,round(x["roi"]*100,3),round(x["dd"]*100,2),x["wins"],"/",x["closed"],x["paused"],flush=True)
                    for item in run['trades']:
                        row=dict(item,side="Long" if item["side"]==1 else "Short")
                        for name in ("signal","opened","closed"):
                            row[name]=utc(item[name])
                        w.writerow([key,variant,mode,*(row[field] for field in fields)])
                    if key=="full" and variant=="adaptive":
                        output["replays"][mode]=dict(
                            start=a,asof=b,stats=x,brakeAt=x.get("brakeAt"),curve=case["series"],
                            trades=run["trades"],scans=run["scans"],bars=run["bars"],
                            signals=[s for s in run["signals"] if s["decision"] not in ("Filter","Brake")],
                            paused=run["paused"],position=None,pending=None,equity=x["equity"],fees=x["fees"],
                            funding=x["funding"],strategy=variant,venue="Binance USD-M",name="6 months · "+mode)
    if not shift:
        assert abs(output["periods"]["bear"]["runs"]["original"]["Codex"]["stats"]["equity"]-139.21215787450657)<1e-8
    for a,b in zip(MONTHS,MONTHS[1:]):
        a+=shift
        b+=shift
        month=dict(start=a,end=b,btc=market(rows,a,b)["BTC"])
        for m in MODES:
            curve=dict(output["replays"][m]["curve"])
            month[m]=curve[b]/curve[a]-1
        output["months"].append(month)
    with stress():
        for mode in MODES:
            vote=Veto(votes)
            run=e.replay(rows,BEGIN+shift,END+shift,vote if mode=="Codex" else None,strategy="adaptive")
            check(run,rows,votes,mode)
            output["stress"][mode]=e.metrics(run)
    save_archive(archive,output)
    print("Saved",archive.name,"and",journal.name)

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--fetch",action="store_true",help="Fetch missing Binance market data only")
    parser.add_argument("--as-of",type=int,choices=[28,29],default=29,help="December 2026 UTC cutoff")
    args=parser.parse_args()
    main(args.fetch,args.as_of)

