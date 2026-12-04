param(
    [switch]$Zip
)

$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $PSScriptRoot
$version = (Get-Content (Join-Path $project 'VERSION') -Raw).Trim()
$build = (Get-Content (Join-Path $project 'BUILD') -Raw).Trim()
$label = if ([int]$build -gt 0) { "$version-dev.$build" } else { $version }
$dist = Join-Path $project 'dist'
$work = Join-Path $project 'pybuild'
$release = Join-Path $project 'release'
$out = Join-Path $release ("SCADRenderer-$label-win64")
$python = Join-Path $env:USERPROFILE '.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    $python = (Get-Command 'python.exe' -ErrorAction Stop).Source
}

if (Test-Path -LiteralPath $out) {
    Remove-Item -LiteralPath $out -Recurse -Force
}
New-Item -ItemType Directory -Force -Path $out | Out-Null

& $python -m PyInstaller `
    --noconfirm --clean `
    --distpath $dist `
    --workpath $work `
    (Join-Path $PSScriptRoot 'SCADRenderer.spec')
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller failed with exit code $LASTEXITCODE"
}

Copy-Item -Path (Join-Path $dist 'SCADRenderer\*') -Destination $out -Recurse -Force
Copy-Item -LiteralPath (Join-Path $project 'VERSION') -Destination $out
Copy-Item -LiteralPath (Join-Path $project 'BUILD') -Destination $out
Copy-Item -LiteralPath (Join-Path $project 'README.md') -Destination $out
Copy-Item -LiteralPath (Join-Path $project 'CHANGELOG.md') -Destination $out
Copy-Item -LiteralPath (Join-Path $project 'scad-drop\theme.json') -Destination $out

$tray = Join-Path $out 'tray'
$vendor = Join-Path $tray 'vendor'
New-Item -ItemType Directory -Force -Path $vendor | Out-Null
# PowerShell tray runtime is intentionally not packaged; ScadTray.exe is the tray.
Copy-Item -LiteralPath (Join-Path $project 'scad-drop\vendor\marked.min.js') -Destination $vendor
Copy-Item -LiteralPath (Join-Path $project 'scad-drop\vendor\marked.LICENSE.md') -Destination $vendor
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'install.ps1') -Destination $out

# C# recent-files helper for the left-click dual list.
$csc = Join-Path $env:SystemRoot 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (-not (Test-Path -LiteralPath $csc)) {
    $csc = Join-Path $env:SystemRoot 'Microsoft.NET\Framework\v4.0.30319\csc.exe'
}
if (-not (Test-Path -LiteralPath $csc)) {
    throw 'C# compiler not found'
}
$recentDir = Join-Path $project 'scad-drop\ScadRecent'
$uiaDir = 'C:\Windows\Microsoft.NET\Framework64\v4.0.30319\WPF'
& $csc /nologo /target:winexe `
    "/out:$(Join-Path $tray 'ScadRecent.exe')" `
    "/win32manifest:$(Join-Path $recentDir 'ScadRecent.manifest')" `
    /reference:System.Windows.Forms.dll `
    /reference:System.Drawing.dll `
    /reference:System.Core.dll `
    /reference:System.Web.Extensions.dll `
    /reference:Microsoft.VisualBasic.dll `
    "/reference:$(Join-Path $uiaDir 'UIAutomationClient.dll')" `
    "/reference:$(Join-Path $uiaDir 'UIAutomationTypes.dll')" `
    (Join-Path $project 'scad-drop\Theme.cs') `
    (Join-Path $recentDir 'DualList.cs') `
    (Join-Path $recentDir 'Touchpad.cs') `
    (Join-Path $recentDir 'ScadRecent.cs')
if ($LASTEXITCODE -ne 0) {
    throw "ScadRecent build failed with exit code $LASTEXITCODE"
}

# C# tray: owns NotifyIcon, menu and exact tray-icon anchoring.
$trayDir = Join-Path $project 'scad-drop\ScadTray'
$trayIcons = Join-Path $tray 'icons'
New-Item -ItemType Directory -Force -Path $trayIcons | Out-Null
& $python (Join-Path $project 'scad-drop\icons-tray\make_tray_icons.py')
Copy-Item -Path (Join-Path $project 'scad-drop\icons-tray\icon-*.png') -Destination $trayIcons -Force
& $csc /nologo /target:winexe /main:ScadTray.Program `
    "/out:$(Join-Path $tray 'ScadTray.exe')" `
    "/win32manifest:$(Join-Path $trayDir 'ScadTray.manifest')" `
    /reference:System.Windows.Forms.dll `
    /reference:System.Drawing.dll `
    /reference:System.Core.dll `
    /reference:System.Web.Extensions.dll `
    /reference:System.Management.dll `
    /reference:Microsoft.VisualBasic.dll `
    "/reference:$(Join-Path $uiaDir 'UIAutomationClient.dll')" `
    "/reference:$(Join-Path $uiaDir 'UIAutomationTypes.dll')" `
    (Join-Path $project 'scad-drop\Theme.cs') `
    (Join-Path $trayDir 'ScadTray.cs') `
    (Join-Path $recentDir 'DualList.cs') `
    (Join-Path $recentDir 'Touchpad.cs') `
    (Join-Path $recentDir 'ScadRecent.cs')
if ($LASTEXITCODE -ne 0) {
    throw "ScadTray build failed with exit code $LASTEXITCODE"
}

if ($Zip) {
    $zip = "$out.zip"
    if (Test-Path -LiteralPath $zip) { Remove-Item -LiteralPath $zip -Force }
    Compress-Archive -Path (Join-Path $out '*') -DestinationPath $zip -CompressionLevel Optimal
    Write-Output "ZIP: $zip"
}
Write-Output "Release: $out"
Get-ChildItem -LiteralPath $out | Select-Object Name, Length | Format-Table -AutoSize
