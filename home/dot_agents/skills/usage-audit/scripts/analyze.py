#!/usr/bin/env python3
"""Build a content-free usage report from T3 v17/v18 and optional local ledgers."""
import argparse
import bisect
import csv
import hashlib
import json
import math
import re
import shlex
import shutil
import sqlite3
import statistics
import subprocess
from collections import Counter, defaultdict, deque
from contextlib import contextmanager, closing
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
from outcomes import external_spend, task_metrics, tier_mapping, write_report


CHANNELS = ("uncached", "cache_read", "cache_write", "output", "reasoning_subset")
Z = timezone.utc
ID = re.compile(r"[a-z0-9_][a-z0-9_.-]{0,95}", re.I)
TASK = {
    "review": r"(?:^|\b)(?:review|audit|cross-check|second opinion)(?:\b|$)",
    "verification": r"\b(?:verify|validate|validation|smoke|tests?|check)\b",
    "documentation": r"\b(?:docs|documentation|readme|write-up|handoff|runbook)\b",
    "exploration": r"\b(?:explore|exploration|research|inventory|investigate|survey)\b",
    "design": r"\b(?:design|architect|architecture|concept|plan|prototype)\b",
    "implementation": r"\b(?:build|implement|implementation|fix|repair|add|update|refactor|integrate|migration)\b",
}


def ms(raw):
    try:
        return round(datetime.fromisoformat(raw.replace("Z", "+00:00")).timestamp() * 1000)
    except (ValueError, TypeError, AttributeError):
        return None


def iso(t):
    return datetime.fromtimestamp(t / 1000, Z).isoformat() if t is not None else None


def load(path):
    with path.open() as stream:
        return json.load(stream)


def ident(x, default="unknown"):
    return x if isinstance(x, str) and ID.fullmatch(x) else default


def anon(kind, value):
    return kind + "-" + hashlib.sha256(f"local-agent-audit-v1:{kind}:{value}".encode()).hexdigest()[:16] if value else ""


def stats(values):
    if not values:
        return None
    x = sorted(values)
    return dict(n=len(x), mean=round(statistics.mean(x), 2), median=statistics.median(x),
                p90=x[math.ceil(.90 * len(x)) - 1], p95=x[math.ceil(.95 * len(x)) - 1], max=x[-1])


def dump(path, value):
    with path.open("w") as stream:
        json.dump(value, stream, indent=2, sort_keys=True)
        stream.write("\n")


def task_label(title, brief):
    # A title is preferred. A long prompt is never retained or emitted.
    title = title.lower()
    start = brief[:220].lower()
    for sample in (title, start):
        found = [(m.start(), order, label) for order, (label, pat) in enumerate(TASK.items())
                 if (m := re.search(pat, sample))]
        if found:
            return min(found)[2]
    return "unknown"


def query_db(path):
    P = "orchestration_v2_projection_"
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        threads = {}
        for tid, pid, at, by, lineage, title, source in db.execute(
            f"""SELECT thread_id,project_id,created_at,json_extract(payload_json,'$.createdBy'),
                 json_extract(payload_json,'$.lineage'),title,json_extract(payload_json,'$.creationSource')
                 FROM {P}threads"""
        ):
            threads[tid] = (pid, ms(at), by, json.loads(lineage), task_label(title or "", ""), source)
        native = defaultdict(set)
        for tid, nid in db.execute(f"""SELECT thread_id,json_extract(payload_json,'$.nativeThreadRef.nativeId')
                                      FROM {P}provider_threads"""):
            if nid:
                native[nid].add(tid)
        projects = dict(db.execute("SELECT project_id,workspace_root FROM projection_projects"))
        child = {}
        child_attempts = []
        for pid, cid, origin, provider, status, at, run, title, prompt in db.execute(
            f"""SELECT thread_id,child_thread_id,origin,provider,status,coalesce(started_at,updated_at),run_id,
               json_extract(payload_json,'$.title'),substr(json_extract(payload_json,'$.prompt'),1,220)
               FROM {P}subagents WHERE child_thread_id IS NOT NULL ORDER BY updated_at,subagent_id"""
        ):
            child[cid] = (pid, origin, provider, status, ms(at), run, task_label(title or "", prompt or ""))
            child_attempts.append((origin,status,ms(at)))
        runs = list(db.execute(f"""SELECT run_id,thread_id,provider,status,requested_at,
              json_extract(payload_json,'$.modelSelection.model'),
              json_extract(payload_json,'$.modelSelection.options') FROM {P}runs"""))
        transfers = list(db.execute(f"""SELECT type,status,updated_at,source_provider,target_provider
                                         FROM {P}context_transfers"""))
    return threads, native, projects, child, runs, transfers, child_attempts


