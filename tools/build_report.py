"""Run the compiled C++ engine and embed actual results in an offline HTML report."""
import json
from pathlib import Path
import subprocess

root=Path(__file__).resolve().parents[1]
bin_=root/"build"/"marketlens"
out=root/"reports";out.mkdir(exist_ok=True)

def run(operation, name, *args):
    return json.loads(subprocess.check_output([str(bin_),operation,str(root/"data"/(name+".csv")),name,*args],text=True,timeout=10))

datasets={}
for symbol in ("SYNTH_A","SYNTH_B"):
    datasets[symbol]={
        "summary":run("summary",symbol),
        "forecast":run("forecast",symbol,"60","0.1"),
        "stress":run("stress",symbol,"-0.15","10")
    }
result={"datasets":datasets,"correlation":run("correlation","SYNTH_A",str(root/"data"/"SYNTH_B.csv"),"SYNTH_B"),"provenance":"Deterministic synthetic prices, not live market data"}
(out/"results.json").write_text(json.dumps(result,indent=2)+"\n")
# Data are generated numeric values and fixed labels. Escape closing script tags defensively.
encoded=json.dumps(result,separators=(",",":")).replace("<","\\u003c")
template=(root/"web"/"report.html").read_text()
(out/"market_report.html").write_text(template.replace("__MARKET_DATA__",encoded))
print("Verified engine results saved to reports/results.json and reports/market_report.html")
for symbol,item in datasets.items():
    f=item["forecast"]; print(symbol,f["eval_count"],f["metrics"])
