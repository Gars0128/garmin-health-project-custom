# Если Venu 2 подключены кабелем: докладывает новые FIT из Monitor и Sleep в архив (старое не трогает)
# и пересобирает data/daily.csv. Без часов тихо выходит. Запуск: powershell -File tools/import_watch.ps1
param([string]$Archive = "C:\GARMIN")
$ErrorActionPreference = "Stop"
$sh = New-Object -ComObject Shell.Application
$dev = $sh.Namespace(17).Items() | Where-Object Name -eq 'Venu 2'
if (-not $dev) { Write-Output "часы не подключены"; exit 0 }
$garmin = (($dev.GetFolder.Items() | Select-Object -First 1).GetFolder.Items() | Where-Object Name -eq 'GARMIN').GetFolder
$added = 0
foreach ($sub in 'Monitor', 'Sleep') {
    New-Item -ItemType Directory -Force "$Archive\$sub" | Out-Null
    $src = ($garmin.Items() | Where-Object Name -eq $sub).GetFolder
    foreach ($i in $src.Items()) {
        $have = Get-ChildItem "$Archive\$sub" -Filter "$($i.Name).*" -ErrorAction SilentlyContinue
        if (-not $have) { $sh.Namespace("$Archive\$sub").CopyHere($i, 16 + 4 + 1024); $added++ }
    }
}
Start-Sleep -Seconds 3  # CopyHere с MTP асинхронный
Write-Output "новых файлов: $added"
$root = Split-Path -Parent $PSScriptRoot
& "$root\.venv\Scripts\python.exe" -X utf8 "$root\tools\fit_daily.py" $Archive "$root\..\data\daily.csv"
