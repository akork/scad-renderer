param()
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$editor = Join-Path $root 'scad-drop\DualList\DualList.cs'
$icon = Join-Path $root 'scad-drop\DualList\RenameIcon.cs'
$theme = Join-Path $root 'scad-drop\Theme.cs'
$harness = Join-Path $PSScriptRoot 'InlineEditorHarness.cs'
$exe = Join-Path $PSScriptRoot 'InlineEditorHarness.exe'
$csc = 'C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe'
& $csc /nologo /target:exe "/out:$exe" /reference:System.Windows.Forms.dll /reference:System.Drawing.dll /reference:System.Core.dll /reference:System.Web.Extensions.dll /reference:Microsoft.VisualBasic.dll $theme $icon $editor $harness | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'harness compile failed' }
& $exe | Out-Null
$report = Get-Content (Join-Path $PSScriptRoot 'inline-out\report.txt')
function Assert([bool]$ok, [string]$message) { if (-not $ok) { throw $message } }
$initial = $report | Where-Object { $_ -like '*name=Bigger_elephant_rounded_r1.0|action=-1|*' } | Select-Object -First 1
$selected = $report | Where-Object { $_ -like '*name=Bigger_elephant_rounded_r1.0|action=-2|*' } | Select-Object -First 1
$left1 = $report | Where-Object { $_ -like '*name=Bigger_elephant_rounded_r1.0|action=1|*' } | Select-Object -First 1
$left2 = $report | Where-Object { $_ -like '*name=Bigger_elephant_rounded_r1.0|action=2|*' } | Select-Object -First 1
$left3 = $report | Where-Object { $_ -like '*name=Bigger_elephant_rounded_r1.0|action=3|*' } | Select-Object -First 1
$left4 = $report | Where-Object { $_ -like '*name=Bigger_elephant_rounded_r1.0|action=4|*' } | Select-Object -First 1
$right1 = $report | Where-Object { $_ -like '*name=Bigger_elephant_rounded_r1.0|action=11|*' } | Select-Object -First 1
Assert ($initial -like '*caret=28|sel=0,28*') 'initial selection is not the whole name'
Assert ($selected -like '*caret=16|sel=7,9*') 'elephant_ selection is wrong'
Assert ($left1 -like '*caret=24|sel=24,0*') 'Ctrl+Left step 1 is wrong'
Assert ($left2 -like '*caret=16|sel=16,0*') 'Ctrl+Left step 2 is wrong'
Assert ($left3 -like '*caret=7|sel=7,0*') 'Ctrl+Left step 3 is wrong'
Assert ($left4 -like '*caret=0|sel=0,0*') 'Ctrl+Left start is wrong'
Assert ($right1 -like '*caret=7|sel=7,0*') 'Ctrl+Right first subword is wrong'
$undo = Get-Content (Join-Path $PSScriptRoot 'inline-out\undo.txt')
Assert (($undo | Where-Object { $_ -like 'delete=Bigger_rounded_r1.0' }).Count -eq 1) 'selection delete result is wrong'
Assert (($undo | Where-Object { $_ -like 'undo=Bigger_elephant_rounded_r1.0|caret=16|sel=7,9' }).Count -eq 1) 'undo did not restore text and selection'
Assert (($undo | Where-Object { $_ -like 'redo=Bigger_rounded_r1.0' }).Count -eq 1) 'redo did not restore deletion'
Assert (($undo | Where-Object { $_ -like 'word-delete=Bigger_elephant_rounded_' }).Count -eq 1) 'word delete result is wrong'
Assert (($undo | Where-Object { $_ -like 'word-undo=Bigger_elephant_rounded_r1.0' }).Count -eq 1) 'word undo did not restore text'
$suggest = Get-Content (Join-Path $PSScriptRoot 'inline-out\suggest.txt')
Assert (($suggest | Where-Object { $_ -eq 'empty-1=Alpha_one' }).Count -eq 1) 'empty Tab first suggestion is wrong'
Assert (($suggest | Where-Object { $_ -eq 'empty-2=Alpha_two' }).Count -eq 1) 'empty Tab cycling is wrong'
Assert (($suggest | Where-Object { $_ -eq 'prefix-1=Alpha_one' }).Count -eq 1) 'prefix Tab suggestion is wrong'
Assert (($suggest | Where-Object { $_ -eq 'prefix-2=Alpha_two' }).Count -eq 1) 'prefix Tab cycling is wrong'
$pngs = Get-ChildItem (Join-Path $PSScriptRoot 'inline-out') -Filter '*.png'
Assert ($pngs.Count -ge 30) 'screenshots are missing'
Write-Host ("Inline editor harness: 17 checks passed, {0} screenshots" -f $pngs.Count)
