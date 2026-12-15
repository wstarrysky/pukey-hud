# Run from PowerShell 7 on Windows x64 with MSVC, stable Rust and uv.
[CmdletBinding()]
param([switch]$Smoke)
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
Push-Location (Join-Path $PSScriptRoot '..')
try {
    $work = (New-Item -ItemType Directory -Force .artifacts/desktop).FullName
    New-Item -ItemType Directory -Force output | Out-Null
    $stage = Join-Path $work ("package-" + [Guid]::NewGuid().ToString("N"))
    $py = Join-Path $work "buildenv\Scripts\python.exe"
    if (!(Test-Path -LiteralPath $py)) { uv venv --python 3.12 "$work\buildenv" }
    uv pip install --python $py "pyinstaller==6.16.0"
    cargo test --manifest-path desktop/Cargo.toml --release --locked
    cargo build --manifest-path desktop/Cargo.toml --release --locked
    & $py desktop/build-worker.py $stage
    Copy-Item -LiteralPath desktop/target/release/PukeyDesk.exe -Destination $stage
    Copy-Item -LiteralPath "$stage\PukeyEngine\_internal\VCRUNTIME140.dll" -Destination $stage
    Copy-Item -LiteralPath desktop/cards -Destination $stage -Recurse
    Copy-Item -LiteralPath desktop/README.md -Destination "$stage\README.txt"
    Copy-Item -LiteralPath LICENSE -Destination "$stage\LICENSE.txt"
    & $py desktop/notices.py $stage
    $test = Start-Process -FilePath "$stage\PukeyDesk.exe" -ArgumentList '--self-test', ('"' + $work + '\preflight"') -WindowStyle Hidden -PassThru
    if (!$test.WaitForExit(45000) -or $test.ExitCode) { throw "Desktop self-test failed. Check $work\preflight.error.txt" }
    & .\desktop\installer\build.ps1 -Stage $stage
    if ($Smoke) { & .\desktop\installer\smoke.ps1 -Stage $stage }
    Set-Content -LiteralPath "$work\last-package.txt" -Value $stage -Encoding utf8NoBOM
} finally {
    Pop-Location
}
