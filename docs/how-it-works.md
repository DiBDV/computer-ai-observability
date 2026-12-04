# How the metrics get from Claude Code to Grafana

This page explains the full path a usage metric takes on one computer, from
Claude Code to the Grafana dashboard. Use it to find where a problem is, or to
adapt the setup to your own machine.

For installing the dashboard, see the [usage guide](usage.md).

## Overview

```text
Claude Code
   │  OTLP over gRPC, 127.0.0.1:4317
   ▼
OpenTelemetry receiver (Grafana Alloy)
   │  converts OTLP metrics to Prometheus samples
   ▼
Prometheus, 127.0.0.1:9090   (remote write receiver enabled)
   │  PromQL
   ▼
Grafana, local, datasource selected by the dashboard's "Prometheus" variable
```

Everything runs on the same computer. No metric leaves it.

| Layer | Role | Configured in |
| --- | --- | --- |
| Claude Code | Counts tokens and cost, exports metrics | `env` block of `~/.claude/settings.json` |
| OTLP receiver | Accepts metrics from Claude Code | Alloy config (`otelcol.receiver.otlp`) |
| Prometheus | Stores the time series | `prometheus.args` and `prometheus.yml` |
| Grafana | Draws the dashboards | `dashboards/` in this repo, via `apply.sh` |

This repo provides the dashboards, the Grafana provider, and the telemetry
variables. It does not ship the receiver or Prometheus. You run those yourself.

## Step 1: Claude Code exports metrics

Claude Code reads its settings from the `env` block in
`~/.claude/settings.json`. The variables in `tool-telemetry.env.example` tell
it to export metrics:

| Variable | Effect |
| --- | --- |
| `CLAUDE_CODE_ENABLE_TELEMETRY=1` | Turns telemetry on. The flag name depends on the tool. |
| `OTEL_METRICS_EXPORTER=otlp` | Exports metrics through OpenTelemetry Protocol (OTLP). |
| `OTEL_EXPORTER_OTLP_PROTOCOL=grpc` | Sends OTLP over gRPC. |
| `OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:4317` | Where to send metrics: the local receiver. |
| `OTEL_EXPORTER_OTLP_METRICS_TEMPORALITY_PREFERENCE=cumulative` | Counters report running totals, not changes since the last export. |

Claude Code reads these variables when it starts. Restart it after you change
them.

Keep `OTEL_LOG_USER_PROMPTS` unset. When it is set, prompt text can reach the
telemetry store. The dashboards don't need prompt text.

### Why cumulative counters

A cumulative counter only goes up, and the number it reports is the total so
far. Prometheus stores this well, and the dashboard can ask for the change over
any window with `increase()` or `max_over_time()`. A delta counter reports only
the change since the last export. Prometheus can't store that correctly, so the
totals would drift. That is why the temporality setting is required.

## Step 2: The receiver accepts OTLP and forwards it

The receiver listens on `127.0.0.1:4317` for gRPC. The author's setup uses
Grafana Alloy. Its configuration in this setup looks like this:

```alloy
otelcol.receiver.otlp "ai_assistant" {
  grpc {
    endpoint = "127.0.0.1:4317"
  }
  http {
    endpoint = "127.0.0.1:4318"
  }
  output {
    metrics = [otelcol.exporter.prometheus.local.input]
  }
}

otelcol.exporter.prometheus "local" {
  forward_to = [prometheus.remote_write.local.receiver]
}

prometheus.remote_write "local" {
  endpoint {
    url = "http://127.0.0.1:9090/api/v1/write"
  }
}
```

What each block does:

- `otelcol.receiver.otlp` listens for OTLP on gRPC (4317) and HTTP (4318). Only
  the metrics output is used here.
- `otelcol.exporter.prometheus` converts OpenTelemetry metrics into the
  Prometheus model. It also renames them to Prometheus naming.
- `prometheus.remote_write` sends the converted samples to Prometheus.

Alloy has its own UI, which is useful for checking the pipeline. The default
address is `http://127.0.0.1:12345`.

Any OTLP receiver can take this role, as long as it accepts gRPC on port 4317
and writes to Prometheus. The dashboards don't depend on Alloy itself.

## Step 3: Prometheus stores the series