def usage_rows(cache, home, start, end):
    grouped = {}
    diagnostics = Counter()
    coverage = defaultdict(Counter)
    cache_ids = defaultdict(set)
    for name, f in cache["files"].items():
        path = Path(name)
        provider = f["p"]
        present = path.is_file()
        cov = coverage[provider]
        cov["cache_paths"] += 1
        cov["paths_present" if present else "paths_missing"] += 1
        cov["scanner_malformed_all_dates"] += f["mr"]
        if present:
            stat = path.stat()
            cov["changed_since_cache"] += (stat.st_size != f["s"] or abs(stat.st_mtime * 1000 - f["m"]) > 1)
        for r in f["r"] + f["t"]:
            t, model, session, *rest = r
            if not start <= t < end:
                diagnostics["outside_window"] += 1
                continue
            sid = cache["sessions"][session] or str(path)
            amounts, key = rest[:5], rest[5]
            rate_model = r[11]
            entry = [t, sid, provider, cache["models"][model], amounts, r[9], r[10],
                     cache["models"][rate_model] if rate_model is not None else None,
                     r[13] if len(r) > 13 else 0, present, key, r[14] if len(r) > 14 else 1]
            cache_ids[sid].add(path)
            signature = (provider, key) if key else (provider, sid, t, model, tuple(amounts))
            if key is None:
                diagnostics["records_without_request_id"] += 1
            if signature not in grouped:
                grouped[signature] = entry
                continue
            old = grouped[signature]
            diagnostics["duplicate_keyed" if key else "duplicate_exact_no_id"] += 1
            diagnostics["keyed_cross_session" if key and sid != old[1] else "duplicates_other"] += 1
            # Keep original file ordering for attribution as the installed scanner does.
            old[4] = list(map(max, zip(old[4], amounts)))
            old[8] = max(old[8], entry[8])
            old[9] |= present
            old[11] = max(old[11], entry[11])
            if r[9] is not None:
                old[5] = max(old[5] or 0, r[9])
    return sorted(grouped.values(), key=lambda x: x[0]), diagnostics, coverage, cache_ids


def price(rates, entry):
    _, _, _, model, vals, reported, speed, rate_model, oneh, *_ = entry
    rate = rates.get(rate_model or model)
    if rate is None or "input_cost_per_token" not in rate or "output_cost_per_token" not in rate:
        return reported, None
    u, c, w, o, _ = vals
    oneh = min(w, oneh)
    p = sum(vals[:3])
    thresholds = [int(m[1]) for k in rate if (m := re.fullmatch(r"input_cost_per_token_above_(\d+)k_tokens", k))
                  and p > int(m[1]) * 1000]
    if len(entry) > 11 and entry[11] > 1 and thresholds:
        return reported, None
    suffix = f"_above_{max(thresholds)}k_tokens" if thresholds else ""
    inp = rate["input_cost_per_token"]
    out = rate["output_cost_per_token"]
    read = rate.get("cache_read_input_token_cost", inp)
    write = rate.get("cache_creation_input_token_cost", inp)
    write_hour = rate.get("cache_creation_input_token_cost_above_1hr", write)
    ti = rate.get("input_cost_per_token" + suffix, inp)
    if suffix:
        out = rate.get("output_cost_per_token" + suffix, out)
        factor = ti / inp if inp else 1
        write = rate.get("cache_creation_input_token_cost" + suffix, write * factor)
        write_hour = rate.get("cache_creation_input_token_cost_above_1hr" + suffix, write_hour * factor)
        read = rate.get("cache_read_input_token_cost" + suffix, read * factor)
    if speed != 0:
        # The installed snapshot contains only standard rows. Fail explicitly for a future unknown tier.
        return reported, None
    pieces = [u*ti, c*read, (w-oneh)*write + oneh*write_hour, o*out]
    if reported is not None and sum(pieces) > 0:
        pieces = [x * reported / sum(pieces) for x in pieces]
    return reported if reported is not None else sum(pieces), pieces


@contextmanager
def lines(path):
    if path.suffix == ".zst":
        if not shutil.which("zstd"):
            raise RuntimeError("zstd executable required for compressed transcript scan")
        with subprocess.Popen(["zstd", "-dcq", "--", str(path)], stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL) as proc:
            yield proc.stdout
            if proc.wait():
                raise RuntimeError("zstd decoding failed")
    else:
        with path.open("rb") as stream:
            yield stream


def bytes_size(value):
    if isinstance(value, str):
        return len(value.encode())
    if isinstance(value, list):
        # Exclude binary attachments from the text proxy; serialized length is tracked separately.
        return sum(bytes_size(x.get("text", "")) for x in value if isinstance(x, dict))
    return 0


def read_target(name, args, cwd):
    if name.lower() in {"read", "read_file"}:
        target = args.get("file_path") or args.get("path")
    elif name in {"exec_command", "Bash"}:
        cmd = args.get("cmd", args.get("command", ""))
        if any(c in cmd for c in "|;&\n><$`"):
            return None
        try:
            words = shlex.split(cmd)
        except ValueError:
            return None
        target = words[1] if len(words) == 2 and words[0] in {"cat", "head", "tail"} else None
    else:
        return None
    if isinstance(target, str) and target:
        return str(Path(args.get("workdir") or cwd or "/") / target)
    return None


