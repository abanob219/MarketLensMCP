# MarketLens MCP — C++ quantitative research lab

**A reproducible market-analytics engine, chronological ML evaluation, and read-only AI tool integration.**

MarketLens is an AI-assisted educational portfolio prototype. Its C++17 engine reads bounded, strictly validated local price series and computes risk statistics, aligned correlations, walk-forward ridge regression forecasts, and hypothetical stress paths. A small Python adapter exposes the same C++ engine through the official Model Context Protocol (MCP) SDK to compatible AI clients. A self-contained interactive research report uses actual recorded results.

**No live market feeds, real trading, broker connectivity, personalized investment advice, API keys, or network data pulls.** Shipped CSVs contain deterministic fictional prices named SYNTH_A and SYNTH_B. Model evaluations are intentionally synthetic; they do not establish real-market predictive performance.

## Run in minutes

Requirements: C++17 compiler (clang++ or g++), Make, Python 3.11+, and optionally the official MCP SDK. On macOS, use the Xcode command-line developer tools if no compiler is installed.

```bash
make
./build/marketlens summary data/SYNTH_A.csv SYNTH_A
./build/marketlens forecast data/SYNTH_A.csv SYNTH_A 60 0.1
./build/marketlens correlation data/SYNTH_A.csv SYNTH_A data/SYNTH_B.csv SYNTH_B
./build/marketlens stress data/SYNTH_A.csv SYNTH_A -0.15 10
make demo
```

Open `reports/market_report.html` in a browser. Switch between the two fictional series, inspect actual vs predicted returns, compare measured model errors, and vary the illustrative stress shock. The page is a standalone replay of engine output: it does not query the engine, retrieve live prices, or send data over the network. You can regenerate both fixtures with `python3 tools/generate_data.py` and the report with `make demo`.

## Architecture

```
          validated local CSV (date, close)
                    |
        +-----------v----------------+
        |  C++17 research engine     |
        |  CSV validation            |
        |  risk / drawdown / MAs     |
        |  synchronized correlation  |
        |  rolling ridge + baselines |
        |  deterministic stress      |
        +------------+---------------+
                     | JSON-only CLI
       +-------------+-------------------+
       |                                 |
  offline report builder             Python MCP transport
  (captures measured output)       (fixed subprocess arguments)
       |                                 |
  interactive HTML                  five read-only tools
       |                            stdio / loopback HTTP
     browser                         compatible AI client
```

All numerical analytics and training are implemented in C++; Python generates fictional fixtures, calls the executable, packages a report, and manages MCP transport. The engine uses only the C++ standard library. No hidden ML service is involved.

## Analytics and numerical conventions

- Arithmetic one-observation return: `p[t]/p[t-1] - 1`.
- Total return: final close divided by initial close minus one.
- Annualized volatility: sample standard deviation of observation returns multiplied by sqrt(252). This assumes roughly daily trading observations and is only descriptive. Do not apply the daily annualization convention directly to hourly or monthly data.
- Drawdown: price relative to its running peak minus one; maximum drawdown is the most negative value. Moving averages use the latest up-to-20 or up-to-50 observations if fewer are present.
- Correlation: synchronize price observations on common dates first, compute matching interval returns, and calculate Pearson correlation. Constant return series are reported as undefined rather than creating NaN JSON. Missing common dates can make intervals longer than a day.
- Stress: apply a specified immediate price shock, then deterministic low/flat/high terminal scenarios using factors exp(-s sqrt(h)), 1, exp(s sqrt(h)), where s is the historical sample standard deviation of log returns and h is the scenario horizon. These are not confidence intervals, VaR estimates, or probability forecasts.

### Walk-forward ridge regression

Features at forecast index t are the previous observed return, mean of the previous 5 returns, mean of the previous 20 returns, and standard deviation of the previous 5 returns. Each prediction uses training pairs with target index strictly less than t. The last 60 such training pairs are used by default; each feature is centered and scaled using only that window. A five-variable (intercept + four features) ridge normal-equation system is solved with pivoted Gaussian elimination. The positive ridge penalty applies to coefficients other than the intercept. This small fixed-size system is easy to inspect, though larger or ill-conditioned problems should use more stable decompositions.

Two naive comparisons use the same chronological test observations: predict zero return or repeat the previous observed return. Report mean absolute error (MAE), root mean squared error (RMSE), and directional accuracy (positive vs non-positive, including zero predictions). At most 500 of the most recent eligible observations are evaluated. The final next-return estimate is an exploratory out-of-sample extrapolation, not a price target or trading signal.

The `test_no_future_leakage` regression test changes the last actual close and verifies that its previously computed prediction and all earlier prediction records remain unchanged. No hyperparameters are tuned to maximize the reported results.

### Actual reproducible measurements

Fixed seed 20261228; each synthetic series has 420 observations and 339 one-step evaluation observations. Default window 60, ridge lambda 0.1. Errors below are decimal returns (0.01 is one percentage point).

| Series | Ridge MAE | Zero MAE | Previous MAE | Ridge RMSE | Ridge direction |
|---|---:|---:|---:|---:|---:|
| SYNTH_A | 0.0105073 | 0.0097702 | 0.0129132 | 0.0144345 | 50.44% |
| SYNTH_B | 0.0090156 | 0.0086417 | 0.0125836 | 0.0115778 | 50.44% |

The **zero-return baseline has the lowest MAE on both synthetic series**, so adding the ridge model did not improve this metric. That negative result is an intentional part of honest evaluation.

| Series | Total return | Annualized volatility | Max drawdown |
|---|---:|---:|---:|
| SYNTH_A | 19.44% | 20.32% | -26.03% |
| SYNTH_B | 48.74% | 16.95% | -13.29% |

