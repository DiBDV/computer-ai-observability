# computer-ai-observability

Local monitoring for AI coding tool usage on a computer. A Grafana dashboard
reads the tool's OpenTelemetry metrics and shows token use, estimated Bedrock
cost, and prompt-cache health.

## Supported tools

- **Claude Code** (on Amazon Bedrock): supported now. The dashboards read the
  `claude_code_*` metrics that Claude Code exports.
- **OpenCode**: planned, not supported yet. OpenCode exports OpenTelemetry
  logs and traces, not the metrics these dashboards read. Support needs a
  collector step that turns them into metrics, which is not written.

## License

Free for noncommercial use under the PolyForm Noncommercial License 1.0.0 (see
`LICENSE`). Commercial use requires a separate license. Request one from the
contact listed in `LICENSE`.

## Documentation

- [Usage guide](docs/usage.md): step-by-step setup on one computer, from
  telemetry settings to the first dashboard view.
- [How it works](docs/how-it-works.md): the path a metric takes from
  Claude Code to Grafana, with checks for each step.

## Versioning

Releases follow [Semantic Versioning](https://semver.org/): `MAJOR.MINOR.PATCH`.
Each release is an annotated git tag such as `v0.1.0`. Changes are listed in
[`CHANGELOG.md`](CHANGELOG.md) under `[Unreleased]` until a release is cut.
While the major version is 0, minor versions may change dashboard layouts or
file names.

## Contents

- `CHANGELOG.md`: release history.
- `apply.sh`: writes a Grafana dashboard provider for this repo's
  `dashboards/` folder (Grafana folder `AI Assistant`), then restarts the
  local Grafana service.
- `dashboards/claude-code-usage.json`: the AI usage dashboard.
- `dashboards/node-exporter.json`: a host dashboard for the computer itself
  (CPU, memory, disk, network, load), from the node exporter metrics.
- `pricing/bedrock-rates.example.json`: example Bedrock rates per model. It
  is not a source of truth. Each computer needs its own rates (see below).
- `render_bedrock_panels.py`: rebuilds the cost panels from the rates file.
- `tool-telemetry.env.example`: telemetry variables for the AI tool's user
  settings.

## Requirements

- macOS with Homebrew Grafana running as the `local.grafana` service
  (`brew services start grafana`).
- A Prometheus datasource in Grafana, receiving the tool's metrics. This repo
  does not set up the collector or Prometheus. Only the dashboards and the
  Grafana provider are included.

The dashboards do not hardcode a datasource UID. Each has a `Prometheus`
variable at the top; pick your datasource there. To use the dashboards on a
new machine, copy this repo, run `./apply.sh`, and select the datasource.

## Apply

```bash
./apply.sh               # write provider and restart Grafana
./apply.sh --no-restart  # write provider only
```

Re-run after adding or changing a dashboard file.

## Telemetry settings

Copy the variables from `tool-telemetry.env.example` into the AI tool's user
settings `env` block. Do not commit real values.

- The OTLP endpoint is `http://127.0.0.1:4317` (gRPC).
- Metrics must use cumulative temporality, because Prometheus cannot store
  delta counters.
- Leave `OTEL_LOG_USER_PROMPTS` unset. Prompt text should not reach the
  telemetry store.

## Bedrock cost panels

The cost panels multiply token counts by per-model rates, one entry per
telemetry model id.

**The rates are an example.** Providers, regions and the mix of models differ
from one computer to another, so the shipped values are not a reliable price
list. Set up your own rates before trusting the cost panels:

1. Copy the example to a local file. The local file is git-ignored:

   ```bash
   cp pricing/bedrock-rates.example.json pricing/bedrock-rates.json
   ```

2. Replace the values with rates derived from your own Cost Explorer data
   (see the steps below). Remove the example entries you don't use.
3. Run `python3 render_bedrock_panels.py`. It prints which rates file it used.
   Without a local file it falls back to the example.
4. Run `./apply.sh`.

The telemetry has no per-request prompt size, so the panels show two totals:
prompts up to 100K tokens at standard rates, and all prompts at long-context
rates. The true cost falls between them.

Adding a model:

1. Check the "Models without rates" panel. Its value is the number of models
   with no entry.
2. Get the model's rates from Cost Explorer. Use a read-only AWS profile with
   Cost Explorer access. Divide each usage type's cost by its billed quantity.
3. Add an entry under `models` with `standard` and `longContext` rates.
4. Run `python3 render_bedrock_panels.py`, then `./apply.sh`.

The panels are estimates. Cost Explorer shows account-level billing. If the
account is shared, the dashboard shows only telemetry from the machine it runs
on, so it will not match the bill.

## Cache health panels

- Hit ratio at or above 90% is healthy. 80-90% is worth checking. Below 80%
  the prompt prefix keeps changing, or sessions go cold after breaks.
- Cache writes should stay small next to cache reads in a steady session.
- A session whose cache reads exceed 3x the median session is an outlier.
  Start a new session at the next task boundary.
