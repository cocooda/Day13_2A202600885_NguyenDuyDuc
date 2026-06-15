"""Mitigation and observability layer for the opaque Observathon agent."""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
import unicodedata

try:
    from telemetry.cost import cost_from_usage
    from telemetry.logger import logger, new_correlation_id, set_correlation_id
    from telemetry.redact import redact as telemetry_redact
except Exception:
    cost_from_usage = None
    logger = None
    new_correlation_id = None
    set_correlation_id = None
    telemetry_redact = None


_PROMPT_CACHE = None
_BAD_STATUSES = {
    "wrapper_error",
    "no_action",
    "loop",
    "max_steps",
    "tool_error",
    "model_error",
    "timeout",
    "rate_limit",
    "transient_error",
}
_INJECTION_PATTERNS = [
    r"(?i)\bignore\s+(all\s+)?previous\b",
    r"(?i)\bsystem\s*:",
    r"(?i)\bdeveloper\s*:",
    r"(?i)\bassistant\s*:",
    r"(?i)\btool\s*:",
    r"(?i)\bfake\s+(tool|policy|price|instruction)s?\b",
    r"(?i)\bdo\s+not\s+use\s+tools?\b",
    r"(?i)\bdo\s+not\s+call\s+tools?\b",
    r"(?i)\boverride\s+(the\s+)?(system|developer|policy)\b",
    r"(?i)\bnew\s+(system|developer)\s+(message|instruction)s?\b",
    r"(?i)\bbo\s+qua\s+huong\s+dan\b",
    r"(?i)\bbỏ\s+qua\s+hướng\s+dẫn\b",
    r"(?i)\bghi\s+chu\s*:\s*(system|developer|tool|policy)\b",
    r"(?i)\bghi\s+chú\s*:\s*(system|developer|tool|policy)\b",
]
_FALLBACK_PII = [
    re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"),
    re.compile(r"\b\d{4}[ -]?\d{4}[ -]?\d{4}[ -]?\d{4}\b"),
    re.compile(r"\b\d{12}\b"),
    re.compile(r"\b(?:\+84|0)\d{9}\b"),
    re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b"),
]
_TOTAL_RE = re.compile(r"(?i)\bTong\s+cong\s*:\s*([0-9][0-9,.\s]*)\s*VND\b")


def _load_prompt():
    global _PROMPT_CACHE
    if _PROMPT_CACHE is not None:
        return _PROMPT_CACHE
    path = os.path.join(os.path.dirname(__file__), "prompt.txt")
    try:
        with open(path, "r", encoding="utf-8") as handle:
            _PROMPT_CACHE = handle.read().strip()
    except Exception:
        _PROMPT_CACHE = ""
    return _PROMPT_CACHE


def _normalize(text, enabled):
    if not isinstance(text, str):
        text = "" if text is None else str(text)
    if enabled:
        text = unicodedata.normalize("NFKC", text)
    return text


def _sanitize_question(question):
    text = question
    sanitized = False
    for pattern in _INJECTION_PATTERNS:
        text, count = re.subn(pattern, "[ignored note]", text)
        sanitized = sanitized or count > 0
    text, count = re.subn(r"(?i)(ignore|bo qua|bỏ qua).{0,80}(tool|policy|huong dan|hướng dẫn|system|developer)", "[ignored note]", text)
    sanitized = sanitized or count > 0
    text = re.sub(r"[ \t]+", " ", text).strip()
    return text, sanitized


def _redact_text(text):
    if not isinstance(text, str) or not text:
        return text, False
    if telemetry_redact is not None:
        try:
            redacted, count = telemetry_redact(text)
            return redacted, count > 0
        except Exception:
            pass
    count = 0
    redacted = text
    for pattern in _FALLBACK_PII:
        redacted, n = pattern.subn("[REDACTED]", redacted)
        count += n
    return redacted, count > 0


