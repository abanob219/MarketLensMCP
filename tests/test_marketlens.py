import asyncio
import csv
import json
import math
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp_bridge import server

ROOT=Path(__file__).resolve().parents[1]
BIN=ROOT/"build"/"marketlens"
A=ROOT/"data"/"SYNTH_A.csv"
B=ROOT/"data"/"SYNTH_B.csv"

def run(*args,ok=True):
    p=subprocess.run([str(BIN),*(str(x) for x in args)],capture_output=True,text=True,timeout=10)
    if ok:
        if p.returncode: raise AssertionError(p.stderr)
        return json.loads(p.stdout)
    if p.returncode==0: raise AssertionError("expected rejection")
    return p.stderr

class EngineTests(unittest.TestCase):
    def tempfile(self,content):
        f=tempfile.NamedTemporaryFile(mode="w",delete=False,suffix=".csv")
        self.addCleanup(lambda:Path(f.name).unlink(missing_ok=True))
        f.write(content);f.close();return Path(f.name)
    def test_hand_calculated_metrics(self):
        p=self.tempfile("date,close\n2024-01-01,100\n2024-01-02,120\n2024-01-03,90\n")
        x=run("summary",p,"test")
        self.assertAlmostEqual(x["total_return"],-.1)
        self.assertAlmostEqual(x["max_drawdown"],-.25)
        self.assertAlmostEqual(x["moving_average_20"],310/3)
        self.assertAlmostEqual(x["mean_daily_return"],-.025)
        self.assertAlmostEqual(x["annualized_volatility"],math.sqrt(252)*math.sqrt(2)*.225,places=6)
    def test_reject_invalid(self):
        for body in ("date,close\n2024-02-30,2\n2024-03-01,3",
                     "date,close\n2024-03-01,2\n2024-03-01,3",
                     "date,close\n2024-03-01,2\n2024-02-10,3",
                     "date,close\n2024-01-01,nan\n2024-01-02,3",
                     "date,close\n2024-01-01,0\n2024-01-02,3",
                     "date,close,extra\n2024-01-01,2,3\n2024-01-02,3,4",
                     "date,close\n2024-01-01,2\n",
                     "date,close\n2024-01-01,2 trailing\n2024-01-02,3"):
            with self.subTest(body=body): run("summary",self.tempfile(body),"bad",ok=False)
    def test_leap_day(self):
        p=self.tempfile("date,close\n2024-02-29,12\n2024-03-01,13\n")
        self.assertEqual(run("summary",p,"a")["observations"],2)
    def test_correlation_identical(self):
        self.assertAlmostEqual(run("correlation",A,"A",A,"AA")["pearson"],1)
    def test_correlation_alignment(self):
        p=self.tempfile("date,close\n2024-01-01,100\n2024-01-02,101\n2024-01-03,110\n2024-01-04,115\n2024-01-05,120")
        q=self.tempfile("date,close\n2024-01-01,200\n2024-01-03,220\n2024-01-04,230\n2024-01-05,240")
        x=run("correlation",p,"A",q,"B")
        self.assertEqual(x["common_dates"],4);self.assertAlmostEqual(x["pearson"],1)
    def test_constant_returns_correlation_undefined(self):
        p=self.tempfile("date,close\n2024-01-01,10\n2024-01-02,10\n2024-01-03,10\n2024-01-04,10\n")
        self.assertIsNone(run("correlation",p,"A",p,"B")["pearson"])
    def test_forecast_vs_baseline(self):
        x=run("forecast",A,"A",60,.1)
        self.assertEqual(x["eval_count"],339)
        y=x["predictions"]; self.assertEqual(len(y),339)
        mae=sum(abs(z["actual_return"]-z["predicted_return"]) for z in y)/len(y)
        self.assertAlmostEqual(mae,x["metrics"]["ridge"]["mae"])
        self.assertAlmostEqual(sum(abs(z["actual_return"]) for z in y)/len(y), x["metrics"]["zero_return"]["mae"])
        self.assertGreater(x["metrics"]["ridge"]["mae"],x["metrics"]["zero_return"]["mae"])
    def test_no_future_leakage(self):
        with A.open() as f: rows=list(csv.reader(f))
        # Change only the final observed close. Forecast for that date cannot change.
        rows[-1][1]=str(float(rows[-1][1])*1.2)
        p=self.tempfile("\n".join(",".join(r) for r in rows)+"\n")
        original=run("forecast",A,"A")
        revised=run("forecast",p,"A")
        self.assertEqual(original["predictions"][-1]["predicted_return"],revised["predictions"][-1]["predicted_return"])
        self.assertNotEqual(original["predictions"][-1]["actual_return"],revised["predictions"][-1]["actual_return"])
        self.assertEqual(original["predictions"][:-1],revised["predictions"][:-1])
    def test_forecast_input_validation(self):
        for args in ((29,.1),(500,.1),(60,0),(60,"nan"),(60.5,.1)):
            run("forecast",A,"A",*args,ok=False)
    def test_stress(self):
        x=run("stress",A,"A",-.2,10)
        self.assertAlmostEqual(x["shock_close"],x["starting_close"]*.8,places=5)
        self.assertLess(x["low_path_terminal"],x["flat_path_terminal"])
        self.assertGreater(x["high_path_terminal"],x["flat_path_terminal"])
        run("stress",A,"A",-1,10,ok=False)
        run("stress",A,"A",-.1,61,ok=False)
    def test_stress_extreme_allowed_prices_remain_finite(self):
        p=self.tempfile("date,close\n2024-01-01,0.01\n2024-01-02,10000000\n2024-01-03,0.01\n")
        x=run("stress",p,"A",1,60)
        self.assertTrue(math.isfinite(x["high_path_terminal"]))
    def test_label_escaping(self):
        self.assertEqual(run("summary",A,'test " quote \\')["dataset"],'test " quote \\')

