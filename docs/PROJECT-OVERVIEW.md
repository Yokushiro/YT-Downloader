# Project overview — YT Downloader 1.2.3

This file records the design and implementation scope of the 1.2.x line.

## Smart Pipeline

1. Inspect source formats before downloading.
2. Select a source at the requested resolution. If the requested resolution is unavailable, report it rather than silently presenting a lower resolution as an exact match.
3. Download the required video and audio streams.
4. Copy compatible streams without re-encoding.
5. Re-encode only the video and/or audio stream that does not match the requested output settings.
6. Mux/remux into the requested container.
7. Verify the resulting file with FFprobe.

Expected log stages: `FORMAT_CHECK`, `DOWNLOAD`, `VIDEO_CONVERT`, `AUDIO_CONVERT`, `MUX`, and `VERIFY`.

## GPU and CPU encoding

- `Auto`: try a compatible hardware encoder, then fall back to CPU when appropriate.
- `GPU`: require hardware encoding and report a clear error if it cannot be initialized; do not silently use CPU.
- `CPU`: use software encoding.

Potential hardware backends are NVIDIA NVENC, AMD AMF and Intel Quick Sync (QSV). Actual codec support varies by GPU generation and driver. FFmpeg listing an encoder is not proof that the hardware can initialize it, so a short real encode probe is required.

The maintainer validated an H.264 NVENC test on a GeForce GTX 970 with NVIDIA driver 582.78 after switching to FFmpeg 7.1.1. This is one tested configuration, not a universal compatibility guarantee.

## Conversion quality presets

`Faster`, `Balanced`, and `Quality` represent relative speed/quality intent. Each backend requires its own mapping; for example, x264 CRF is not equivalent to NVENC CQ or AMF/QSV quality controls. These settings are relevant only when a stream is transcoded. If streams are copied/remuxed, no encoder is invoked and these presets have no effect.

## Downloading FFmpeg

The project pins FFmpeg 7.1.1 to avoid the NVENC API 13.1 requirement found in a newer nightly build, which failed on the maintainer's driver exposing NVENC API 13.0. The download script must validate the archive, verify both `ffmpeg.exe` and `ffprobe.exe`, and replace stale/unpinned binaries rather than accepting files solely because they exist.

A Windows `CRYPT_E_REVOCATION_OFFLINE` error may occur when certificate-revocation endpoints cannot be reached. The script's `curl --ssl-no-revoke` fallback is intended only for that network limitation; it still validates the certificate chain and hostname. Normal certificate validation must remain the default.

## Release and validation status

The 1.2.3 line includes Smart Pipeline work, hardware encoder selection, FFmpeg compatibility handling, improved binary acquisition, build scripts and user documentation. A clean Windows build, packaged installer, and end-to-end YouTube download should be verified before marking a release as fully tested.