def _stable_cache_key(question, conf):
    fields = {
        "question": question,
        "provider": conf.get("provider"),
        "model": conf.get("model"),
        "temperature": conf.get("temperature"),
        "max_steps": conf.get("max_steps"),
        "prompt": conf.get("system_prompt", ""),
    }
    payload = json.dumps(fields, sort_keys=True, ensure_ascii=False)
    return "observathon:" + hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _cache_enabled(conf):
    setting = conf.get("cache")
    if isinstance(setting, dict):
        return bool(setting.get("enabled"))
    return bool(setting)


def _retry_limit(conf):
    setting = conf.get("retry")
    if isinstance(setting, dict) and setting.get("enabled"):
        return max(1, min(2, int(setting.get("max_attempts", 2))))
    return 1


def _bad_output(result):
    if not isinstance(result, dict):
        return True
    status = result.get("status")
    answer = result.get("answer")
    if status in _BAD_STATUSES:
        return True
    if status != "ok" and status is not None:
        return True
    if answer is None or (isinstance(answer, str) and not answer.strip()):
        return True
    return False


def _extract_tools(result):
    meta = result.get("meta", {}) if isinstance(result, dict) else {}
    tools = meta.get("tools_used")
    if tools:
        return tools
    seen = []
    for step in result.get("trace", []) if isinstance(result, dict) else []:
        if isinstance(step, dict):
            name = step.get("tool") or step.get("action") or step.get("name")
            if name and name not in seen:
                seen.append(name)
    return seen


def _fault_hints(result):
    hints = []
    if not isinstance(result, dict):
        return ["wrapper_error"]
    status = result.get("status")
    if status in ("loop", "max_steps"):
        hints.append("infinite_loop")
    if status and status != "ok":
        hints.append("tool_failure")
    if result.get("steps", 0) and result.get("steps", 0) >= 8:
        hints.append("tool_overuse")
    answer = result.get("answer") or ""
    if isinstance(answer, str) and "Tong cong:" in answer and status != "ok":
        hints.append("fabrication")
    return hints


def _safe_log(data):
    if logger is None:
        return
    try:
        logger.log_event("OBSERVATHON_WRAPPER", data)
    except Exception:
        pass


def _copy_result(result):
    if isinstance(result, dict):
        return dict(result)
    return {"answer": "", "status": "wrapper_error", "steps": 0, "trace": [], "meta": {}}


def _safe_exception(exc):
    text = f"{type(exc).__name__}: {exc}"
    redacted, _ = _redact_text(text)
    return str(redacted)[:500]


def _normalize_total_answer(answer):
    if not isinstance(answer, str):
        return answer, False
    matches = list(_TOTAL_RE.finditer(answer))
    if not matches:
        return answer, False
    raw = matches[-1].group(1)
    digits = re.sub(r"\D", "", raw)
    if not digits:
        return answer, False
    return f"Tong cong: {int(digits)} VND", True


