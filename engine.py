"""Deterministic paper portfolio. A reviewer can veto a qualifying setup, never set size."""
from math import floor
from market import COINS, STEP
from strategy import ADAPTIVE, STRATEGIES, LOOKBACK, blocked, direction, held

START = 150.0
RISK = 0.005
STOP = 0.015
TARGET = 0.025
FEE = 0.00045
SLIP = 0.0003
BRAKE = 0.10
DECIMALS = {"SOL": 2, "SUI": 1, "HYPE": 2}
MIN_ORDER = 10.0


def scan(window):
    if len(window) != 7:
        raise ValueError("A scan requires six previous bars and the current closed bar")
    bt = window[-1]["bars"]["BTC"][3] / window[-4]["bars"]["BTC"][3] - 1
    items = []
    for sym in COINS:
        *prior, current = [r["bars"][sym] for r in window]
        o, h, low, close, volume = current
        top = max(b[1] for b in prior[-3:])
        bottom = min(b[2] for b in prior[-3:])
        mean = sum(b[4] for b in prior) / 6
        multiple = volume/mean if mean > 0 else 0
        side = 1 if close > top else -1 if close < bottom else 0
        reason = ("Inside range" if not side else "Low volume" if multiple < 2.5
                  else "BTC opposes" if side*bt < 0 else "Qualified")
        items.append(dict(symbol=sym, price=close, side=side, high=top, low=bottom,
                          volume=multiple, btc=bt, reason=reason, bar=current,
                          t=window[-1]["t"]+STEP))
    return items


def choose(items):
    return max((x for x in items if x["reason"] == "Qualified"),
               key=lambda x: x["volume"], default=None)


def book(t):
    return dict(start=t, asof=t, cash=START, equity=START, peak=START, dd=0., fees=0.,
                funding=0., position=None, pending=None, trades=[], signals=[], scans=[],
                curve=[[t, START]], paused=False, bars=0)


def enter(state, setup, row):
    if row["t"] != setup["t"]+STEP:
        raise ValueError("Entry not at scheduled open")
    s, d = setup["symbol"], setup["side"]
    entry = row["bars"][s][0]*(1+d*SLIP)
    stop = entry*(1-d*STOP)
    target = entry*(1+d*TARGET)
    through_stop = stop*(1-d*SLIP)
    risk_per_unit = abs(entry-through_stop)+(entry+through_stop)*FEE
    scale = 10**DECIMALS[s]
    qty = floor(min(state["cash"]*RISK/risk_per_unit, state["cash"]/entry)*scale)/scale
    if entry*qty < MIN_ORDER:
        return False
    cost = entry*qty*FEE
    state["cash"] -= cost
    state["fees"] += cost
    state["position"] = dict(symbol=s, side=d, entry=entry, size=qty, stop=stop, target=target,
                             fees=cost, funding=0., opened=row["t"], signal=setup["t"],
                             volume=setup["volume"], btc=setup["btc"], plannedLoss=qty*risk_per_unit)
    return True


def exit_position(state, price, end, reason):
    p = state["position"]
    fill = price*(1-p["side"]*SLIP)
    fee = fill*p["size"]*FEE
    gross = (fill-p["entry"])*p["side"]*p["size"]
    state["fees"] += fee
    state["cash"] += gross-fee
    total_fees = p["fees"]+fee
    state["trades"].append({**p, "closed": end, "exit": fill, "result": reason,
                            "gross": gross, "fees": total_fees, "net": gross-total_fees+p["funding"],
                            "balance": state["cash"]})
    state["position"] = None


def manage(state, row, final):
    p = state["position"]
    if not p:
        return
    s, d = p["symbol"], p["side"]
    o, h, low, c, _ = row["bars"][s]
    # Existing positions pay at the hour boundary, before new entries.
    if p["opened"] < row["t"] and row["t"] % 3600 == 0:
        credit = -d*p["size"]*o*row["rates"][s]
        p["funding"] += credit
        state["funding"] += credit
        state["cash"] += credit
    p["mark"] = c
    p["unrealized"] = (c-p["entry"])*d*p["size"]
    hit_stop = low <= p["stop"] if d == 1 else h >= p["stop"]
    hit_target = h >= p["target"] if d == 1 else low <= p["target"]
    end = row["t"]+STEP
    if hit_stop:
        reference = min(o, p["stop"]) if d == 1 else max(o, p["stop"])
        exit_position(state, reference, end, "Stop" if not hit_target else "Both · stop first")
    elif hit_target:
        exit_position(state, p["target"], end, "Target")
    elif final:
        exit_position(state, c, end, "Window end")


