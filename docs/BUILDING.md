# Building on Windows

1. Install Python 3.10+ x64 and Inno Setup 6.
2. Clone/download the repository.
3. Run `build.bat` from the project root.
4. The script creates `.venv`, installs PyInstaller and yt-dlp, downloads FFmpeg + Deno, then creates the portable EXE.
5. If Inno Setup is detected, it also creates an installer under `installer/`.

## FFmpeg download troubleshooting

The downloader pins FFmpeg 7.1.1 because newer FFmpeg builds may require an NVENC API newer than older NVIDIA drivers provide. If normal HTTPS requests fail with `CRYPT_E_REVOCATION_OFFLINE`, the script retries with `curl.exe --ssl-no-revoke`; this disables only revocation checking, not certificate chain or hostname validation. If the pinned upstream asset URL changes, update and verify the release URL and checksum before changing the script.

## Validate GPU encoding

Run the bundled FFmpeg with a tiny synthetic source and the encoder you want to test. `ffmpeg -encoders` is only an inventory; confirm successful initialization and output. See the app log for the selected backend and the reason a fallback occurred.
