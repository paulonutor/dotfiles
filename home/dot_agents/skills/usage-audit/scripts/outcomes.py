"""Optional, content-free pilot and billing ledgers."""
import hashlib
import json
import math
import re
from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal
from pathlib import Path


TIERS = {"deterministic", "economy_external", "economy_subscription", "standard", "premium"}
DEFAULT_TIERS = {
    "claude-haiku-5-5":"economy_subscription", "gpt-6-luna":"economy_subscription",
    "gpt-5.6-luna":"economy_subscription", "gpt-6.1-terra":"economy_subscription",
    "gpt-5.6-terra":"economy_subscription", "claude-sonnet-5-5":"standard",
    "gpt-6.1-sol":"standard", "gpt-6.2-sol":"standard", "gpt-5.6-sol":"standard",
    "claude-opus-5-5":"premium", "claude-fable-5-2":"premium",
    "gpt-6.2-astra":"premium", "gpt-6.3-astra":"premium",
}
PUBLIC_ARMS = {"native", "external"}
PUBLIC_PROVIDERS = {"openrouter", "deepseek", "deepinfra", "nanogpt", "omniroute"}
SAFE_LABEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,95}")
TASK_NUMBERS = {
    "seconds":"number", "rework_count":"int", "processed_tokens":"int",
    "initial_context_tokens":"int", "peak_context_tokens":"int",
    "premium_quota_delta_pp":"percentage",
}


def tier_mapping(path):
    if path is None:
        return DEFAULT_TIERS.copy()
    mapping = json.loads(path.read_text())
    if not isinstance(mapping, dict) or any(
        not SAFE_LABEL.fullmatch(k) or v not in TIERS for k, v in mapping.items()
    ):
        raise ValueError("Invalid explicit model-tier mapping")
    return DEFAULT_TIERS | mapping


def records(path, required, optional):
    with path.open() as stream:
        for i, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
                if not isinstance(row, dict) or required - row.keys() or row.keys() - required - optional:
                    raise ValueError
            except ValueError:
                raise ValueError(f"Invalid ledger record at line {i}") from None
            yield row


def stamp(value):
    try:
        dt = datetime.fromisoformat(value)
        if dt.tzinfo is None:
            raise ValueError
        return round(dt.timestamp()*1000)
    except (ValueError,TypeError):
        raise ValueError("Ledger timestamps require an explicit time zone") from None


def label(value):
    if not isinstance(value, str) or not SAFE_LABEL.fullmatch(value):
        raise ValueError("Expected a bounded identifier in the ledger")
    return value


def public_label(kind, value, allowed):
    if value in allowed:
        return value
    digest = hashlib.sha256(f"usage-audit:{kind}:{value}".encode()).hexdigest()[:16]
    return f"{kind}-{digest}"


def number(value, kind):
    if value is None:
        return None
    if type(value) not in (int,float) or not math.isfinite(value) or value < 0:
        raise ValueError("Ledger number must be finite and nonnegative")
    if (kind == "int" and type(value) is not int) or (kind == "percentage" and value > 100):
        raise ValueError("Ledger number outside declared metric range")
    return value


def result_flag(value):
    if value is not None and type(value) is not bool:
        raise ValueError("Ledger outcome must be true, false or null")
    return value


def task_metrics(path, start, end, stats):
    if path is None:
        return {"available":False}
    selected = defaultdict(list)
    unique = {}
    required = {"task_id","arm","finished_at","tier","accepted"}
    for row in records(path, required, set(TASK_NUMBERS) | {"escalated"}):
        key = (label(row["task_id"]), label(row["arm"]))
        t = stamp(row["finished_at"])
        if row["tier"] not in TIERS:
            raise ValueError("Unknown task tier")
        result_flag(row["accepted"])
        result_flag(row.get("escalated"))
        for k, kind in TASK_NUMBERS.items():
            number(row.get(k),kind)
        if key in unique:
            if unique[key] != row:
                raise ValueError("Conflicting outcomes for one task and arm")
            continue
        unique[key] = row
        if start <= t < end:
            selected[public_label("arm", key[1], PUBLIC_ARMS)].append(row)
    arms = {}
    for arm, rows in selected.items():
        accepted = [r for r in rows if r["accepted"] is True]
        measured = [r for r in rows if r["accepted"] is not None]
        escalation = [r["escalated"] for r in rows if r.get("escalated") is not None]
        arms[arm] = {
            "tasks":len(rows), "tier_counts":Counter(r["tier"] for r in rows),
            "acceptance_observed":len(measured), "accepted":len(accepted),
            "escalation_observed":len(escalation), "escalations":sum(escalation),
            "all_task_metrics":{k:stats([r[k] for r in rows if r.get(k) is not None]) for k in TASK_NUMBERS},
            "accepted_task_metrics":{k:stats([r[k] for r in accepted if r.get(k) is not None]) for k in TASK_NUMBERS},
        }
    represented = defaultdict(set)
    for arm, rows in selected.items():
        for r in rows:
            if r["accepted"] is not None:
                represented[r["task_id"]].add(arm)
    return {"available":bool(selected), "status":"in_window_records" if selected else "no_in_window_records",
            "tasks_with_two_or_more_scored_arms":sum(len(v)>=2 for v in represented.values()),
            "by_arm":arms}


