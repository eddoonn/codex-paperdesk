"""Public data client. Only public candles and historical funding are requested."""
import concurrent.futures
import json
import math
import os
from pathlib import Path
import time
from urllib.request import Request, urlopen

STEP = 300  # Unix time, UTC, in seconds
COINS = ("SOL", "SUI", "HYPE")
MARKETS = (*COINS, "BTC")
ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, allow_nan=False, separators=(",", ":")), encoding="utf8")
    os.replace(tmp, path)


def public(payload):
    if payload["type"] not in ("candleSnapshot", "fundingHistory"):
        raise ValueError("Only public history queries are supported")
    req = Request("https://api.hyperliquid.xyz/info", json.dumps(payload).encode(),
                  {"Content-Type": "application/json", "User-Agent": "PaperDesk/1.0"})
    for attempt in range(3):
        try:
            with urlopen(req, timeout=12) as response:
                result = json.load(response)
            if not isinstance(result, list):
                raise ValueError("No list in market response")
            return result
        except (OSError, ValueError):
            if attempt == 2:
                raise
            time.sleep(1 + attempt * 2)


def candles(coin, start, end):
    rows = public({"type": "candleSnapshot", "req": {
        "coin": coin, "interval": "5m", "startTime": start*1000, "endTime": end*1000-1}})
    result = {}
    for x in rows:
        t = int(x["t"]) // 1000
        if not start <= t < end:
            continue
        bar = [float(x[k]) for k in "ohlcv"]
        o, h, low, c, v = bar
        if (x["s"] != coin or x["i"] != "5m" or t % STEP or t in result or
                int(x["T"]) != (t+STEP)*1000-1 or not all(map(math.isfinite, bar)) or
                not (0 < low <= min(o, c) <= max(o, c) <= h and v >= 0)):
            raise ValueError(f"Invalid {coin} candle at {t}")
        result[t] = bar
    return result


def rates(coin, start, end):
    if (start+3599)//3600*3600 >= end:
        return {}
    rows = public({"type": "fundingHistory", "coin": coin, "startTime": start*1000,
                   "endTime": end*1000-1})
    result = {}
    for x in rows:
        t = int(x["time"])//3600000*3600
        if start <= t < end:
            r = float(x["fundingRate"])
            if x["coin"] != coin or not math.isfinite(r) or t in result:
                raise ValueError("Unexpected funding data")
            result[t] = r
    return result


def history(start, end):
    """Fetch fully closed candles in [start,end). Fail on any hole in the common timeline."""
    if start % STEP or end % STEP or not start < end <= time.time():
        raise ValueError("Window must contain complete 5-minute bars")
    if (end-start)//STEP > 4900:
        raise ValueError("Gap exceeds the public history window. Retain the old session and start a new one.")
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        bars = {s: pool.submit(candles, s, start, end) for s in MARKETS}
        funding = {s: pool.submit(rates, s, start, end) for s in COINS}
    bars = {s: f.result() for s, f in bars.items()}
    funding = {s: f.result() for s, f in funding.items()}
    rows = []
    for t in range(start, end, STEP):
        row = {"t": t, "bars": {}, "rates": {}}
        for s in MARKETS:
            if t not in bars[s]:
                raise ValueError(f"Waiting for {s} candle at {t}")
            row["bars"][s] = bars[s][t]
        if t % 3600 == 0:
            for s in COINS:
                if t not in funding[s]:
                    raise ValueError(f"Missing {s} funding at {t}")
                row["rates"][s] = funding[s][t]
        rows.append(row)
    return rows


if __name__ == "__main__":
    end = (int(time.time())-20)//STEP*STEP
    rows = history(end-14*86400-6*STEP, end)
    save(DATA / "latest.json", rows)
    print(len(rows), "aligned candles per asset including warm-up, saved in data/latest.json")
