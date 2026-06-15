from __future__ import annotations

import json
import sys
from pathlib import Path


REQUIRED_VARS = [
    "LLM_KEY",
    "LLM_MODEL",
    "LLM_URL",
    "OPENAI_API_KEY",
    "LOCAL_BASE_URL",
    "OBS_BACKEND",
    "OBS_TRACE_FILE",
    "REDACT_PII",
]


def _strip_inline_comment(value: str) -> str:
    quote = None
    for index, char in enumerate(value):
        if char in ("'", '"'):
            quote = None if quote == char else char
        elif char == "#" and quote is None and (index == 0 or value[index - 1].isspace()):
            return value[:index]
    return value


def _parse_env(path: Path):
    entries = {}
    warnings = []
    for line_no, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if "=" not in raw:
            warnings.append(f"line {line_no}: missing =")
            continue
        name_part, value_part = raw.split("=", 1)
        name = name_part.strip()
        value = _strip_inline_comment(value_part).strip()
        if name_part != name or value_part.startswith(" ") or value_part.startswith("\t"):
            warnings.append(f"{name or 'line ' + str(line_no)}: spaces around =")
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            warnings.append(f"{name}: quoted value may be passed literally by Docker --env-file")
        entries[name] = value
    return entries, warnings


def check_env_file(path: str | Path = ".env"):
    env_path = Path(path)
    warnings = []
    if not env_path.exists():
        return {
            "path": str(env_path),
            "vars": [{"name": name, "set": False, "trimmed_length": 0} for name in REQUIRED_VARS],
            "warnings": [f"{env_path} not found"],
            "ok": False,
        }

    entries, parse_warnings = _parse_env(env_path)
    warnings.extend(parse_warnings)
    rows = []
    for name in REQUIRED_VARS:
        value = entries.get(name, "").strip()
        rows.append({"name": name, "set": bool(value), "trimmed_length": len(value)})
        if not value:
            warnings.append(f"{name} is missing or empty")

    llm_key = entries.get("LLM_KEY", "").strip()
    openai_key = entries.get("OPENAI_API_KEY", "").strip()
    if llm_key and openai_key and llm_key != openai_key:
        warnings.append("OPENAI_API_KEY does not match LLM_KEY")

    local_base = entries.get("LOCAL_BASE_URL", "").strip()
    llm_url = entries.get("LLM_URL", "").strip()
    if local_base and llm_url and local_base == llm_url and not local_base.startswith("http://127.0.0.1:"):
        warnings.append("LOCAL_BASE_URL points to LLM_URL; proxy runs should override it to localhost.")

    return {"path": str(env_path), "vars": rows, "warnings": warnings, "ok": not warnings}


def main(argv=None, output=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    output = sys.stdout if output is None else output
    path = argv[0] if argv else ".env"
    report = check_env_file(path)
    print(json.dumps(report, indent=2, sort_keys=True), file=output)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
