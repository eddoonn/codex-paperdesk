"""Check timing, portfolio safeguards and migration of existing paper books."""
from copy import deepcopy
from unittest.mock import patch
import unittest
import engine as e
import desk
from test_desk import T,bar

def pattern(side=1,hold=True):
    bars=[bar(t) for t in range(T-2016*300,T,300)]
    signal=bar(T,btc=100+side*.25,vol=30)
    s=101.2 if side==1 else 98.8
    signal['bars']['SOL']=[100.9,101.22,100.85,s,30] if side==1 else [99.1,99.15,98.78,s,30]
    bars[0]['bars']['BTC']=[100-4*side]*4+[10]
    bars.append(signal)
    for j in [1,2,3]:
        price=100 if j==1 and not hold else s
        row=bar(T+j*300,btc=100+side*.25)
        row['bars']['SOL']=[price]*4+[10]
        bars.append(row)
    return bars

class AdaptiveTests(unittest.TestCase):
    def test_budget_resets_at_midnight_even_without_signals(self):
        midnight=(T//86400+1)*86400
        with patch("desk.history",side_effect=lambda a,b:[bar(t) for t in range(a,b,300)]):
            b=desk.advance(None,midnight-300,True)
            b["ai"].update(calls=6,reviewDay=midnight//86400-1)
            updated=desk.advance(b,midnight,True)
            self.assertEqual(updated["ai"]["calls"],0)

    def test_old_position_survives_strategy_migration(self):
        with patch("desk.history",side_effect=lambda a,b:[bar(t) for t in range(a,b,300)]):
            b=desk.advance(None,T,True)
            e.enter(b['live'],dict(t=T-600,symbol="SOL",side=-1,volume=4,btc=-.001),bar(T-300))
            old=deepcopy(b['live']['position'])
            new=desk.advance(b,T,True,"adaptive")
            self.assertEqual(new['live']['position'],old)
            self.assertEqual(new['live']['cash'],b['live']['cash'])
            self.assertEqual(new['live']['strategy'],"adaptive")
    def test_confirm_then_fill_or_cancel(self):
        for side in (-1,1):
            for hold in (True,False):
                bars=pattern(side,hold)
                run=e.replay(bars,T,T+1200,strategy="adaptive")
                self.assertEqual(len(run["trades"]),int(hold))
                if hold:
                    self.assertEqual(run["trades"][0]["opened"],T+600)
                    self.assertEqual(run["trades"][0]["side"],side)
                else:
                    self.assertEqual(run["signals"][0]["decision"],"Unconfirmed")

    def test_rejections_are_before_review(self):
        for change in ("btc","daily","wick","wide","hype"):
            bars=pattern()
            if change=="btc": bars[0]["bars"]["BTC"]=[100]*4+[10]
            if change=="daily": bars[2016-288]["bars"]["SOL"]=[104]*4+[10]
            if change=="wick": bars[2016]["bars"]["SOL"][1]=101.6
            if change=="wide": bars[2016]["bars"]["SOL"][2]=98
            if change=="hype":
                for r in bars:
                    r["bars"]["SOL"],r["bars"]["HYPE"]=r["bars"]["HYPE"],r["bars"]["SOL"]
                self.assertEqual(len(e.replay(bars,T,T+1200,strategy="all")["trades"]),1)
            b=e.replay(bars,T,T+1200,lambda p:self.fail("unwanted model call"),strategy="adaptive")
            self.assertEqual(b["signals"][0]["decision"],"Filter")
            self.assertFalse(b["trades"])

    def test_entry_cap_uses_fill_day_and_cooldown(self):
        from strategy import blocked
        bars=pattern()
        p=e.choose(e.scan(bars[2010:2017]))
        b=e.book(T)
        from strategy import direction
        ctx=direction(bars,2016)
        b["trades"]=[{"closed":T-300,"opened":T-600}]
        self.assertIn("cooldown",blocked("adaptive",p,ctx,b))
        # Use the scheduled fill's UTC day, even when the signal is just before midnight.
        p["t"]=T+86400-300
        b["trades"]=[{"opened":T+10,"closed":T+300},{"opened":T+43200,"closed":T+43500}]
        self.assertFalse(blocked("adaptive",p,ctx,b))
        p["t"]=T+85000
        self.assertIn("limit",blocked("adaptive",p,ctx,b))

    def test_forward_migrates_without_reset_and_matches_replay(self):
        bars=pattern()
        def history(start,end): return [deepcopy(r) for r in bars if start<=r["t"]<end]
        with patch("desk.history",side_effect=history), patch("reviewer.judge",return_value=("Accept","ok")):
            before=desk.advance(None,T,True)
            before['ai'].update(calls=2,reviewDay=T//86400)
            s=before
            for i in (1,2,3):
                with patch("desk.time.time",return_value=T+i*300+15):
                    s=desk.advance(s,T+i*300,True,"adaptive")
            self.assertEqual(s["ai"]["calls"],3)
            self.assertEqual(s['ai']["strategySince"],T)
            self.assertEqual(s["live"]["position"],s["ai"]["position"])
            self.assertEqual(s["live"]["position"]["opened"],T+600)
            self.assertEqual(s["live"]["curve"],e.replay(bars,T,T+1200,strategy="adaptive")["curve"][:-1])
            self.assertEqual(before["live"]["asof"],T)
            self.assertEqual(len(desk.summary(s["live"])["signals"]),1)

    def test_no_short_history_or_stale_signal(self):
        with self.assertRaises(ValueError):
            e.replay(pattern()[1:],T,T+1200,strategy="adaptive")
        bars=pattern()
        bars[0]["t"]-=300
        with self.assertRaises(ValueError):
            e.replay(bars,T,T+1200,strategy="adaptive")

