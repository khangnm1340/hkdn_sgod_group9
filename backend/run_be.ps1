# Chay backend Django. Dung: .\run_be.ps1
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not (Test-Path ".\.venv\Scripts\python.exe")) {
    py -3.12 -m venv .venv
}
$py = ".\.venv\Scripts\python.exe"

& $py -m pip install -r requirements.txt
& $py manage.py migrate
& $py manage.py runserver
