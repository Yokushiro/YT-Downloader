<div align="center">

# YT Downloader

**A Windows desktop YouTube downloader with smart stream selection and GPU-aware conversion.**

[![Version](https://img.shields.io/badge/version-1.2.3-blue)](https://github.com/Yokushiro/YT-Downloader/releases)
[![Platform](https://img.shields.io/badge/platform-Windows%2010%2F11-0078D6)](#requirements)
[![Author](https://img.shields.io/badge/author-Yokushiro-8A2BE2)](https://github.com/Yokushiro)

*Download only what you need. Convert only what you must.*

</div>

## Features

- **Smart format pipeline** — inspect available video and audio streams before downloading.
- **Exact resolution selection** — when a specific resolution is requested, the app does not silently substitute a lower one.
- **Stream-copy first** — compatible streams are copied without re-encoding; when possible, the output is assembled with a lossless remux.
- **Independent audio/video conversion** — only the stream that does not match the requested output is transcoded.
- **Output verification** — FFprobe checks the resulting container, resolution and codecs.
- **GPU / CPU encoding modes** — Auto, strict GPU, or CPU. Available hardware encoders depend on GPU, driver, codec and FFmpeg build.
- **YouTube cookies support** — browser-based authentication and Netscape `cookies.txt` workflow.
- **Detailed logs** — processing stages and diagnostic messages.

## Encoding modes

| Mode | Behaviour |
|---|---|
| **Auto** | Tries a compatible hardware encoder; falls back to CPU when hardware encoding is unavailable. |
| **GPU** | Requires a working compatible hardware encoder. It does not silently fall back to CPU. |
| **CPU** | Uses software encoding through FFmpeg. |

Supported hardware backends exposed by the bundled FFmpeg may include NVIDIA NVENC, AMD AMF and Intel Quick Sync (QSV). This does **not** mean every GPU supports every codec. The app probes an actual encode because listing an encoder in FFmpeg is not proof that the installed driver can initialize it.

### Conversion quality presets

The **Faster / Balanced / Quality** selector controls the quality-versus-speed trade-off during transcoding:

- **Faster** — prioritizes encoding speed; generally uses faster presets and may produce larger files at comparable visual quality.
- **Balanced** — middle ground between speed, compression efficiency and visual quality.
- **Quality** — prioritizes compression efficiency and visual quality; takes longer.

The app maps these choices to encoder-specific settings. CPU x264, NVENC, AMF and QSV do not share identical quality parameters, so the same label is a practical intent, not a promise of identical bitrate, file size or image quality across different GPUs. These presets matter only when a stream is actually re-encoded; stream copy/remux does not use them.

## Requirements

- Windows 10/11 x64.
- Internet connection for the build process and downloading media.
- Python 3.10+ and Inno Setup 6 to build the Windows application.
- FFmpeg and Deno are downloaded by `fetch_binaries.ps1` during build.

## Build from source

1. Install Python 3.10+ (include the Python launcher) and [Inno Setup 6](https://jrsoftware.org/isdl.php).
2. Clone this repository:

   ```powershell
   git clone https://github.com/Yokushiro/YT-Downloader.git
   cd YT-Downloader
   ```

3. Run `build.bat`.
4. The portable executable is created at `dist/YT-Downloader.exe`. If Inno Setup is installed, the installer is created in `installer/`.

The build script downloads pinned FFmpeg binaries and Deno. If your network blocks certificate revocation checks, the FFmpeg downloader has a `curl --ssl-no-revoke` fallback. Use it only as a network-compatibility fallback; normal certificate-chain and hostname validation remain enabled.

## YouTube cookies

If YouTube requires authentication, export cookies in Netscape `cookies.txt` format and select the file in the application. See [docs/COOKIES.md](docs/COOKIES.md).

## Documentation

- [Changelog](docs/CHANGELOG-RU.md)
- [GPU encoding guide](docs/GPU-ENCODING.md)
- [Cookies guide](docs/COOKIES.md)
- [Build and troubleshooting](docs/BUILDING.md)

## Known limitations

- Hardware encoding availability depends on the exact GPU model, driver version, FFmpeg build and requested codec.
- VP9 output uses software encoding in the current implementation.
- Downloading and remuxing are not accelerated by the video encoder; GPU acceleration applies to supported transcoding stages.
- YouTube may change its delivery/authentication mechanisms. Keep yt-dlp updated from the application when downloads stop working.

## Publish the source and build a release

The repository includes a Windows GitHub Actions workflow. To upload the source tree from this ZIP and trigger the `v1.2.3` release workflow:

1. Extract the project ZIP.
2. Open PowerShell in the extracted project folder.
3. Run `Set-ExecutionPolicy -Scope Process Bypass` if the current policy blocks local scripts.
4. Run `.\publish-to-github.ps1`.
5. Sign in through Git Credential Manager if Git requests authentication, then monitor the Actions page.

The workflow creates the GitHub Release and attaches `YT-Downloader.exe` after the build succeeds. Do not treat a failed or still-running workflow as a published binary release.

## Support the project

If YT Downloader is useful to you, you can support development on [Boosty](https://boosty.to/yokushiro/donate).

## Credits

Created by **Lev (Yokushiro) Afanasyev**. Uses [yt-dlp](https://github.com/yt-dlp/yt-dlp), [FFmpeg](https://ffmpeg.org/) and [Deno](https://deno.com/).
