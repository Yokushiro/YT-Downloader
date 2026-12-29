param(
    [string]$Repository = "https://github.com/Yokushiro/YT-Downloader.git",
    [string]$Tag = "v1.2.3"
)
$ErrorActionPreference = 'Stop'
$Source = $PSScriptRoot
$Target = Join-Path $Source '_github_checkout'

if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    throw "Git for Windows is required. Install it from https://git-scm.com/download/win and retry."
}

if (Test-Path $Target) {
    throw "Target folder already exists: $Target. Remove it or rename it before retrying."
}

Write-Host "Cloning $Repository ..." -ForegroundColor Cyan
git clone $Repository $Target
if ($LASTEXITCODE -ne 0) { throw "git clone failed. Check repository permissions and sign in with Git Credential Manager." }

$exclude = @('.git', '_github_checkout', '.venv', 'bin', 'dist', 'build', '__pycache__')
Get-ChildItem -LiteralPath $Source -Force | Where-Object { $_.Name -notin $exclude } | ForEach-Object {
    Copy-Item -LiteralPath $_.FullName -Destination $Target -Recurse -Force
}

Push-Location $Target
try {
    git add -A
    if ($LASTEXITCODE -ne 0) { throw 'git add failed.' }
    git diff --cached --quiet
    if ($LASTEXITCODE -ne 0) {
        git commit -m "Release YT Downloader $Tag"
        if ($LASTEXITCODE -ne 0) { throw 'git commit failed.' }
        git push origin main
        if ($LASTEXITCODE -ne 0) { throw 'git push main failed.' }
    } else {
        Write-Host 'No source changes to commit.' -ForegroundColor Yellow
    }

    git tag -f $Tag
    if ($LASTEXITCODE -ne 0) { throw 'git tag failed.' }
    git push origin $Tag --force
    if ($LASTEXITCODE -ne 0) { throw 'pushing the release tag failed.' }
} finally {
    Pop-Location
}

Write-Host "Source pushed. GitHub Actions should now build the Windows executable and publish $Tag." -ForegroundColor Green
Write-Host "Monitor: https://github.com/Yokushiro/YT-Downloader/actions"
Write-Host "Release: https://github.com/Yokushiro/YT-Downloader/releases/tag/$Tag"
