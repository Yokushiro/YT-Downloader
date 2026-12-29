# -*- coding: utf-8 -*-
"""YT Downloader — графический интерфейс для yt-dlp.

yt-dlp подключается как библиотека, ffmpeg/ffprobe и deno лежат в папке bin/
(при сборке PyInstaller они упаковываются внутрь программы).
"""
import ctypes
import hashlib
import itertools
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import tempfile
import urllib.request
import webbrowser
import zipimport
from concurrent.futures import ThreadPoolExecutor
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

# В режиме --windowed у процесса нет stdout/stderr — yt-dlp на них пишет.
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w")

VERSION = "1.2.3"

# --------------------------------------------------------------------------
# Пути к встроенным бинарникам
# --------------------------------------------------------------------------
if getattr(sys, "frozen", False):
    BASE_DIR = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
BIN_DIR = os.path.join(BASE_DIR, "bin")
os.environ["PATH"] = BIN_DIR + os.pathsep + os.environ.get("PATH", "")

SETTINGS_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "YT-Downloader")
SETTINGS_FILE = os.path.join(SETTINGS_DIR, "settings.json")

# --------------------------------------------------------------------------
# Обновление yt-dlp без пересборки программы.
# Свежие wheel-файлы yt-dlp (nightly) и yt-dlp-ejs хранятся в папке настроек и
# подключаются раньше встроенных копий. При выходе новой версии программы
# обновление сбрасывается — берётся yt-dlp, встроенный в новую сборку.
# --------------------------------------------------------------------------
OVERRIDE_DIR = os.path.join(SETTINGS_DIR, "override")
OVERRIDE_META = os.path.join(OVERRIDE_DIR, "override.json")
OVERRIDE_PACKAGES = ("yt_dlp", "yt_dlp_ejs")


class ZipOverrideFinder:
    def __init__(self, paths):
        self.importers = [zipimport.zipimporter(p) for p in paths]

    def find_spec(self, fullname, path=None, target=None):
        if fullname.split(".")[0] not in OVERRIDE_PACKAGES:
            return None
        for importer in self.importers:
            spec = importer.find_spec(fullname)
            if spec is not None:
                return spec
        return None


def discard_override():
    shutil.rmtree(OVERRIDE_DIR, ignore_errors=True)


def apply_override():
    """Подключает скачанные wheel-файлы. Возвращает True, если подмена включена."""
    try:
        with open(OVERRIDE_META, "r", encoding="utf-8") as f:
            meta = json.load(f)
    except Exception:
        return False
    files = [os.path.join(OVERRIDE_DIR, n) for n in meta.get("files", [])]
    if meta.get("app_version") != VERSION or not files or not all(os.path.isfile(p) for p in files):
        discard_override()
        return False
    sys.meta_path.insert(0, ZipOverrideFinder(files))
    return True


OVERRIDE_ACTIVE = apply_override()
try:
    import yt_dlp  # noqa: E402
except Exception:
    if not OVERRIDE_ACTIVE:
        raise
    # обновлённая версия не загрузилась — откатываемся к встроенной
    sys.meta_path[:] = [f for f in sys.meta_path if not isinstance(f, ZipOverrideFinder)]
    for _name in [m for m in sys.modules if m.split(".")[0] in OVERRIDE_PACKAGES]:
        del sys.modules[_name]
    discard_override()
    OVERRIDE_ACTIVE = False
    import yt_dlp  # noqa: E402

YTDLP_VERSION = yt_dlp.version.__version__

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
except Exception:
    pass

# --------------------------------------------------------------------------
# Варианты выбора в интерфейсе
# --------------------------------------------------------------------------
RES_MAP = {
    "Лучшее доступное": None,
    "2160p (4K)": 2160,
    "1440p (2K)": 1440,
    "1080p (Full HD)": 1080,
    "720p (HD)": 720,
    "480p": 480,
    "360p": 360,
    "240p": 240,
}
AUDIO_ONLY = "Только аудио"
RES_CHOICES = list(RES_MAP) + [AUDIO_ONLY]

# значение — регулярка для фильтра [vcodec~=...]
CODEC_MAP = {
    "Авто": None,
    "H.264 (AVC)": r"^avc1",
    "H.265 (HEVC)": r"^(hev1|hvc1)",
    "VP9": r"^vp0?9",
    "AV1": r"^av01",
}
# аудиокодек потока при скачивании видео (регулярка для фильтра [acodec~=...])
AUDIO_CODEC_MAP = {
    "Авто": None,
    "AAC": r"^(mp4a|aac)",
    "Opus": r"^opus",
    "Vorbis": r"^vorbis",
    "MP3": r"^mp3",
}
VIDEO_EXT = ["mp4", "mkv", "webm", "mov"]
AUDIO_EXT = ["mp3", "m4a", "opus", "flac", "wav", "aac"]

CODEC_NAMES = {"avc1": "H.264", "hev1": "HEVC", "hvc1": "HEVC", "vp09": "VP9", "vp9": "VP9", "av01": "AV1"}

AUDIO_NAMES = {"mp4a": "AAC", "aac": "AAC", "opus": "Opus", "vorbis": "Vorbis", "mp3": "MP3"}

AUTHOR = "Лев (Yokushiro) Афанасьев"
DONATE_URL = "https://boosty.to/yokushiro/donate"

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


class Cancelled(Exception):
    pass


class QuietLogger:
    """Логгер-заглушка: yt-dlp ничего не пишет в консоль, ошибки сохраняем."""

    def __init__(self):
        self.last_error = ""

    def debug(self, msg):
        pass

    def info(self, msg):
        pass

    def warning(self, msg):
        pass

    def error(self, msg):
        self.last_error = str(msg)


# --------------------------------------------------------------------------
# Загрузка свежего yt-dlp с PyPI
# --------------------------------------------------------------------------
PYPI_URL = "https://pypi.org/pypi/{}/json"


def _http_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": f"YT-Downloader/{VERSION}"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.load(resp)


def _pick_wheel(files):
    for f in files:
        if f.get("packagetype") == "bdist_wheel" and not f.get("yanked") and f["filename"].endswith("none-any.whl"):
            return f
    return None


def _download_file(url, dest, sha256):
    digest = hashlib.sha256()
    req = urllib.request.Request(url, headers={"User-Agent": f"YT-Downloader/{VERSION}"})
    tmp = dest + ".part"
    with urllib.request.urlopen(req, timeout=60) as resp, open(tmp, "wb") as out:
        while True:
            chunk = resp.read(65536)
            if not chunk:
                break
            digest.update(chunk)
            out.write(chunk)
    if digest.hexdigest() != sha256:
        os.remove(tmp)
        raise RuntimeError("Контрольная сумма загруженного файла не совпала")
    os.replace(tmp, dest)


def _version_tuple(v):
    v = re.sub(r"\.dev\d+$", "", v)
    return tuple(int(x) for x in re.findall(r"\d+", v))


