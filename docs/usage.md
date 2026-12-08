# Usage guide

This guide sets up AI coding tool monitoring on one computer, from the
telemetry settings to the first dashboard view.

## What you get

- A local Grafana dashboard in the `AI Assistant` folder. It shows token
  use, estimated cost, and prompt-cache health, with a `Provider` variable to
  switch between Amazon Bedrock and the Anthropic API.
- `apply.sh`, which installs the Grafana provider and restarts Grafana.
- `render_bedrock_panels.py`, which rebuilds the cost panels from your
  own rates file.

## Before you start

You need:

- macOS with Homebrew.
- Grafana installed with Homebrew and running as the `local.grafana`
  service. This guide uses port 3930.
- A Prometheus datasource in Grafana with UID `prometheus`.
- An OpenTelemetry receiver that accepts OTLP gRPC on `127.0.0.1:4317`
  and writes metrics to Prometheus. This repo does not include one.
- An AI coding tool that exports OpenTelemetry metrics.

## Step 1: Check Grafana

```bash
brew services list | grep grafana
curl -s http://localhost:3930/api/health
```

The health call should report `"database": "ok"`. If it does not, start
the service:

```bash
brew services start grafana
```

## Step 2: Turn on telemetry

Open `tool-telemetry.env.example`. Copy its variables into the `env` block
of the AI tool's user settings. For Claude Code that is `~/.claude/settings.json`.

The variables do four things:

- `CLAUDE_CODE_ENABLE_TELEMETRY=1` turns telemetry on. The flag name
  depends on the tool.
- `OTEL_METRICS_EXPORTER=otlp` and `OTEL_EXPORTER_OTLP_PROTOCOL=grpc`
  send metrics over OTLP gRPC.
- `OTEL_EXPORTER_OTLP_ENDPOINT` points at your local receiver.
- `OTEL_EXPORTER_OTLP_METRICS_TEMPORALITY_PREFERENCE=cumulative` is
  required. Prometheus cannot store delta counters.

Keep `OTEL_LOG_USER_PROMPTS` unset. Prompt text must not reach the
telemetry store.

Do not commit your settings file with real values.

## Step 3: Confirm metrics arrive

Open Grafana, go to Explore, choose the `prometheus` datasource, and run:

```text
claude_code_token_usage_tokens_total
```

Start a short session with the AI tool first. You should see series with
the labels `type`, `model`, and `session_id`. If you see nothing, go to
the troubleshooting section below.

## Step 4: Install the dashboard

From the repo folder:

```bash
cd /path/to/computer-ai-observability
./apply.sh
```

`apply.sh` does three things:

1. Writes a Grafana provider file to
   `$(brew --prefix)/etc/grafana/provisioning/dashboards/grafana-local.yaml`.
   The provider loads every JSON file in `dashboards/` into the
   `AI Assistant` folder.
2. Checks that each dashboard file is valid JSON.
3. Restarts the `local.grafana` service.

To write the provider without restarting Grafana:

```bash
./apply.sh --no-restart
```

`apply.sh` finds the Homebrew prefix itself, so Intel Macs (`/usr/local`)
work without edits. If Homebrew lives elsewhere, set `HOMEBREW_PREFIX`
before running it.

Open Grafana and go to the `AI Assistant` folder. Set the time range to
the last 6 hours.

## Step 5: Set your own cost rates

Cost is priced per provider. Usage on the Anthropic API (`firstParty`) uses
`pricing/anthropic-rates.json`, which holds Anthropic's list prices. Usage on
Amazon Bedrock uses `pricing/bedrock-rates.json`, which you create from your
own billing data. Skip the rest of this step if you only use the Anthropic
API.

The shipped Bedrock rates are an example. They are not a price list for your
computer. Providers, regions, and model mix differ, so replace them
before you trust the Bedrock cost.

1. Copy the example to a local file. The local file is git-ignored:

   ```bash
   cp pricing/bedrock-rates.example.json pricing/bedrock-rates.json
   ```

2. Edit `pricing/bedrock-rates.json`. Each model id from Step 3 gets an
   entry with two tiers. All rates are USD per 1,000,000 tokens:

   ```json
   {
     "models": {
       "<model-id-from-telemetry>": {
         "standard": {
           "input": 0.0, "output": 0.0,
           "cacheCreation": 0.0, "cacheRead": 0.0
         },
         "longContext": {
           "input": 0.0, "output": 0.0,
           "cacheCreation": 0.0, "cacheRead": 0.0
         }
       }
     }
   }
   ```

   Use rates from your own Cost Explorer data. Use a read-only AWS
   profile with Cost Explorer access. For each usage type, divide the
   cost by the billed quantity. Remove example entries you do not use.

3. Rebuild the panels and reload the dashboard:

   ```bash
   python3 render_bedrock_panels.py
   ./apply.sh
   ```

   The script prints which rates files it used. If the local Bedrock file
   does not exist, it falls back to the example.

## Step 6: Check the result

- The **Models without rates** panel should show `0`. A higher number
  means some usage is not in the cost panels. Add rates for that model.
- The **Estimated cost (USD)** panel shows two totals. Prompts up to 100K
  tokens use standard rates. All prompts use long-context rates. The
  real cost falls between them, because telemetry has no per-request
  prompt size.

These costs are estimates. Cost Explorer shows account-level billing. If
the account is shared, the dashboard shows only this computer's usage.

## Choosing a provider

The **Provider** dropdown at the top of the dashboard filters every panel by
the `anthropic_provider` label. Leave it on All to see the combined total, or
pick `bedrock` or `firstParty` to compare them. Usage through a custom base
URL, such as a local model server, is not priced. It appears in the **Models
without rates** panel.

## Reading the cache health panels

- Hit ratio of 90% or more is healthy. 80-90% is worth checking. Below
  80%, the prompt prefix keeps changing, or sessions go cold after breaks.
- In a steady session, cache writes stay small next to cache reads.
- A session with cache reads over 3x the median is an outlier. Start a
  new session at the next task boundary.

## Adding a new model

1. Check the **Models without rates** panel.
2. Get the model's rates from Cost Explorer, as in Step 5.
3. Add an entry under `models` in the rates file for that provider
   (`pricing/bedrock-rates.json` or `pricing/anthropic-rates.json`).
4. Run `python3 render_bedrock_panels.py`, then `./apply.sh`.

## Troubleshooting

Work through these layers in order: telemetry, receiver, Prometheus,
Grafana.

- **No series in Explore.** Check that the tool was restarted after you
  edited its settings, and that the variables are in the `env` block.
  Check that the receiver listens on `127.0.0.1:4317`.
- **Series exist but the dashboard is empty.** Check the time range. Check
  that the datasource UID is `prometheus`.
- **Totals look too high or reset.** Check the temporality setting. It
  must be `cumulative`.
- **Dashboard missing from the folder.** Run `./apply.sh` again. Check that
  the provider file exists. Restart with `brew services restart grafana`.
- **`apply.sh` fails at the restart step.** The `local.grafana` service is
  not loaded. Run `brew services start grafana`, then `./apply.sh`.
- **Cost panels show zero.** The rates file has no entry for the model
  that is in use. See the **Models without rates** panel.
- **Cost does not match the bill.** Expected for an estimate. See Step 6.
