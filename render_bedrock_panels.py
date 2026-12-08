#!/usr/bin/env python3
"""Rebuild the cost panels in the AI usage dashboard.

Reads the rates file and rewrites three panels in
dashboards/claude-code-usage.json:

- Estimated cost (USD): total for the selected range, two tiers.
- Estimated cost over time (USD): cost per 5-minute window. Standard tier
  split by token type, long-context tier as one total.
- Models without rates: count of telemetry models that have no entry.

A dashboard variable `provider` (label anthropic_provider: bedrock,
firstParty, ...) filters every panel. Cost is priced per provider, so
Bedrock and direct API usage each use their own rates file. Rates apply
only to series with anthropic_custom_base_url="false"; usage through a
custom base URL (for example a local server) is not priced and shows up
in the Models without rates panel.

Run after editing a rates file, then run apply.sh.
"""
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent
# Local rates (git-ignored) win over the shared example. Rates differ per
# account and region, so the example is only a starting point.
RATES_LOCAL = ROOT / "pricing" / "bedrock-rates.json"
RATES_EXAMPLE = ROOT / "pricing" / "bedrock-rates.example.json"
RATES = RATES_LOCAL if RATES_LOCAL.exists() else RATES_EXAMPLE
DASH = ROOT / "dashboards" / "claude-code-usage.json"
METRIC = "claude_code_token_usage_tokens_total"
TYPES = ["input", "output", "cacheCreation", "cacheRead"]
DS = {"type": "prometheus", "uid": "${datasource}"}


RATE_FILES = [
    (RATES, "bedrock"),
    (ROOT / "pricing" / "anthropic-rates.json", "firstParty"),
]


def load_models():
    """List of (model, provider, spec). Telemetry labels each series with
    anthropic_provider, and the same model id can appear under both
    providers at different prices, so rates are matched on both labels."""
    out = []
    for path, default_provider in RATE_FILES:
        if not path.exists():
            continue
        data = json.loads(path.read_text())
        provider = data.get("provider", default_provider)
        out += [(name, provider, spec) for name, spec in data["models"].items()]
    return out


def sel(name, provider, typ=None):
    t = f',type="{typ}"' if typ else ""
    return (f'{{model="{name}",anthropic_provider="{provider}",'
            f'anthropic_custom_base_url="false"{t}}}')


def total_expr(models, tier):
    terms = []
    for name, provider, spec in models:
        for typ in TYPES:
            rate = spec[tier].get(typ)
            if rate is None:
                continue
            terms.append(
                f'(sum(max_over_time({METRIC}{sel(name, provider, typ)}'
                f"[$__range])) * {rate} or vector(0))"
            )
    return "(" + " + ".join(terms) + ") / 1000000" if terms else "vector(0)"


def window_expr(models, tier, only_type=None):
    """Cost per 5-minute window for one tier; optionally one token type."""
    terms = []
    for name, provider, spec in models:
        for typ in TYPES:
            if only_type is not None and typ != only_type:
                continue
            rate = spec[tier].get(typ)
            if rate is None:
                continue
            terms.append(
                f'(sum(increase({METRIC}{sel(name, provider, typ)}'
                f"[5m])) * {rate} or vector(0))"
            )
    return "(" + " + ".join(terms) + ") / 1000000" if terms else "vector(0)"


def unpriced_expr(models):
    """Count of (model, provider) pairs in telemetry with no rates entry."""
    pairs = " or ".join(
        f'{METRIC}{sel(name, provider)}' for name, provider, _ in models
    )
    by = "model, anthropic_provider"
    return (
        f"count(count by ({by}) ({METRIC}) unless on ({by}) "
        f"count by ({by}) ({pairs})) or vector(0)"
    )


def target(ref, expr, legend):
    return {"refId": ref, "datasource": DS, "expr": expr, "legendFormat": legend}


def _sess(t):
    """Per-session max of a token type over the selected range."""
    return f'sum by (session_id) (max_over_time({METRIC}{{type="{t}"}}[$__range]))'


