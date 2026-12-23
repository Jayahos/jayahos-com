#!/usr/bin/env python3
"""Generate Nepali MP3 audio for Jayahos News using Gemini TTS."""

import base64
import json
import os
import subprocess
import sys
from pathlib import Path
from urllib import request

ROOT = Path(__file__).resolve().parent.parent
CONTENT_DIR = ROOT / "content" / "news"
TMP_AUDIO_DIR = ROOT / ".tmp_news_audio"
RELEASE_TAG = "news-audio"
GEMINI_TTS_MODEL = "gemini-2.5-flash-preview-tts"
GEMINI_VOICE = "Kore"


def build_bulletin_script(day: dict) -> str:
    section_labels = {
        "North Carolina": "नर्थ क्यारोलाइनाबाट",
        "USA": "अमेरिकाका प्रमुख समाचार",
        "Nepal": "अब नेपालका समाचार",
    }
    lines = [
        "Read this Nepali news bulletin slowly, calmly, and clearly in a warm NPR newsreader style, pausing briefly between stories:\n",
        f"नमस्कार, जयहोस दैनिक समाचार ब्रिफिङमा स्वागत छ, म सारा आचार्य। आज {day.get('date', '')} का मुख्य समाचारहरू।",
    ]
    for sec in day.get("sections", []):
        sec_label = section_labels.get(sec.get("name", ""), sec.get("name", ""))
        lines.append(f"\n{sec_label}।")
        for item in sec.get("items", []):
            lines.append(f"{item.get('headline', '')}। {item.get('summary', '')}")
    lines.append("\nआजका लागि जयहोस दैनिक समाचार यत्ति नै। सुन्नुभएकोमा धन्यवाद।")
    return "\n".join(lines)


def synthesize_gemini_mp3(prompt_text: str, api_key: str, out_mp3: Path) -> bytes:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_TTS_MODEL}:generateContent?key={api_key}"
    payload = {
        "contents": [{"parts": [{"text": prompt_text}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {
                "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": GEMINI_VOICE}}
            },
        },
    }
    req = request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    with request.urlopen(req, timeout=120) as resp:
        res = json.loads(resp.read().decode("utf-8"))

    b64_audio = res["candidates"][0]["content"]["parts"][0]["inlineData"]["data"]
    pcm_path = out_mp3.with_suffix(".pcm")
    voice_wav = out_mp3.with_suffix(".voice.wav")
    pcm_path.write_bytes(base64.b64decode(b64_audio))
    subprocess.run(
        ["ffmpeg", "-y", "-f", "s16le", "-ar", "24000", "-ac", "1", "-i", str(pcm_path), "-filter:a", "atempo=0.90", str(voice_wav)],
        check=True,
        capture_output=True,
    )
    bg_custom = ROOT / "assets" / "audio" / "news-bg.mp3"
    if bg_custom.exists():
        subprocess.run(
            [
                "ffmpeg", "-y", "-i", str(voice_wav), "-i", str(bg_custom),
                "-filter_complex", "[1:a]aloop=loop=-1:size=2e+09,volume=0.25[bg];[0:a][bg]amix=inputs=2:duration=first:dropout_transition=2",
                "-b:a", "64k", str(out_mp3),
            ],
            check=True,
            capture_output=True,
        )
    else:
        subprocess.run(
            [
                "ffmpeg", "-y", "-i", str(voice_wav),
                "-f", "lavfi", "-i", "sine=frequency=196:sample_rate=24000",
                "-f", "lavfi", "-i", "sine=frequency=293.66:sample_rate=24000",
                "-filter_complex", "[1:a][2:a]amix=inputs=2,volume=0.025[bg];[0:a][bg]amix=inputs=2:duration=first:dropout_transition=2",
                "-b:a", "64k", str(out_mp3),
            ],
            check=True,
            capture_output=True,
        )
    pcm_path.unlink(missing_ok=True)
    voice_wav.unlink(missing_ok=True)
    return out_mp3.read_bytes()


def upload_to_release(mp3_path: Path) -> str:
    check = subprocess.run(["gh", "release", "view", RELEASE_TAG], cwd=ROOT, capture_output=True, text=True)
    if check.returncode != 0:
        subprocess.run(
            ["gh", "release", "create", RELEASE_TAG, "--title", "Jayahos News Audio", "--notes", "Automated daily news MP3s"],
            cwd=ROOT,
            check=True,
        )
    subprocess.run(["gh", "release", "upload", RELEASE_TAG, str(mp3_path), "--clobber"], cwd=ROOT, check=True)
    return f"https://github.com/Jayahos/jayahos-com/releases/download/{RELEASE_TAG}/{mp3_path.name}"


def main() -> int:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        print("GEMINI_API_KEY not set; skipping TTS.")
        return 0

    TMP_AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    for json_path in sorted(CONTENT_DIR.glob("*.json"), reverse=True):
        day = json.loads(json_path.read_text(encoding="utf-8"))
        if day.get("audio_url") and os.environ.get("FORCE_TTS") != "1":
            continue
        date_str = day["date"]
        mp3_path = TMP_AUDIO_DIR / f"{date_str}.mp3"
        mp3_bytes = synthesize_gemini_mp3(build_bulletin_script(day), api_key, mp3_path)
        url = upload_to_release(mp3_path)
        day["audio_url"] = url
        day["audio_bytes"] = len(mp3_bytes)
        json_path.write_text(json.dumps(day, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"Generated & uploaded {mp3_path.name} ({len(mp3_bytes)} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
