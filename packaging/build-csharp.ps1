<#
.SYNOPSIS
Compiles ScadRecent.exe and ScadTray.exe with the csc.exe that ships with .NET Framework 4.

.DESCRIPTION
build-release.ps1 and the CI workflow both call this script, so the compiler flags
are kept in one place.

.PARAMETER OutDir
Folder that receives ScadRecent.exe and ScadTray.exe (created when missing).
#>
param(
    [Parameter(Mandatory = $true)][string]$OutDir
)

$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $PSScriptRoot

$csc = Join-Path $env:SystemRoot 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (-not (Test-Path -LiteralPath $csc)) {
    $csc = Join-Path $env:SystemRoot 'Microsoft.NET\Framework\v4.0.30319\csc.exe'
}
if (-not (Test-Path -LiteralPath $csc)) {
    throw 'C# compiler not found'
}
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null

$dualDir = Join-Path $project 'scad-drop\DualList'
$recentDir = Join-Path $project 'scad-drop\ScadRecent'
$trayDir = Join-Path $project 'scad-drop\ScadTray'
$uiaDir = Join-Path $env:SystemRoot 'Microsoft.NET\Framework64\v4.0.30319\WPF'

# ScadRecent.exe: the two-column list of recent files (it also runs standalone).
& $csc /nologo /target:winexe `
    "/out:$(Join-Path $OutDir 'ScadRecent.exe')" `
    "/win32manifest:$(Join-Path $recentDir 'ScadRecent.manifest')" `
    /reference:System.Windows.Forms.dll `
    /reference:System.Drawing.dll `
    /reference:System.Core.dll `
    /reference:System.Web.Extensions.dll `
    /reference:Microsoft.VisualBasic.dll `
    "/reference:$(Join-Path $uiaDir 'UIAutomationClient.dll')" `
    "/reference:$(Join-Path $uiaDir 'UIAutomationTypes.dll')" `
    (Join-Path $project 'scad-drop\Theme.cs') `
    (Join-Path $dualDir 'RenameIcon.cs') `
    (Join-Path $dualDir 'DualList.cs') `
    (Join-Path $recentDir 'Touchpad.cs') `
    (Join-Path $recentDir 'ScadRecent.cs')
if ($LASTEXITCODE -ne 0) {
    throw "ScadRecent build failed with exit code $LASTEXITCODE"
}

# ScadTray.exe: NotifyIcon, menu and exact tray-icon anchoring; it hosts the same list in-process.
& $csc /nologo /target:winexe /main:ScadTray.Program `
    "/out:$(Join-Path $OutDir 'ScadTray.exe')" `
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
    (Join-Path $dualDir 'RenameIcon.cs') `
    (Join-Path $trayDir 'ScadTray.cs') `
    (Join-Path $dualDir 'DualList.cs') `
    (Join-Path $recentDir 'Touchpad.cs') `
    (Join-Path $recentDir 'ScadRecent.cs')
if ($LASTEXITCODE -ne 0) {
    throw "ScadTray build failed with exit code $LASTEXITCODE"
}

Write-Output "Built: $OutDir"
