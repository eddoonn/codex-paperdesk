"""Regression coverage for the long-running CLI reviewer."""
import os
from types import SimpleNamespace
from pathlib import Path
import unittest
from unittest.mock import patch
import reviewer

NOW = 1797379200

class ReviewReliability(unittest.TestCase):
    def test_stale_transports_and_unrelated_plugins_are_excluded(self):
        def validate(argv,**kw):
            for name in ("CODEX_MCP_PARENT_BINDING","CODEX_APP_TOOLS_PIPE_PATH","PAPERDESK_DISCORD_WEBHOOK_URL"):
                self.assertNotIn(name,kw["env"])
            self.assertIn("plugins",argv)
            self.assertIn("apps",argv)
            path=Path(kw["cwd"])/argv[argv.index("--output-last-message")+1]
            path.write_text('{"decision":"Reject","note":"Weak BTC"}',encoding="utf8")
            return SimpleNamespace(returncode=0,stdout="startup output",stderr="")
        with patch.dict(os.environ,{"CODEX_MCP_PARENT_BINDING":"stale","CODEX_APP_TOOLS_PIPE_PATH":"old",
                                    "PAPERDESK_DISCORD_WEBHOOK_URL":"private"}),patch(
                "reviewer.shutil.which",return_value="codex"),patch("reviewer.subprocess.run",side_effect=validate):
            self.assertEqual(reviewer.judge({"t":NOW}),("Reject","Weak BTC"))

    def test_permanent_errors_never_retry_or_publish_stderr(self):
        for reason,word in [("usage_limit_reached","quota"),("unauthorized","sign-in"),
                            ("invalid_json_schema","schema"),("unknown failure","exit 5")]:
            result=SimpleNamespace(returncode=5,stdout="",stderr="private "+reason)
            state={}
            with patch("reviewer.shutil.which",return_value="cli"),patch("reviewer.subprocess.run",return_value=result) as run,patch("reviewer.time.sleep"),patch("reviewer.time.time",return_value=NOW+20):
                d,n=reviewer.gate(state,{"t":NOW})
                self.assertEqual(d,"Skip")
                self.assertIn(word,n.lower())
                self.assertNotIn("private",n)
                self.assertEqual(run.call_count,1)
                self.assertEqual(state["calls"],1)
                self.assertEqual(state["reviewStatus"],n)
                reviewer.gate(state,{"t":NOW+300})
                self.assertEqual(run.call_count,1)

    def test_temporary_outage_retries_once_then_waits(self):
        r=SimpleNamespace(returncode=1,stdout="",stderr="stream disconnected")
        with patch("reviewer.shutil.which",return_value="cli"),patch("reviewer.subprocess.run",return_value=r) as run,patch("reviewer.time.sleep"),patch("reviewer.time.time",return_value=NOW+20):
            state={}
            reviewer.gate(state,{"t":NOW})
            self.assertEqual(state['calls'],2)
            reviewer.gate(state,{"t":NOW+300})
            self.assertEqual(run.call_count,2)
            self.assertIn("temporary",state["reviewStatus"].lower())

    def test_next_utc_day_recovers(self):
        state={"reviewDay":NOW//86400,"calls":6,"reviewStatus":"Prior failure","reviewAfter":NOW+1000}
        with patch("reviewer.time.time",return_value=NOW+86400+20),patch("reviewer.judge",return_value=("Reject","Valid")):
            self.assertEqual(reviewer.gate(state,{"t":NOW+86400}),("Reject","Valid"))
            self.assertEqual(state['calls'],1)
            self.assertEqual(state["reviewStatus"],"Connected")

