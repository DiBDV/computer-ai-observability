<!-- markdownlint-disable MD024 -->
# Changelog

All notable changes to this project are documented here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and the project uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
Versions are git tags of the form `vMAJOR.MINOR.PATCH`.

## [Unreleased]

## [0.3.0] - 2026-12-08

### Added

- `Provider` dashboard variable. It filters every panel by the
  `anthropic_provider` label (`bedrock`, `firstParty`, and so on). The
  default is All.
- Cost estimates for the Anthropic API. `pricing/anthropic-rates.json` holds
  list prices for Haiku 5.5, Sonnet 5.5, Opus 5.5 and Fable 5.2, with the
  source and the date they were checked.

### Changed

- The cost panels are renamed "Estimated cost (USD)" and "Estimated cost over
  time (USD)", because they now cover more than Bedrock. Saved links and
  alert rules that use the old titles need updating.
- Rates are matched on model and provider. The same model id can cost
  different amounts on Bedrock and the Anthropic API, so each provider uses
  its own rates file.
- Rates apply only to series with `anthropic_custom_base_url="false"`. Usage
  through a custom base URL, such as a local model server, is not priced and
  is counted in "Models without rates".
- "Models without rates" counts (model, provider) pairs. Its query is
  refreshed every time `render_bedrock_panels.py` runs.
- `render_bedrock_panels.py` reads both rates files. Use of the Bedrock
  example file as a fallback is unchanged.

### Fixed

- A model with no data no longer makes the whole cost total disappear.
- Panels written by `render_bedrock_panels.py` use the `Prometheus`
  datasource variable instead of the fixed UID `prometheus`.

## [0.2.0] - 2026-12-04

### Added

- "Bedrock cost over time (USD)" splits the standard tier by token type
  (input, output, cache writes, cache reads), because Bedrock prices each
  type differently.
- Page `docs/how-it-works.md`: the path from Claude Code to Grafana, with
  checks for each step.

### Changed

- The long-context tier in "Bedrock cost over time (USD)" is one total line,
  labelled "over 100K (all types)".

## [0.1.0] - 2026-12-01

### Added

- Grafana dashboard for AI coding tool usage and estimated Bedrock cost,
  with cache health panels and a daily and weekly cost view.
- Grafana dashboard for host metrics from node exporter.
- `apply.sh` writes a Grafana provider for `dashboards/` and restarts the
  local Grafana service. It finds the Homebrew prefix on Apple Silicon and
  Intel Macs.
- `render_bedrock_panels.py` rebuilds the cost panels from a local,
  git-ignored rates file.
- Usage guide in `docs/usage.md` and the PolyForm Noncommercial 1.0.0
  license in `LICENSE`.
- GitHub Actions secret scan with gitleaks, and Dependabot updates for
  action pins.

### Changed

- Dashboards use a `Prometheus` datasource variable instead of a hardcoded
  datasource UID, so they import on any machine.
- Example rates are placeholders, not a price list.

### Security

- `.gitignore` excludes the private Bedrock rates file, macOS metadata, and
  local env and Claude settings files.