def install_latest_ytdlp():
    """Скачивает самую свежую версию yt-dlp (включая nightly). Возвращает {'updated': bool, 'version': str}."""
    best = None
    for ver, files in _http_json(PYPI_URL.format("yt-dlp"))["releases"].items():
        wheel = _pick_wheel(files)
        if wheel and (best is None or wheel["upload_time_iso_8601"] > best[2]["upload_time_iso_8601"]):
            best = (ver, wheel, wheel)
    if best is None:
        raise RuntimeError("На PyPI не найден пакет yt-dlp")
    latest, wheel = best[0], best[1]
    if _version_tuple(latest) <= _version_tuple(YTDLP_VERSION):
        return {"updated": False, "version": YTDLP_VERSION}

    wheels = [wheel]
    # yt-dlp требует строго согласованную версию yt-dlp-ejs (решение JS-проверок YouTube)
    info = _http_json(f"https://pypi.org/pypi/yt-dlp/{latest}/json")["info"]
    for req in info.get("requires_dist") or []:
        m = re.match(r"yt-dlp-ejs\s*(?:==\s*([0-9A-Za-z.]+))?", req)
        if m:
            ejs = _http_json(PYPI_URL.format("yt-dlp-ejs") if not m.group(1) else f"https://pypi.org/pypi/yt-dlp-ejs/{m.group(1)}/json")
            ejs_wheel = _pick_wheel(ejs["urls"])
            if not ejs_wheel:
                raise RuntimeError("Не найден пакет yt-dlp-ejs")
            wheels.append(ejs_wheel)
            break

    os.makedirs(OVERRIDE_DIR, exist_ok=True)
    names = []
    for w in wheels:
        _download_file(w["url"], os.path.join(OVERRIDE_DIR, w["filename"]), w["digests"]["sha256"])
        names.append(w["filename"])
    with open(OVERRIDE_META, "w", encoding="utf-8") as f:
        json.dump({"app_version": VERSION, "yt_dlp": latest, "files": names}, f, indent=2)
    for name in os.listdir(OVERRIDE_DIR):  # убрать старые wheel-файлы
        if name not in names and name != "override.json":
            try:
                os.remove(os.path.join(OVERRIDE_DIR, name))
            except OSError:
                pass
    return {"updated": True, "version": re.sub(r"\.dev\d+$", "", latest)}


# --------------------------------------------------------------------------
# Вспомогательные функции
# --------------------------------------------------------------------------
def fmt_speed(bps):
    if not bps:
        return ""
    units = ["Б/с", "КБ/с", "МБ/с", "ГБ/с"]
    v, i = float(bps), 0
    while v >= 1024 and i < len(units) - 1:
        v /= 1024
        i += 1
    return f"{v:.1f} {units[i]}"


def fmt_eta(sec):
    if sec is None:
        return ""
    m, s = divmod(int(sec), 60)
    h, m = divmod(m, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def clean_error(e, logger=None):
    text = (logger.last_error if logger and logger.last_error else str(e)) or e.__class__.__name__
    text = ANSI_RE.sub("", text).replace("ERROR: ", "").strip()
    low = text.lower()
    if ("sign in to confirm" in low or "confirm you're not a bot" in low
            or "confirm you’re not a bot" in low or "not a bot" in low):
        return ("YouTube требует подтверждение входа (антибот-защита). "
                "Выберите в поле «Cookies YouTube» браузер, в котором вы вошли в YouTube "
                "(Chrome / Edge / Firefox), закройте этот браузер и повторите загрузку. "
                "Если не помогло — обновите yt-dlp кнопкой выше. "
                "Для части роликов вход или подтверждение со стороны YouTube обязательны.")
    if "failed to decrypt with dpapi" in low or "dpapi" in low:
        return ("Chrome не разрешил yt-dlp расшифровать cookies (DPAPI / App-Bound Encryption). "
                "Выберите экспортированный файл cookies.txt. Если файл уже выбран, проверьте его кнопкой "
                "«Проверить cookies». Убедитесь, что экспорт выполнен из авторизованного YouTube.")
    if "could not copy" in low and "cookie" in low:
        return ("Не удалось прочитать cookies браузера. Полностью закройте выбранный браузер "
                "и повторите загрузку; также проверьте, что профиль браузера не заблокирован.")
    return text[:500]


def video_key(url):
    """Stable identity for common YouTube URL forms; falls back to normalized URL."""
    from urllib.parse import urlparse, parse_qs
    try:
        p = urlparse(url.strip())
        host = (p.hostname or "").lower()
        path = p.path.strip("/")
        qs = parse_qs(p.query)
        vid = None
        if host.endswith("youtu.be"):
            vid = path.split("/")[0]
        elif host.endswith("youtube.com") or host.endswith("youtube-nocookie.com"):
            if path == "watch":
                vid = (qs.get("v") or [None])[0]
            elif path.startswith(("shorts/", "embed/", "live/")):
                vid = path.split("/", 1)[1].split("/")[0]
        if vid:
            return "youtube:" + vid
        return p.scheme.lower() + "://" + (p.netloc or "").lower() + p.path.rstrip("/") + (("?" + p.query) if p.query else "")
    except Exception:
        return url.strip()


def parse_urls(raw):
    seen, out = set(), []
    for token in re.split(r"\\s+", raw.strip()):
        if token.lower().startswith(("http://", "https://")):
            key = video_key(token)
            if key not in seen:
                seen.add(key)
                out.append(token)
    return out


def validate_cookie_file(path):
    """Validate an exported Netscape cookies file without exposing cookie values."""
    if not path:
        return None
    if not os.path.isfile(path):
        raise ValueError("Указанный файл cookies.txt не найден. Проверьте путь или выберите файл заново.")
    if os.path.getsize(path) == 0:
        raise ValueError("Файл cookies.txt пустой. Экспортируйте cookies YouTube заново.")
    found = False
    try:
        with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
            for line in f:
                line = line.rstrip("\\r\\n")
                if not line or (line.startswith("#") and not line.startswith("#HttpOnly_")):
                    continue
                # Netscape files are normally tab-separated, but some browser
                # exporters write spaces or mixed whitespace. Split into 7 fields
                # while preserving the cookie value (which may contain spaces).
                fields = line.split("\\t") if "\\t" in line else line.split(None, 6)
                if len(fields) < 7:
                    fields = re.split(r"\\s+", line.strip(), maxsplit=6)
                if len(fields) >= 7:
                    domain = fields[0].lower()
                    if domain.startswith("#httponly_"):
                        domain = domain[len("#httponly_"):]
                    if domain.lstrip(".") in ("youtube.com", "www.youtube.com", "google.com", "www.google.com") or domain.endswith(".youtube.com") or domain.endswith(".google.com"):
                        found = True
                        break
    except OSError as e:
        raise ValueError(f"Не удалось прочитать cookies.txt: {e}")
    if not found:
        raise ValueError("Файл не похож на Netscape cookies.txt или в нём нет cookies YouTube/Google. Экспортируйте cookies именно для youtube.com.")
    return os.path.abspath(path)

def common_opts(logger, cookies_browser=None, cookie_file=None):
    opts = {
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "logger": logger,
        "ffmpeg_location": BIN_DIR,
        "windowsfilenames": True,
    }
    # YouTube increasingly requires a logged-in browser session for some videos.
    # yt-dlp reads cookies directly; no password or cookie file is stored by this app.
    if cookie_file:
        # При указанном файле никогда не переключаемся незаметно на cookies браузера.
        opts["cookiefile"] = validate_cookie_file(cookie_file)
    elif cookies_browser and cookies_browser != "Не использовать":
        browser_name = {"Google Chrome": "chrome", "Microsoft Edge": "edge", "Firefox": "firefox"}.get(cookies_browser)
        if browser_name:
            opts["cookiesfrombrowser"] = (browser_name,)
    deno = os.path.join(BIN_DIR, "deno.exe")
    if os.path.isfile(deno):  # JS-рантайм нужен для YouTube
        opts["js_runtimes"] = {"deno": {"path": deno}}
    return opts


def build_format(height, vregex, container, aregex=None):
    """Строка формата yt-dlp. Если нужного кодека нет — запасные варианты с ослаблением фильтров."""
    if container == "webm" and not vregex:
        vregex = r"^(vp0?9|av01)"
    if container == "webm" and not aregex:
        aregex = r"^(opus|vorbis)"
    h = f"[height<={height}]" if height else ""
    vf = f"[vcodec~='{vregex}']" if vregex else ""
    af = f"[acodec~='{aregex}']" if aregex else ""
    # При выборе «Лучшее доступное» или 1440p/4K сначала ищем
    # максимальное разрешение без ограничения видеокодека. YouTube
    # обычно отдаёт 1440p/2160p в VP9/AV1, тогда как AVC часто
    # ограничен 1080p. Для Full HD и ниже сохраняем приоритет выбранного кодека.
    if height is None or height >= 1440:
        parts = [
            f"bv*{h}+ba{af}",
            f"bv*{h}+ba",
            f"bv*{h}{vf}+ba{af}",
            f"bv*{h}{vf}+ba",
            f"b{h}",
            f"b{h}{vf}",
        ]
    else:
        parts = [
            f"bv*{h}{vf}+ba{af}",  # выбранный кодек в приоритете
            f"bv*{h}+ba{af}",      # запасной вариант без фильтра видеокодека
            f"bv*{h}{vf}+ba",
            f"b{h}{vf}",
            f"bv*{h}+ba",
            f"b{h}",
        ]
    out = []
    for part in parts:
        if part not in out:
            out.append(part)
    return "/".join(out)


def flatten(info, fallback):
    """Разворачивает плейлисты/каналы в список (url, title)."""
    if not info:
        yield fallback, fallback
        return
    if info.get("_type") in ("playlist", "multi_video") and info.get("entries") is not None:
        for e in info["entries"]:
            if e:
                yield from flatten(e, fallback)
        return
    url = info.get("webpage_url") or info.get("url") or fallback
    yield url, (info.get("title") or url)


def expand_url(url, cookies_browser=None, cookie_file=None):
    logger = QuietLogger()
    opts = common_opts(logger, cookies_browser, cookie_file)
    opts.update({"extract_flat": "in_playlist", "skip_download": True})
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False)
    items = list(flatten(info, url))
    return items or [(url, url)]