def add_session_health(panels, by_title):
    """Per-session cache health table and outlier stats.

    Rules of thumb written into the panel descriptions:
    - Hit ratio at or above 90% is healthy. 80-90% is worth checking. Below
      80% usually means the prompt prefix keeps changing (model, effort, tool
      or MCP changes) or the session keeps going cold after breaks.
    - Cache writes should stay small next to cache reads in a steady session.
    - A session whose cache reads exceed 3x the median session is an outlier,
      usually a session that ran too long.
    """
    reads, creates, inputs = _sess("cacheRead"), _sess("cacheCreation"), _sess("input")
    ratio = f"{reads} / ({reads} + {creates} + {inputs})"
    next_id = max(p["id"] for p in panels) + 1

    if "Cache health by session" not in by_title:
        panels.append({
            "id": next_id,
            "title": "Cache health by session",
            "type": "table",
            "datasource": DS,
            "gridPos": {"x": 0, "y": 32, "w": 24, "h": 9},
            "targets": [
                {**target("A", reads, "reads"), "instant": True, "format": "table"},
                {**target("B", creates, "writes"), "instant": True, "format": "table"},
                {**target("C", ratio, "hit"), "instant": True, "format": "table"},
            ],
            "transformations": [
                {"id": "merge", "options": {}},
                {"id": "organize", "options": {
                    "excludeByName": {"Time": True},
                    "renameByName": {
                        "session_id": "Session",
                        "Value #A": "Cache reads",
                        "Value #B": "Cache writes",
                        "Value #C": "Hit ratio",
                    }}},
            ],
            "fieldConfig": {
                "defaults": {"decimals": 2},
                "overrides": [
                    {"matcher": {"id": "byName", "options": "Hit ratio"},
                     "properties": [
                         {"id": "unit", "value": "percentunit"},
                         {"id": "custom.cellOptions", "value": {"type": "color-background"}},
                         {"id": "thresholds", "value": {"mode": "absolute", "steps": [
                             {"color": "red", "value": None},
                             {"color": "orange", "value": 0.8},
                             {"color": "green", "value": 0.9}]}},
                     ]},
                    {"matcher": {"id": "byName", "options": "Cache reads"},
                     "properties": [{"id": "unit", "value": "short"}]},
                    {"matcher": {"id": "byName", "options": "Cache writes"},
                     "properties": [{"id": "unit", "value": "short"}]},
                ],
            },
            "options": {"showHeader": True, "sortBy": [{"displayName": "Cache reads", "desc": True}]},
            "description": (
                "One row per session in the selected range. Hit ratio = cache "
                "reads / (cache reads + cache writes + input). Rules of thumb: "
                "90% or more is healthy; 80-90% is worth checking; below 80% means "
                "the prompt prefix keeps changing (model, effort, tool or MCP "
                "changes) or the session goes cold after breaks. Cache writes "
                "should stay small next to cache reads in a steady session."
            ),
        })
        next_id += 1

    if "Outlier sessions" not in by_title:
        reads_vec = reads
        panels.append({
            "id": next_id,
            "title": "Outlier sessions",
            "type": "stat",
            "datasource": DS,
            "gridPos": {"x": 0, "y": 41, "w": 8, "h": 4},
            "targets": [target("A", f"count({reads_vec} > 3 * quantile(0.5, {reads_vec})) or vector(0)", "outliers")],
            "fieldConfig": {"defaults": {"unit": "short", "decimals": 0,
                                         "thresholds": {"mode": "absolute", "steps": [
                                             {"color": "green", "value": None},
                                             {"color": "red", "value": 1}]}},
                            "overrides": []},
            "options": {"colorMode": "background", "graphMode": "none"},
            "description": (
                "Sessions whose cache reads are more than 3x the median session in "
                "the selected range. Usually a session that ran too long. Start a "
                "new session at the next task boundary, or compact earlier."
            ),
        })
        next_id += 1

    if "Hit ratio (all sessions)" not in by_title:
        overall = (f"sum(max_over_time({METRIC}{{type=\"cacheRead\"}}[$__range])) / "
                   f"(sum(max_over_time({METRIC}{{type=\"cacheRead\"}}[$__range])) + "
                   f"sum(max_over_time({METRIC}{{type=\"cacheCreation\"}}[$__range])) + "
                   f"sum(max_over_time({METRIC}{{type=\"input\"}}[$__range])))")
        panels.append({
            "id": next_id,
            "title": "Hit ratio (all sessions)",
            "type": "stat",
            "datasource": DS,
            "gridPos": {"x": 8, "y": 41, "w": 8, "h": 4},
            "targets": [target("A", overall, "hit ratio")],
            "fieldConfig": {"defaults": {"unit": "percentunit", "decimals": 1,
                                         "thresholds": {"mode": "absolute", "steps": [
                                             {"color": "red", "value": None},
                                             {"color": "orange", "value": 0.8},
                                             {"color": "green", "value": 0.9}]}},
                            "overrides": []},
            "options": {"colorMode": "background", "graphMode": "none"},
            "description": (
                "Cache reads / all input-side tokens across the selected range. "
                "Rules of thumb: 90% or more is healthy, 80-90% is worth checking, "
                "below 80% the prompt prefix is changing too often."
            ),
        })


RENAMES = {
    "Bedrock cost (USD)": "Estimated cost (USD)",
    "Bedrock cost over time (USD)": "Estimated cost over time (USD)",
}
PROVIDER_FILTER = 'anthropic_provider=~"$provider"'
SELECTOR = re.compile(r"\b(claude_code_\w+_total)(\{[^}]*\})?")


