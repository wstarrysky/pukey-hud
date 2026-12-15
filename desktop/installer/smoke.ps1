# Installs a test copy under the project, checks registration and removes it.
# Refuses to touch an existing installation or start the game.
[CmdletBinding()]
param(
    [string]$Stage,
    [string]$Setup
)
$ErrorActionPreference = 'Stop'
$root = (Get-Item -LiteralPath "$PSScriptRoot\..\..").FullName
if (!$Stage) { $Stage = Join-Path $root '.artifacts\desktop\stage' }
if (!$Setup) { $Setup = Join-Path $root 'output\PukeyDesk-0.1.11-Setup.exe' }
$Stage = (Get-Item -LiteralPath $Stage).FullName.TrimEnd('\')
$Setup = (Get-Item -LiteralPath $Setup).FullName
$key = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\PukeyDesk'
$link = Join-Path ([Environment]::GetFolderPath('Programs')) 'Pukey Desk.lnk'
if ((Test-Path -LiteralPath $key) -or (Test-Path -LiteralPath $link)) {
    throw 'Installation or shortcut exists, refuse to run smoke test'
}
function Invoke-QuietSetup([string]$PathToExe, [string]$Arguments) {
    $proc = Start-Process -FilePath $PathToExe -ArgumentList $Arguments -WindowStyle Hidden -PassThru
    if (!$proc.WaitForExit(90000)) { throw 'Timeout running installer' }
    return $proc.ExitCode
}

$work = (New-Item -ItemType Directory -Force -Path "$root\.artifacts\installer").FullName
$id = [Guid]::NewGuid().ToString('N')
$target = Join-Path $work "test $id"
$occupied = New-Item -ItemType Directory -Path "$target\occupied"
$custom = "$target\自定义 path"
$testRoot = "$custom\data\self-test"
$sentinel = "$occupied\existing.txt"
Set-Content -LiteralPath $sentinel -Value $id
try {
    $code = Invoke-QuietSetup $Setup "/S /D=$occupied"
    if ($code -eq 0 -or (Test-Path -LiteralPath $key) -or (Get-Content -LiteralPath $sentinel) -ne $id) {
        throw 'Existing destination guard failed'
    }
    $code = Invoke-QuietSetup $Setup "/S /D=$custom"
    if ($code -ne 0) { throw "Silent installation failed ($code)" }
    $reg = Get-ItemProperty -LiteralPath $key
    if ($reg.InstallLocation -ne $custom -or $reg.UninstallString -ne ('"' + "$custom\Uninstall.exe" + '"')) {
        throw 'Unexpected registration'
    }
    if (!(Test-Path -LiteralPath $link)) { throw 'Missing Start menu shortcut' }
    $files = @(Get-ChildItem -LiteralPath $Stage -Recurse -Force -File)
    foreach ($file in $files) {
        $dest = $custom + $file.FullName.Substring($Stage.Length)
        if ((Get-FileHash -LiteralPath $file.FullName).Hash -ne (Get-FileHash -LiteralPath $dest).Hash) {
            throw "Content mismatch for $dest"
        }
    }
    if (Test-Path -LiteralPath "$custom\PukeyEngine\PukeyEngine.exe") {
        $start = Invoke-QuietSetup "$custom\PukeyDesk.exe" '--self-test'
        if ($start -ne 0) { throw "Installed app self-test failed" }
        foreach ($item in 'runs','slots','.pukey-desk-v1') {
            if (!(Test-Path -LiteralPath "$custom\data\$item")) { throw "Missing local data entry $item" }
        }
        $check = Get-ChildItem "$testRoot\*\self-test.json" | Get-Content -Raw | ConvertFrom-Json
        if ($check.verified_slots -ne 3 -or !$check.demo.demo -or $check.demo.changed -ne 0 -or $check.demo.compared -ne 2) {
            throw 'Installed engine could not reproduce the public demo'
        }
        $archive = (Get-Item "$testRoot\*\demo\examples\fair-battle-1.jsonl").FullName
        $digest = (Get-FileHash -LiteralPath $archive).Hash
        Write-Output "Verified installed slots and offline engine. Test archive in $testRoot"
    }
    Set-Content -LiteralPath "$custom\user.txt" -Value $id
    Write-Output "Verified custom path, registration, start menu and $($files.Count) staged files."
} finally {
    $reg = Get-ItemProperty -LiteralPath $key -ErrorAction SilentlyContinue
    if ($reg -and $reg.InstallLocation -in @($custom, $occupied.FullName)) {
        $uninstaller = Join-Path $reg.InstallLocation 'Uninstall.exe'
        $result = Invoke-QuietSetup $uninstaller '/S'
        # NSIS delegates self-removal to a temporary process.
        $timeout = [DateTime]::UtcNow.AddSeconds(30)
        while (((Test-Path -LiteralPath $key) -or (Test-Path -LiteralPath $uninstaller)) -and [DateTime]::UtcNow -lt $timeout) {
            Start-Sleep -Milliseconds 150
        }
        if ($result -or (Test-Path -LiteralPath $key) -or (Test-Path -LiteralPath $link) -or (Test-Path -LiteralPath $uninstaller)) {
            throw 'Uninstall did not remove all owned resources'
        }
    }
}
if ((Get-Content -LiteralPath "$custom\user.txt") -ne $id -or (Get-Content -LiteralPath $sentinel) -ne $id) {
    throw 'Uninstall did not preserve user data'
}
if (Get-ChildItem -LiteralPath $custom -Force | Where-Object { $_.Name -notin @('data','user.txt') }) { throw 'Unexpected files remain after uninstall' }
if ($archive -and (Get-FileHash -LiteralPath $archive).Hash -ne $digest) {
    throw 'Offline demo data not retained'
}
Remove-Item -LiteralPath "$custom\user.txt", $sentinel
[IO.Directory]::Delete($occupied.FullName, $false)
if ($archive) {
    try {
        $code = Invoke-QuietSetup $Setup "/S /D=$custom"
        if ($code -ne 0) { throw "Reinstall over retained data failed ($code)" }
        if ((Get-FileHash -LiteralPath $archive).Hash -ne $digest) { throw 'Reinstall changed retained data' }
        if ((Invoke-QuietSetup "$custom\PukeyDesk.exe" '--self-test') -ne 0) { throw 'Reinstalled self-test failed' }
        if (@(Get-Item "$testRoot\*\self-test.json").Count -ne 2) { throw 'Unexpected archive count' }
    } finally {
        $reg = Get-ItemProperty -LiteralPath $key -ErrorAction SilentlyContinue
        if ($reg -and $reg.InstallLocation -eq $custom) {
            $code = Invoke-QuietSetup "$custom\Uninstall.exe" '/S'
            $timeout = [DateTime]::UtcNow.AddSeconds(30)
            while ((Test-Path -LiteralPath "$custom\Uninstall.exe") -and [DateTime]::UtcNow -lt $timeout) {
                Start-Sleep -Milliseconds 150
            }
            if ($code -or (Test-Path -LiteralPath $key) -or (Test-Path -LiteralPath $link) -or (Test-Path -LiteralPath "$custom\Uninstall.exe")) { throw 'Second uninstall failed' }
        }
    }
    if ((Get-FileHash -LiteralPath $archive).Hash -ne $digest) { throw 'Second uninstall changed the data' }
    Write-Output 'Verified retained data checksum after uninstall, reinstall, second self-test and uninstall.'
} else {
    [IO.Directory]::Delete($custom, $false)
    [IO.Directory]::Delete($target, $false)
}
