"""Reproduce results from the fixed four-market history and frozen pilot decisions."""
import csv
import gzip
from datetime import datetime, timezone
import io
import json
from engine import replay, metrics
from market import DATA, STEP
import pilot
import time
from market import history, save


def stamp(y, m, d, h):
    return int(datetime(y, m, d, h, tzinfo=timezone.utc).timestamp())


def fixed_runs():
    rows = json.loads((DATA / "history.json").read_text(encoding="utf8"))
    votes = json.loads(pilot.DECISIONS.read_text(encoding="utf8"))
    schedules = {
        "full": ("14 days · Rules", rows[6]["t"], rows[-1]["t"]+STEP),
        "post": ("Post dates · Rules", stamp(2026,12,24,18), stamp(2026,12,26,6)),
        "base": ("36 hours · Rules", pilot.START, pilot.END),
        "review": ("36 hours · Codex", pilot.START, pilot.END),
    }
    out = {}
    for key, (name, start, end) in schedules.items():
        run = pilot.reviewed(rows, votes) if key == "review" else replay(rows, start, end)
        out[key] = dict(name=name, stats=metrics(run), **run)
    return out


def compact(run):
    """Keep the equity series and every choice. Collapse repeated brake notices."""
    first=next((v for v in run["signals"] if v["decision"]=="Brake"),None)
    decisions=[v for v in run["signals"] if v["decision"]!="Brake"]
    if first:
        decisions.append(first)
    peak=0
    brake=None
    for t,value in run["curve"]:
        peak=max(peak,value)
        if 1-value/peak>=.10:
            brake=t
            break
    return {**run,"signals":decisions,"brakeAt":brake}


def load_runs():
    snapshot=DATA/"replays.json.gz"
    saved=json.loads(gzip.decompress(snapshot.read_bytes())) if snapshot.exists() else {}
    out={}
    if (DATA/"history.json").exists():
        out.update(fixed_runs())
    else:
        out.update({k:v for k,v in saved.items() if k not in ("quarter","assisted")})
    if (DATA/"quarter.json.gz").exists():
        from quarter_data import START, END, data
        from quarter_review import VOTES, reviewed
        rows=data()
        rule=replay(rows,START,END)
        out["quarter"]=compact(dict(name="3 months · Rules",venue="Binance USD-M",stats=metrics(rule),**rule))
        if VOTES.exists():
            try:
                run=reviewed(rows,json.loads(VOTES.read_text()))
            except KeyError:
                pass  # Partial CLI batch collection is not a finished replay.
            else:
                out["assisted"]=compact(dict(name="3 months · Codex",venue="Binance USD-M",stats=metrics(run),**run))
    else:
        out.update({k:v for k,v in saved.items() if k in ("quarter","assisted")})
    fresh = DATA/"latest.json"
    if fresh.exists():
        bars = json.loads(fresh.read_text(encoding="utf8"))
        run = replay(bars, bars[6]["t"], bars[-1]["t"]+STEP)
        out["latest"] = dict(name="Latest 14 days · Rules", stats=metrics(run), **run)
    from six_months import ARCHIVE,load
    if ARCHIVE.exists():
        study=load()
        for mode,key in (("Rules","sixRules"),("Codex","sixCodex")):
            out[key]=study["replays"][mode]
        # One shared summary for the comparison panel. Keep raw feeds out of the browser.
        out["sixRules"]["study"]={
            "months":study["months"],"votes":study["votes"],"stress":study["stress"],
            "periods":{k:{"start":v["start"],"end":v["end"],"btc":v["market"]["BTC"],
                "runs":{variant:{m:a["stats"] for m,a in pair.items()} for variant,pair in v["runs"].items()}}
                for k,v in study["periods"].items()}}
        files=[DATA/(key+"_votes.json") for key in ("prior","quarter","recent")]
        if all(path.exists() for path in files):
            from six_months import describe
            votes={t:v for path in files for t,v in json.loads(path.read_text(encoding="utf8")).items()}
            out["sixRules"]["study"]["matched"]={
                label:describe([t for t in out["sixRules"]["trades"] if votes[str(t["signal"])] in codes])
                for label,codes in [("accept","A"),("reject","MBRW")]}
    return {k:out[k] for k in ("sixRules","sixCodex","quarter","assisted","full","post","base","review","latest") if k in out}


def utc(t):
    return datetime.fromtimestamp(t,timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def export(run):
    f = io.StringIO()
    writer = csv.writer(f, lineterminator="\n")
    fields = "symbol side signal opened closed entry size stop target exit result gross fees funding net balance".split()
    writer.writerow(fields)
    for trade in run["trades"]:
        row = dict(trade)
        for key in ("signal","opened","closed"):
            row[key] = utc(row[key])
        row["side"] = "Long" if row["side"] == 1 else "Short"
        writer.writerow([round(row[k], 8) if isinstance(row[k], float) else row[k] for k in fields])
    return f.getvalue()


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--refresh",action="store_true",help="Add a rolling 14-day replay using public data")
    parser.add_argument("--snapshot",action="store_true",help="Store simulated replay results for offline use")
    args=parser.parse_args()
    if args.refresh:
        end = (int(time.time())-20)//STEP*STEP
        save(DATA/"latest.json",history(end-14*86400-6*STEP,end))
    results=load_runs()
    if args.snapshot:
        bundle={k:v for k,v in results.items() if k!="latest"}
        (DATA/"replays.json.gz").write_bytes(gzip.compress(json.dumps(bundle,separators=(",",":")).encode(),mtime=0))
    for key, run in results.items():
        print(key, utc(run["start"]), utc(run["asof"]), len(run["signals"]), run["stats"])
        (DATA / (key+".csv")).write_bytes(export(run).encode("utf8"))