class MCPTests(unittest.TestCase):
    def test_path_restricted(self):
        for s in ("../SYNTH_A","/etc/passwd","SYNTH_A.csv","x; ls","foo"):
            with self.assertRaises(ValueError):server.locate(s)
    def test_configured_local_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp); (p/"OWN.csv").write_bytes(A.read_bytes());(p/"LINK.csv").symlink_to(A)
            with patch.dict(os.environ,{"MARKETLENS_DATA_DIR":tmp}):
                self.assertEqual(server.list_datasets()["datasets"],["OWN"])
                self.assertEqual(server.summarize_market("OWN")["provenance"],"user-supplied local snapshot")
                with self.assertRaises(ValueError):server.locate("LINK")
    def test_real_mcp_stdio_protocol(self):
        async def check():
            params=StdioServerParameters(command=os.environ.get("PYTHON", "python3"),args=["-m","mcp_bridge.server"],cwd=str(ROOT))
            async with stdio_client(params) as (reader,writer):
                async with ClientSession(reader,writer) as session:
                    await session.initialize()
                    tool_list=await session.list_tools()
                    self.assertEqual({x.name for x in tool_list.tools},{"list_datasets","summarize_market","evaluate_forecast","compare_correlation","stress_scenario"})
                    for t in tool_list.tools:
                        self.assertTrue(t.annotations.readOnlyHint)
                        self.assertFalse(t.annotations.destructiveHint)
                    for name,args in [("list_datasets",{}),("summarize_market",{"symbol":"SYNTH_A"}),("evaluate_forecast",{"symbol":"SYNTH_A"}),("compare_correlation",{"symbol_a":"SYNTH_A","symbol_b":"SYNTH_B"}),("stress_scenario",{"symbol":"SYNTH_A"})]:
                        r=await session.call_tool(name,args)
                        self.assertFalse(r.isError,name)
                        self.assertEqual(r.structuredContent["provenance"],"synthetic")
                    r=await session.call_tool("summarize_market",{"symbol":"../secret"})
                    self.assertTrue(r.isError)
        asyncio.run(check())
if __name__=="__main__":unittest.main()