def external_spend(path, start, end):
    if path is None:
        return {"available":False, "measured_usd":None}
    totals, unique = defaultdict(Decimal), {}
    required = {"provider","charge_id","billed_at","usd"}
    for row in records(path, required, {"arm"}):
        key = (label(row["provider"]), label(row["charge_id"]))
        t = stamp(row["billed_at"])
        usd = number(row["usd"],"number")
        if usd is None:
            raise ValueError("External billing requires a numeric USD amount")
        arm = label(row["arm"]) if "arm" in row else None
        parsed = (t,usd,arm)
        if key in unique:
            if unique[key] != parsed:
                raise ValueError("Conflicting amounts for one provider charge ID")
            continue
        unique[key] = parsed
        if start <= t < end:
            totals[key[0],arm] += Decimal(str(usd))
    providers, arms = defaultdict(Decimal), defaultdict(Decimal)
    for (provider,arm), value in totals.items():
        providers[public_label("provider", provider, PUBLIC_PROVIDERS)] += value
        if arm is not None:
            arms[public_label("arm", arm, PUBLIC_ARMS)] += value
    return {"available":bool(totals), "status":"in_window_records" if totals else "no_in_window_records",
            "measured_usd":float(sum(totals.values())) if totals else None,
            "unique_in_window_charges":sum(start <= t < end for t,_,_ in unique.values()),
            "by_provider_usd":{k:float(v) for k,v in providers.items()},
            "explicitly_attributed_by_arm_usd":{k:float(v) for k,v in arms.items()}}


def write_report(path, data):
    w, total, context = data["window"], data["overall"], data["context"]
    tasks, spend = data["task_outcomes"], data["external_actual_spend"]
    lines = ["# Local usage report", "", f"{w['start_inclusive']} to {w['end_exclusive']} (UTC, end excluded).", "",
             f"Cache v{data['source_coverage']['cache_version']}. {total['records']:,} metered rows and "
             f"{total['sessions']:,} matched session IDs.",
             f"Processed tokens **{total['processed']:,}**. API equivalent **${total['estimated_api_usd']:,.2f}** "
             f"with {total['unpriced_records']:,} unpriced rows.", "",
             "| Provider / model tier | Processed | Cache read | Cache write |", "| --- | ---: | ---: | ---: |"]
    for key, v in data["by_provider_and_model_tier"].items():
        lines.append(f"| {key} | {v['processed']:,} | {v['tokens']['cache_read']:,} | {v['tokens']['cache_write']:,} |")
    lines.extend(["", "## Attribution and context", "",
                  "Session counts by observed role: " + ", ".join(f"{k} {v['sessions']}" for k,v in data["by_role"].items()) + "."])
    for key, title in (("first_observed","First observed prompt"),("pooled","Recorded request prompt"),
                       ("net_growth","Last minus first prompt per eligible session")):
        v = context[key]
        if v:
            lines.append(f"- {title} median {v['median']:,}, p95 {v['p95']:,}, n={v['n']:,}.")
    if context["observed_compactions"] is None:
        lines.append("- Compaction and tool activity unavailable in cache-only mode.")
    else:
        lines.append(f"- {context['observed_compactions']:,} observed compaction clusters, {context['compactions_with_neighbors']:,} with surrounding comparable usage.")
    lines.append(f"- {context['combined_model_call_rows_excluded']:,} cache rows combining several calls excluded from per-request context stats.")
    lines.extend(["","## Quota and outcomes",""])
    for provider, series in data["quota_history"].items():
        for s in series:
            lines.append(f"- {provider}, {s['window_minutes']} min: {s['reset_times_observed_at_100_percent']} distinct reset values sampled at saturation.")
    if not data["quota_history"]:
        lines.append("- Quota history unavailable.")
    if spend["available"]:
        lines.append(f"- Supplied external billing export: ${spend['measured_usd']:,.6f} across {spend['unique_in_window_charges']} charges.")
    else:
        lines.append("- Actual external spending unavailable without matching billing records.")
    for arm, v in tasks.get("by_arm",{}).items():
        lines.append(f"- {arm}: {v['accepted']}/{v['acceptance_observed']} scored tasks accepted, {v['escalations']}/{v['escalation_observed']} known escalations.")
    if not tasks["available"]:
        lines.append("- Task acceptance, time and rework unavailable without matching outcome records.")
    lines.extend(["","See usage-summary.json and sessions.csv for coverage, methods and matching."])
    Path(path).write_text("\n".join(lines)+"\n")
