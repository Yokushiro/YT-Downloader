# GPU and CPU encoding

YT Downloader separates stream acquisition/muxing from encoding. GPU acceleration applies to supported transcoding stages; downloading and stream-copy/remux are not made faster by the video encoder.

## Modes

| Mode | Behavior |
|---|---|
| Auto | Try an available compatible hardware encoder; use CPU fallback if hardware initialization fails. |
| GPU | Require hardware encoding. Report a clear error if the requested hardware encoder cannot initialize. |
| CPU | Use software encoding. |

## Backends

- NVIDIA NVENC — availability depends on NVIDIA GPU generation, driver and requested codec.
- AMD AMF — availability depends on Radeon model, driver and FFmpeg build.
- Intel Quick Sync (QSV) — availability depends on Intel graphics/media capabilities, driver and FFmpeg build.
- VA-API may be available on supported Linux configurations; it is not assumed to be a universal Windows backend.

A codec may be supported for one generation but not another. For example, support for H.264, HEVC and AV1 differs across GPU generations. Encoder names listed by FFmpeg are not enough: a short real encode probe should confirm that the driver and device can initialize.

## Quality presets

- **Faster** — favors speed, often selecting faster encoder presets and lower compression efficiency.
- **Balanced** — compromises speed and compression/visual quality.
- **Quality** — favors compression efficiency and visual quality at the cost of processing time.

These labels are not exact equivalents across vendors. CPU x264 CRF, NVENC CQ, AMF quality/QP and QSV ICQ/QVBR controls have different meanings and ranges. Do not compare them as if they were the same numeric scale. Preset mapping should be implemented per backend and codec.

Presets apply only when the corresponding stream is transcoded. If source streams already match the requested codecs and are copied into the output container, the encoder is not invoked.

## Troubleshooting NVENC

1. Run `nvidia-smi` to confirm that the driver sees the GPU.
2. Run `ffmpeg -hide_banner -encoders` and confirm `h264_nvenc` is listed.
3. Test an actual encode:

   ```powershell
   .\bin\ffmpeg.exe -hide_banner -loglevel verbose -f lavfi -i testsrc2=size=1280x720:rate=30 -t 3 -c:v h264_nvenc -preset p4 -f null NUL
   ```

4. Read the full NVENC API/driver message. An FFmpeg build can include NVENC but require a newer API than the installed driver exposes.
5. Confirm the application uses the same `ffmpeg.exe` that was tested. A PyInstaller one-file application may execute bundled files from a temporary extraction directory.

The maintainer validated H.264 NVENC on GTX 970 with driver 582.78 using FFmpeg 7.1.1. This is a single tested configuration and does not guarantee every encoder/codec/GPU combination.
