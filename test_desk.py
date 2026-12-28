"""Offline regression checks. No calls to a model, wallet or external website."""
import csv
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace

import desk
import engine as e
import market
import reviewer
from replays import load_runs, export

T = 1797379200


def bar(t, close=100, vol=10, btc=100):
    regular = [100, 101, 99, 100, 10]
    return {"t":t, "bars":{"SOL":[100, max(close,101), min(close,99), close, vol],
            "HYPE":regular[:], "SUI":regular[:], "BTC":[100,max(btc,101),min(btc,99),btc,100]},
            "rates":{s:.0001 for s in market.COINS} if t%3600==0 else {}}


def setup():
    return [bar(T+i*300) for i in range(6)]+[bar(T+1800,102,25,101)]


class StrategyTests(unittest.TestCase):
    def test_volume_and_direction(self):
        x = setup()
        s = e.choose(e.scan(x))
        self.assertEqual((s["volume"],s["high"],s["side"]), (2.5,101,1))
        for close,v,b,expected in [(98,26,99,-1),(98,24,99,0),(98,32,101,0),
                                   (102,50,99,0),(101,34,101,0),(102,25,100,1)]:
            x[-1] = bar(T+1800,close,v,b)
            self.assertEqual((e.choose(e.scan(x)) or {}).get("side",0),expected)

    def test_ranking(self):
        x = setup()
        x[-1]["bars"]["SUI"]=[100,103,99,102,40]
        self.assertEqual(e.choose(e.scan(x))["symbol"],"SUI")

    def test_lookahead_and_delay(self):
        x = setup()
        state=e.book(x[-1]["t"])
        def vote(p):
            self.assertEqual(set(p),set("symbol price side high low volume btc reason bar t".split()))
            self.assertEqual(p["bar"], x[-1]["bars"]["SOL"])
            p["side"]=-1
            return "Accept","Good"
        e.tick(state,x,review=vote)
        self.assertEqual(state["pending"]["side"],1)
        self.assertIsNone(state["position"])
        x.append(bar(state["asof"],104))
        e.tick(state,x[-7:])
        self.assertIsNone(state["position"])
        x.append(bar(state["asof"]))
        e.tick(state,x[-7:])
        p=state["position"]
        self.assertEqual(p["opened"],p["signal"]+300)
        self.assertAlmostEqual(p["entry"],100.03)
        self.assertLessEqual(p["plannedLoss"],.75)
        self.assertGreater(p["plannedLoss"],.70)
        self.assertLess(p["size"]*p["entry"], e.START)

    def test_veto_offline_brake(self):
        x=setup()
        for mode in ("veto","late","brake"):
            state=e.book(x[-1]["t"])
            if mode=="brake":
                state["peak"]=180
            e.tick(state,x,review=lambda p:("Reject","No"),offline=mode=="late")
            self.assertIsNone(state["pending"])
            self.assertEqual(state["signals"][-1]["decision"],
                             {"veto":"Reject","late":"Missed","brake":"Brake"}[mode])

    def test_gap_or_duplicate(self):
        x=setup()
        state=e.book(x[-1]["t"])
        e.tick(state,x)
        with self.assertRaises(ValueError):
            e.tick(state,x)
        x[3]["t"]+=300
        with self.assertRaises(ValueError):
            e.tick(e.book(x[-1]["t"]),x)

    def trade(self,d,ohlc,final=False):
        state=e.book(T)
        row=bar(T)
        e.enter(state,dict(t=T-300,symbol="SOL",side=d,volume=3,btc=.01),row)
        row["bars"]["SOL"]=ohlc+[20]
        e.manage(state,row,final)
        return state["trades"][0]

    def test_ambiguous_candles_stop_first(self):
        for d in (-1,1):
            trade=self.trade(d,[100,104,96,100])
            self.assertEqual(trade["result"],"Both · stop first")
            self.assertAlmostEqual(trade["net"],-trade["plannedLoss"])
            self.assertAlmostEqual(trade["net"],trade["balance"]-e.START)

    def test_short_and_long_targets(self):
        for d in (-1,1):
            trade=self.trade(d,[100,104,99,103] if d>0 else [100,101,96,97])
            self.assertGreater(trade["net"],0)
            self.assertEqual(trade["result"],"Target")
            self.assertGreater(trade["fees"],0)
            self.assertAlmostEqual(trade["net"],trade["gross"]-trade["fees"])
            self.assertAlmostEqual(trade["exit"],trade["target"]*(1-d*e.SLIP))

    def test_hourly_funding_and_gap(self):
        hour=T//3600*3600
        for d in (-1,1):
            state=e.book(hour-300)
            e.enter(state,dict(t=hour-600,symbol="SOL",side=d,volume=3,btc=0),bar(hour-300))
            gap=bar(hour)
            gap["bars"]["SOL"]=[100-5*d]*4+[8]
            e.manage(state,gap,False)
            t=state["trades"][0]
            self.assertAlmostEqual(t["funding"],-d*t["size"]*(100-5*d)*.0001)
            self.assertLess(t["net"],-t["plannedLoss"])
            self.assertAlmostEqual(t["balance"]-e.START,t["net"])

    def test_end_close(self):
        t=self.trade(1,[100,101,99,100],True)
        self.assertEqual(t["result"],"Window end")
        self.assertLess(t["net"],0)

    def test_filter_public(self):
        with self.assertRaises(ValueError):
            market.public({"type":"unrecognized"})

    def test_empty_data_is_not_a_price(self):
        with patch("market.public",return_value=[]), self.assertRaises(ValueError):
            market.history(T,T+300)

    def test_forward_persistence(self):
        def fake(a,b):
            return [bar(t) for t in range(a,b,300)]
        with patch("desk.history", side_effect=fake):
            first=desk.advance(None,T)
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder,"book.json")
                market.save(path,first)
                second=desk.advance(json.loads(path.read_text()),T+300)
            self.assertEqual(second["live"]["bars"],1)
            self.assertEqual(desk.advance(second,T+300),second)
            self.assertEqual(first["live"]["bars"],0)

    def test_review_protocol(self):
        pick=e.choose(e.scan(setup()))
        with patch("reviewer.shutil.which",return_value="codex"),patch("reviewer.subprocess.run") as stub:
            for response, expected in [('{"decision":"Accept","note":"Clear close."}',"Accept"),
                    ('{"decision":"Accept","note":"ok","size":1}',"Skip"),
                    ('{"decision":"Buy","note":"ok"}',"Skip"),("unreadable","Skip")]:
                stub.return_value=SimpleNamespace(returncode=0,stdout=response)
                self.assertEqual(reviewer.judge(pick)[0],expected)
                self.assertIn("read-only",stub.call_args.args[0])
                self.assertNotIn("cash",stub.call_args.kwargs["input"])
            stub.side_effect=OSError()
            self.assertEqual(reviewer.judge(pick)[0],"Skip")

    def test_budget_and_timing(self):
        state={}
        with patch("reviewer.time.time",return_value=T),patch("reviewer.judge",return_value=("Accept","ok")) as model:
            for _ in range(reviewer.LIMIT):
                self.assertEqual(reviewer.gate(state,{"t":T})[0],"Accept")
            self.assertEqual(reviewer.gate(state,{"t":T})[0],"Skip")
            self.assertEqual(reviewer.gate({},{"t":T-125})[0],"Skip")
            self.assertEqual(model.call_count,reviewer.LIMIT)

    def test_reconciled_history(self):
        runs=load_runs()
        for key, r in runs.items():
            self.assertIsNone(r["position"])
            self.assertIsNone(r["pending"])
            self.assertAlmostEqual(sum(t["net"] for t in r["trades"]), r["equity"]-150)
            self.assertAlmostEqual(sum(t["fees"] for t in r["trades"]),r["fees"])
            self.assertEqual(len(list(csv.DictReader(io.StringIO(export(r))))),len(r["trades"]))
            for prev,nxt in zip(r["trades"],r["trades"][1:]):
                self.assertLessEqual(prev["closed"],nxt["signal"])
        self.assertEqual(len(runs["review"]["signals"]),15)
        self.assertEqual(len(runs["full"]["trades"]),47)
        self.assertEqual(runs["full"]["bars"],14*288)
        self.assertEqual(runs["review"]["bars"],36*12)


if __name__=="__main__":
    unittest.main(verbosity=2)
