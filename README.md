# YT Downloader

**Yokushiro · Windows desktop video downloader**

YT Downloader is a Windows desktop application built around `yt-dlp` and FFmpeg. It provides selectable output formats, video and audio codecs, resolution options, cookie-based authentication, and a Smart Pipeline intended to avoid unnecessary re-encoding.

> **Release status:** v1.2.3 project files are being prepared. Hardware encoding and clean-install behavior must be validated on additional Windows systems before this release is considered production-ready.

## Features

- Download video and audio using yt-dlp.
- Choose resolution, output container, video codec, and audio codec.
- Smart Pipeline: inspect available source formats; preserve compatible streams and remux where possible; convert only streams that do not match the selected output settings.
- CPU encoding and hardware encoder discovery for NVIDIA NVENC, AMD AMF, and Intel Quick Sync, subject to GPU, driver, and FFmpeg support.
- Encoding profiles: Faster, Balanced, and Quality. These map to encoder-specific controls and are not guaranteed to produce identical bitrates or file sizes across hardware vendors.
- Final-output inspection with FFprobe.
- YouTube cookie import for videos requiring authentication.

## Encoding modes

| Mode | Behavior |
|---|---|
| Auto | Try a compatible hardware encoder, then fall back to CPU when appropriate. |
| GPU | Require an available hardware encoder; do not silently fall back to CPU. |
| CPU | Use software encoding. |

### Conversion quality

- **Faster** prioritizes encoding speed and may produce larger files at comparable visual quality.
- **Balanced** aims for a practical compromise between speed and quality.
- **Quality** spends more time on encoding to preserve detail at a comparable output size or quality target.

The exact rate-control implementation differs by encoder (for example, x264 CRF versus NVENC/AMF/QSV quality controls). A preset is a preference, not a promise of a fixed bitrate, size, or identical quality across devices.

## Requirements

- Windows 10/11 x64.
- Python 3.12+ for source execution (the build script installs project dependencies).
- FFmpeg/FFprobe supplied by `scripts/fetch_binaries.ps1` / `fetch_binaries.ps1`.
- For hardware encoding: a supported GPU, a compatible vendor driver, and an FFmpeg build containing the required encoder.

## Build from source

1. Download or clone this repository.
2. Run `build.bat` from the project directory.
3. The build script installs Python dependencies and obtains the required media tools.
4. The Windows executable/build output is written by the build script.

See [docs/BUILDING.md](docs/BUILDING.md) for details.

## YouTube cookies

Some videos require an authenticated YouTube session. Follow [docs/COOKIES.md](docs/COOKIES.md). Never commit your cookies file, credentials, or personal download logs.

## Documentation

- [Build instructions](docs/BUILDING.md)
- [GPU encoding](docs/GPU-ENCODING.md)
- [YouTube cookies](docs/COOKIES.md)
- [Changelog (RU)](docs/CHANGELOG-RU.md)

## Known limitations and testing status

Hardware encoder availability depends on the exact GPU generation, driver, operating system, and FFmpeg build. The GTX 970 has been confirmed by the project maintainer to complete a short H.264 NVENC test with FFmpeg 7.1.1 on driver 582.78. That does not establish support for every GPU model or codec.

A successful source-level check is not equivalent to a clean Windows install, packaged EXE validation, or full YouTube download test. Please report your Windows version, GPU model, driver version, FFmpeg version, and relevant log output when opening an issue. Remove cookies, tokens, and private URLs before sharing logs.

## Contributing

Bug reports and pull requests are welcome. Please include reproducible steps and sanitized logs. Avoid uploading copyrighted media, personal cookies, or private credentials.

## License

A license has not yet been selected for this repository. Until a license file is added, all rights are reserved by the copyright holder; do not assume the code is available for reuse under an open-source license.
