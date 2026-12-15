# Build with a private NSIS compiler. Does not install NSIS or modify PATH.
[CmdletBinding()]
param(
    [string]$Stage,
    [string]$Output
)
$ErrorActionPreference = 'Stop'
$root = (Get-Item -LiteralPath "$PSScriptRoot\..\..").FullName
New-Item -ItemType Directory -Force (Join-Path $root 'output') | Out-Null
if (!$Stage) { $Stage = Join-Path $root '.artifacts\desktop\stage' }
if (!$Output) { $Output = Join-Path $root 'output\PukeyDesk-0.1.11-Setup.exe' }
$Stage = (Get-Item -LiteralPath $Stage).FullName.TrimEnd('\')
$Output = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Output)
if (!(Test-Path -LiteralPath "$Stage\PukeyDesk.exe" -PathType Leaf)) { throw 'Missing staged PukeyDesk.exe' }
if (Test-Path -LiteralPath "$Stage\Uninstall.exe") { throw 'Uninstall.exe is reserved' }
if (Test-Path -LiteralPath "$Stage\data") { throw 'Refusing to package user data. Use a clean staging directory.' }
if ($Output.StartsWith("$Stage\", [StringComparison]::OrdinalIgnoreCase)) { throw 'Keep output outside stage' }
$work = Join-Path $root '.artifacts\installer'
New-Item -ItemType Directory -Force -Path $work, (Split-Path -Parent $Output) | Out-Null
$zip = Join-Path $work 'nsis-3.13.zip'
$hash = 'BA63DFFC4410EE89193E1CB5A41989991BD77C61068DA17E3156D136B7B0B3D8'
if (!(Test-Path -LiteralPath $zip)) {
    $url = 'https://downloads.sourceforge.net/project/nsis/NSIS%203/3.13/nsis-3.13.zip'
    & curl.exe -fsSL --retry 2 --remove-on-error -o $zip $url
    if ($LASTEXITCODE) { throw "NSIS download failed. Supply the archive at $zip" }
}
if ((Get-FileHash -LiteralPath $zip).Hash -ne $hash) { throw 'Unexpected NSIS archive digest' }
Expand-Archive -LiteralPath $zip -DestinationPath $work -Force
$nsis = Join-Path $work 'nsis-3.13\Bin\makensis.exe'
$items = @(Get-ChildItem -LiteralPath $Stage -Force -Recurse | Sort-Object FullName)
$files = @($items | Where-Object { !$_.PSIsContainer })
$dirs = @($items | Where-Object PSIsContainer | Sort-Object FullName -Descending)
foreach ($item in $items) {
    if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -or $item.FullName.Contains('$')) {
        throw "Unsupported link or path: $($item.FullName)"
    }
}
# Generate both extraction and removal from exactly the same file list.
$install = foreach ($file in $files) {
    $relative = $file.DirectoryName.Substring($Stage.Length)
    'SetOutPath "$INSTDIR' + $relative + '"'
    'File "' + $file.FullName + '"'
}
$uninstall = @(foreach ($file in $files) {
    'Delete "$INSTDIR' + $file.FullName.Substring($Stage.Length) + '"'
})
$uninstall += @(foreach ($dir in $dirs) {
    'RMDir "$INSTDIR' + $dir.FullName.Substring($Stage.Length) + '"'
})
$encoding = [System.Text.UTF8Encoding]::new($true)
[IO.File]::WriteAllLines("$work\install.nsh", [string[]]$install, $encoding)
[IO.File]::WriteAllLines("$work\uninstall.nsh", [string[]]$uninstall, $encoding)
$size = [math]::Ceiling(($files | Measure-Object -Property Length -Sum).Sum / 1024)
$icon = Join-Path $root 'desktop\assets\pukey.ico'
$params = @('/V2', '/INPUTCHARSET', 'UTF8', "/DWORK=$work", "/DOUTPUT=$Output", "/DSIZE_KB=$size")
if (Test-Path -LiteralPath $icon -PathType Leaf) { $params += "/DICON_PATH=$icon" }
& $nsis @params "$PSScriptRoot\PukeyDesk.nsi"
if ($LASTEXITCODE) { throw "makensis failed ($LASTEXITCODE)" }
Get-FileHash -LiteralPath $Output