def transcript_scan(home, cache_paths, start, end, aliases):
    codex_root, claude_root = home / ".codex", home / ".claude"
    groups = {"codex": set(), "claude": set()}
    for provider, roots in {
        "codex": [codex_root/"sessions", codex_root/"archived_sessions"],
        "claude": [claude_root/"projects"],
    }.items():
        for root in roots:
            groups[provider].update(root.rglob("*.jsonl"))
            groups[provider].update(root.rglob("*.jsonl.zst"))
    for path, provider in cache_paths.items():
        if path.is_file() and provider in groups:
            groups[provider].add(path)
    coverage, sessions, calls, outputs, compacts = defaultdict(Counter), {}, {}, {}, set()
    roles, unmatched_activity, prompt = {}, defaultdict(set), defaultdict(dict)
    ledger_candidates = defaultdict(list)
    for provider, paths in groups.items():
        for path in sorted(paths, key=lambda x: (x.suffix == ".zst", str(x))):
            cov = coverage[provider]
            cov["discovered"] += 1
            cov["compressed"] += path.suffix == ".zst"
            cov["outside_cache_paths"] += path not in cache_paths
            if path.stat().st_mtime * 1000 < start:
                cov["pre_window_mtime_skipped"] += 1
                continue
            if path.suffix == ".zst" and not shutil.which("zstd"):
                cov["compressed_skipped_missing_zstd"] += 1
                continue
            sid = path.name.removesuffix(".zst").removesuffix(".jsonl") if provider == "claude" else ""
            side_parent = path.parent.parent.name if provider == "claude" and path.parent.name == "subagents" else ""
            cwd, fork_time, model = "", None, ""
            try:
                with lines(path) as stream:
                    for raw in stream:
                        try:
                            record = json.loads(raw)
                        except (ValueError, UnicodeError):
                            cov["bad_json_lines"] += 1
                            continue
                        if not isinstance(record, dict):
                            continue
                        typ, t = record.get("type"), ms(record.get("timestamp"))
                        data = record.get("payload") or {}
                        if not isinstance(data, dict):
                            continue
                        if provider == "codex" and typ == "session_meta" and not sid:
                            sid = data.get("id", "")
                            cwd = data.get("cwd", "")
                            src = data.get("source")
                            native = (src.get("subagent") if isinstance(src, dict) else None)
                            spawned = native.get("thread_spawn") if isinstance(native, dict) else None
                            if isinstance(spawned, dict):
                                roles[sid] = ("provider_native", spawned.get("parent_thread_id", ""))
                            elif native:
                                roles[sid] = ("provider_native", "")
                            if data.get("forked_from_id") or (isinstance(spawned, dict) and spawned.get("parent_thread_id")):
                                fork_time = t
                            if sid and isinstance(data.get("base_instructions"), dict):
                                value = data["base_instructions"].get("text")
                                if isinstance(value, str):
                                    prompt[provider][sid] = len(value.encode())
                        elif provider == "codex" and typ == "turn_context":
                            model = data.get("model", model)
                        elif provider == "claude":
                            sid = record.get("sessionId") or sid
                            cwd = record.get("cwd") or cwd
                        if not sid or t is None or not start <= t < end or (fork_time and t < fork_time):
                            continue
                        # Sidechain tool artifacts can share their parent's sessionId.
                        owner = aliases.get(path, sid) if side_parent else sid
                        sessions.setdefault(owner, (provider, cwd))
                        if (provider == "codex" and typ == "token_usage_record") or (
                            provider == "claude" and typ == "assistant" and
                            isinstance(record.get("message"), dict) and record["message"].get("usage") and
                            record["message"].get("model") != "<synthetic>"
                        ):
                            unmatched_activity[owner].add(path)
                        if provider == "codex" and typ == "token_usage_record" and path not in cache_paths:
                            rid, usage = data.get("response_id"), data.get("usage")
                            if isinstance(rid, str) and rid and isinstance(usage, dict):
                                fields = ("input_tokens","cached_input_tokens","cache_write_input_tokens",
                                          "output_tokens","reasoning_output_tokens")
                                amounts = tuple(usage.get(k, 0) for k in fields)
                                if all(type(x) is int and x >= 0 for x in amounts):
                                    total, cached, written, output, reasoning = amounts
                                    if total >= cached+written and output >= reasoning and total+output > 0:
                                        ledger_candidates[rid].append((owner,t,model,(total-cached-written,cached,written,output,reasoning)))

                        if (typ == "compacted" or data.get("type") == "context_compacted" or
                            record.get("subtype") in {"compact_boundary", "microcompact_boundary"}):
                            kind = record.get("subtype") or "compaction"
                            compacts.add((owner, t, kind))
                        blocks = []
                        if provider == "codex" and typ == "response_item":
                            blocks = [data]
                        elif provider == "claude" and isinstance(record.get("message"), dict):
                            content = record["message"].get("content")
                            blocks = content if isinstance(content, list) else []
                        for item in blocks:
                            if not isinstance(item, dict):
                                continue
                            kind = item.get("type")
                            key = item.get("call_id") or item.get("tool_use_id") or item.get("id")
                            if not isinstance(key, str):
                                continue
                            if kind in {"function_call", "custom_tool_call", "tool_use"}:
                                args = item.get("input") or item.get("arguments") or {}
                                if isinstance(args, str) and args.startswith("{"):
                                    try:
                                        args = json.loads(args)
                                    except ValueError:
                                        args = {}
                                name = ident(item.get("name"))
                                target = read_target(name, args if isinstance(args, dict) else {}, cwd)
                                calls.setdefault((owner, key), (name, target, t))
                            elif kind in {"function_call_output", "custom_tool_call_output", "tool_result"}:
                                value = item.get("output", item.get("content"))
                                measure = (bytes_size(value), len(json.dumps(value, ensure_ascii=True).encode()), t,
                                           bool(item.get("is_error")))
                                old = outputs.get((owner, key))
                                if old is None or measure[1] > old[1]:
                                    outputs[(owner, key)] = measure
            except (OSError, RuntimeError):
                cov["file_read_errors"] += 1
    return coverage, sessions, calls, outputs, compacts, roles, unmatched_activity, prompt, ledger_candidates


