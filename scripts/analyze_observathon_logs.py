from __future__ import annotations

import argparse
import base64
import glob
import json
import os
from collections import Counter


def iter_jsonl(path):
    if not path or not os.path.exists(path):
        return
    with open(path, "r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except json.JSONDecodeError:
                continue


def iter_paths(paths):
    for path in paths:
        matches = glob.glob(path)
        if matches:
            for match in matches:
                if os.path.isdir(match):
                    for name in glob.glob(os.path.join(match, "*.log")):
                        yield name
                else:
                    yield match
        elif os.path.isdir(path):
            for name in glob.glob(os.path.join(path, "*.log")):
                yield name
        else:
            yield path


def decode_sealed_errors(run_doc):
    sealed = run_doc.get("sealed") if isinstance(run_doc, dict) else None
    if not isinstance(sealed, dict) or not sealed.get("data"):
        return []
    try:
        raw = base64.b64decode(str(sealed["data"]))
        payload = json.loads(raw.decode("utf-8"))
    except Exception:
        return []
    errors = []
    if isinstance(payload, list):
        for item in payload:
            if isinstance(item, dict) and item.get("error"):
                errors.append(str(item["error"]))
    elif isinstance(payload, dict) and payload.get("error"):
        errors.append(str(payload["error"]))
    return errors


def iter_run_output(path):
    if not path or not os.path.exists(path):
        return None, []
    try:
        with open(path, "r", encoding="utf-8") as handle:
            doc = json.load(handle)
    except Exception:
        return None, []
    if not isinstance(doc, dict) or not isinstance(doc.get("results"), list):
        return None, []
    return doc["results"], decode_sealed_errors(doc)


def percentile(values, pct):
    values = sorted(v for v in values if isinstance(v, (int, float)))
    if not values:
        return None
    index = int(round((len(values) - 1) * pct))
    return values[index]


def as_data(event):
    if isinstance(event.get("data"), dict):
        data = dict(event["data"])
        for key in ("event", "timestamp", "correlation_id"):
            if key in event and key not in data:
                data[key] = event[key]
        return data
    return event


def add_usage(total, usage):
    if not isinstance(usage, dict):
        return
    for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
        try:
            total[key] += int(usage.get(key, 0) or 0)
        except (TypeError, ValueError):
            pass


def add_error(errors, value):
    if value is None:
        return
    text = str(value).strip()
    if text and text not in errors:
        errors.append(text)


def analyze(paths):
    status = Counter()
    tools = Counter()
    faults = Counter()
    cache = Counter()
    retry_count = 0
    sanitized = 0
    pii_redacted = 0
    latency = []
    wall = []
    usage = Counter()
    cost = 0.0
    rows = 0
    representative_errors = []
    saw_run_output = False

    def add_run_output(path):
        nonlocal rows, saw_run_output
        run_rows, sealed_errors = iter_run_output(path)
        if run_rows is None:
            return False
        saw_run_output = True
        for item in run_rows:
            if not isinstance(item, dict):
                continue
            rows += 1
            if item.get("status"):
                status[str(item.get("status"))] += 1
            if item.get("answer") is None or item.get("answer") == "":
                if item.get("status") in ("empty", "no_action"):
                    faults[str(item.get("status"))] += 1
            add_error(representative_errors, item.get("error") or item.get("message"))
        for error in sealed_errors:
            add_error(representative_errors, error)
        return True

    for path in iter_paths(paths):
        if add_run_output(path):
            continue

        for event in iter_jsonl(path) or ():
            rows += 1
            data = as_data(event)
            if data.get("status"):
                status[str(data.get("status"))] += 1
            add_error(representative_errors, data.get("error") or data.get("message") or data.get("exception"))
            if data.get("reported_latency_ms") is not None:
                latency.append(data.get("reported_latency_ms"))
            elif data.get("latency_ms") is not None:
                latency.append(data.get("latency_ms"))
            if data.get("wall_ms") is not None:
                wall.append(data.get("wall_ms"))
            retry_count += int(data.get("retry_count") or data.get("wrapper_retry_count") or 0)
            if data.get("sanitized") or data.get("wrapper_sanitized"):
                sanitized += 1
            if data.get("pii_redacted") or data.get("wrapper_pii_redacted") or data.get("pii_in_answer"):
                pii_redacted += 1
            if data.get("cache"):
                cache[str(data.get("cache"))] += 1
            if data.get("cache_hit") is True:
                cache["hit"] += 1
            elif data.get("cache_hit") is False:
                cache["miss"] += 1
            add_usage(usage, data.get("usage"))
            for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
                if data.get(key) is not None:
                    usage[key] += int(data.get(key) or 0)
            try:
                cost += float(data.get("estimated_cost_usd") or data.get("cost_usd") or 0)
            except (TypeError, ValueError):
                pass
            for tool in data.get("tools_used") or data.get("tools") or []:
                tools[str(tool)] += 1
            for hint in data.get("fault_hints") or []:
                faults[str(hint)] += 1

    if rows == 0 and not saw_run_output and os.path.exists("run_output.json"):
        add_run_output("run_output.json")

    return {
        "rows": rows,
        "status_counts": dict(status),
        "wrapper_error_count": status.get("wrapper_error", 0),
        "ok_count": status.get("ok", 0),
        "empty_count": status.get("empty", 0),
        "no_action_count": status.get("no_action", 0),
        "loop_count": status.get("loop", 0),
        "max_steps_count": status.get("max_steps", 0),
        "latency_ms": {"p50": percentile(latency, 0.50), "p95": percentile(latency, 0.95)},
        "wall_ms": {"p50": percentile(wall, 0.50), "p95": percentile(wall, 0.95)},
        "token_usage": dict(usage),
        "estimated_cost_usd": round(cost, 8),
        "retry_count": retry_count,
        "cache_counts": dict(cache),
        "tool_usage": dict(tools),
        "sanitization_count": sanitized,
        "pii_redaction_count": pii_redacted,
        "fault_signals": dict(faults),
        "representative_errors": representative_errors[:10],
    }


def main():
    parser = argparse.ArgumentParser(description="Summarize Observathon wrapper traces/logs.")
    parser.add_argument("paths", nargs="*", default=["traces/traces.jsonl"], help="JSONL log or trace files")
    args = parser.parse_args()
    print(json.dumps(analyze(args.paths), ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
