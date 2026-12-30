"""Small synthetic checks for normalization, pricing and five-hour boundaries."""
import unittest
from pathlib import Path

from analyze import price, summarize, usage_rows, windows


class NormalizationTests(unittest.TestCase):
    def test_keyed_claude_merge_and_codex_exact_duplicate(self):
        cache = {
            "files": {
                "/missing/first": {"p":"claude","s":0,"m":0,"mr":0,"t":[],
                    "r":[[100,0,0,10,20,30,1,0,"key",None,0,None]]},
                "/missing/second": {"p":"claude","s":0,"m":0,"mr":0,"t":[],
                    "r":[[101,0,1,10,20,30,3,0,"key",None,0,None]]},
                "/missing/a": {"p":"codex","s":0,"m":0,"mr":0,"t":[],
                    "r":[[110,1,2,2,80,0,3,1,None,None,0,None]]},
                "/missing/b": {"p":"codex","s":0,"m":0,"mr":0,"t":[],
                    "r":[[110,1,2,2,80,0,3,1,None,None,0,None],
                         [111,1,2,2,80,0,3,1,None,None,0,None],
                         [120,1,2,2,80,0,3,1,None,None,0,None]]},
            },
            "models":["claude","codex"], "sessions":["original","copy","id"],
        }
        kept, counts, _, _ = usage_rows(cache, Path("/"), 100, 120)
        self.assertEqual(len(kept),3)
        self.assertEqual((kept[0][1],kept[0][4][3]),("original",3))
        self.assertEqual(counts["duplicate_exact_no_id"],1)
        self.assertEqual(counts["outside_window"],1)
        summary = summarize(kept, {id(row):(None,None) for row in kept})
        self.assertEqual(summary["processed"],233)
        self.assertEqual(summary["tokens"]["reasoning_subset"],2)

    def test_rate_tier_and_claude_one_hour_write(self):
        rates = {"model": dict(input_cost_per_token=2,output_cost_per_token=10,
                 cache_read_input_token_cost=.2,cache_creation_input_token_cost=2.5,
                 cache_creation_input_token_cost_above_1hr=4,
                 input_cost_per_token_above_1k_tokens=4)}
        record = [0,"session","claude","model",[100,900,20,10,5],None,0,None,5,True,None]
        total, channels = price(rates,record)
        self.assertEqual(channels, [400,360,115,100])
        self.assertEqual(total,975)

    def test_window_excludes_exact_left_endpoint(self):
        five_hours = 5*3600*1000
        rows = [[t,str(t),"codex","m",[n,0,0,0,0]]+[None,0,None,0,True,None]
                for t,n in [(0,44),(five_hours,50),(five_hours+10,1)]]
        costs = {id(row):(0,None) for row in rows}
        self.assertEqual(windows(rows,costs)[0]["processed"],51)
        self.assertEqual(windows(rows,costs)[0]["records"],2)


if __name__ == "__main__":
    unittest.main()
