"""Smoke-test the official MCP Streamable HTTP client over loopback; no remote network."""
from pathlib import Path
import asyncio, subprocess, sys
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

ROOT=Path(__file__).resolve().parents[1]

async def check(p):
    for i in range(20):
        if p.poll() is not None:
            raise RuntimeError("Server exited; ensure port 8777 is available.")
        try:
            async with httpx.AsyncClient(trust_env=False,timeout=5) as client:
                async with streamable_http_client("http://127.0.0.1:8777/mcp",http_client=client) as (r,w,_):
                    async with ClientSession(r,w) as s:
                        await s.initialize()
                        t=await s.list_tools()
                        y=await s.call_tool("stress_scenario",{"symbol":"SYNTH_A"})
                        assert len(t.tools)==5 and not y.isError
                        assert y.structuredContent["provenance"]=="synthetic"
                        print("Streamable HTTP MCP: initialized, discovered 5 tools, validated stress result")
                        return
        except Exception:
            if i==19: raise
            await asyncio.sleep(.25)

if __name__=="__main__":
    p=subprocess.Popen([sys.executable,"-m","mcp_bridge.server","--transport","streamable-http"],cwd=ROOT,
                       stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try: asyncio.run(check(p))
    finally:
        p.terminate();p.wait(timeout=10)
