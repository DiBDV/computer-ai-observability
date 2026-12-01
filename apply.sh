#!/usr/bin/env bash
# Applies the Grafana additions kept in this folder:
#   - provisioning provider for dashboards/ (folder "AI Assistant")
#   - restart of local.grafana so Grafana loads the provider
# Usage: ./apply.sh [--no-restart]
# Safe to re-run. Writes no secrets.
set -euo pipefail

DIR="$(cd "$(dirname "$0")" && pwd)"
# Homebrew prefix: /opt/homebrew on Apple Silicon, /usr/local on Intel.
# Override with HOMEBREW_PREFIX if your install is elsewhere.
BREW_PREFIX="${HOMEBREW_PREFIX:-$(brew --prefix 2>/dev/null || echo /opt/homebrew)}"
PROV="$BREW_PREFIX/etc/grafana/provisioning/dashboards/grafana-local.yaml"

mkdir -p "$(dirname "$PROV")" "$DIR/dashboards"

cat > "$PROV" <<YAML
apiVersion: 1
providers:
  - name: grafana-local-dashboards
    orgId: 1
    folder: AI Assistant
    type: file
    disableDeletion: true
    allowUiUpdates: false
    options:
      path: $DIR/dashboards
YAML
echo "provider written: $PROV"

shopt -s nullglob
for f in "$DIR"/dashboards/*.json; do
  python3 -m json.tool "$f" >/dev/null
  echo "valid dashboard JSON: $(basename "$f")"
done

if [[ "${1:-}" != "--no-restart" ]]; then
  launchctl kickstart -k "gui/$(id -u)/local.grafana"
  echo "local.grafana restarted"
fi
