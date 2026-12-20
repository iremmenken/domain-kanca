tas@echo off
chcp 65001 >nul
setlocal
rem Oltalama URL Tespiti - servisi ve web panelini baslatir.
rem   baslat.bat          : yerel ayarlar (secilen sistem, varsa GPU)
rem   baslat.bat canli    : canli ortam ayarlari (GPU'suz, kademeli yapi, istek siniri)
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo [HATA] Sanal ortam bulunamadi: .venv
  echo Once kurulumu yapin ^(README, bolum 11^):
  echo   python -m venv .venv
  echo   .venv\Scripts\python -m pip install -r requirements.txt
  pause
  exit /b 1
)

set "HF_HOME=%~dp0.cache\hf"
set "PYTHONIOENCODING=utf-8"
if exist "%HF_HOME%\hub" set "HF_HUB_OFFLINE=1"
if not defined PHISHDET_PORT set "PHISHDET_PORT=8000"

if /i "%~1"=="canli" (
  set "PHISHDET_PUBLIC=1"
  set "PHISHDET_SYSTEM=cascade"
  set "PHISHDET_DEVICE=cpu"
  set "PHISHDET_RATE_LIMIT=60"
  set "PHISHDET_BATCH_MAX=50"
  echo Mod: canli ortam ayarlari ^(GPU'suz, kademeli yapi^)
) else (
  echo Mod: yerel
)

echo Panel adresi: http://127.0.0.1:%PHISHDET_PORT%/
echo Model yukleniyor; hazir olunca tarayici kendiliginden acilir.
echo Durdurmak icin bu pencerede Ctrl+C yapin.
echo.

rem Servis hazir olunca paneli tarayicida ac (PHISHDET_NO_BROWSER=1 ile kapatilir).
if not defined PHISHDET_NO_BROWSER start "" /b powershell -NoProfile -WindowStyle Hidden -Command "for($i=0;$i -lt 180;$i++){try{if((Invoke-RestMethod http://127.0.0.1:%PHISHDET_PORT%/health -TimeoutSec 2).durum -eq 'hazir'){Start-Process 'http://127.0.0.1:%PHISHDET_PORT%/';break}}catch{};Start-Sleep 1}"

".venv\Scripts\python.exe" -W ignore -m uvicorn service.app:app --host 127.0.0.1 --port %PHISHDET_PORT% --no-access-log
if errorlevel 1 (
  echo.
  echo [HATA] Servis baslatilamadi. Kapi %PHISHDET_PORT% kullaniliyor olabilir.
  pause
)
endlocal