def quota_history(home, start, end):
    result = {}
    folder = home / "Library/Application Support/com.steipete.codexbar/history"
    for provider in ("codex", "claude"):
        path = folder / (provider + ".json")
        if not path.is_file():
            continue
        data = load(path)
        result[provider] = []
        for account in data["accounts"].values():
            for series in account:
                if isinstance(series, dict):
                    records = series.get("entries", [])
                    stamps, saturated = [], set()
                    sampled_resets = set()
                    max_used = 0
                    for row in records:
                        if isinstance(row, dict):
                            t = ms(row.get("capturedAt"))
                            if t is None:
                                continue
                            stamps.append(t)
                            if start <= t < end and isinstance(row.get("usedPercent"), (int, float)):
                                used = row["usedPercent"]
                                reset = ms(row.get("resetsAt"))
                                max_used = max(max_used, used)
                                if reset is not None:
                                    sampled_resets.add(reset)
                                    if used >= 100:
                                        saturated.add(reset)
                    result[provider].append(dict(window_minutes=series.get("windowMinutes"),
                                                 all_samples=len(records),
                                                 usable_timestamp_samples=len(stamps),
                                                 in_window=sum(start <= t < end for t in stamps),
                                                 distinct_sampled_reset_times=len(sampled_resets),
                                                 reset_times_observed_at_100_percent=len(saturated),
                                                 max_sampled_percent=max_used,
                                                 earliest=iso(min(stamps, default=None)),
                                                 latest=iso(max(stamps, default=None))))
    return result


def summarize(rows, prices):
    sums = [sum(x[4][i] for x in rows) for i in range(len(CHANNELS))]
    costs = [prices[id(row)] for row in rows]
    cost_parts = [p for _, p in costs if p is not None]
    return dict(records=len(rows), model_calls=sum(row[11] if len(row)>11 else 1 for row in rows), sessions=len({x[1] for x in rows}),
                tokens=dict(zip(CHANNELS, sums)), input_context=sum(sums[:3]),
                processed=sum(sums[:4]), estimated_api_usd=round(sum(c for c, _ in costs if c is not None), 4),
                estimated_api_usd_by_channel=dict(zip(CHANNELS[:4], (round(sum(a), 4) for a in zip(*cost_parts)))),
                unpriced_records=sum(c is None for c, _ in costs),
                retained_cache_only_records=sum(not x[9] for x in rows))


def group_summary(rows, prices, key):
    groups = defaultdict(list)
    for row in rows:
        groups[key(row)].append(row)
    return {k: summarize(v, prices) for k, v in groups.items()}


