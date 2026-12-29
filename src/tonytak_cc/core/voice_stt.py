"""Local speech-to-text transcription for voice messages (faster-whisper + Gemini fallback)."""

from __future__ import annotations

import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from tonytak_cc.core.interfaces import redact_secrets

_WHISPER_PYTHON_CACHE: dict[str, str] = {}

_WHISPER_RUNNER_SCRIPT = r"""
import json, sys, wave
import numpy as np
from faster_whisper import WhisperModel

audio_path = sys.argv[1]
lang = (sys.argv[2] or "").strip().lower()
model_size = (sys.argv[3] or "tiny").strip() or "tiny"

if lang.startswith("ar"):
    lang_arg = "ar"
elif lang.startswith("en"):
    lang_arg = "en"
else:
    lang_arg = None

with wave.open(audio_path, "rb") as wf:
    raw = wf.readframes(wf.getnframes())
audio_arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0

try:
    model = WhisperModel(model_size, device="cpu", compute_type="int8", cpu_threads=2, local_files_only=True)
except Exception:
    model = WhisperModel(model_size, device="cpu", compute_type="int8", cpu_threads=2)

segments, info = model.transcribe(
    audio_arr,
    language=lang_arg,
    beam_size=1,
    vad_filter=False,
)
parts = []
for seg in segments:
    txt = (seg.text or "").strip()
    if txt:
        parts.append(txt)

print(json.dumps({
    "ok": True,
    "text": " ".join(parts).strip(),
    "language": getattr(info, "language", "") or (lang_arg or ""),
    "engine": f"faster-whisper ({model_size})",
}, ensure_ascii=False))
"""


def find_ffmpeg_bin() -> str:
    """Locate an executable ffmpeg binary."""
    found = shutil.which("ffmpeg")
    if found:
        return found
    for candidate in (Path("/usr/bin/ffmpeg"), Path("/usr/local/bin/ffmpeg")):
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return ""


