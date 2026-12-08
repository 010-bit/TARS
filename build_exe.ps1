<#
  TARS OS · crea TARS.exe
    .\build_exe.ps1             versión normal (rápida y ligera; voz gratis de Edge o ElevenLabs)
    .\build_exe.ps1 -Completa   incluye voz local Kokoro y micrófono (varios GB)
    .\build_exe.ps1 -Inicio     además, registra TARS.exe para arrancar con Windows

  Resultado: dist\TARS\TARS.exe  (mueve la carpeta dist\TARS entera donde quieras).
  Tus ajustes, memoria y conversaciones siguen en %USERPROFILE%\.tars; el .exe no lleva nada privado.
  Si "no se puede ejecutar scripts": powershell -ExecutionPolicy Bypass -File .\build_exe.ps1
#>
param([switch]$Completa, [switch]$Inicio)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

Write-Host "== TARS OS · empaquetado ==" -ForegroundColor Cyan
python --version
python -m pip install --upgrade "pyinstaller>=6.6" | Out-Null
python -m pip install -r requirements.txt | Out-Null

if ($Completa) { $env:TARS_BUILD_COMPLETA = "1" } else { Remove-Item Env:TARS_BUILD_COMPLETA -ErrorAction SilentlyContinue }

# Cerrar TARS.exe si está abierto (si no, Windows no deja reemplazarlo)
Get-Process TARS -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue

python -m PyInstaller --noconfirm --clean tars.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller falló (código $LASTEXITCODE)" }

$exe = Join-Path $PSScriptRoot "dist\TARS\TARS.exe"
if (-not (Test-Path $exe)) { throw "No se generó $exe" }

# config.local.json (privado) se copia JUNTO al .exe solo en tu PC, nunca dentro del .exe.
if (Test-Path "config.local.json") { Copy-Item "config.local.json" "dist\TARS\config.local.json" -Force }

# Acceso directo en el escritorio y en el menú Inicio
$shell = New-Object -ComObject WScript.Shell
foreach ($dir in @([Environment]::GetFolderPath("Desktop"), (Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs"))) {
    $lnk = $shell.CreateShortcut((Join-Path $dir "TARS OS.lnk"))
    $lnk.TargetPath = $exe
    $lnk.WorkingDirectory = Split-Path $exe
    $lnk.IconLocation = "$exe,0"
    $lnk.Description = "TARS OS"
    $lnk.Save()
}

if ($Inicio) {
    Set-ItemProperty -Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run" -Name "TARS OS" -Value "`"$exe`" --inicio"
    Write-Host "TARS arrancará con Windows." -ForegroundColor Green
}

$size = "{0:N0} MB" -f ((Get-ChildItem "dist\TARS" -Recurse | Measure-Object Length -Sum).Sum / 1MB)
Write-Host "`nListo: $exe  ($size)" -ForegroundColor Green
Write-Host "Accesos directos creados en el escritorio y el menú Inicio."
Write-Host "Arrancar con Windows: AJUSTES > ASISTENTE > INICIO (o .\build_exe.ps1 -Inicio)."