def windows(rows, prices):
    queue = deque()
    running, scored = 0, []
    for row in rows:
        queue.append(row)
        running += sum(row[4][:4])
        while row[0] - queue[0][0] >= 5*3600*1000:
            running -= sum(queue.popleft()[4][:4])
        scored.append((running, row[0]))
    selected = []
    ordered_times = [r[0] for r in rows]
    for _, end in sorted(scored, reverse=True):
        if any(abs(end - t) < 5*3600*1000 for t in selected):
            continue
        selected.append(end)
        if len(selected) == 5:
            break
    return [dict(end_inclusive=iso(end), start_exclusive=iso(end - 5*3600*1000),
                 **summarize(rows[bisect.bisect_right(ordered_times, end-5*3600*1000):
                                  bisect.bisect_right(ordered_times, end)], prices))
            for end in selected]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, default=Path.home())
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--until", default=datetime.now(Z).isoformat())
    parser.add_argument("--days", type=int, choices=(7,14,30,90), default=7)
    parser.add_argument("--zone", default="Europe/Berlin")
    parser.add_argument("--skip-transcripts", action="store_true")
    parser.add_argument("--cache", type=Path, help="Override the detected T3 cache with a verified snapshot")
    parser.add_argument("--tier-map", type=Path)
    parser.add_argument("--outcome-ledger", type=Path)
    parser.add_argument("--external-billing", type=Path)
    args = parser.parse_args()
    home, out = args.home.resolve(), args.out
    t3 = home/".t3/userdata"
    end = ms(args.until)
    if end is None or args.days <= 0:
        parser.error("provide a valid ISO timestamp and positive day count")
    start = end - args.days * 86400000
    tz = ZoneInfo(args.zone)
    candidates = [t3/f"usage-scan-cache-v{v}.json" for v in (18,17)]
    cache_file = args.cache or next((p for p in candidates if p.is_file()), None)
    if cache_file is None:
        parser.error("no supported T3 v17/v18 usage cache was found")
    snapshot = cache_file.read_bytes()
    cache = json.loads(snapshot)
    if cache["version"] not in {17,18}:
        parser.error("expected a v17 or v18 usage cache")
    tiers = tier_mapping(args.tier_map)
    outcomes = task_metrics(args.outcome_ledger, start, end, stats)
    spend = external_spend(args.external_billing, start, end)
    rows, dedupe, coverage, cache_ids = usage_rows(cache, home, start, end)
    state = query_db(t3/"statev2.sqlite")
    threads, native, projects, child, runs, transfers, child_attempts = state
    rate_data = load(t3/"usage-model-rates.json")
    prices = {id(x): price(rate_data["document"], x) for x in rows}
    by_id = defaultdict(list)
    for row in rows:
        by_id[row[1]].append(row)
    paths = {Path(p): f["p"] for p, f in cache["files"].items()}
    reverse = defaultdict(list)
    for sid, files in cache_ids.items():
        for path in files:
            reverse[path].append(sid)
    aliases = {p: ids[0] for p, ids in reverse.items() if len(ids) == 1}
    scanned = ({}, {}, {}, {}, set(), {}, {}, {}, {}) if args.skip_transcripts else transcript_scan(home, paths, start, end, aliases)
    raw_cov, raw_sessions, calls, outputs, compaction, native_roles, raw_usage, prompt, ledger_candidates = scanned

    project_roots = sorted(((str(Path(root)), pid) for pid, root in projects.items() if root),
                           key=lambda x: -len(x[0]))

    def project_from_cwd(cwd):
        for root, pid in project_roots:
            if cwd == root or cwd.startswith(root + "/"):
                return pid
            worktrees = home/".t3/worktrees"/Path(root).name
            if cwd.startswith(str(worktrees) + "/"):
                return pid
        return None

    def trace(tid):
        visited = set()
        while tid in threads and tid not in visited:
            visited.add(tid)
            parent = child[tid][0] if tid in child else threads[tid][3].get("parentThreadId")
            if not parent:
                return tid, len(visited) - 1
            tid = parent
        return None, None

    calls_by_session, results_by_session, reads_by_session = Counter(), Counter(), defaultdict(Counter)
    roots_read = defaultdict(lambda: defaultdict(set))
    output_by_name = defaultdict(list)
    for (sid, key), (name, target, when) in calls.items():
        calls_by_session[sid] += 1
        if target:
            reads_by_session[sid][target] += 1
            if len(native.get(sid, ())) == 1 and (root := trace(next(iter(native[sid])))[0]):
                roots_read[root][target].add(sid)
    for (sid, key), (size, wire_size, _, error) in outputs.items():
        results_by_session[sid] += wire_size
        output_by_name[calls.get((sid, key), ("unattributed",))[0]].append((size, wire_size, error))
    compact_by_session = defaultdict(list)
    for sid, when, kind in compaction:
        # App/CLI may write a compacted envelope and an event close together.
        compact_by_session[sid].append((when, kind))
    compact_pairs = defaultdict(list)
    compact_counts = Counter()
    for sid, events in compact_by_session.items():
        events = sorted(events)
        last = -60000
        tr = [row for row in by_id.get(sid, []) if row[11] == 1]
        times = [r[0] for r in tr]
        for when, kind in events:
            if when - last < 2000:
                continue
            last = when
            compact_counts[sid] += 1
            i = bisect.bisect_left(times, when)
            if 0 < i < len(times) and when-times[i-1] <= 1800000 and times[i]-when <= 1800000:
                before = sum(tr[i-1][4][:3])
                after = sum(tr[i][4][:3])
                later = sum(tr[i+9][4][:3]) if i+9 < len(tr) and times[i+9]-when <= 7200000 else None
                compact_pairs[sid].append((before, after, later))

    def model_label(row):
        value = row[3]
        if re.fullmatch(r"(?:gpt-|claude-|codex-auto-review)[0-9a-z.-]*", value):
            return value
        return anon("model", value) or "unknown"

    session_rows = {}
    for sid, records in by_id.items():
        provider = records[0][2]
        native_ids = native.get(sid, set())
        tid = next(iter(native_ids)) if len(native_ids) == 1 else None
        thread = threads.get(tid)
        nested = [p for p in cache_ids[sid] if p.parent.name == "subagents"]
        role, parent, task, pid, depth, root = "unattributed", "", "unknown", None, None, None
        if thread:
            pid, _, creator, lineage, task, _ = thread
            root, depth = trace(tid)
            parent = lineage.get("parentThreadId")
            if tid in child:
                parent, role, _, _, _, _, classified = child[tid]
                task = classified if classified != "unknown" else task
            elif lineage.get("relationshipToParent") == "fork":
                role = "fork"
            elif creator == "user":
                role = "user_created"
            elif creator == "system":
                role = "imported_system"
            else:
                role = "agent_other"
        elif sid in native_roles:
            role, parent = native_roles[sid]
        elif nested and len(nested) == len(cache_ids[sid]):
            role = "claude_sidechain_only"
            parent = nested[0].parent.parent.name if len({p.parent.parent.name for p in nested}) == 1 else ""
        if not pid:
            pid = project_from_cwd(raw_sessions.get(sid, (None, ""))[1])
        if not pid:
            for path in sorted(cache_ids[sid]):
                if provider == "claude":
                    # Claude's directory encoding is lossy. Match only a known, exact root prefix.
                    for candidate_root, candidate_pid in project_roots:
                        root_key = candidate_root.replace("/", "-")
                        worktree_key = str(home/".t3/worktrees"/Path(candidate_root).name).replace("/", "-")
                        if root_key in path.parts or any(piece.startswith(worktree_key+"-t3-") for piece in path.parts):
                            pid = candidate_pid
                            break
                    if pid:
                        break
        s = summarize(records, prices)
        context = [sum(x[4][:3]) for x in records if x[11] == 1]
        details = stats(context) or {}
        session_rows[sid] = dict(
            session=anon("session", sid), provider=provider, project=anon("project", pid) or "unknown",
            app_thread=anon("thread", tid), root_thread=anon("thread", root),
            parent_app_thread=anon("thread", parent if parent in threads else None),
            parent_native_session=anon("session", parent if parent and parent not in threads else None),
            role=role, task_proxy=task, observed_thread_depth=depth,
            models="|".join(sorted({model_label(x) for x in records})),
            first_request=iso(records[0][0]), last_request=iso(records[-1][0]),
            usage_records=s["records"], model_calls=s["model_calls"], processed=s["processed"], **s["tokens"],
            estimated_api_usd=s["estimated_api_usd"], unpriced_records=s["unpriced_records"],
            retained_cache_only_records=s["retained_cache_only_records"],
            first_observed_context=context[0] if records[0][11] == 1 else None,
            last_context=context[-1] if records[-1][11] == 1 else None,
            net_context_growth=context[-1]-context[0] if records[0][11] == records[-1][11] == 1 else None,
            max_context=details.get("max"), mean_context=details.get("mean"), median_context=details.get("median"),
            p90_context=details.get("p90"), p95_context=details.get("p95"),
            transcript_observed=sid in raw_sessions, observed_tool_calls=calls_by_session[sid],
            observed_tool_result_json_bytes=results_by_session[sid],
            observed_repeat_read_calls=sum(n-1 for n in reads_by_session[sid].values()),
            observed_compactions=compact_counts[sid],
        )
    pairs = [p for v in compact_pairs.values() for p in v]
    day = lambda row: datetime.fromtimestamp(row[0]/1000, tz).date().isoformat()
    def week(row):
        y, w, _ = datetime.fromtimestamp(row[0]/1000, tz).isocalendar()
        return f"{y}-W{w:02d}"

    graph_threads = {tid: thread for tid, thread in threads.items() if thread[1] is not None and start <= thread[1] < end}
    children = {cid: v for cid, v in child.items() if v[4] is not None and start <= v[4] < end}
    root_runs = defaultdict(list)
    run_status = Counter()
    effort = Counter()
    provider_by_run = {r[0]:r[2] for r in runs}
    for run_id, tid, provider, status, requested, model, options in runs:
        if (stamp := ms(requested)) is None or not start <= stamp < end:
            continue
        run_status[status] += 1
        opts = {x.get("id"): x.get("value") for x in json.loads(options or "[]")}
        selected = ident(opts.get("reasoningEffort", opts.get("effort")))
        effort[f"{ident(provider)}/{ident(model)}/{selected}"] += 1
        root_runs[tid].append((stamp, status))
    retry_proxy = sum(s in {"failed", "interrupted"} and a <= b <= a+1800000
                      for r in root_runs.values()
                      for (a, s), (b, _) in zip(sorted(r), sorted(r)[1:]))
    review_groups = Counter((c[0], c[5]) for c in children.values() if c[6] == "review")
    chain_counts = Counter(trace(t)[1] for t in graph_threads)
    graph = dict(
        app_threads=len(graph_threads), creators=Counter(v[2] for v in graph_threads.values()),
        creation_sources=Counter(v[5] for v in graph_threads.values()),
        depths={str(k): v for k, v in chain_counts.items()},
        app_subagents_by_origin=Counter(x[1] for x in children.values()),
        raw_subagent_rows_by_origin=Counter(origin for origin,status,t in child_attempts if t is not None and start <= t < end),
        subagent_terminals=Counter(x[3] for x in children.values()),
        subagents_by_task_proxy=Counter(x[6] for x in children.values()),
        subagent_origin_and_child_driver=Counter(x[1]+"/"+x[2] for x in children.values()),
        cross_provider_app_children=sum(c[1] == "app_owned" and c[5] in provider_by_run and
                                        c[2] != provider_by_run[c[5]] for c in children.values()),
        children_without_parent_run=sum(c[5] not in provider_by_run for c in children.values()),
        run_status=run_status, run_effort=effort, probable_retries_30m=retry_proxy,
        parent_runs_with_multiple_review_children=sum(v > 1 for v in review_groups.values()),
        review_children_after_first_same_parent_run=sum(v-1 for v in review_groups.values()),
        transfers=Counter(f"{typ}/{status}" for typ, status, updated, _, _ in transfers if
                          (stamp := ms(updated)) is not None and start <= stamp < end),
    )
    tool_stats = {name: dict(result_count=len(v), text_bytes=stats([x[0] for x in v]),
                             serialized_json_bytes=stats([x[1] for x in v]),
                             total_text_bytes=sum(x[0] for x in v), recorded_error_flags=sum(x[2] for x in v))
                  for name, v in output_by_name.items()}
    weighted = group_summary([x for x in rows if session_rows[x[1]]["root_thread"]],
                             prices, lambda x: session_rows[x[1]]["root_thread"])
    def category(row):
        return "runtime_auto_review" if row[3] == "codex-auto-review" else session_rows[row[1]]["task_proxy"]

    known_codex_ids = set()
    known_codex_usage = set()
    for entry in rows:
        if entry[2] == "codex":
            known_codex_usage.add(tuple(entry[4]))
            key = entry[10]
            if key and key.startswith("["):
                parsed = json.loads(key)
                if len(parsed) == 3 and parsed[0] == "codex":
                    known_codex_ids.add(parsed[-1])
    supplement = Counter()
    supplement_sessions = set()
    supplement_by_coverage = defaultdict(Counter)
    supplement_times = []
    for rid, observations in ledger_candidates.items():
        supplement["explicit_response_ids_examined"] += 1
        if rid in known_codex_ids:
            supplement["matched_by_response_id"] += 1
        elif any(amounts in known_codex_usage for _,_,_,amounts in observations):
            supplement["possible_match_by_token_vector"] += 1
        elif len({v[-1] for v in observations}) != 1:
            supplement["conflicting_copies"] += 1
        else:
            sid,t,_,amounts = min(observations, key=lambda x:x[1])
            supplement_times.append(t)
            partition = supplement_by_coverage["session_in_cache" if sid in by_id else "session_outside_cache"]
            partition["records"] += 1
            partition["processed"] += sum(amounts[:4])
            supplement["additional_candidate_records"] += 1
            supplement["additional_candidate_processed_tokens"] += sum(amounts[:4])
            supplement_sessions.add(sid)
    supplement["additional_candidate_sessions"] = len(supplement_sessions)

    def model_tier(row):
        return tiers.get(f"{row[2]}/{row[3]}", tiers.get(row[3], "unclassified"))

    summary = dict(
        schema=2, task_outcomes=outcomes, external_actual_spend=spend,
        model_tier_policy="Observed model labels mapped by the default and optional overrides", window=dict(start_inclusive=iso(start), end_exclusive=iso(end), time_zone=args.zone),
        cache_sha256=hashlib.sha256(snapshot).hexdigest(),
        source_coverage=dict(cache_version=cache["version"], t3=coverage, retained_transcripts=raw_cov,
                             cache_scan_covered_since=[iso(x) for x in sorted(set(cache["coveredSince"].values()))],
                             observed_first=iso(rows[0][0]) if rows else None,
                             observed_last=iso(rows[-1][0]) if rows else None,
                             ambiguity_native_mapping=sum(len(native.get(sid, ())) > 1 for sid in by_id),
                             cached_sessions_with_observed_transcript=sum(sid in raw_sessions for sid in by_id),
                             outside_ledger_observed_usage_candidate_sessions=dict(Counter(
                                 raw_sessions.get(sid, ("unknown",))[0] for sid in raw_usage if sid not in by_id)),
                             session_ids_with_multiple_cache_paths=sum(len(v)>1 for v in cache_ids.values()),
                             mapped_sessions_with_claude_sidechain_path=sum(
                                 any(x.parent.name == "subagents" for x in v) and sid in native
                                 for sid,v in cache_ids.items()),
                             cached_sessions_without_observed_transcript=sum(sid not in raw_sessions for sid in by_id)),
        supplemental_codex_ledger=dict(
            **supplement, by_session_coverage=supplement_by_coverage,
            first_candidate=iso(min(supplement_times,default=None)),
            last_candidate=iso(max(supplement_times,default=None))), dedupe=dedupe, overall=summarize(rows, prices), graph=graph,
        by_provider=group_summary(rows, prices, lambda r:r[2]),
        by_model=group_summary(rows, prices, model_label),
        by_model_tier=group_summary(rows, prices, model_tier),
        by_provider_and_model_tier=group_summary(rows, prices, lambda r:r[2]+"/"+model_tier(r)),
        by_project=group_summary(rows, prices, lambda r:session_rows[r[1]]["project"]),
        by_role=group_summary(rows, prices, lambda r:session_rows[r[1]]["role"]),
        by_task_proxy=group_summary(rows, prices, category),
        by_model_and_task_proxy=group_summary(rows, prices, lambda r:model_label(r)+"/"+category(r)),
        by_day=group_summary(rows, prices, day), by_iso_week=group_summary(rows, prices, week),
        by_provider_day=group_summary(rows, prices, lambda r:r[2]+"/"+day(r)),
        five_hour_peaks={p:windows([r for r in rows if r[2] == p], prices) for p in sorted({r[2] for r in rows})},
        quota_history=quota_history(home, start, end),
        context=dict(
            pooled=stats([sum(x[4][:3]) for x in rows if x[11] == 1]),
            combined_model_call_rows_excluded=sum(x[11] != 1 for x in rows),
            by_provider={p:stats([sum(x[4][:3]) for x in rows if x[2] == p and x[11] == 1]) for p in sorted({r[2] for r in rows})},
            first_observed=stats([s["first_observed_context"] for s in session_rows.values() if s["first_observed_context"] is not None]),
            requests_per_session=stats([s["model_calls"] for s in session_rows.values()]),
            net_growth=stats([s["net_context_growth"] for s in session_rows.values() if s["net_context_growth"] is not None]),
            sessions_100_or_more_requests=sum(s["model_calls"] >= 100 for s in session_rows.values()),
            tool_count=Counter(v[0] for v in calls.values()), tools=tool_stats,
            result_text_bytes_above_32k=sum(x[0]-32768 for x in outputs.values() if x[0]>32768),
            result_count_above_32k=sum(x[0]>32768 for x in outputs.values()),
            repeat_reads_observed_all_transcripts=sum(n-1 for v in reads_by_session.values() for n in v.values()),
            transcript_tool_calls=len(calls), transcript_tool_results=len(outputs),
            text_bytes=stats([x[0] for x in outputs.values()]),
            serialized_json_bytes=stats([x[1] for x in outputs.values()]),
            repeated_read_calls=sum(s["observed_repeat_read_calls"] for s in session_rows.values()),
            cross_session_read_targets_in_root=sum(len(v)>1 for r in roots_read.values() for v in r.values()),
            cross_session_read_pairs_excess=sum(len(v)-1 for r in roots_read.values() for v in r.values()),
            codex_base_instructions_bytes=stats(list(prompt.get("codex", {}).values())),
            observed_compactions=None if args.skip_transcripts else sum(compact_counts.values()), compactions_with_neighbors=len(pairs),
            compaction_before=stats([p[0] for p in pairs]), compaction_after=stats([p[1] for p in pairs]),
            compaction_change=stats([p[1]-p[0] for p in pairs]),
            post_compaction_growth_at_request_10=stats([p[2]-p[1] for p in pairs if p[2] is not None]),
        ),
        top_sessions=sorted(session_rows.values(), key=lambda x:-x["processed"])[:15],
        top_workflows=[dict(root=k, **v) for k,v in sorted(weighted.items(), key=lambda item:-item[1]["processed"])[:15]],
        rates_fetched=iso(rate_data.get("fetchedAtMs")), skipped_transcripts=args.skip_transcripts,
    )
    out.mkdir(mode=0o700, parents=True, exist_ok=True)
    dump(out/"usage-summary.json", summary)
    write_report(out/"report.md", summary)
    with (out/"sessions.csv").open("w", newline="") as stream:
        if session_rows:
            writer = csv.DictWriter(stream, fieldnames=list(next(iter(session_rows.values()))))
            writer.writeheader()
            writer.writerows(sorted(session_rows.values(), key=lambda x:-x["processed"]))
    print(f'{len(rows):,} usage rows, {len(session_rows):,} sessions, {len(calls):,} observed calls')


if __name__ == "__main__":
    main()
