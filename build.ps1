$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    Write-Error "未找到 python，请先安装 Python 3.10+ 并勾选 Add python.exe to PATH。"
}

python -m pip install -r requirements.txt
python -m PyInstaller --noconfirm --clean --onefile --windowed --collect-all customtkinter --name "AisBackupEditor" app.py

Write-Host ""
Write-Host "完成。exe 在 dist\AisBackupEditor.exe"