def find_faster_whisper_python(profiles_dir: Path | None = None) -> str:
    """Find a Python interpreter with faster_whisper installed (cached)."""
    cache_key = str(profiles_dir or "")
    if cache_key in _WHISPER_PYTHON_CACHE:
        cached = _WHISPER_PYTHON_CACHE[cache_key]
        if not cached or Path(cached).is_file():
            return cached

    candidates: list[Path] = []
    if profiles_dir is not None:
        candidates.append(Path(profiles_dir).expanduser() / "media-venv" / "bin" / "python")
    candidates.append(Path.home() / ".agy-profiles" / "media-venv" / "bin" / "python")
    candidates.append(Path(sys.executable))
    which_py = shutil.which("python3")
    if which_py:
        candidates.append(Path(which_py))

    seen: set[str] = set()
    for cand in candidates:
        cand_str = str(cand)
        if cand_str in seen or not cand.is_file() or not os.access(cand, os.X_OK):
            continue
        seen.add(cand_str)
        try:
            proc = subprocess.run(
                [cand_str, "-c", "import faster_whisper"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=6.0,
                check=False,
            )
            if proc.returncode == 0:
                _WHISPER_PYTHON_CACHE[cache_key] = cand_str
                return cand_str
        except (OSError, subprocess.SubprocessError):
            continue

    _WHISPER_PYTHON_CACHE[cache_key] = ""
    return ""


def convert_audio_to_wav(src: Path, dst: Path, *, timeout: float = 20.0) -> tuple[bool, str]:
    """Normalize arbitrary browser-recorded audio (webm/ogg/m4a/mp3) to 16kHz mono PCM WAV."""
    ffmpeg = find_ffmpeg_bin()
    if not ffmpeg:
        return False, "ffmpeg is not installed."
    cmd = [
        ffmpeg,
        "-y",
        "-nostdin",
        "-loglevel",
        "error",
        "-i",
        str(src),
        "-ac",
        "1",
        "-ar",
        "16000",
        "-c:a",
        "pcm_s16le",
        str(dst),
    ]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return False, "Audio conversion timed out."
    except OSError as exc:
        return False, redact_secrets(f"Failed to run ffmpeg: {exc}")

    if proc.returncode != 0 or not dst.is_file() or dst.stat().st_size == 0:
        err = redact_secrets((proc.stderr or "").strip() or f"ffmpeg exited with code {proc.returncode}")
        return False, err
    return True, ""


def transcribe_with_faster_whisper(
    wav_path: Path,
    *,
    lang: str = "auto",
    python_bin: str,
    model_size: str = "base",
    timeout: float = 60.0,
) -> dict[str, Any]:
    """Run local faster-whisper transcription in a subprocess."""
    cmd = [python_bin, "-c", _WHISPER_RUNNER_SCRIPT, str(wav_path), lang or "auto", model_size or "base"]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return {
            "ok": False,
            "text": "",
            "language": "",
            "engine": "faster-whisper",
            "error": "Voice transcription timed out.",
        }
    except OSError as exc:
        return {"ok": False, "text": "", "language": "", "engine": "faster-whisper", "error": redact_secrets(str(exc))}

    raw_out = (proc.stdout or "").strip()
    if proc.returncode != 0 or not raw_out:
        err = redact_secrets((proc.stderr or raw_out or f"faster-whisper exited with {proc.returncode}").strip())
        return {"ok": False, "text": "", "language": "", "engine": "faster-whisper", "error": err[:300]}

    last_line = raw_out.splitlines()[-1]
    try:
        parsed = json.loads(last_line)
    except json.JSONDecodeError:
        return {
            "ok": False,
            "text": "",
            "language": "",
            "engine": "faster-whisper",
            "error": "Malformed transcription output.",
        }

    return {
        "ok": bool(parsed.get("ok")),
        "text": redact_secrets(str(parsed.get("text") or "").strip()),
        "language": str(parsed.get("language") or ""),
        "engine": str(parsed.get("engine") or f"faster-whisper ({model_size})"),
        "error": redact_secrets(str(parsed.get("error") or "")),
    }


def load_gemini_api_key(profiles_dir: Path | None = None) -> str:
    """Load GEMINI_API_KEY from environment or shared gemini.env without logging it."""
    env_key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    if env_key:
        return env_key

    candidates: list[Path] = []
    if profiles_dir is not None:
        candidates.append(Path(profiles_dir).expanduser() / "shared" / "gemini.env")
    candidates.append(Path.home() / ".agy-profiles" / "shared" / "gemini.env")

    for env_file in candidates:
        if not env_file.is_file():
            continue
        try:
            for line in env_file.read_text(encoding="utf-8", errors="ignore").splitlines():
                stripped = line.strip()
                if not stripped or stripped.startswith("#"):
                    continue
                if stripped.startswith("export "):
                    stripped = stripped[7:].strip()
                if stripped.startswith("GEMINI_API_KEY="):
                    val = stripped.split("=", 1)[1].strip().strip('"').strip("'")
                    if val:
                        return val
        except OSError:
            continue
    return ""


def transcribe_with_gemini(
    audio_path: Path,
    *,
    mime_type: str = "audio/wav",
    lang: str = "auto",
    api_key: str,
    timeout: float = 30.0,
) -> dict[str, Any]:
    """Fallback speech-to-text using Gemini API REST endpoint (key passed via header)."""
    if not api_key:
        return {"ok": False, "text": "", "language": "", "engine": "gemini", "error": "GEMINI_API_KEY not configured."}
    try:
        raw_bytes = audio_path.read_bytes()
    except OSError as exc:
        return {"ok": False, "text": "", "language": "", "engine": "gemini", "error": redact_secrets(str(exc))}

    b64 = base64.b64encode(raw_bytes).decode("ascii")
    lang_hint = "Arabic (Egyptian/MSA)" if str(lang or "").lower().startswith("ar") else (
        "English" if str(lang or "").lower().startswith("en") else "Arabic or English as spoken"
    )
    prompt = (
        f"Transcribe this voice recording verbatim in {lang_hint}. "
        "Output ONLY the spoken text with no explanations, quotes, or timestamps. "
        "If there is no intelligible speech, output ONLY the word NONE."
    )
    payload = {
        "contents": [
            {
                "parts": [
                    {"text": prompt},
                    {"inline_data": {"mime_type": mime_type or "audio/wav", "data": b64}},
                ]
            }
        ],
        "generationConfig": {"temperature": 0.0, "maxOutputTokens": 1024},
    }
    models_to_try = ("gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3.8-flash")
    data: dict[str, Any] | None = None
    used_model = models_to_try[0]
    last_err = ""

    for model_id in models_to_try:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_id}:generateContent"
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            method="POST",
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": api_key,
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                used_model = model_id
                break
        except urllib.error.HTTPError as exc:
            last_err = f"Gemini STT HTTP {exc.code}"
            if exc.code in (404, 429, 503):
                continue
            return {"ok": False, "text": "", "language": "", "engine": "gemini", "error": last_err}
        except (OSError, ValueError) as exc:
            last_err = redact_secrets(str(exc))
            continue

    if data is None:
        return {"ok": False, "text": "", "language": "", "engine": "gemini", "error": last_err or "Gemini STT failed."}

    parts: list[str] = []
    for cand in data.get("candidates") or []:
        content = cand.get("content") or {}
        for part in content.get("parts") or []:
            txt = str(part.get("text") or "").strip()
            if txt:
                parts.append(txt)
    text = redact_secrets(" ".join(parts).strip())
    if text.upper() == "NONE":
        text = ""
    return {
        "ok": True,
        "text": text,
        "language": lang if lang in ("ar", "en") else "",
        "engine": used_model,
        "error": "",
    }


