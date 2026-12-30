# Prepara lo zip di Nux da distribuire: app, Python e librerie in una cartella.
# Uso, dalla cartella del repository:  powershell -ExecutionPolicy Bypass -File scripts\release.ps1
param([string]$Version = "0.1.0-demo.1")
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
# fuori dal repository e da OneDrive: sono migliaia di file
$build = Join-Path $env:LOCALAPPDATA "nux-release"
$app = Join-Path $build "Nux"
$zip = Join-Path $HOME "Downloads\Nux-$Version-windows-x64.zip"

function Run {
    & $args[0] $args[1..($args.Count - 1)]
    if ($LASTEXITCODE -ne 0) { throw "Comando non riuscito: $args" }
}

Set-Location $root
if (Test-Path $app) { Remove-Item -Recurse -Force $app }
if (Test-Path $zip) { Remove-Item -Force $zip }
New-Item -ItemType Directory -Force $app | Out-Null

Write-Host "1/4 Python"
Run uv python install 3.13 --install-dir (Join-Path $build "python") --no-bin
$source = Get-ChildItem (Join-Path $build "python") -Directory -Filter "cpython-3.13.*" |
    Where-Object { -not $_.LinkType } | Select-Object -Last 1
Copy-Item -Recurse $source.FullName (Join-Path $app "python")
$python = Join-Path $app "python"
foreach ($extra in "tcl", "include", "libs", "Scripts", "BUILD", "Lib\test", "Lib\idlelib", "Lib\tkinter", "Lib\ensurepip", "Lib\site-packages\pip") {
    $path = Join-Path $python $extra
    if (Test-Path $path) { Remove-Item -Recurse -Force $path }
}

Write-Host "2/4 Librerie"
$list = Join-Path $build "requirements.txt"
Run uv export --quiet --frozen --no-dev --no-emit-project --output-file $list
Run uv pip install --quiet --only-binary ":all:" --python (Join-Path $python "python.exe") --target (Join-Path $python "Lib\site-packages") --requirement $list

Write-Host "3/4 App"
Copy-Item desktop\bin\nux.exe, desktop\bin\WebView2Loader.dll, LICENSE $app
Copy-Item scripts\LEGGIMI.txt $app
Copy-Item -Recurse nux (Join-Path $app "nux")
# i file compilati contengono i percorsi di questo PC
Get-ChildItem $app -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force

Write-Host "4/4 Controllo e zip"
Push-Location $app
Run (Join-Path $python "python.exe") -B -c "import nux.bridge, ollama, httpx, pypdfium2, cv2, openpyxl, docx, reportlab, markdown_it; from nux.core import ocr; ocr._engine()"
Pop-Location
Run tar.exe -a -c -f $zip -C $build Nux
$hash = (Get-FileHash $zip -Algorithm SHA256).Hash.ToLower()
Write-Host ""
Write-Host "Pronto: $zip ($([math]::Round((Get-Item $zip).Length / 1MB)) MB)"
Write-Host "SHA-256: $hash"