Prometheus must accept remote writes. Start it with the flag
`--web.enable-remote-write-receiver`. The listen address is
`127.0.0.1:9090`.

A minimal `prometheus.args` for this setup:

```text
--config.file /opt/homebrew/etc/prometheus/prometheus.yml
--web.listen-address=127.0.0.1:9090
--storage.tsdb.path /opt/homebrew/var/prometheus
--web.enable-remote-write-receiver
```

The scrape configuration in `prometheus.yml` covers Prometheus itself and the
node exporter. The Claude Code metrics don't need a scrape job, because they
arrive by remote write.

### Metric names

Claude Code metrics arrive with these names. The dashboards query them:

| Metric | What it counts |
| --- | --- |
| `claude_code_token_usage_tokens_total` | Tokens, by `type` and `model` |
| `claude_code_cost_usage_USD_total` | Cost in USD, by `model` |
| `claude_code_session_count_total` | Sessions started |
| `claude_code_active_time_seconds_total` | Active time, in seconds |

The token metric carries these labels:

| Label | Values |
| --- | --- |
| `type` | `input`, `output`, `cacheCreation`, `cacheRead` |
| `model` | Model ID as Claude Code reports it, for example `claude-haiku-5-5` |
| `session_id` | One value per Claude Code session |

The `session_id` label lets the dashboard show per-session cache health and
find outlier sessions.

## Step 4: Grafana reads Prometheus

The dashboards have a `Prometheus` variable at the top. Choose the datasource
that points at your Prometheus. The dashboard panels reference that variable,
not a fixed UID, so the same JSON works on any computer.

Two kinds of queries appear in the dashboards:

- **Totals for a range.** `max_over_time(...[$__range])` takes the largest
  value of each counter in the selected time range, then sums them. This is
  correct for cumulative counters.
- **Changes in a window.** `increase(...[5m])` measures growth in 5-minute
  steps. The cost-over-time panel uses it.

Cost panels multiply token counts by the rates in your local rates file. See
[Step 5 of the usage guide](usage.md#step-5-set-your-own-cost-rates).

## Check each hop

Work from the first hop to the last. Stop at the first one that fails.

1. **Claude Code is exporting.** Start a short session, then check the
   variables with the tool's own settings. The settings must be in `env`, and
   Claude Code must have been restarted.

2. **The receiver is listening.**

   ```bash
   lsof -nP -iTCP:4317 -sTCP:LISTEN
   ```

   If nothing is listed, the receiver isn't running. Start it, then check
   again.

3. **The receiver is healthy.** Open `http://127.0.0.1:12345` in a browser. The
   Alloy UI shows the components and whether they are healthy.

4. **Prometheus is ready and has the data.**

   ```bash
   curl -s http://127.0.0.1:9090/-/ready
   curl -s 'http://127.0.0.1:9090/api/v1/query?query=count(claude_code_token_usage_tokens_total)'
   ```

   The first call should print `Prometheus Server is Ready.` The second returns
   a non-empty `result` once metrics have arrived.

5. **Grafana reads Prometheus.** In Grafana, open Explore, choose the
   Prometheus datasource, and run `claude_code_token_usage_tokens_total`. If
   that works and the dashboard is still empty, check the time range and the
   `Prometheus` variable.

## Common problems

| Symptom | Likely cause |
| --- | --- |
| No series in Prometheus | Claude Code wasn't restarted after the settings change, or the endpoint is wrong. |
| Series appear, then totals reset or drop | Temporality is not `cumulative`. |
| Alloy reports remote write errors | Prometheus isn't accepting writes. Check the `--web.enable-remote-write-receiver` flag at `http://127.0.0.1:9090/api/v1/status/flags`. |
| Dashboard is empty but Explore shows data | Time range, or the `Prometheus` variable points at the wrong datasource. |
| Cost panels show 0 | The rates file has no entry for the model. See the "Models without rates" panel. |

## What this does not cover

- Prompt text. It is not exported when `OTEL_LOG_USER_PROMPTS` is unset.
- Other machines. Each computer runs its own stack and its own dashboard. A
  shared account shows only this computer's usage in the dashboard.
- Billing. Costs are estimates from token counts and your own rates. They are
  not an invoice.
- Other AI tools. The dashboards read the `claude_code_*` metrics. Another tool
  needs to export the same metrics to work with them.