# --------------------------------------------------------------------------
# Точный подбор исходных потоков и формирование конечного файла
# --------------------------------------------------------------------------
VIDEO_CODEC_RULES = {
    "H.264 (AVC)": (r"^(avc1|avc|h264)", "libx264", "h264"),
    "H.265 (HEVC)": (r"^(hev1|hvc1|hevc)", "libx265", "hevc"),
    "VP9": (r"^(vp0?9)", "libvpx-vp9", "vp9"),
    "AV1": (r"^(av01|av1)", "libaom-av1", "av1"),
}
AUDIO_CODEC_RULES = {
    "AAC": (r"^(mp4a|aac)", "aac", "aac"),
    "Opus": (r"^opus", "libopus", "opus"),
    "Vorbis": (r"^vorbis", "libvorbis", "vorbis"),
    "MP3": (r"^(mp3|mp3float)", "libmp3lame", "mp3"),
}

def codec_family(codec, rules):
    value = (codec or "").lower()
    for name, (pattern, _encoder, family) in rules.items():
        if re.search(pattern, value):
            return family
    return "unknown"

def select_source_formats(formats, height, video_name, audio_name):
    """Выбирает реальные YouTube-потоки. Для заданного разрешения требуется точная высота."""
    usable = [f for f in formats if f.get("format_id") and not f.get("has_drm")]
    videos = [f for f in usable if f.get("vcodec") not in (None, "none")]
    audios = [f for f in usable if f.get("acodec") not in (None, "none") and f.get("vcodec") in (None, "none")]
    if height is not None:
        videos = [f for f in videos if f.get("height") == height]
        if not videos:
            available = sorted({int(f["height"]) for f in usable if f.get("vcodec") not in (None, "none") and f.get("height")}, reverse=True)
            raise RuntimeError(f"Запрошено {height}p, но такого разрешения нет у источника. Доступно: {', '.join(map(str, available)) or 'не определено'}p.")
    if not videos:
        raise RuntimeError("Не найден доступный видеопоток.")
    wanted_v = VIDEO_CODEC_RULES.get(video_name)
    wanted_a = AUDIO_CODEC_RULES.get(audio_name)
    def vscore(f):
        exact = bool(wanted_v and re.search(wanted_v[0], (f.get("vcodec") or "").lower()))
        return (int(bool(audios) and f.get("acodec") in (None, "none")), int(exact), int(f.get("fps") or 0), int(f.get("tbr") or 0), int(f.get("filesize") or f.get("filesize_approx") or 0))
    video = max(videos, key=vscore)
    # Если выбранный видеопоток уже содержит звук, используем его; иначе подбираем отдельную дорожку.
    audio = None
    if video.get("acodec") in (None, "none"):
        if not audios:
            raise RuntimeError("Не найден отдельный аудиопоток.")
        def ascore(f):
            exact = bool(wanted_a and re.search(wanted_a[0], (f.get("acodec") or "").lower()))
            return (int(exact), int(f.get("abr") or f.get("tbr") or 0), int(f.get("filesize") or f.get("filesize_approx") or 0))
        audio = max(audios, key=ascore)
    return video, audio

def ffprobe_json(path):
    exe = os.path.join(BIN_DIR, "ffprobe.exe" if os.name == "nt" else "ffprobe")
    if not os.path.isfile(exe):
        exe = shutil.which("ffprobe") or exe
    proc = subprocess.run([exe, "-v", "error", "-show_streams", "-show_format", "-of", "json", path],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode:
        raise RuntimeError("ffprobe не смог проверить итоговый файл: " + (proc.stderr[-700:] or "неизвестная ошибка"))
    return json.loads(proc.stdout)

GPU_ENCODERS = {
    "H.264 (AVC)": [("h264_nvenc", "NVIDIA NVENC"), ("h264_amf", "AMD AMF"), ("h264_qsv", "Intel Quick Sync")],
    "H.265 (HEVC)": [("hevc_nvenc", "NVIDIA NVENC"), ("hevc_amf", "AMD AMF"), ("hevc_qsv", "Intel Quick Sync")],
    "VP9": [],
    "AV1": [("av1_nvenc", "NVIDIA NVENC"), ("av1_amf", "AMD AMF"), ("av1_qsv", "Intel Quick Sync")],
}


def ffmpeg_executable():
    exe = os.path.join(BIN_DIR, "ffmpeg.exe" if os.name == "nt" else "ffmpeg")
    return exe if os.path.isfile(exe) else (shutil.which("ffmpeg") or exe)


def ffmpeg_encoder_names():
    proc = subprocess.run([ffmpeg_executable(), "-hide_banner", "-encoders"], capture_output=True,
                          text=True, encoding="utf-8", errors="replace", timeout=20)
    if proc.returncode not in (0, 1):
        raise RuntimeError("Не удалось получить список кодировщиков FFmpeg: " + proc.stderr[-500:])
    return set(re.findall(r"^\s*[A-Z\.]{6}\s+(\S+)", proc.stdout, re.M))


def probe_hardware_encoder(encoder):
    """Проверяет не только наличие энкодера в FFmpeg, но и запуск с драйвером/GPU."""
    cmd = [ffmpeg_executable(), "-hide_banner", "-loglevel", "error", "-f", "lavfi",
           "-i", "color=c=black:s=128x128:r=1", "-frames:v", "1", "-an", "-c:v", encoder,
           "-f", "null", "-"]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15)
        return proc.returncode == 0, (proc.stderr or "")[-350:]
    except Exception as exc:
        return False, str(exc)


