"""Adaptive entry rules shared by forward paper trading and historical replays."""
from market import COINS, STEP

DAY = 86400
BARS = DAY // STEP
LOOKBACK = 7 * BARS
ADAPTIVE = ("adaptive", "all")
STRATEGIES = (*ADAPTIVE, "original", "short")


def direction(rows, i):
    """Only closes available as of row i. Both changes end on that candle."""
    if (i < LOOKBACK or rows[i]["t"]-rows[i-LOOKBACK]["t"] != 7*DAY
            or rows[i]["t"]-rows[i-BARS]["t"] != DAY):
        raise ValueError("Seven complete days of prior closes required")
    def change(s, length):
        return rows[i]["bars"][s][3]/rows[i-length]["bars"][s][3]-1
    return {"btc7":change("BTC",LOOKBACK), "daily":{s:change(s,BARS) for s in COINS}}


def blocked(mode, p, context, book):
    """Return the reason to skip a top-ranked candidate before any model call."""
    d,s=p["side"],p["symbol"]
    if mode=="original":
        return ""
    if mode=="short":
        return "Long disabled" if d>0 else ""
    if mode not in ADAPTIVE or not context:
        raise ValueError("Missing or invalid strategy context")
    if mode=="adaptive" and s=="HYPE":
        return "HYPE excluded"
    if context["btc7"]*d < .02:
        return "BTC 7d neutral or opposed"
    if context["daily"][s]*d <= 0:
        return "Coin 24h opposed or flat"
    _,h,low,c,_=p["bar"]
    if (h-low)/c > .015:
        return "Candle wider than stop"
    if (h-c if d>0 else c-low) > (h-low)*.25:
        return "Weak breakout close"
    trades=book["trades"]
    if trades and p["t"]-trades[-1]["closed"] < 6*3600:
        return "Six-hour cooldown"
    if len(trades)>=2 and trades[-2]["opened"]//DAY == (p["t"]+STEP)//DAY:
        return "Daily entry limit"
    return ""


def held(p,row):
    """The intervening five-minute bar must still close through the original level."""
    close=row["bars"][p["symbol"]][3]
    return close > p["high"] if p["side"]==1 else close < p["low"]

