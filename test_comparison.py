"""Local tests for the second paper account, history and notifications. No network."""
from copy import deepcopy
import json
import unittest
from unittest.mock import patch
import alerts
import desk
import engine
import quarter_review
import reviewer
from test_desk import T, bar
from replays import load_runs


class Comparison(unittest.TestCase):
    def test_discord_target_validation(self):
        path="/api/webhooks/"+"9"*18+"/"+"a"*60
        self.assertTrue(alerts.valid("https://discord.com"+path))
        for bad in ["http://discord.com","https://discord.com.example.org","https://localhost"]:
            self.assertFalse(alerts.valid(bad+path))
        self.assertFalse(alerts.valid("https://discord.com"+path+"?s=1"))
        with patch("alerts.endpoint",return_value=""),patch("alerts.build_opener") as request:
            self.assertEqual(alerts.deliver("test","test"),"Not configured")
            request.assert_not_called()

    def test_events_no_duplicate(self):
        start={"ai":engine.book(T),"live":engine.book(T)}
        now=deepcopy(start)
        pos={"symbol":"SOL","side":1,"opened":T,"entry":99,"size":.5,"target":102,
             "stop":97,"plannedLoss":.75}
        now["ai"]["position"]=pos
        now["ai"]["asof"]+=300
        self.assertEqual(len(alerts.events(start,now,T+350)),1)
        self.assertIn("Codex",alerts.events(start,now,T+350)[0][0])
        self.assertFalse(alerts.events(now,now,T+350))
        self.assertFalse(alerts.events(start,now,T+3600))
        self.assertFalse(alerts.events(None,now,T+350))
        later=deepcopy(now)
        later["ai"]["trades"]=[dict(pos,closed=T+600,result="Target",exit=102,net=1.,balance=151.)]
        later["ai"]["position"]=None
        later["ai"]["asof"]+=300
        self.assertEqual(len(alerts.events(start,later,T+600)),2)
        self.assertEqual(len(alerts.events(now,later,T+600)),1)
        self.assertIn("Closed",alerts.events(now,later,T+600)[0][0])

    def test_independent_books(self):
        def history(a,b):
            return [bar(t,102,26,101) if t==T else bar(t) for t in range(a,b,300)]
        with patch("desk.history",side_effect=history),patch("reviewer.judge",return_value=("Reject","Test veto")) as judge:
            books=desk.advance(None,T,True)
            for end in (T+300,T+600,T+900):
                with patch("desk.time.time",return_value=end+15):
                    books=desk.advance(json.loads(json.dumps(books)),end,True)
            self.assertEqual(judge.call_count,1)
            self.assertEqual(books["live"]["position"]["symbol"],"SOL")
            self.assertIsNone(books["ai"]["position"])
            self.assertEqual(books["ai"]["signals"][0]["decision"],"Reject")

    def test_alert_request_is_restricted(self):
        with patch("alerts.endpoint",return_value="https://example.invalid"),patch("alerts.build_opener") as mock:
            res=mock.return_value.open.return_value.__enter__.return_value
            res.status=200
            res.read.return_value=b'{"id":"simulated"}'
            self.assertEqual(alerts.deliver("Test","@everyone"),"Delivered")
            req=mock.return_value.open.call_args.args[0]
            self.assertEqual(json.loads(req.data)["allowed_mentions"]["parse"],[])
            self.assertTrue(req.full_url.endswith("?wait=true"))
            mock.return_value.open.side_effect=RuntimeError("confidential test error")
            self.assertEqual(alerts.deliver("Test","Example"),"Delivery unavailable")

    def test_normalized_inputs(self):
        pick={"price":101,"side":1,"high":100,"low":97,"bar":[100,102,99,101,300],
              "volume":3,"btc":.001,"t":123456,"symbol":"SOL"}
        self.assertEqual(quarter_review.features(pick),[100.,10.,99.,297.,99.,3.])
        self.assertEqual(len(quarter_review.features(pick)),6)

    def test_cli_transient_error(self):
        with patch("reviewer.time.time",return_value=T+15),patch("reviewer.time.sleep"),patch(
            "reviewer.judge",side_effect=[("Skip",reviewer.TEMPORARY),("Accept","OK")]):
            state={}
            self.assertEqual(reviewer.gate(state,{"t":T})[0],"Accept")
            self.assertEqual(state["calls"],2)

    def test_matched_dates(self):
        runs=load_runs()
        for name in ("quarter","assisted"):
            b=runs[name]
            self.assertEqual(b["start"],quarter_review.START)
            self.assertEqual(b["asof"],quarter_review.END)
            self.assertEqual(b["bars"],26208)
            self.assertAlmostEqual(b["cash"],150+sum(t["net"] for t in b["trades"]))
            if b["brakeAt"]:
                self.assertFalse(any(t["signal"]>=b["brakeAt"] for t in b["trades"]))
        by_day={}
        for v in runs["assisted"]["signals"]:
            if v["decision"] in ("Accept","Reject"):
                day=v["t"]//86400
                by_day[day]=by_day.get(day,0)+1
        self.assertTrue(by_day)
        self.assertLessEqual(max(by_day.values()),6)


if __name__=="__main__":
    unittest.main()
