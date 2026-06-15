# Observathon Run Notes

Current setup:
- Windows host.
- Linux practice simulator runs through Docker.
- Current binary is practice only; public/private score binaries are not available yet.
- Do not commit real keys. Rotate any leaked key.

Provider mode:
- `solution/config.json` uses `"provider": "local"` and `"model": "deepseek-v4-flash"`.
- The local provider is OpenAI-compatible. API key and base URL are environment-only.

Environment setup:

```powershell
$env:LLM_KEY="YOUR_SECRET_KEY"
$env:LLM_MODEL="deepseek-v4-flash"
$env:LLM_URL="https://opencode.ai/zen/go/v1"

$env:OPENAI_API_KEY=$env:LLM_KEY
$env:LOCAL_BASE_URL=$env:LLM_URL
```

Debug endpoint through Docker:

```powershell
docker run --rm `
  -v "${PWD}:/lab" `
  -e LLM_KEY="$env:LLM_KEY" `
  -e LLM_MODEL="$env:LLM_MODEL" `
  -e LLM_URL="$env:LLM_URL" `
  python:3.12-slim `
  bash -c "cd /lab && python scripts/test_openai_compatible_endpoint.py"
```

Selfcheck through Docker:

```powershell
docker run --rm `
  -v "${PWD}:/lab" `
  python:3.12-slim `
  bash -c "cd /lab && python harness/selfcheck.py"
```

Practice simulator through Docker:

```powershell
docker run --rm `
  -v "${PWD}:/lab" `
  -e LLM_KEY="$env:LLM_KEY" `
  -e LLM_MODEL="$env:LLM_MODEL" `
  -e LLM_URL="$env:LLM_URL" `
  -e OPENAI_API_KEY="$env:LLM_KEY" `
  -e LOCAL_BASE_URL="$env:LLM_URL" `
  -e OBS_BACKEND="file" `
  -e OBS_TRACE_FILE="traces/traces.jsonl" `
  -e REDACT_PII="1" `
  python:3.12-slim `
  bash -c "cd /lab && chmod +x bin/practice/observathon-sim && ./bin/practice/observathon-sim --practice --config solution/config.json --wrapper solution/wrapper.py --out run_output.json --concurrency 2"
```

Analysis:

```powershell
python scripts\analyze_observathon_logs.py run_output.json
python scripts\analyze_observathon_logs.py traces\traces.jsonl
python scripts\analyze_observathon_logs.py run_output.json traces\traces.jsonl logs\*.log
```

Use analysis output to replace `TODO_AFTER_RUN` evidence in `solution/findings.json` after a real successful provider run.