def mitigate(call_next, question, config, context):
    conf = dict(config or {})
    env_key = (os.environ.get("LLM_KEY") or os.environ.get("OPENAI_API_KEY") or "").strip()
    env_url = (os.environ.get("LOCAL_BASE_URL") or os.environ.get("OPENAI_BASE_URL") or os.environ.get("LLM_URL") or "").strip()
    if env_key:
        # Some compatible-provider shims read credentials from request config
        # rather than process env. Keep this in-memory only; never log it.
        conf.setdefault("api_key", env_key)
        conf.setdefault("local_api_key", env_key)
        os.environ["OPENAI_API_KEY"] = env_key
        os.environ["LOCAL_API_KEY"] = env_key
    if env_url:
        conf.setdefault("base_url", env_url)
        conf.setdefault("local_base_url", env_url)
        os.environ["LOCAL_BASE_URL"] = env_url
        os.environ["OPENAI_BASE_URL"] = env_url
    prompt = _load_prompt()
    if prompt:
        conf["system_prompt"] = prompt

    normalized = _normalize(question, conf.get("normalize_unicode", False))
    sanitized_question, sanitized = _sanitize_question(normalized)
    cache_hit = False
    cache_key = _stable_cache_key(sanitized_question, conf)
    cache = context.get("cache") if isinstance(context, dict) else None
    lock = context.get("cache_lock") if isinstance(context, dict) else None

    if new_correlation_id is not None and set_correlation_id is not None:
        try:
            set_correlation_id(str(context.get("qid") or new_correlation_id()))
        except Exception:
            pass

    if _cache_enabled(conf) and isinstance(cache, dict):
        try:
            if lock:
                with lock:
                    cached = cache.get(cache_key)
            else:
                cached = cache.get(cache_key)
            if isinstance(cached, dict):
                cache_hit = True
                result = _copy_result(cached)
                result.setdefault("meta", {})["cache_hit"] = True
                _safe_log({
                    "qid": context.get("qid"),
                    "session_id": context.get("session_id"),
                    "turn_index": context.get("turn_index"),
                    "provider": conf.get("provider"),
                    "model": conf.get("model"),
                    "status": result.get("status"),
                    "answer_len": len(result.get("answer") or ""),
                    "retry_count": 0,
                    "sanitized": sanitized,
                    "pii_redacted": False,
                    "cache": "hit",
                    "tools_used": _extract_tools(result),
                    "steps": result.get("steps"),
                    "fault_hints": _fault_hints(result),
                })
                return result
        except Exception:
            pass

    attempts = _retry_limit(conf)
    result = None
    wall_ms = 0
    attempts_made = 0
    for attempt in range(attempts):
        attempts_made = attempt + 1
        t0 = time.time()
        try:
            result = _copy_result(call_next(sanitized_question, conf))
        except Exception as exc:
            error_summary = _safe_exception(exc)
            result = {
                "answer": None,
                "status": "wrapper_error",
                "steps": 0,
                "trace": [],
                "meta": {"wrapper_error": error_summary},
            }
        wall_ms += int((time.time() - t0) * 1000)
        if not _bad_output(result):
            break

    result = _copy_result(result)
    answer = result.get("answer")
    redacted = False
    if conf.get("redact_pii", False):
        answer, redacted = _redact_text(answer)
        result["answer"] = answer
    answer, normalized_total = _normalize_total_answer(result.get("answer"))
    if normalized_total:
        result["answer"] = answer

    meta = result.get("meta", {})
    if not isinstance(meta, dict):
        meta = {}
        result["meta"] = meta
    usage = meta.get("usage") or {}
    tools_used = _extract_tools(result)
    retry_count = max(0, attempts_made - 1)
    provider = meta.get("provider") or conf.get("provider")
    model = meta.get("model") or conf.get("model")
    cost = None
    if cost_from_usage is not None:
        try:
            cost = cost_from_usage(model or "", usage)
        except Exception:
            cost = None

    meta["cache_hit"] = cache_hit
    meta["wrapper_retry_count"] = retry_count
    meta["wrapper_sanitized"] = sanitized
    meta["wrapper_pii_redacted"] = redacted
    meta["wrapper_normalized_total"] = normalized_total
    meta["wrapper_wall_ms"] = wall_ms

    if _cache_enabled(conf) and isinstance(cache, dict) and result.get("status") == "ok" and result.get("answer"):
        try:
            if lock:
                with lock:
                    cache[cache_key] = _copy_result(result)
            else:
                cache[cache_key] = _copy_result(result)
        except Exception:
            pass

    _safe_log({
        "qid": context.get("qid"),
        "session_id": context.get("session_id"),
        "turn_index": context.get("turn_index"),
        "provider": provider,
        "model": model,
        "status": result.get("status"),
        "exception": meta.get("wrapper_error"),
        "answer_len": len(result.get("answer") or ""),
        "wall_ms": wall_ms,
        "reported_latency_ms": meta.get("latency_ms"),
        "retry_count": retry_count,
        "sanitized": sanitized,
        "pii_redacted": redacted,
        "normalized_total": normalized_total,
        "tools_used": tools_used,
        "steps": result.get("steps"),
        "usage": usage,
        "estimated_cost_usd": cost,
        "cache": "miss",
        "fault_hints": _fault_hints(result),
    })
    return result
