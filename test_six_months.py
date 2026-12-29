"""Check the archived six-month comparison without making network requests."""
import unittest
import json, gzip
import six_months as six
from market import DATA


class ResearchTests(unittest.TestCase):
    def test_matched_decisions_cover_rules_trades(self):
        from replays import load_runs
        run=load_runs()["sixRules"]
        grp=run["study"]["matched"]
        self.assertEqual((grp["accept"]["count"],grp["reject"]["count"]),(103,19))
        self.assertAlmostEqual(sum(x["net"] for x in grp.values()),run["stats"]["pnl"])
        self.assertEqual(run["study"]["periods"]["full"]["runs"]["adaptive"]["Codex"]["reviews"],110)

    def test_dates(self):
        self.assertEqual((six.END-six.BEGIN)//300,52704)
        self.assertEqual((six.SPLIT-six.BEGIN)//86400,92)
        self.assertEqual((six.END-six.SPLIT)//86400,91)

    def test_review_cap_and_missing_votes(self):
        calls=six.Veto({str(i*300):"A" for i in range(7)})
        for i in range(6):
            self.assertEqual(calls({"t":i*300})[0],"Accept")
        self.assertEqual(calls({"t":1800})[0],"Skip")
        with self.assertRaises(KeyError):
            calls({"t":86400})

    def test_archived_summary(self):
        data=six.load()
        self.assertEqual(data["votes"],4632)
        self.assertEqual(data["periods"]["full"]["start"],six.BEGIN+86400)
        self.assertEqual(data["periods"]["full"]["end"],six.END+86400)
        for key,window in data["periods"].items():
            for variant,versions in window["runs"].items():
                for name,book in versions.items():
                    stats=book['stats']
                    self.assertAlmostEqual(stats["equity"],150+stats["pnl"])
                    self.assertEqual(stats["wins"]+stats["losses"],stats["closed"])
                    self.assertEqual(len(book["series"]),1+(window["end"]-window["start"])//3600)
                    self.assertAlmostEqual(stats["equity"],book["series"][-1][1],places=5)
                    self.assertAlmostEqual(stats["pnl"],sum(a['net'] for a in book['assets'].values()))
                    if variant=="adaptive":
                        self.assertEqual(book["assets"]["HYPE"]["count"],0)

    def test_previous_study_reproduced(self):
        data=json.loads(gzip.decompress((DATA/"six28.json.gz").read_bytes()))
        self.assertEqual(data["votes"],4641)
        self.assertAlmostEqual(data["periods"]["bear"]["runs"]["original"]["Codex"]["stats"]["equity"],139.21215787450657)
        self.assertAlmostEqual(data["periods"]["bear"]["runs"]["short"]["Rules"]["stats"]["roi"],.0658320501)
        self.assertAlmostEqual(data["periods"]["bull"]["runs"]["short"]["Rules"]["stats"]["roi"],-.099917616)