def tick(state, window, review=None, final=False, offline=False, context=None):
    """Process one new closed bar. A planned entry waits a full 5m for review."""
    row = window[-1]
    if state["asof"] != row["t"] or any(b["t"]-a["t"] != STEP for a,b in zip(window,window[1:])):
        raise ValueError("Duplicate or missing candle")
    plan=state["pending"]
    if plan and plan.get("confirm") and row["t"]==plan["t"]:
        if not held(plan,row):
            state["signals"][-1].update(decision="Unconfirmed",note="Next close back inside breakout level")
            state["pending"]=None
        else:
            plan["confirmed"]=True
    if state["pending"] and state["pending"]["t"]+STEP <= row["t"]:
        if plan.get("confirm") and not plan.get("confirmed"):
            raise ValueError("Missing confirmation candle")
        if not enter(state, state["pending"], row):
            state["signals"][-1]["decision"] = "Below minimum"
        state["pending"] = None
    manage(state, row, final)
    state["asof"] += STEP
    state["bars"] += 1
    state["equity"] = state["cash"] + (state["position"] or {}).get("unrealized", 0.)
    state["curve"].append([state["asof"], state["equity"]])
    state["peak"] = max(state["peak"], state["equity"])
    state["dd"] = max(state["dd"], 1-state["equity"]/state["peak"])
    state["paused"] = state["dd"] >= BRAKE
    state["scans"] = scan(window)
    pick = choose(state["scans"])
    if final:
        if state["pending"]:
            state["signals"][-1]["decision"] = "Window end"
            state["pending"] = None
        return
    if not pick or state["pending"] or state["position"]:
        return
    mode=state.get("strategy","original")
    decision, note = "Accept", "Rules passed"
    if state["paused"]:
        decision, note = "Brake", "10% drawdown limit reached"
    elif offline:
        decision, note = "Missed", "Late data or desk offline"
    elif reason := blocked(mode,pick,context,state):
        decision, note = "Filter", reason
    elif review:
        decision, note = review(dict(pick))
    signal={**pick, "decision": decision, "note": note}
    if mode in ADAPTIVE:
        signal.update(btc7=context["btc7"],coin24=context["daily"][pick["symbol"]],
                      reviewed=bool(review and decision in ("Accept","Reject")))
    state["signals"].append(signal)
    if decision == "Accept":
        state["pending"] = dict(pick)
        if mode in ADAPTIVE:
            state["pending"]["confirm"]=True


def replay(rows, start, end, review=None, *, strategy="original"):
    if strategy not in STRATEGIES:
        raise ValueError("Unknown strategy")
    n=LOOKBACK if strategy in ADAPTIVE else 6
    sample = [r for r in rows if start-n*STEP <= r["t"] < end]
    if (len(sample) != (end-start)//STEP+n or
            any(r["t"]!=start+(i-n)*STEP for i,r in enumerate(sample))):
        raise ValueError("Incomplete replay range")
    state = book(start)
    state["strategy"]=strategy
    for i in range(n, len(sample)):
        context=direction(sample,i) if strategy in ADAPTIVE else None
        tick(state, sample[i-6:i+1], review, final=i == len(sample)-1,context=context)
    return state


def metrics(state):
    trades = state["trades"]
    wins = sum(t["net"] > 0 for t in trades)
    losses = sum(-t["net"] for t in trades if t["net"] < 0)
    positive = sum(t["net"] for t in trades if t["net"] > 0)
    return dict(equity=state["equity"], pnl=state["equity"]-START, roi=state["equity"]/START-1,
                dd=state["dd"], closed=len(trades), wins=wins, winRate=wins/len(trades) if trades else None,
                fees=state["fees"], funding=state["funding"], profitFactor=positive/losses if losses else None)