def add_provider_filter(expr):
    """Add the provider variable to every claude_code_* selector."""
    def fix(m):
        name, body = m.group(1), m.group(2)
        if body and PROVIDER_FILTER in body:
            return m.group(0)
        inner = body[1:-1] + "," if body else ""
        return f"{name}{{{inner}{PROVIDER_FILTER}}}"
    return SELECTOR.sub(fix, expr)


def provider_variable():
    return {
        "name": "provider",
        "label": "Provider",
        "type": "query",
        "datasource": DS,
        "query": {"query": f"label_values({METRIC}, anthropic_provider)",
                  "refId": "provider"},
        "definition": f"label_values({METRIC}, anthropic_provider)",
        "refresh": 2,
        "sort": 1,
        "multi": True,
        "includeAll": True,
        "allValue": ".*",
        "current": {"selected": True, "text": ["All"], "value": ["$__all"]},
        "options": [],
        "hide": 0,
        "skipUrlSync": False,
    }


def main():
    models = load_models()
    dash = json.loads(DASH.read_text())
    panels = dash["panels"]
    for panel in panels:
        panel["title"] = RENAMES.get(panel["title"], panel["title"])
    by_title = {p["title"]: p for p in panels}

    cost = by_title["Estimated cost (USD)"]
    cost["targets"] = [
        target("A", total_expr(models, "standard"), "prompts up to 100K"),
        target("B", total_expr(models, "longContext"), "prompts over 100K"),
    ]
    cost["description"] = (
        "Estimated cost for the selected range and providers, from token counts x "
        "the rates in pricing/*-rates.json (Bedrock and direct API each have "
        "their own). "
        "Estimate only, not a bill. Two totals: "
        "prompts up to 100K tokens at standard rates, and all prompts at "
        "long-context rates. The real bill falls between them. Models without "
        "rates are not counted; see the Models without rates panel."
    )

    # Standard tier is split by token type, because Bedrock prices cache
    # writes, cache reads, input and output differently. One line per type
    # keeps a cache-heavy hour from looking like an input-heavy one.
    type_labels = {"input": "input", "output": "output",
                   "cacheCreation": "cache writes", "cacheRead": "cache reads"}
    over_time = by_title["Estimated cost over time (USD)"]
    over_time["targets"] = [
        target(chr(ord("A") + i),
               window_expr(models, "standard", typ),
               f"up to 100K: {type_labels[typ]}")
        for i, typ in enumerate(TYPES)
    ] + [
        target(chr(ord("A") + len(TYPES)),
               window_expr(models, "longContext"),
               "over 100K (all types)"),
    ]
    over_time["description"] = (
        "Estimated cost per 5-minute window for the selected providers, from "
        "token counts x the pricing/*-rates.json rates. Prompts up to 100K tokens are "
        "split by token type (input, output, cache writes, cache reads), "
        "because each type has its own rate. Prompts over 100K tokens are "
        "one line at long-context rates. Estimate only, not a bill."
    )

    add_session_health(panels, by_title)

    if "Models without rates" in by_title:
        by_title["Models without rates"]["targets"] = [
            target("A", unpriced_expr(models), "models")]
    else:
        new_id = max(p["id"] for p in panels) + 1
        panels.append({
            "id": new_id,
            "title": "Models without rates",
            "type": "stat",
            "datasource": DS,
            "gridPos": {"x": 12, "y": 24, "w": 12, "h": 4},
            "targets": [target("A", unpriced_expr(models), "models")],
            "fieldConfig": {"defaults": {"unit": "short", "decimals": 0,
                                         "thresholds": {"mode": "absolute",
                                                        "steps": [
                                                            {"color": "green", "value": None},
                                                            {"color": "red", "value": 1}]}},
                            "overrides": []},
            "options": {"colorMode": "background", "graphMode": "none"},
            "description": (
                "Number of telemetry (model, provider) pairs with no entry in "
                "the pricing/*-rates.json files. Above 0 means the cost "
                "cost panels miss some usage. Add the model's rates, then run "
                "render_bedrock_panels.py."
            ),
        })

    for panel in panels:
        for t in panel.get("targets", []):
            t["expr"] = add_provider_filter(t["expr"])
    tmpl = dash.setdefault("templating", {}).setdefault("list", [])
    if not any(v["name"] == "provider" for v in tmpl):
        tmpl.append(provider_variable())

    DASH.write_text(json.dumps(dash, indent=2, ensure_ascii=False) + "\n")
    print("rates files:", ", ".join(str(p.relative_to(ROOT)) for p, _ in RATE_FILES if p.exists()))
    print("priced models:", ", ".join(f"{n} ({p})" for n, p, _ in models))
    print("dashboard updated:", DASH.name)


if __name__ == "__main__":
    main()