def choose_video_encoder(codec_name, mode, quality):
    """Возвращает (encoder, args, label). GPU mode is strict; Auto may fall back to CPU."""
    rule = VIDEO_CODEC_RULES[codec_name]
    cpu_encoder = rule[1]
    quality_args = {
        "H.264 (AVC)": ["-preset", {"Быстрее":"veryfast", "Баланс":"medium", "Качество":"slow"}[quality], "-crf", "18"],
        "H.265 (HEVC)": ["-preset", {"Быстрее":"veryfast", "Баланс":"medium", "Качество":"slow"}[quality], "-crf", "20"],
        "VP9": ["-deadline", "good", "-cpu-used", {"Быстрее":"5", "Баланс":"2", "Качество":"0"}[quality], "-b:v", "0", "-crf", "30"],
        "AV1": ["-cpu-used", {"Быстрее":"6", "Баланс":"4", "Качество":"2"}[quality], "-crf", "30", "-b:v", "0"],
    }[codec_name]
    if mode == "CPU":
        return cpu_encoder, quality_args, "CPU"
    available = ffmpeg_encoder_names()
    errors = []
    for encoder, label in GPU_ENCODERS.get(codec_name, []):
        if encoder not in available:
            continue
        ok, reason = probe_hardware_encoder(encoder)
        if ok:
            # Encoder-specific rate control: CQ for NVENC, QP for AMF, ICQ for QSV.
            if "nvenc" in encoder:
                args = ["-preset", {"Быстрее":"p1", "Баланс":"p4", "Качество":"p7"}[quality], "-rc", "vbr", "-cq", {"Быстрее":"25", "Баланс":"20", "Качество":"17"}[quality], "-b:v", "0"]
            elif "amf" in encoder:
                args = ["-quality", {"Быстрее":"speed", "Баланс":"balanced", "Качество":"quality"}[quality], "-qp_i", {"Быстрее":"25", "Баланс":"20", "Качество":"17"}[quality], "-qp_p", {"Быстрее":"27", "Баланс":"22", "Качество":"19"}[quality]]
            else:
                args = ["-preset", "veryfast", "-global_quality", {"Быстрее":"25", "Баланс":"20", "Качество":"16"}[quality]]
            return encoder, args, label
        errors.append(f"{label}: {reason}")
    if mode == "GPU":
        detail = "\n".join(errors) if errors else "Встроенный FFmpeg не содержит подходящих аппаратных энкодеров."
        raise RuntimeError(f"GPU-режим недоступен для {codec_name}. Проверьте драйверы и сборку FFmpeg.\n{detail}")
    return cpu_encoder, quality_args, "CPU (GPU недоступен — fallback)"


def build_ffmpeg_command(video_path, audio_path, output_path, cfg, source_video, source_audio):
    """Возвращает команду FFmpeg и перечень операций над потоками."""
    ffmpeg = os.path.join(BIN_DIR, "ffmpeg.exe" if os.name == "nt" else "ffmpeg")
    if not os.path.isfile(ffmpeg):
        ffmpeg = shutil.which("ffmpeg") or ffmpeg
    cmd = [ffmpeg, "-y", "-i", video_path]
    if audio_path:
        cmd += ["-i", audio_path]
    cmd += ["-map", "0:v:0"]
    if audio_path:
        cmd += ["-map", "1:a:0"]
    elif source_audio or source_video.get("acodec") not in (None, "none"):
        cmd += ["-map", "0:a:0?"]
    vname = cfg["video_name"]
    aname = cfg["audio_name"]
    wanted_v = VIDEO_CODEC_RULES.get(vname)
    wanted_a = AUDIO_CODEC_RULES.get(aname)
    src_v = codec_family(source_video.get("vcodec"), VIDEO_CODEC_RULES)
    src_a = codec_family((source_audio or source_video).get("acodec"), AUDIO_CODEC_RULES)
    operations = []
    if wanted_v and src_v != wanted_v[2]:
        encoder, encoder_args, backend = choose_video_encoder(vname, cfg.get("encode_mode", "Auto"), cfg.get("quality", "Баланс"))
        cmd += ["-c:v", encoder] + encoder_args
        operations.append("VIDEO_CONVERT")
        operations.append("ENCODER:" + backend)
    else:
        cmd += ["-c:v", "copy"]
    if wanted_a:
        if src_a != wanted_a[2]:
            cmd += ["-c:a", wanted_a[1]]
            if aname == "AAC": cmd += ["-b:a", "192k"]
            elif aname == "MP3": cmd += ["-b:a", "192k"]
            else: cmd += ["-b:a", "160k"]
            operations.append("AUDIO_CONVERT")
        else:
            cmd += ["-c:a", "copy"]
    else:
        cmd += ["-c:a", "copy"]
    if cfg["ext"] in ("mp4", "mov"):
        cmd += ["-movflags", "+faststart"]
    cmd += [output_path]
    if not operations: operations.append("MUX")
    elif "MUX" not in operations: operations.append("MUX")
    return cmd, operations


# --------------------------------------------------------------------------
# Строка загрузки с собственным прогрессбаром
# --------------------------------------------------------------------------
class Row:
    def __init__(self, parent, title):
        self.frame = ttk.Frame(parent, padding=(8, 5))
        self.frame.pack(fill="x")
        self.title = ttk.Label(self.frame, text=self._short(title), anchor="w")
        self.title.grid(row=0, column=0, columnspan=2, sticky="ew")
        self.bar = ttk.Progressbar(self.frame, maximum=100, mode="determinate")
        self.bar.grid(row=1, column=0, sticky="ew", padx=(0, 10))
        self.status = ttk.Label(self.frame, text="В очереди", width=44, anchor="w")
        self.status.grid(row=1, column=1, sticky="w")
        self.frame.columnconfigure(0, weight=1)
        ttk.Separator(parent).pack(fill="x")

    @staticmethod
    def _short(text, n=110):
        return text if len(text) <= n else text[: n - 1] + "…"

    def set_title(self, title):
        self.title.config(text=self._short(title))

    def set_progress(self, pct, text):
        self.bar["value"] = pct
        self.status.config(text=text, foreground="")

    def finish(self, ok, text):
        if ok:
            self.bar["value"] = 100
            self.status.config(text=text, foreground="#1a7f37")
        elif ok is False:
            self.status.config(text=text, foreground="#c62828")
        else:
            self.status.config(text=text, foreground="#777777")