Common-date return correlation = **0.37085**, using 420 matching dates (419 intervals). Machine-readable actual run: [reports/results.json](reports/results.json).

## MCP integration — call C++ analytics from an AI application

Install only the bridge dependency into a virtual environment (using your local environment):

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
make
make test
python -m mcp_bridge.server
```

The server waits for MCP messages on standard input/output. It exposes these five annotated read-only, idempotent tools:

| Tool | Arguments | Result |
|---|---|---|
| list_datasets | none | Dataset names and provenance |
| summarize_market | symbol | Price history and risk statistics |
| compare_correlation | symbol_a, symbol_b | Aligned historical correlation |
| evaluate_forecast | symbol, training_window, ridge_lambda | Walk-forward predictions and baseline comparisons |
| stress_scenario | symbol, shock, horizon_observations | Deterministic illustrative scenario |

Every successful response includes explicit data provenance and a research notice. No tool trades, writes files, executes a caller-provided command, accepts arbitrary paths, or connects to market websites.

### Connect to Claude Desktop locally

Use the official MCP host instructions to configure a local stdio server on your own machine. Replace the placeholders with absolute paths to your virtual environment and clone:

```json
{
  "mcpServers": {
    "marketlens": {
      "command": "/ABSOLUTE/PATH/MarketLensMCP/.venv/bin/python",
      "args": ["/ABSOLUTE/PATH/MarketLensMCP/mcp_bridge/server.py"]
    }
  }
}
```

Compile first with `make` in the clone. Merge this entry into your existing config rather than overwriting unrelated servers. Follow the host's instructions to restart. Example prompts:

- "List MarketLens' local datasets. Are these real market prices?"
- "Summarize SYNTH_A's recorded return, historical risk and maximum drawdown."
- "Compare the model to both naive baselines. Was the more complicated model better?"
- "Show an educational -15% shock scenario for SYNTH_B; label assumptions and limitations."

### Connect to ChatGPT or another Streamable HTTP client

The same official MCP SDK supports a loopback HTTP transport:

```bash
python -m mcp_bridge.server --transport streamable-http
# Local MCP endpoint: http://127.0.0.1:8777/mcp
python tools/check_http.py  # Run when port 8777 is free; launches & stops its own server.
```

A local SDK client can connect to this endpoint directly. ChatGPT is a remote host, and localhost on your computer is not normally reachable from it. An available, authorized ChatGPT custom MCP/plugin connection requires an appropriate supported secure tunnel or properly deployed HTTPS endpoint with authentication, authorization, and hosting security controls, according to account/workspace policy. **Do not expose this unauthenticated development server directly to the internet.** The project does not provision a tunnel, public endpoint, OAuth service, or paid integration.

Docs: [MCP Python SDK](https://py.sdk.modelcontextprotocol.io/), [local MCP host setup](https://modelcontextprotocol.io/docs/2026-07-28/develop/connect-local-servers), [OpenAI custom MCP plugin testing](https://developers.openai.com/plugins/deploy/connect-chatgpt).

### Local data and boundaries

By default the MCP server opens only its bundled synthetic data. For authorized, non-sensitive local historical CSVs, set `MARKETLENS_DATA_DIR` at startup to a dedicated directory containing only files intended for research:

```text
date,close
2025-01-02,10.25
2025-01-03,10.31
```

Place `MY_SAMPLE.csv` in that directory and use symbol `MY_SAMPLE`. Data must contain strictly increasing, valid calendar dates, finite positive closes from 0.01 to 10,000,000, at most 20,000 records and 4 MiB, and a strict two-field header. Supply enough observations for the chosen forecasting window. Use a vetted adjusted-close series where appropriate; this prototype does not adjust for splits, cash distributions, holidays, commissions, or slippage. Symbols accept only uppercase ASCII letters, digits, underscore, and dash, up to 32 characters. The MCP bridge rejects unknown symbols, path traversal, and symlinked files; calls a fixed compiled binary without a shell; enforces numeric bounds and a timeout; and returns capped JSON. Internal errors do not return arbitrary filesystem contents.

The direct terminal CLI can read a path you explicitly provide, while the MCP tools cannot browse files outside the startup-configured data directory. The server binds only to loopback for HTTP; it remains a local development prototype without multi-user auth. When you use an AI client, tool results may be sent to that AI provider; only use data you are permitted to send.

## Verification

```bash
make test
python tools/check_http.py
make demo
```

15 automated unittest checks passed in the development environment using G++ 14.2 / Python 3.12 / MCP SDK 1.29.0. Tests include hand-calculated metrics, date/number validation, overlapping-date alignment, undefined correlations, extreme-value stress bounds, rolling forecast MAE reconciliation, future-data mutation, dataset path restrictions, and a real stdio MCP subprocess that initializes a session, enumerates all five tool schemas and calls all five tools, including rejection of traversal. The separate Streamable HTTP smoke test initializes, lists and calls a tool over localhost. JavaScript syntax was checked with Node; visual cross-browser interactions and integration with the actual Claude Desktop or ChatGPT UI were not tested in this environment.

## Interview talking points

1. Why use zero-return and previous-return models before a more complicated algorithm? Better complexity does not guarantee lower error.
2. How do you ensure training and prediction do not accidentally read future data? Explain temporal features, train-only feature standardization, fixed rolling window, and the mutation test.
3. Why use common date alignment rather than pairing row indices? Data from different calendars may not be comparable otherwise.
4. What does MCP add? A standard typed tool interface with explicit read-only boundaries, so a host can request structured results instead of inventing market numbers.
5. What would make the system suitable for external use? Verified licensed data, independent validation, robust statistics, access controls, authentication, monitoring, user permission for data sharing, and professional review. This prototype is intentionally not an investment or execution system.
