#!/usr/bin/env python3
"""Rebuild the Bedrock cost panels in the AI usage dashboard.

Reads the rates file and rewrites three panels in
dashboards/claude-code-usage.json:

- Bedrock cost (USD): total for the selected range, two tiers.
- Bedrock cost over time (USD): cost per 5-minute window. Standard tier
  split by token type, long-context tier as one total.
- Models without rates: count of telemetry models that have no entry.

Run after editing the rates file, then run apply.sh.
"""
import json
import pathlib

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


def load_models():
    return json.loads(RATES.read_text())["models"]


def total_expr(models, tier):
    terms = []
    for name, spec in models.items():
        for typ in TYPES:
            rate = spec[tier].get(typ)
            if rate is None:
                continue
            terms.append(
                f'sum(max_over_time({METRIC}{{model="{name}",type="{typ}"}}'
                f"[$__range])) * {rate}"
            )
    return "(" + " + ".join(terms) + ") / 1000000" if terms else "vector(0)"


def window_expr(models, tier, only_type=None):
    """Cost per 5-minute window for one tier; optionally one token type."""
    terms = []
    for name, spec in models.items():
        for typ in TYPES:
            if only_type is not None and typ != only_type:
                continue
            rate = spec[tier].get(typ)
            if rate is None:
                continue
            terms.append(
                f'sum(increase({METRIC}{{model="{name}",type="{typ}"}}'
                f"[5m])) * {rate}"
            )
    return "(" + " + ".join(terms) + ") / 1000000" if terms else "vector(0)"


def unpriced_expr(models):
    priced = "|".join(models)
    return (
        f"count(count by (model) ({METRIC}) unless on (model) "
        f'count by (model) ({METRIC}{{model=~"{priced}"}})) or vector(0)'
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


def main():
    models = load_models()
    dash = json.loads(DASH.read_text())
    panels = dash["panels"]
    by_title = {p["title"]: p for p in panels}

    cost = by_title["Bedrock cost (USD)"]
    cost["targets"] = [
        target("A", total_expr(models, "standard"), "prompts up to 100K"),
        target("B", total_expr(models, "longContext"), "prompts over 100K"),
    ]
    cost["description"] = (
        "Estimated Bedrock cost for the selected range, from token counts x "
        "the rates in pricing/bedrock-rates.json (local copy of the example). "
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
    over_time = by_title["Bedrock cost over time (USD)"]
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
        "Estimated Bedrock cost per 5-minute window, from token counts x the "
        "rates in pricing/bedrock-rates.json. Prompts up to 100K tokens are "
        "split by token type (input, output, cache writes, cache reads), "
        "because each type has its own rate. Prompts over 100K tokens are "
        "one line at long-context rates. Estimate only, not a bill."
    )

    add_session_health(panels, by_title)

    if "Models without rates" not in by_title:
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
                "Number of telemetry models that have no entry in "
                "pricing/bedrock-rates.json. Above 0 means the Bedrock "
                "cost panels miss some usage. Add the model's rates, then run "
                "render_bedrock_panels.py."
            ),
        })

    DASH.write_text(json.dumps(dash, indent=2, ensure_ascii=False) + "\n")
    print("rates file:", RATES.relative_to(ROOT))
    print("priced models:", ", ".join(models))
    print("dashboard updated:", DASH.name)


if __name__ == "__main__":
    main()
