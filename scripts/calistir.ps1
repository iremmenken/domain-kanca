# Analiz servisini yerel makinede başlatır (yalnızca 127.0.0.1 üzerinden erişilir).
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$env:HF_HOME = Join-Path $root ".cache\hf"
& "$root\.venv\Scripts\python.exe" -m uvicorn service.app:app --host 127.0.0.1 --port 8000
