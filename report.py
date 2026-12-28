"""Build an offline, portable HTML comparison with embedded data and CSV exports."""
import base64
import json
from pathlib import Path
from replays import load_runs, export
from market import ROOT

def embed(mime, content):
    return "data:"+mime+";base64,"+base64.b64encode(content).decode()

def render():
    web = ROOT / "web"
    template = (web/"index.html").read_text(encoding="utf8")
    style = (web/"style.css").read_text(encoding="utf8")
    js = (web/"app.js").read_text(encoding="utf8")
    icon = embed("image/svg+xml",(web/"mark.svg").read_bytes())
    runs = load_runs()
    csv = {k:embed("text/csv",export(run).encode()) for k,run in runs.items()}
    data = json.dumps({"runs":runs,"csv":csv},allow_nan=False,separators=(",",":")).replace("<", "\\u003c")
    return (template.replace("/mark.svg",icon)
            .replace("<title>PaperDesk · Paper trading</title>","<title>PaperDesk · Historical replays</title>")
            .replace('<link rel="stylesheet" href="/style.css">',"<style>"+style+"</style>")
            .replace('<script src="/app.js"></script>',"<script>window.replayBundle="+data+";\n"+js+"</script>"))

if __name__=="__main__":
    (ROOT.parent/"PaperDesk Replays.html").write_text(render(),encoding="utf8")
