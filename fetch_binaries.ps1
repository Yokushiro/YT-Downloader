$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
try {
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12 -bor [Net.SecurityProtocolType]::Tls13
} catch {
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
}

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$bin  = Join-Path $root 'bin'
New-Item -ItemType Directory -Force $bin | Out-Null
$tmp = Join-Path $env:TEMP ('ytdl_' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Force $tmp | Out-Null

# Download with retries: Invoke-WebRequest first, then curl.exe (ships with Windows 10/11).
function Get-File($url, $out) {
    Remove-Item $out -Force -ErrorAction SilentlyContinue

    for ($i = 1; $i -le 3; $i++) {
        try {
            Write-Host "  attempt $i (Invoke-WebRequest)..."
            Invoke-WebRequest -Uri $url -OutFile $out -UseBasicParsing
            if ((Test-Path $out) -and (Get-Item $out).Length -gt 1MB) { return }
            throw "Downloaded file is missing or unexpectedly small."
        } catch {
            Write-Host "  failed: $($_.Exception.Message)"
            Remove-Item $out -Force -ErrorAction SilentlyContinue
            Start-Sleep -Seconds 2
        }
    }

    $curl = Join-Path $env:SystemRoot 'System32\curl.exe'
    if (Test-Path $curl) {
        for ($i = 1; $i -le 3; $i++) {
            Write-Host "  attempt $i (curl.exe with normal certificate checks)..."
            & $curl -fL --retry 2 --retry-delay 2 -o $out $url
            if ($LASTEXITCODE -eq 0 -and (Test-Path $out) -and (Get-Item $out).Length -gt 1MB) { return }
            Remove-Item $out -Force -ErrorAction SilentlyContinue
            Start-Sleep -Seconds 2
        }

        Write-Warning "Standard TLS revocation checking may be blocked by this network."
        Write-Host "Final fallback: curl.exe --ssl-no-revoke (certificate chain and hostname validation remain enabled)."
        & $curl --ssl-no-revoke -fL --retry 2 --retry-delay 2 -o $out $url
        if ($LASTEXITCODE -eq 0 -and (Test-Path $out) -and (Get-Item $out).Length -gt 1MB) { return }
        Remove-Item $out -Force -ErrorAction SilentlyContinue
    }

    throw "Could not download $url. Download it manually from the URL shown above and place the archive in the temporary folder, or retry on a network that permits certificate revocation checks."
}
try {
    $needFfmpeg = $true
    if ((Test-Path "$bin\ffmpeg.exe") -and (Test-Path "$bin\ffprobe.exe")) {
        $currentVersion = (& "$bin\ffmpeg.exe" -hide_banner -version 2>&1 | Select-Object -First 1)
        if ($currentVersion -match '^ffmpeg version 7\.1\.1\b') {
            Write-Host "Compatible pinned FFmpeg already present: $currentVersion"
            $needFfmpeg = $false
        } else {
            Write-Host "Replacing incompatible or unpinned FFmpeg: $currentVersion"
        }
    }

    if ($needFfmpeg) {
        Write-Host 'Downloading pinned FFmpeg 7.1.1 from the GitHub release...'
        $zip = "$tmp\ffmpeg.zip"
        Get-File 'https://github.com/GyanD/codexffmpeg/releases/download/7.1.1/ffmpeg-7.1.1-essentials_build.zip' $zip
        Expand-Archive $zip -DestinationPath "$tmp\ffmpeg" -Force
        $ff = Get-ChildItem "$tmp\ffmpeg" -Recurse -Filter ffmpeg.exe | Select-Object -First 1
        $fp = Get-ChildItem "$tmp\ffmpeg" -Recurse -Filter ffprobe.exe | Select-Object -First 1
        if (-not $ff -or -not $fp) { throw 'Downloaded FFmpeg archive does not contain ffmpeg.exe and ffprobe.exe.' }
        Copy-Item $ff.FullName "$bin\ffmpeg.exe" -Force
        Copy-Item $fp.FullName "$bin\ffprobe.exe" -Force
        $ffmpegVersion = (& "$bin\ffmpeg.exe" -hide_banner -version 2>&1 | Select-Object -First 1)
        if ($ffmpegVersion -notmatch '^ffmpeg version 7\.1\.1\b') { throw "Unexpected FFmpeg version after installation: $ffmpegVersion" }
        Write-Host "Installed: $ffmpegVersion"
    }

    if (-not (Test-Path "$bin\deno.exe")) {
        Write-Host 'Downloading deno (JS runtime required by yt-dlp for YouTube)...'
        $zip = "$tmp\deno.zip"
        try {
            Get-File 'https://github.com/denoland/deno/releases/latest/download/deno-x86_64-pc-windows-msvc.zip' $zip
            Expand-Archive $zip -DestinationPath "$tmp\deno" -Force
            Get-ChildItem "$tmp\deno" -Recurse -Include deno.exe | Copy-Item -Destination $bin -Force
        } catch {
            Write-Host ''
            Write-Host '=================================================================='
            Write-Host 'Automatic download of deno failed. Do it manually:'
            Write-Host '  1. Open in a browser (or via VPN):'
            Write-Host '     https://github.com/denoland/deno/releases/latest'
            Write-Host '  2. Download deno-x86_64-pc-windows-msvc.zip'
            Write-Host "  3. Extract deno.exe into: $bin"
            Write-Host '  4. Run build.bat again (ffmpeg is already downloaded).'
            Write-Host '=================================================================='
            throw
        }
    } else {
        Write-Host 'deno already present - skipping.'
    }
}
finally {
    Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
}

foreach ($f in 'ffmpeg.exe', 'ffprobe.exe', 'deno.exe') {
    if (-not (Test-Path "$bin\$f")) { throw "Missing $f in bin\" }
}
Write-Host 'Binaries ready in bin\'