def transcribe_audio_file(
    audio_path: Path,
    *,
    lang: str = "auto",
    mime_type: str = "",
    profiles_dir: Path | None = None,
    model_size: str = "base",
) -> dict[str, Any]:
    """Transcribe a recorded audio clip using local faster-whisper with Gemini fallback."""
    src = Path(audio_path)
    if not src.is_file() or src.stat().st_size == 0:
        return {"ok": False, "text": "", "language": "", "engine": "none", "error": "Audio file is empty or missing."}

    tmp_wav: Path | None = None
    work_path = src
    work_mime = mime_type or "audio/wav"

    try:
        # 1. Fast primary STT: Gemini 2.5 Flash (native Arabic/Egyptian + English in ~1-2s, accepts webm/ogg/wav)
        gem_err = ""
        api_key = load_gemini_api_key(profiles_dir)
        if api_key:
            direct_mime = (mime_type or "").split(";", 1)[0].strip().lower()
            if not direct_mime:
                ext = src.suffix.lower()
                direct_mime = {
                    ".wav": "audio/wav",
                    ".webm": "audio/webm",
                    ".ogg": "audio/ogg",
                    ".opus": "audio/ogg",
                    ".mp3": "audio/mp3",
                    ".m4a": "audio/mp4",
                }.get(ext, "audio/webm")
            gem_res = transcribe_with_gemini(src, mime_type=direct_mime, lang=lang, api_key=api_key)
            if gem_res.get("ok"):
                return gem_res
            gem_err = str(gem_res.get("error") or "")

        # 2. Offline local STT fallback: convert to 16kHz mono WAV + faster-whisper (wave + numpy)
        conv_note = ""
        if src.suffix.lower() != ".wav":
            fd, tmp_name = tempfile.mkstemp(prefix="tcc_voice_", suffix=".wav")
            os.close(fd)
            tmp_wav = Path(tmp_name)
            ok_conv, conv_err = convert_audio_to_wav(src, tmp_wav)
            if ok_conv:
                work_path = tmp_wav
                work_mime = "audio/wav"
            else:
                try:
                    tmp_wav.unlink(missing_ok=True)
                except OSError:
                    pass
                tmp_wav = None
                conv_note = conv_err

        whisper_py = find_faster_whisper_python(profiles_dir)
        whisper_err = ""
        if whisper_py and work_path.suffix.lower() == ".wav":
            res = transcribe_with_faster_whisper(
                work_path,
                lang=lang,
                python_bin=whisper_py,
                model_size=model_size,
            )
            if res.get("ok"):
                return res
            whisper_err = str(res.get("error") or "")

        _ = work_mime
        detail = (
            gem_err
            or whisper_err
            or conv_note
            or "No speech-to-text engine available (configure GEMINI_API_KEY or faster-whisper)."
        )
        return {
            "ok": False,
            "text": "",
            "language": "",
            "engine": "none",
            "error": redact_secrets(detail),
        }
    finally:
        if tmp_wav is not None:
            try:
                tmp_wav.unlink(missing_ok=True)
            except OSError:
                pass
