"""Paper-trade notifications. The webhook is never serialized into the project."""
import ctypes
from ctypes import wintypes as wt
from datetime import datetime, timezone
import getpass
import json
import os
import re
import time
from urllib.error import HTTPError
from urllib.request import Request, HTTPRedirectHandler, build_opener

TARGET = "PaperDesk/Discord"
ENV_NAME = "PAPERDESK_DISCORD_WEBHOOK_URL"


class Credential(ctypes.Structure):
    _fields_ = [("Flags", wt.DWORD), ("Type", wt.DWORD), ("TargetName", wt.LPWSTR),
                ("Comment", wt.LPWSTR), ("LastWritten", wt.FILETIME), ("Size", wt.DWORD),
                ("Blob", ctypes.c_void_p), ("Persist", wt.DWORD), ("AttributeCount", wt.DWORD),
                ("Attributes", ctypes.c_void_p), ("TargetAlias", wt.LPWSTR), ("UserName", wt.LPWSTR)]


def valid(url):
    return bool(re.fullmatch(r"https://discord\.com/api(?:/v\d+)?/webhooks/\d{15,22}/[\w.-]{40,160}",url or "",re.ASCII))


def store_webhook(url):
    if not valid(url):
        raise ValueError("Expected a dedicated HTTPS Discord webhook URL")
    if os.name != "nt":
        raise RuntimeError("Set "+ENV_NAME+" outside the project on non-Windows systems")
    blob = url.encode("utf-16-le")
    buf = ctypes.create_string_buffer(blob)
    item = Credential(Type=1,TargetName=TARGET,UserName="PaperDesk",Persist=2,
                      Size=len(blob),Blob=ctypes.addressof(buf))
    if not ctypes.windll.advapi32.CredWriteW(ctypes.byref(item),0):
        raise OSError("Unable to write the local credential")


def endpoint():
    if os.environ.get(ENV_NAME):
        url = os.environ[ENV_NAME].strip()
        return url if valid(url) else ""
    if os.name!="nt":
        return ""
    ptr=ctypes.POINTER(Credential)()
    api=ctypes.windll.advapi32
    if not api.CredReadW(TARGET,1,0,ctypes.byref(ptr)):
        return ""
    try:
        url=ctypes.string_at(ptr.contents.Blob,ptr.contents.Size).decode("utf-16-le", errors="ignore")
        return url if valid(url) else ""
    finally:
        api.CredFree(ptr)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None


def deliver(title,description,colour=0x63E4B9):
    url=endpoint()
    if not url:
        return "Not configured"
    body={"username":"PaperDesk","allowed_mentions":{"parse":[]},"embeds":[{
        "title":title,"description":description,"color":colour,
        "footer":{"text":"Paper trading only  •  Hyperliquid  •  Simulated fills"},
        "timestamp":datetime.now(timezone.utc).isoformat()}]}
    req=Request(url+"?wait=true",json.dumps(body).encode(),
                {"Content-Type":"application/json","User-Agent":"PaperDesk/1.0"})
    for attempt in range(2):
        try:
            with build_opener(NoRedirect()).open(req,timeout=7) as r:
                return "Delivered" if r.status==200 and json.load(r).get("id") else "Unconfirmed"
        except HTTPError as err:
            if err.code==429 and attempt==0:
                try:
                    delay=float(err.headers.get("Retry-After","2"))
                except ValueError:
                    delay=2
                time.sleep(max(.5,min(8.,delay)))
                continue
            return "HTTP "+str(err.code)
        except Exception:
            return "Delivery unavailable"


def events(before, after, now):
    """Generate only changes since the previous committed live snapshot."""
    if not before:
        return []
    items=[]
    for key,book in (("live","Rules"),("ai","Codex")):
        if key not in before or key not in after:
            continue
        prev,cur=before[key],after[key]
        changes=cur["trades"][len(prev["trades"]):]
        if cur["position"]:
            changes=changes+[cur["position"]]
        for p in changes:
            symbol=p["symbol"]+" "+("LONG" if p["side"]>0 else "SHORT")
            if p["opened"]>=prev["asof"] and 0<=now-p["opened"]<=900:
                title=f"{book} • Opened {symbol}"
                detail=(f"Entry **{p['entry']:.6g}** · Size {p['size']:.8g}\n"
                        f"Stop {p['stop']:.6g} · Target {p['target']:.6g}\n"
                        f"Planned risk \u0024{p['plannedLoss']:.2f} · {utc(p['opened'])}")
                items.append((title,detail,0x99B4FF))
            if "closed" in p and 0<=now-p["closed"]<=900:
                title=f"{book} • Closed {symbol} • {p['result']}"
                detail=(f"Exit **{p['exit']:.6g}** · Net **{p['net']:+.2f} USD**\n"
                        f"Balance \u0024{p['balance']:.2f} · {utc(p['closed'])}")
                items.append((title,detail,0x63E4B9 if p["net"]>=0 else 0xFF8993))
        if cur["paused"] and not prev["paused"]:
            items.append((book+" • Entries paused","The account crossed the 10% drawdown threshold.",0xFF8993))
        for s in cur["signals"][len(prev["signals"]):]:
            if s["decision"]=="Skip" and s["note"]!="Daily review budget reached" and now-s["t"]<=900:
                items.append((book+" • Review skipped",s["symbol"]+" · "+utc(s["t"])+" · Review unavailable.",0xEABD6D))
    return items


def utc(t):
    return datetime.fromtimestamp(t,timezone.utc).strftime("%d %b %H:%M UTC")


if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("--configure",action="store_true")
    parser.add_argument("--test",action="store_true")
    opts=parser.parse_args()
    if opts.configure:
        store_webhook(getpass.getpass("Dedicated webhook (hidden): ").strip())
    print("Configured" if endpoint() else "Not configured")
    if opts.test:
        print(deliver("PaperDesk • Notifications enabled",
                      "Rules and Codex paper accounts are connected. This channel will receive simulated entries, exits, and risk or review alerts."))