# --------------------------------------------------------------------------
# Приложение
# --------------------------------------------------------------------------
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"YT Downloader {VERSION} (yt-dlp)")
        self.geometry("920x760")
        self.minsize(780, 560)

        style = ttk.Style(self)
        for theme in ("vista", "clam"):
            if theme in style.theme_names():
                style.theme_use(theme)
                break

        self.q = queue.Queue()
        self.rows = {}
        self.ids = itertools.count(1)
        self.cancel = threading.Event()
        self.running = False
        self.total = self.done = self.errors = 0

        s = self.load_settings()
        self.var_dir = tk.StringVar(value=s.get("folder") or os.path.join(os.path.expanduser("~"), "Videos", "YT-Downloader"))
        self.var_res = tk.StringVar(value=s.get("res") if s.get("res") in RES_CHOICES else "Лучшее доступное")
        self.var_codec = tk.StringVar(value=s.get("codec") if s.get("codec") in CODEC_MAP else "Авто")
        self.var_acodec = tk.StringVar(value=s.get("acodec") if s.get("acodec") in AUDIO_CODEC_MAP else "Авто")
        self.var_ext = tk.StringVar(value=s.get("ext") or "mp4")
        self.var_par = tk.IntVar(value=int(s.get("parallel") or 2))
        self.var_cookies = tk.StringVar(value=s.get("cookies_browser") or "Не использовать")
        self.var_cookie_file = tk.StringVar(value=s.get("cookie_file") or "")
        self.var_encode_mode = tk.StringVar(value=s.get("encode_mode") if s.get("encode_mode") in ("Auto", "GPU", "CPU") else "Auto")
        self.var_quality = tk.StringVar(value=s.get("quality") if s.get("quality") in ("Быстрее", "Баланс", "Качество") else "Баланс")

        self.build_ui()
        self.on_res_change()
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.after(100, self.poll)

    # ---------------- настройки ----------------
    def load_settings(self):
        try:
            with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}

    def save_settings(self):
        try:
            os.makedirs(SETTINGS_DIR, exist_ok=True)
            with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "folder": self.var_dir.get(),
                        "res": self.var_res.get(),
                        "codec": self.var_codec.get(),
                        "acodec": self.var_acodec.get(),
                        "ext": self.var_ext.get(),
                        "parallel": self.var_par.get(),
                        "cookies_browser": self.var_cookies.get(),
                        "cookie_file": self.var_cookie_file.get(),
                        "encode_mode": self.var_encode_mode.get(),
                        "quality": self.var_quality.get(),
                    },
                    f,
                    ensure_ascii=False,
                    indent=2,
                )
        except Exception:
            pass

    # ---------------- интерфейс ----------------
    def build_ui(self):
        root = ttk.Frame(self, padding=10)
        root.pack(fill="both", expand=True)
        root.columnconfigure(0, weight=1)
        root.rowconfigure(5, weight=1)

        # 1. Ссылки
        head = ttk.Frame(root)
        head.grid(row=0, column=0, sticky="ew")
        ttk.Label(head, text="Ссылки: одна — для одного видео, несколько (по одной в строке) — пакетная загрузка").pack(side="left")
        ttk.Button(head, text="Вставить из буфера", command=self.paste).pack(side="right")

        txt_frame = ttk.Frame(root)
        txt_frame.grid(row=1, column=0, sticky="ew", pady=(4, 8))
        txt_frame.columnconfigure(0, weight=1)
        self.txt = tk.Text(txt_frame, height=6, wrap="none", undo=True)
        self.txt.grid(row=0, column=0, sticky="ew")
        sb = ttk.Scrollbar(txt_frame, orient="vertical", command=self.txt.yview)
        sb.grid(row=0, column=1, sticky="ns")
        self.txt.config(yscrollcommand=sb.set)

        # 2. Параметры
        opt = ttk.LabelFrame(root, text="Параметры", padding=8)
        opt.grid(row=2, column=0, sticky="ew")
        for c in (1, 3, 5, 7):
            opt.columnconfigure(c, weight=1)

        ttk.Label(opt, text="Разрешение:").grid(row=0, column=0, sticky="w")
        self.cb_res = ttk.Combobox(opt, textvariable=self.var_res, values=RES_CHOICES, state="readonly", width=16)
        self.cb_res.grid(row=0, column=1, sticky="w", padx=(4, 12))
        self.cb_res.bind("<<ComboboxSelected>>", lambda e: self.on_res_change())

        ttk.Label(opt, text="Видеокодек:").grid(row=0, column=2, sticky="w")
        self.cb_codec = ttk.Combobox(opt, textvariable=self.var_codec, values=list(CODEC_MAP), state="readonly", width=13)
        self.cb_codec.grid(row=0, column=3, sticky="w", padx=(4, 12))

        ttk.Label(opt, text="Аудиокодек:").grid(row=0, column=4, sticky="w")
        self.cb_acodec = ttk.Combobox(opt, textvariable=self.var_acodec, values=list(AUDIO_CODEC_MAP), state="readonly", width=9)
        self.cb_acodec.grid(row=0, column=5, sticky="w", padx=(4, 12))

        ttk.Label(opt, text="Формат файла:").grid(row=0, column=6, sticky="w")
        self.cb_ext = ttk.Combobox(opt, textvariable=self.var_ext, values=VIDEO_EXT, state="readonly", width=7)
        self.cb_ext.grid(row=0, column=7, sticky="w", padx=4)

        ttk.Label(opt, text="Папка:").grid(row=1, column=0, sticky="w", pady=(8, 0))
        ttk.Entry(opt, textvariable=self.var_dir).grid(row=1, column=1, columnspan=6, sticky="ew", padx=(4, 8), pady=(8, 0))
        ttk.Button(opt, text="Обзор…", command=self.browse).grid(row=1, column=7, sticky="e", pady=(8, 0))

        ttk.Label(opt, text="Одновременно:").grid(row=2, column=0, sticky="w", pady=(8, 0))
        ttk.Spinbox(opt, from_=1, to=5, textvariable=self.var_par, width=4).grid(row=2, column=1, sticky="w", padx=4, pady=(8, 0))
        ttk.Label(opt, text="Cookies YouTube:").grid(row=2, column=2, sticky="w", padx=(12, 0), pady=(8, 0))
        self.cb_cookies = ttk.Combobox(
            opt, textvariable=self.var_cookies,
            values=["Не использовать", "Google Chrome", "Microsoft Edge", "Firefox"],
            state="readonly", width=19
        )
        self.cb_cookies.grid(row=2, column=3, sticky="w", padx=4, pady=(8, 0))
        ttk.Label(opt, text="Если YouTube просит войти — выберите браузер, где вы авторизованы.").grid(
            row=2, column=4, columnspan=4, sticky="w", padx=(8, 0), pady=(8, 0)
        )
        ttk.Label(opt, text="Файл cookies.txt:").grid(row=3, column=0, sticky="w", pady=(8, 0))
        ttk.Entry(opt, textvariable=self.var_cookie_file).grid(
            row=3, column=1, columnspan=6, sticky="ew", padx=(4, 8), pady=(8, 0)
        )
        ttk.Button(opt, text="Выбрать…", command=self.browse_cookie_file).grid(
            row=3, column=7, sticky="e", pady=(8, 0)
        )
        ttk.Button(opt, text="Как получить cookies?", command=self.show_cookie_help).grid(
            row=4, column=1, sticky="w", padx=(4, 0), pady=(4, 0)
        )
        ttk.Label(opt, text="Если Chrome выдаёт DPAPI — используйте экспорт cookies.txt.").grid(
            row=5, column=1, columnspan=4, sticky="w", padx=(4, 0), pady=(4, 0)
        )
        self.btn_cookie_test = ttk.Button(opt, text="Проверить cookies", command=self.check_cookies)
        self.btn_cookie_test.grid(row=5, column=7, sticky="e", pady=(4, 0))
        ttk.Label(opt, text="Кодирование видео:").grid(row=6, column=0, sticky="w", pady=(8, 0))
        ttk.Combobox(opt, textvariable=self.var_encode_mode, values=["Auto", "GPU", "CPU"], state="readonly", width=10).grid(row=6, column=1, sticky="w", padx=4, pady=(8, 0))
        ttk.Label(opt, text="Качество:").grid(row=6, column=2, sticky="w", padx=(12, 0), pady=(8, 0))
        ttk.Combobox(opt, textvariable=self.var_quality, values=["Быстрее", "Баланс", "Качество"], state="readonly", width=12).grid(row=6, column=3, sticky="w", padx=4, pady=(8, 0))
        ttk.Label(opt, text="Auto: GPU при наличии, иначе CPU; GPU: без программного fallback.").grid(row=6, column=4, columnspan=4, sticky="w", padx=(8, 0), pady=(8, 0))

        # 3. Кнопки
        btns = ttk.Frame(root)
        btns.grid(row=3, column=0, sticky="ew", pady=8)
        self.btn_start = ttk.Button(btns, text="▶  Скачать", command=self.start)
        self.btn_start.pack(side="left")
        self.btn_cancel = ttk.Button(btns, text="Остановить", command=self.stop, state="disabled")
        self.btn_cancel.pack(side="left", padx=6)
        ttk.Button(btns, text="Очистить список", command=self.clear_rows).pack(side="left")
        ttk.Button(btns, text="Открыть папку", command=self.open_folder).pack(side="left", padx=6)
        self.btn_upd = ttk.Button(btns, text="Обновить yt-dlp", command=self.update_ytdlp)
        self.btn_upd.pack(side="left")
        self.lbl_status = ttk.Label(btns, text="")
        self.lbl_status.pack(side="right")
        ver_text = f"yt-dlp {YTDLP_VERSION}" + (" (обновлён)" if OVERRIDE_ACTIVE else "")
        ttk.Label(btns, text=ver_text, foreground="#666666").pack(side="right", padx=14)

        # 4. Об авторе и поддержка
        about = ttk.Frame(root)
        about.grid(row=4, column=0, sticky="ew", pady=(0, 6))
        ttk.Label(about, text=f"Автор программы — {AUTHOR}. Если программа вам помогла, поддержите разработчика донатом:").pack(anchor="w")
        link = ttk.Label(about, text=DONATE_URL, foreground="#0b57d0", cursor="hand2", font=("Segoe UI", 9, "underline"))
        link.pack(anchor="w")
        link.bind("<Button-1>", lambda e: webbrowser.open(DONATE_URL))

        # 5. Список загрузок с прокруткой
        box = ttk.LabelFrame(root, text="Загрузки", padding=2)
        box.grid(row=5, column=0, sticky="nsew")
        box.rowconfigure(0, weight=1)
        box.columnconfigure(0, weight=1)
        self.canvas = tk.Canvas(box, highlightthickness=0)
        vsb = ttk.Scrollbar(box, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=vsb.set)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        self.inner = ttk.Frame(self.canvas)
        win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(win, width=e.width))
        self.canvas.bind_all("<MouseWheel>", self.on_wheel)

    def on_wheel(self, event):
        if self.focus_get() is self.txt:
            return
        self.canvas.yview_scroll(int(-event.delta / 120), "units")

    def on_res_change(self):
        audio = self.var_res.get() == AUDIO_ONLY
        exts = AUDIO_EXT if audio else VIDEO_EXT
        self.cb_ext.config(values=exts)
        if self.var_ext.get() not in exts:
            self.var_ext.set(exts[0])
        self.cb_codec.config(state="disabled" if audio else "readonly")
        self.cb_acodec.config(state="disabled" if audio else "readonly")

    def paste(self):
        try:
            data = self.clipboard_get()
        except tk.TclError:
            return
        cur = self.txt.get("1.0", "end").strip()
        if cur:
            self.txt.insert("end", "\n")
        self.txt.insert("end", data.strip() + "\n")

    def browse(self):
        d = filedialog.askdirectory(initialdir=self.var_dir.get() or None, title="Папка для сохранения")
        if d:
            self.var_dir.set(os.path.normpath(d))

    def show_cookie_help(self):
        """Пошаговая инструкция по экспорту cookies YouTube."""
        win = tk.Toplevel(self)
        win.title("Как получить cookies YouTube")
        win.transient(self)
        win.resizable(True, True)
        win.geometry("650x470")
        frame = ttk.Frame(win, padding=14)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="Экспорт cookies YouTube через Chrome",
                  font=("Segoe UI", 11, "bold")).pack(anchor="w", pady=(0, 8))
        guide = (
            "1. Откройте новое окно Chrome в режиме инкогнито (Ctrl+Shift+N).\\n\\n"
            "2. Войдите в свой аккаунт YouTube в этом окне.\\n\\n"
            "3. В этой же вкладке откройте https://www.youtube.com/robots.txt\\n\\n"
            "4. Не открывая других вкладок, нажмите значок расширения "
            "Get cookies.txt LOCALLY и экспортируйте cookies в формате Netscape.\\n\\n"
            "5. Закройте окно инкогнито.\\n\\n"
            "6. В YT Downloader нажмите «Выбрать…», укажите новый cookies.txt, "
            "нажмите «Проверить cookies» и попробуйте скачать одно видео.\\n\\n"
            "Если не получилось, повторите экспорт в новом окне инкогнито."
        )
        box = tk.Text(frame, wrap="word", height=15, padx=8, pady=8)
        box.pack(fill="both", expand=True)
        box.insert("1.0", guide)
        box.configure(state="disabled")
        ttk.Label(frame,
                  text="Важно: cookies дают доступ к вашей сессии. Не передавайте файл "
                       "cookies.txt другим людям и удалите его, когда он больше не нужен.",
                  wraplength=610).pack(anchor="w", pady=(10, 8))
        ttk.Button(frame, text="Закрыть", command=win.destroy).pack(anchor="e")

    def browse_cookie_file(self):
        path = filedialog.askopenfilename(
            title="Выберите экспортированный файл cookies.txt",
            filetypes=[("Файлы cookies", "*.txt"), ("Все файлы", "*.*")]
        )
        if path:
            self.var_cookie_file.set(os.path.normpath(path))
            self.var_cookies.set("Не использовать")

    def check_cookies(self):
        path = self.var_cookie_file.get().strip()
        if not path:
            messagebox.showwarning("Проверка cookies", "Сначала выберите файл cookies.txt.")
            return
        try:
            validate_cookie_file(path)
        except Exception as e:
            messagebox.showerror("Файл cookies", str(e))
            return
        self.btn_cookie_test.state(["disabled"])
        self.lbl_status.config(text="Проверяю доступ к ленте подписок YouTube…")
        threading.Thread(target=self._cookie_test_worker, args=(path,), daemon=True).start()

    def _cookie_test_worker(self, path):
        try:
            logger = QuietLogger()
            opts = common_opts(logger, "Не использовать", path)
            opts.update({"extract_flat": True, "playlistend": 1, "skip_download": True})
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info("https://www.youtube.com/feed/subscriptions", download=False)

            # yt-dlp may return different playlist wrapper types across versions.
            # Do not require the exact "_type == playlist" value: a returned
            # entries collection (including an empty one) means extraction worked.
            ok = (
                isinstance(info, dict)
                and (
                    "entries" in info
                    or info.get("_type") in ("playlist", "multi_video", "compat_list")
                )
            )
            if ok:
                entries = info.get("entries")
                count = len(entries) if entries is not None and hasattr(entries, "__len__") else None
                suffix = f" Найдено элементов: {count}." if count is not None else ""
                self.q.put(("cookie_test", True, "YouTube обработал запрос с выбранным cookies.txt." + suffix))
            else:
                details = ""
                if isinstance(info, dict):
                    details = f" Ответ yt-dlp: _type={info.get('_type')!r}, поля={', '.join(sorted(info.keys())[:12])}."
                self.q.put(("cookie_test", False, "Не удалось подтвердить авторизацию через ленту подписок." + details +
                           " Это не обязательно означает, что файл повреждён. Проверьте скачивание конкретного видео; если оно тоже не работает, пришлите полный текст ошибки."))
        except Exception as e:
            self.q.put(("cookie_test", False, clean_error(e)))

    def open_folder(self):
        d = self.var_dir.get()
        if os.path.isdir(d):
            os.startfile(d)

    def clear_rows(self):
        if self.running:
            messagebox.showinfo("Идёт загрузка", "Сначала остановите текущую загрузку.")
            return
        for r in self.rows.values():
            r.frame.destroy()
        for w in self.inner.winfo_children():
            w.destroy()
        self.rows.clear()
        self.total = self.done = self.errors = 0
        self.update_summary()

    def update_summary(self):
        if self.total:
            self.lbl_status.config(text=f"Завершено {self.done} из {self.total}  ·  ошибок: {self.errors}")
        else:
            self.lbl_status.config(text="")

    # ---------------- запуск ----------------
    def start(self):
        urls = parse_urls(self.txt.get("1.0", "end"))
        if not urls:
            messagebox.showwarning("Нет ссылок", "Вставьте хотя бы одну ссылку (http/https).")
            return
        outdir = self.var_dir.get().strip()
        if not outdir:
            messagebox.showwarning("Папка", "Укажите папку для сохранения.")
            return
        try:
            os.makedirs(outdir, exist_ok=True)
        except OSError as e:
            messagebox.showerror("Папка", f"Не удалось создать папку:\n{e}")
            return

        res, codec, ext = self.var_res.get(), self.var_codec.get(), self.var_ext.get()
        audio = res == AUDIO_ONLY
        if not audio and ext == "webm" and codec in ("H.264 (AVC)", "H.265 (HEVC)"):
            messagebox.showerror("Несовместимо", "Контейнер WebM не поддерживает H.264/H.265.\nВыберите mp4/mkv или кодек VP9/AV1.")
            return

        acodec = self.var_acodec.get()
        if not audio and ext == "webm" and acodec in ("AAC", "MP3"):
            messagebox.showerror("Несовместимо", "Контейнер WebM поддерживает только звук Opus/Vorbis.\nВыберите mp4/mkv или аудиокодек Opus/Vorbis.")
            return

        cookie_path = self.var_cookie_file.get().strip()
        if cookie_path:
            try:
                cookie_path = validate_cookie_file(cookie_path)
            except Exception as e:
                messagebox.showerror("Файл cookies", str(e))
                return

        cfg = {
            "outdir": outdir,
            "audio": audio,
            "height": RES_MAP.get(res),
            "vregex": CODEC_MAP[codec],
            "aregex": AUDIO_CODEC_MAP[acodec],
            "video_name": codec,
            "audio_name": acodec,
            "ext": ext,
            "parallel": max(1, min(5, int(self.var_par.get() or 1))),
            "cookies_browser": self.var_cookies.get(),
            "cookie_file": cookie_path,
            "encode_mode": self.var_encode_mode.get(),
            "quality": self.var_quality.get(),
        }
        self.save_settings()
        self.cancel = threading.Event()
        self.running = True
        self.btn_start.state(["disabled"])
        self.btn_cancel.state(["!disabled"])
        self.lbl_status.config(text="Анализ ссылок…")
        threading.Thread(target=self.coordinator, args=(urls, cfg, self.cancel), daemon=True).start()

    def stop(self):
        self.cancel.set()
        self.btn_cancel.state(["disabled"])
        self.lbl_status.config(text="Останавливаю…")

    def on_close(self):
        self.cancel.set()
        self.save_settings()
        self.destroy()

    # ---------------- рабочие потоки ----------------
    def coordinator(self, urls, cfg, cancel):
        pool = ThreadPoolExecutor(max_workers=cfg["parallel"])
        scheduled = set()
        for url in urls:
            if cancel.is_set():
                break
            try:
                items = expand_url(url, cfg.get("cookies_browser"), cfg.get("cookie_file"))
            except Exception as e:  # noqa: BLE001
                rid = next(self.ids)
                self.q.put(("add", rid, url))
                self.q.put(("done", rid, False, clean_error(e)))
                continue
            for u, title in items:
                key = video_key(u)
                if key in scheduled:
                    continue
                scheduled.add(key)
                rid = next(self.ids)
                self.q.put(("add", rid, title))
                pool.submit(self.download_one, rid, u, cfg, cancel)
        pool.shutdown(wait=True)
        self.q.put(("finished",))

    def download_one(self, rid, url, cfg, cancel):
        q = self.q
        if cancel.is_set():
            q.put(("done", rid, None, "Отменено")); return
        logger = QuietLogger()
        def post(pct, label): q.put(("progress", rid, pct, label))
        try:
            post(0, "FORMAT_CHECK · анализирую доступные потоки…")
            analyze_opts = common_opts(logger, cfg.get("cookies_browser"), cfg.get("cookie_file"))
            with yt_dlp.YoutubeDL(analyze_opts) as ydl:
                info = ydl.extract_info(url, download=False)
            if not info: raise RuntimeError("Не удалось получить информацию о видео")
            q.put(("title", rid, info.get("title") or url))
            if cancel.is_set(): raise Cancelled()
            if cfg["audio"]:
                formats = [f for f in info.get("formats", []) if f.get("acodec") not in (None, "none")]
                if not formats: raise RuntimeError("Не найден аудиопоток")
                chosen = max(formats, key=lambda f: (int(f.get("abr") or f.get("tbr") or 0), int(f.get("filesize") or 0)))
                fmt_selector = chosen["format_id"]
                source_video, source_audio = None, chosen
            else:
                source_video, source_audio = select_source_formats(info.get("formats", []), cfg["height"], cfg["video_name"], cfg["audio_name"])
                fmt_selector = source_video["format_id"] + ("+" + source_audio["format_id"] if source_audio else "")
            if cancel.is_set(): raise Cancelled()
            with tempfile.TemporaryDirectory(prefix="yt_downloader_") as tmp:
                dl_opts = common_opts(logger, cfg.get("cookies_browser"), cfg.get("cookie_file"))
                dl_opts.update({"format": fmt_selector, "outtmpl": os.path.join(tmp, "source.%(ext)s"),
                                "noplaylist": True, "retries": 10, "fragment_retries": 10,
                                "concurrent_fragment_downloads": 4, "quiet": True})
                def hook(d):
                    if cancel.is_set(): raise Cancelled()
                    if d.get("status") == "downloading":
                        total = d.get("total_bytes") or d.get("total_bytes_estimate")
                        pct = 5 + 75 * ((d.get("downloaded_bytes") or 0) / total) if total else 10
                        post(min(80, pct), "DOWNLOAD · " + fmt_speed(d.get("speed")) + (f" · осталось {fmt_eta(d.get('eta'))}" if d.get("eta") is not None else ""))
                dl_opts["progress_hooks"] = [hook]
                with yt_dlp.YoutubeDL(dl_opts) as ydl:
                    ydl.download([url])
                files = [os.path.join(tmp, f) for f in os.listdir(tmp) if os.path.isfile(os.path.join(tmp, f))]
                if not files: raise RuntimeError("yt-dlp завершил загрузку, но исходный файл не найден")
                # При выборе одного muxed-потока аудио и видео находятся в одном файле.
                if cfg["audio"]:
                    source_path = files[0]
                    out = os.path.join(cfg["outdir"], self.safe_filename(info.get("title") or "audio", info.get("id"), cfg["ext"]))
                    post(85, "AUDIO_CONVERT · формирую аудиофайл…")
                    ffmpeg = os.path.join(BIN_DIR, "ffmpeg.exe" if os.name == "nt" else "ffmpeg")
                    if not os.path.isfile(ffmpeg): ffmpeg = shutil.which("ffmpeg") or ffmpeg
                    enc = {"mp3":"libmp3lame", "m4a":"aac", "aac":"aac", "opus":"libopus", "flac":"flac", "wav":"pcm_s16le"}.get(cfg["ext"], "copy")
                    cmd = [ffmpeg, "-y", "-i", source_path, "-vn", "-c:a", enc]
                    if enc in ("aac", "libmp3lame"): cmd += ["-b:a", "192k"]
                    cmd += [out]
                    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
                    if proc.returncode: raise RuntimeError("FFmpeg: " + proc.stderr[-900:])
                    post(100, "VERIFY · проверяю результат…")
                    ffprobe_json(out)
                else:
                    # yt-dlp создаёт один файл после склейки split-потоков; если он создал несколько
                    # файлов, используем точные форматные расширения из выбранных метаданных.
                    video_file = next((f for f in files if os.path.splitext(f)[1].lower() not in (".part",)), None)
                    if not video_file: raise RuntimeError("Не найден загруженный видеофайл")
                    audio_file = None
                    if source_audio:
                        # При формате id+id yt-dlp обычно сам склеивает дорожки в один файл.
                        # Не передаём отдельный аудиофайл повторно, если результат уже содержит звук.
                        try:
                            probe = ffprobe_json(video_file)
                            if not any(st.get("codec_type") == "audio" for st in probe.get("streams", [])):
                                audio_file = next((f for f in files if f != video_file), None)
                        except Exception:
                            audio_file = None
                    out = os.path.join(cfg["outdir"], self.safe_filename(info.get("title") or "video", info.get("id"), cfg["ext"]))
                    cmd, stages = build_ffmpeg_command(video_file, audio_file, out, cfg, source_video, source_audio)
                    if "VIDEO_CONVERT" in stages:
                        backend = next((x.split(":", 1)[1] for x in stages if x.startswith("ENCODER:")), "кодировщик")
                        post(83, f"VIDEO_CONVERT · {backend} · перекодирую только видео…")
                    elif "AUDIO_CONVERT" in stages: post(83, "AUDIO_CONVERT · перекодирую только аудио…")
                    else: post(83, "MUX · потоки подходят, выполняю remux без потери качества…")
                    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
                    if proc.returncode: raise RuntimeError("FFmpeg: " + proc.stderr[-1200:])
                    post(97, "VERIFY · проверяю разрешение, кодеки и контейнер…")
                    result = ffprobe_json(out)
                    streams = result.get("streams", [])
                    v = next((x for x in streams if x.get("codec_type") == "video"), None)
                    a = next((x for x in streams if x.get("codec_type") == "audio"), None)
                    if not v: raise RuntimeError("Проверка не пройдена: в итоговом файле нет видеопотока")
                    if cfg["height"] and v.get("height") != cfg["height"]:
                        raise RuntimeError(f"Проверка не пройдена: получено {v.get('height')}p вместо {cfg['height']}p")
                    if cfg["video_name"] != "Авто" and codec_family(v.get("codec_name"), VIDEO_CODEC_RULES) != VIDEO_CODEC_RULES[cfg["video_name"]][2]:
                        raise RuntimeError("Проверка не пройдена: видеокодек итогового файла не соответствует настройке")
                    if cfg["audio_name"] != "Авто" and not a:
                        raise RuntimeError("Проверка не пройдена: в итоговом файле отсутствует аудиопоток")
                    if cfg["audio_name"] != "Авто" and codec_family(a.get("codec_name"), AUDIO_CODEC_RULES) != AUDIO_CODEC_RULES[cfg["audio_name"]][2]:
                        raise RuntimeError("Проверка не пройдена: аудиокодек итогового файла не соответствует настройке")
                    post(100, "VERIFY · OK")
            q.put(("done", rid, True, "Готово · проверка пройдена"))
        except Cancelled:
            q.put(("done", rid, None, "Отменено"))
        except Exception as e:
            q.put(("done", rid, False, clean_error(e, logger)))

    @staticmethod
    def safe_filename(title, video_id, ext):
        name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(title)).strip(" .")[:150] or "video"
        suffix = re.sub(r"[^A-Za-z0-9_-]", "", str(video_id or ""))
        return f"{name} [{suffix}].{ext}" if suffix else f"{name}.{ext}"

    # ---------------- обновление yt-dlp ----------------
    def update_ytdlp(self):
        self.btn_upd.state(["disabled"])
        self.lbl_status.config(text="Проверяю обновления yt-dlp…")
        threading.Thread(target=self._update_worker, daemon=True).start()

    def _update_worker(self):
        try:
            self.q.put(("upd", install_latest_ytdlp()))
        except Exception as e:  # noqa: BLE001
            self.q.put(("upd_err", clean_error(e)))

    def restart(self):
        self.save_settings()
        env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")
        args = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, os.path.abspath(__file__)]
        subprocess.Popen(args, env=env)
        self.destroy()

    # ---------------- обработка сообщений из потоков ----------------
    def poll(self):
        try:
            while True:
                msg = self.q.get_nowait()
                kind = msg[0]
                if kind == "add":
                    self.rows[msg[1]] = Row(self.inner, msg[2])
                    self.total += 1
                    self.update_summary()
                elif kind == "title":
                    self.rows[msg[1]].set_title(msg[2])
                elif kind == "progress":
                    self.rows[msg[1]].set_progress(msg[2], msg[3])
                elif kind == "done":
                    self.rows[msg[1]].finish(msg[2], msg[3])
                    self.done += 1
                    if msg[2] is False:
                        self.errors += 1
                    self.update_summary()
                elif kind == "upd":
                    self.btn_upd.state(["!disabled"])
                    self.update_summary()
                    res = msg[1]
                    if not res["updated"]:
                        messagebox.showinfo("yt-dlp", f"Уже установлена самая свежая версия: {res['version']}.")
                    elif self.running:
                        messagebox.showinfo("yt-dlp", f"Скачана версия {res['version']}. Она применится после перезапуска программы.")
                    elif messagebox.askyesno("yt-dlp", f"Обновлено до {res['version']}.\nПерезапустить программу сейчас?"):
                        self.restart()
                        return
                elif kind == "cookie_test":
                    self.btn_cookie_test.state(["!disabled"])
                    self.update_summary()
                    if msg[1]:
                        messagebox.showinfo("Проверка cookies", msg[2])
                    else:
                        messagebox.showerror("Проверка cookies", msg[2])
                elif kind == "upd_err":
                    self.btn_upd.state(["!disabled"])
                    self.update_summary()
                    messagebox.showerror("Не удалось обновить yt-dlp", msg[1])
                elif kind == "finished":
                    self.running = False
                    self.btn_start.state(["!disabled"])
                    self.btn_cancel.state(["disabled"])
                    self.update_summary()
        except queue.Empty:
            pass
        self.after(100, self.poll)


if __name__ == "__main__":
    App().mainloop()
