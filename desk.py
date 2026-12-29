"""Local paper-only dashboard and forward simulator. Python 3.10+."""
import argparse
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import secrets
import threading
import time
from urllib.request import urlopen
import webbrowser

import alerts
from engine import book, metrics, scan, tick
from market import history, DATA, ROOT, STEP, save
from replays import load_runs, export
from reviewer import gate, judge
from strategy import ADAPTIVE, STRATEGIES, LOOKBACK, direction

HOST = "127.0.0.1"
PORT = 8765
HOME = f"http://{HOST}:{PORT}"
STATE = DATA / "forward.json"
LOCK = threading.Lock()
STOP_EVENT = threading.Event()
TOKEN = secrets.token_urlsafe(24)
runtime = {"status":"Connecting", "message":"Waiting for the first complete snapshot", "lastFetch":0}
runs = {}
session = None


def latest():
    # Wait for publication. No partial candles enter either book.
    return (int(time.time())-15)//STEP*STEP


def advance(previous, end, ai=False, strategy="original"):
    if strategy not in STRATEGIES:
        raise ValueError("Unknown strategy")
    keep=LOOKBACK+1 if strategy in ADAPTIVE else 120
    if previous is None:
        warm = history(end-(keep if strategy in ADAPTIVE else 96)*STEP, end)
        baseline = book(end)
        baseline["scans"] = scan(warm[-7:])
        previous = {"rows":warm, "live":baseline}
    snap = deepcopy(previous)
    start = snap["live"]["asof"]
    if start > end:
        raise ValueError("Local time precedes the saved session")
    rows = snap["rows"]
    if strategy in ADAPTIVE and len(rows)<keep:
        rows[:0]=history(start-keep*STEP,rows[0]["t"])
    for k in ("live","ai"):
        if k in snap and snap[k].get("strategy")!=strategy:
            snap[k].update(strategy=strategy,strategySince=start)
    if start < end:
        new = history(start, end)
        for row in new:
            rows.append(row)
            late = row["t"]+STEP < end or time.time() > row["t"]+STEP+120
            ctx=direction(rows,len(rows)-1) if strategy in ADAPTIVE else None
            tick(snap["live"], rows[-7:], offline=late,context=ctx)
            if "ai" in snap:
                a = snap["ai"]
                tick(a, rows[-7:], review=lambda p: gate(a,p), offline=late or not ai,context=ctx)
        snap["rows"] = rows[-keep:]
    if ai and "ai" not in snap:
        a = book(end)
        a.update(strategy=strategy,strategySince=end)
        a["scans"] = snap["live"]["scans"]
        snap["ai"] = a
    if "ai" in snap and snap["ai"].get("reviewDay")!=end//86400:
        snap["ai"].update(reviewDay=end//86400,calls=0,reviewAfter=0)
    if strategy in ADAPTIVE:
        snap["trend"]=direction(rows,len(rows)-1)
    else:
        snap.pop("trend",None)
    return snap


def monitor(ai, strategy):
    global session
    while not STOP_EVENT.is_set():
        try:
            end = latest()
            if (not session or session["live"]["asof"] != end or (ai and "ai" not in session)
                    or session["live"].get("strategy") != strategy):
                updated = advance(session, end, ai, strategy)
                if STOP_EVENT.is_set():
                    break
                notifications = alerts.events(session, updated, int(time.time()))
                save(STATE, updated)
                with LOCK:
                    session = updated
                    runtime.update(lastFetch=int(time.time()), message="", status="Connected")
                # Publish only after committing, never during historical replay.
                for item in notifications:
                    try:
                        status=alerts.deliver(*item)
                    except Exception:
                        status="Unavailable"
                    with LOCK:
                        runtime.update(alerts=status)
            else:
                with LOCK:
                    runtime.update(message="", status="Connected")
            STOP_EVENT.wait(max(1,min(45,end+STEP+16-time.time())))
        except Exception as exc:
            with LOCK:
                runtime.update(status="Paused", message=str(exc)[:200])
            STOP_EVENT.wait(30)


def summary(run):
    return {k:v for k,v in run.items() if k not in ("curve","signals","trades")} | {
        "stats":metrics(run), "curve":run["curve"][-5000:], "signals":run["signals"][-250:],
        "trades":run["trades"][-250:]}


def snapshot():
    with LOCK:
        obj = dict(runtime)
        if session:
            for k in ("live","ai"):
                if k in session:
                    obj[k] = summary(session[k])
            obj["rows"] = session["rows"][-120:]
            obj["trend"] = session.get("trend")
            if session["live"]["asof"] < latest() and obj["status"] == "Connected":
                obj.update(status="Updating",message="Waiting for synchronized data")
        return obj


class Desk(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def respond(self, body, kind="application/json", status=200):
        if not isinstance(body,bytes):
            body = body.encode("utf8")
        self.send_response(status)
        self.send_header("Content-Type", kind+"; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length",str(len(body)))
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Content-Security-Policy","default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.headers.get("Host") != f"{HOST}:{PORT}":
            return self.send_error(403)
        path = self.path.split("?")[0]
        assets = {"/":("index.html","text/html"), "/app.js":("app.js","text/javascript"),
                  "/style.css":("style.css","text/css"), "/mark.svg":("mark.svg","image/svg+xml")}
        if path in assets:
            name, mime = assets[path]
            return self.respond((ROOT/"web"/name).read_bytes(), mime)
        if path == "/state":
            return self.respond(json.dumps(snapshot(), allow_nan=False))
        if path == "/runs":
            return self.respond(json.dumps(runs, allow_nan=False))
        if path == "/health":
            return self.respond(json.dumps({"paperdesk":True,"token":TOKEN,"codex":runtime["codex"]}))
        if path.startswith("/journal/") and path.endswith(".csv"):
            key = path[9:-4]
            run = runs.get(key)
            if key in ("live","ai") and session:
                run = session.get(key)
            if run:
                return self.respond(export(run), "text/csv")
        self.send_error(404)

    def do_POST(self):
        if (self.path != "/stop" or self.headers.get("Host") != f"{HOST}:{PORT}" or
                self.headers.get("X-Desk") != TOKEN):
            return self.send_error(403)
        self.respond('{"stopped":true}')
        STOP_EVENT.set()
        threading.Thread(target=self.server.shutdown,daemon=True).start()


def main():
    global session,runs
    parser = argparse.ArgumentParser()
    parser.add_argument("--open",action="store_true",help="Open local browser")
    parser.add_argument("--strategy", choices=("adaptive","original"),default="adaptive",
                        help="New paper entries only. Existing positions retain their exit rules.")
    parser.add_argument("--codex",action="store_true",help="Enable optional CLI reviewer in a second paper book")
    parser.add_argument("--check-review",action="store_true",
                        help="One diagnostic CLI request on a historical signal. Never opens a position.")
    args = parser.parse_args()
    try:
        server = ThreadingHTTPServer((HOST,PORT),Desk)
    except OSError:
        with urlopen(HOME+"/health", timeout=3) as resp:
            info = json.load(resp)
        if info.get("paperdesk") and args.open:
            webbrowser.open(HOME)
            if args.codex and not info["codex"]:
                input("Stop the running desk from its Rules panel, then launch with Codex again. Press Enter.")
            return
        raise
    runtime["codex"] = args.codex
    runtime["alerts"] = "Configured" if alerts.endpoint() else "Not configured"
    runs = load_runs()
    if STATE.exists():
        session = json.loads(STATE.read_text(encoding="utf8"))
        runtime["lastFetch"] = int(STATE.stat().st_mtime)
    if args.check_review:
        sample=next((p for p in (session or {}).get("ai",{}).get("signals",[])
                     if p.get("note","").startswith("CLI failed")),None)
        sample=sample or runs["review"]["signals"][0]
        fields=("symbol","price","side","high","low","volume","btc","bar","t")
        decision,note=judge({k:sample[k] for k in fields})
        runtime["reviewCheck"]=("Passed" if decision in ("Accept","Reject") else note)
        runtime["reviewCheckAt"]=int(time.time())
        print("Reviewer check",runtime["reviewCheck"],flush=True)
    worker = threading.Thread(target=monitor,args=(args.codex,args.strategy),daemon=True)
    worker.start()
    print("PaperDesk simulation only", HOME, flush=True)
    if args.open:
        webbrowser.open(HOME)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        STOP_EVENT.set()
        server.server_close()


if __name__ == "__main__":
    main()
