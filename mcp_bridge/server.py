"""Thin official MCP transport; start with python -m mcp_bridge.server."""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import math
import re
import subprocess
from typing import Annotated, Any
from pydantic import Field
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

ROOT = Path(__file__).resolve().parents[1]
ENGINE = ROOT / "build" / "marketlens"
BUILTIN = ROOT / "data"
TICKER = re.compile(r"^[A-Z0-9][A-Z0-9_-]{0,31}$")
NOTE = "Educational research only. Data are synthetic or user-supplied local snapshots, not live quotes; no investment recommendation."
READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)
mcp = FastMCP("MarketLens", instructions=NOTE, host="127.0.0.1", port=8777,
              streamable_http_path="/mcp", json_response=True)

def data_root() -> Path:
    # Administrator/startup configuration only. No tool accepts filesystem paths.
    try:
        return Path(os.getenv("MARKETLENS_DATA_DIR", str(BUILTIN))).expanduser().resolve(strict=True)
    except OSError as exc:
        raise ValueError("Startup data directory unavailable.") from exc

def locate(symbol: str) -> tuple[Path, str]:
    if not isinstance(symbol, str) or not TICKER.fullmatch(symbol):
        raise ValueError("Symbol must use A-Z, 0-9, underscore or dash; max 32 characters.")
    root = data_root()
    if not root.is_dir():
        raise ValueError("Configured data directory is not a directory.")
    candidate = root / (symbol + ".csv")
    if candidate.is_symlink() or not candidate.is_file() or candidate.resolve().parent != root:
        raise ValueError("Unknown dataset. Use list_datasets first.")
    return candidate, ("synthetic" if root == BUILTIN.resolve() else "user-supplied local snapshot")

def call_engine(operation: str, symbol: str, *extra: str) -> dict[str, Any]:
    if not ENGINE.is_file():
        raise RuntimeError("Compile the C++ engine first: make")
    path, provenance = locate(symbol)
    cmd = [str(ENGINE), operation, str(path), symbol, *extra]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=10, check=False, shell=False)
    if result.returncode != 0:
        raise ValueError(result.stderr.strip()[:300] or "Engine rejected this dataset or request.")
    if len(result.stdout) > 1_000_000:
        raise ValueError("Engine output exceeds limit.")
    return {"provenance": provenance, "research_notice": NOTE, "result": json.loads(result.stdout)}

@mcp.tool(annotations=READ_ONLY, structured_output=True)
def list_datasets() -> dict[str, Any]:
    """Return dataset symbols in the startup-configured directory; no prices or network requests."""
    root = data_root()
    datasets = sorted(p.stem for p in root.glob("*.csv")
                      if p.is_file() and not p.is_symlink() and TICKER.fullmatch(p.stem))
    if len(datasets) > 128:
        raise ValueError("Too many datasets in configured directory (maximum 128).")
    return {"datasets": datasets, "provenance": "synthetic" if root == BUILTIN.resolve() else "user-supplied local snapshot",
            "research_notice": NOTE}

@mcp.tool(annotations=READ_ONLY, structured_output=True)
def summarize_market(symbol: Annotated[str, Field(min_length=1, max_length=32)]) -> dict[str, Any]:
    """Read a local dataset and compute historical return, volatility, maximum drawdown and moving averages."""
    return call_engine("summary", symbol)

@mcp.tool(annotations=READ_ONLY, structured_output=True)
def evaluate_forecast(symbol: Annotated[str, Field(min_length=1,max_length=32)],
                      training_window: Annotated[int,Field(ge=30,le=500)] = 60,
                      ridge_lambda: Annotated[float,Field(ge=0.000001,le=1000)] = 0.1) -> dict[str, Any]:
    """Compare a rolling, leakage-controlled ridge estimate against zero and previous-return baselines."""
    if not isinstance(training_window, int) or not 30 <= training_window <= 500:
        raise ValueError("Invalid training window")
    if not math.isfinite(ridge_lambda) or not 0.000001 <= ridge_lambda <= 1000:
        raise ValueError("Invalid ridge lambda")
    return call_engine("forecast", symbol, str(training_window), str(ridge_lambda))

@mcp.tool(annotations=READ_ONLY, structured_output=True)
def compare_correlation(symbol_a: Annotated[str,Field(min_length=1,max_length=32)],
                        symbol_b: Annotated[str,Field(min_length=1,max_length=32)]) -> dict[str, Any]:
    """Pearson correlation of returns on synchronized common-date intervals. No causation claim."""
    path_b, provenance_b = locate(symbol_b)
    result = call_engine("correlation", symbol_a, str(path_b), symbol_b)
    result["provenance_b"] = provenance_b
    return result

@mcp.tool(annotations=READ_ONLY, structured_output=True)
def stress_scenario(symbol: Annotated[str,Field(min_length=1,max_length=32)],
                    shock: Annotated[float,Field(ge=-.95,le=1)] = -.15,
                    horizon_observations: Annotated[int,Field(ge=1,le=60)] = 10) -> dict[str, Any]:
    """Apply a deterministic price shock and illustrative volatility-scaled paths; not a forecast or probability."""
    if not math.isfinite(shock) or not -.95 <= shock <= 1:
        raise ValueError("Invalid shock")
    if not isinstance(horizon_observations, int) or not 1 <= horizon_observations <= 60:
        raise ValueError("Invalid horizon")
    return call_engine("stress", symbol, str(shock), str(horizon_observations))

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=NOTE)
    parser.add_argument("--transport",choices=("stdio","streamable-http"),default="stdio")
    args = parser.parse_args()
    mcp.run(transport=args.transport)
