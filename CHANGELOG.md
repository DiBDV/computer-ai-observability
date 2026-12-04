<!-- markdownlint-disable MD024 -->
# Changelog

All notable changes to this project are documented here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and the project uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
Versions are git tags of the form `vMAJOR.MINOR.PATCH`.

## [Unreleased]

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
