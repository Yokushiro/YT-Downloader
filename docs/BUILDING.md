# Windows build guide

## Prerequisites

- Windows 10/11 x64.
- Python x64 (Python Launcher `py` recommended).
- Inno Setup 6 (optional; required only to produce the installer).
- Internet access to PyPI and GitHub Releases.

## Build

1. Clone the repository:

   ```powershell
   git clone https://github.com/Yokushiro/YT-Downloader.git
   cd YT-Downloader
   ```

2. Run `build.bat`.
3. The script creates `.venv`, installs PyInstaller and yt-dlp, downloads FFmpeg/FFprobe and Deno, then packages the application.
4. Expected portable output: `dist/YT-Downloader.exe`.
5. If Inno Setup 6 is detected, the installer is generated in `installer/`.

## FFmpeg download troubleshooting

The project pins FFmpeg 7.1.1 to avoid the NVENC API 13.1 requirement found in a newer nightly build. The downloader validates the installed version and replaces stale or unpinned binaries.

If PowerShell's `Invoke-WebRequest` returns 404, check the release URL in `fetch_binaries.ps1` and ensure the pinned archive asset exists. If Windows curl reports `CRYPT_E_REVOCATION_OFFLINE`, the machine/network cannot reach a certificate revocation endpoint. The script retries normal TLS first and may use `curl --ssl-no-revoke` as a fallback; certificate chain and hostname validation remain active. Prefer fixing access to CRL/OCSP endpoints when possible.

## CI

`.github/workflows/build-windows.yml` builds on Windows when manually dispatched or when a `v*` tag is pushed. The workflow uploads the portable executable as an Actions artifact. An artifact is not automatically a GitHub Release asset; publishing a Release and attaching binaries is a separate step.
