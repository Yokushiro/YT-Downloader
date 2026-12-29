# GPU and CPU encoding

YT Downloader uses FFmpeg encoders when a selected output stream must be transcoded.

## Modes

- **Auto**: probe compatible hardware encoding, then fall back to CPU if unavailable.
- **GPU**: require a working hardware encoder; fail with a diagnostic instead of silently switching to CPU.
- **CPU**: software encoding.

## Backends

- NVIDIA: NVENC (`h264_nvenc`, `hevc_nvenc`, `av1_nvenc`, subject to GPU generation and driver).
- AMD: AMF (`h264_amf`, `hevc_amf`, `av1_amf`, subject to GPU/driver support).
- Intel: Quick Sync (`h264_qsv`, `hevc_qsv`, `av1_qsv`, subject to iGPU/dGPU and driver support).
- CPU: software encoders such as `libx264` / `libx265`.

An encoder appearing in `ffmpeg -encoders` only means the FFmpeg build contains it. Device initialization and a short test encode are needed to confirm that the current driver/API can use it. A newer GPU does not automatically require a newer FFmpeg, but compatibility depends on the encoder API and installed driver. Keep the FFmpeg build and driver pairing tested rather than assuming all versions work together.

GPU encoding accelerates supported conversion only. It does not speed up downloading or stream-copy/remux operations. If no conversion is required, the encoder is not started.

## Quality presets

Faster, Balanced and Quality are mapped to backend-specific controls. Their numerical parameters differ across encoders, so do not compare them as identical CRF/CQ/QP values. Choose Faster for throughput, Balanced for everyday use, and Quality when compression efficiency/visual quality matters more than time.
