# computer-ai-observability

Local monitoring for AI coding tool usage on a computer. A Grafana dashboard
reads the tool's OpenTelemetry metrics and shows token use, estimated cost,
and prompt-cache health. A `Provider` variable switches between Amazon
Bedrock, the Anthropic API and any other provider the telemetry reports.

## Supported tools

- **Claude Code** (on Amazon Bedrock or the Anthropic API): supported now.
  The dashboards read the `claude_code_*` metrics that Claude Code exports.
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
- `pricing/anthropic-rates.json`: Anthropic API list prices per model, with
  the source and the date they were checked. Review it before you rely on it.
- `pricing/bedrock-rates.example.json`: example Bedrock rates per model. It
  is not a source of truth. Each computer needs its own rates (see below).
- `render_bedrock_panels.py`: rebuilds the cost panels from the rates files.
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

## Cost panels

The cost panels multiply token counts by per-model rates. Rates are kept per
provider, because the same model id can cost different amounts on Bedrock and
on the Anthropic API.

The `Provider` variable at the top of the dashboard filters every panel by the
`anthropic_provider` label that Claude Code puts on its metrics (`bedrock`,
`firstParty`, and so on). The default is All. The cost panels are named
"Estimated cost (USD)" and "Estimated cost over time (USD)".

| Provider | Rates file | Source |
| --- | --- | --- |
| `firstParty` (Anthropic API) | `pricing/anthropic-rates.json` | Anthropic list prices, shipped in this repo |
| `bedrock` | `pricing/bedrock-rates.json` | Your own Cost Explorer data, git-ignored |

Rates apply only to series with `anthropic_custom_base_url="false"`. Usage
through a custom base URL, for example a local model server, is not priced and
is counted in the "Models without rates" panel.

**The Bedrock rates in the repo are an example.** Providers, regions and the
mix of models differ from one computer to another, so the shipped values are
not a reliable price list. Set up your own before trusting the Bedrock cost:

1. Copy the example to a local file. The local file is git-ignored:

   ```bash
   cp pricing/bedrock-rates.example.json pricing/bedrock-rates.json
   ```

2. Replace the values with rates derived from your own Cost Explorer data
   (see the steps below). Remove the example entries you don't use.
3. Run `python3 render_bedrock_panels.py`. It prints which rates files it
   used. Without a local Bedrock file it falls back to the example.
4. Run `./apply.sh`.

The Anthropic API rates follow Anthropic's published list prices, with cache
writes at the 5-minute price. They do not include Batch API, fast mode or
US-only inference pricing. Check `pricing/anthropic-rates.json` against the
[pricing page](https://platform.claude.com/docs/en/about-claude/pricing) when
prices change.

The telemetry has no per-request prompt size, so the panels show two totals:
prompts up to 100K tokens at standard rates, and all prompts at long-context
rates. The true cost falls between them. Only some models have a separate
long-context price. For the others the two rates are equal.

Adding a model:

1. Check the "Models without rates" panel. Its value is the number of
   (model, provider) pairs with no entry.
2. For Bedrock, get the model's rates from Cost Explorer. Use a read-only AWS
   profile with Cost Explorer access. Divide each usage type's cost by its
   billed quantity. For the Anthropic API, copy the list price.
3. Add an entry under `models` with `standard` and `longContext` rates in the
   matching rates file.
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
