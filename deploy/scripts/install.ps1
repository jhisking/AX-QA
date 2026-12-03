# AX-QA Platform 오프라인(폐쇄망) 설치 — Windows Server / Windows 10+
# 사용(관리자 PowerShell): .\install.ps1 -AppDir C:\axqa -DataDir C:\axqa-data
# 전제: Python 3.10~3.13 (py 런처 또는 python.exe). 인터넷 연결 불필요(wheels 폴더 사용).
param(
  [string]$AppDir = "C:\axqa",
  [string]$DataDir = "C:\axqa-data",
  [int]$Port = 8080,
  [switch]$RegisterTask
)
$ErrorActionPreference = "Stop"
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
if (Get-Command py -ErrorAction SilentlyContinue) { $Py = "py" } else { $Py = "python" }

Write-Host "[1/4] 파일 복사 -> $AppDir"
New-Item -ItemType Directory -Force -Path $AppDir, $DataDir, "$DataDir\workspace" | Out-Null
Copy-Item -Recurse -Force "$Here\axqa", "$Here\requirements.txt", "$Here\requirements-ldap.txt" $AppDir

Write-Host "[2/4] 가상환경·의존성 설치(오프라인)"
& $Py -m venv "$AppDir\.venv"
& "$AppDir\.venv\Scripts\pip.exe" install --no-index --find-links "$Here\wheels" -r "$AppDir\requirements.txt" -r "$AppDir\requirements-ldap.txt"

Write-Host "[3/4] 설정·DB 초기화"
if (-not (Test-Path "$DataDir\axqa.env")) {
  @("AXQA_PORT=$Port", "AXQA_RUNNER_ALLOWED_ROOTS=$DataDir\workspace", "AXQA_ALLOW_EXTERNAL_LLM=false") | Set-Content -Encoding UTF8 "$DataDir\axqa.env"
}
$env:AXQA_DATA_DIR = $DataDir
& "$AppDir\.venv\Scripts\python.exe" -m axqa init

Write-Host "[4/4] 실행 스크립트 생성"
@"
@echo off
set AXQA_DATA_DIR=$DataDir
"$AppDir\.venv\Scripts\python.exe" -m axqa serve
"@ | Set-Content -Encoding ASCII "$AppDir\start-axqa.bat"

if ($RegisterTask) {
  $action = New-ScheduledTaskAction -Execute "$AppDir\start-axqa.bat"
  $trigger = New-ScheduledTaskTrigger -AtStartup
  Register-ScheduledTask -TaskName "AX-QA Platform" -Action $action -Trigger $trigger -User "SYSTEM" -RunLevel Highest -Force | Out-Null
  Start-ScheduledTask -TaskName "AX-QA Platform"
  Write-Host "부팅 시 자동 실행 작업을 등록하고 시작했습니다."
} else {
  Write-Host "실행: $AppDir\start-axqa.bat"
}
Write-Host "접속: http://<서버IP>:$Port  (초기 관리자 비밀번호: $DataDir\INITIAL_ADMIN_PASSWORD.txt)"
