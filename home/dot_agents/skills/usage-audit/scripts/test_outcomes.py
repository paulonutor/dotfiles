"""Regression cases for private optional outcomes and combined/native usage."""
import json
import tempfile
import unittest
from pathlib import Path

from analyze import price, stats, summarize, transcript_scan
from outcomes import external_spend, task_metrics


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def jsonl(self, name, rows):
        path = self.root/name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(row)+"\n" for row in rows))
        return path

    def test_external_zero_requires_matching_record_and_dedupes(self):
        row = dict(provider="Accounts/synthetic-name", charge_id="x",
                   billed_at="1970-01-01T00:00:01Z", usd=0, arm="project/codename")
        path = self.jsonl("billing.jsonl", [row,row])
        self.assertIsNone(external_spend(path,0,500)["measured_usd"])
        result = external_spend(path,0,2000)
        self.assertEqual((result["measured_usd"],result["unique_in_window_charges"]), (0,1))
        self.assertNotIn("synthetic-name", str(result))
        self.assertNotIn("codename", str(result))
        path = self.jsonl("billing.jsonl", [row,dict(row,usd=1)])
        with self.assertRaises(ValueError):
            external_spend(path,0,2000)

    def test_task_coverage_and_no_backend_completion_inference(self):
        record = dict(task_id="task", arm="native", finished_at="1970-01-01T00:00:01Z",
                      tier="economy_subscription", accepted=None, seconds=4)
        other = dict(record, arm="external", accepted=True, escalated=False, rework_count=0)
        path = self.jsonl("outcomes.jsonl",[record,other,other])
        self.assertFalse(task_metrics(path,0,500,stats)["available"])
        result = task_metrics(path,0,2000,stats)
        self.assertEqual(result["by_arm"]["native"]["acceptance_observed"],0)
        self.assertEqual(result["by_arm"]["external"]["accepted"],1)
        self.assertEqual(result["tasks_with_two_or_more_scored_arms"],0)

    def test_transcript_native_child_parent_pair(self):
        self.jsonl(".codex/sessions/child.jsonl",[
            dict(timestamp="1970-01-01T00:00:01Z",type="session_meta",payload={
                "id":"child","source":{"subagent":{"thread_spawn":{"parent_thread_id":"root"}}}
            }),
        ])
        result = transcript_scan(self.root,{},0,2000,{})
        role,parent = result[5]["child"]
        self.assertEqual((role,parent),("provider_native","root"))

    def test_combined_calls_do_not_trigger_long_context_pricing(self):
        rates = {"m":{"input_cost_per_token":1,"output_cost_per_token":2,
                     "input_cost_per_token_above_1k_tokens":2}}
        row = [1,"id","codex","m",[1800,0,0,2,0],None,0,None,0,True,None,2]
        cost = price(rates,row)
        self.assertEqual(cost,(None,None))
        self.assertEqual(summarize([row],{id(row):cost})["model_calls"],2)


if __name__ == "__main__":
    unittest.main()
