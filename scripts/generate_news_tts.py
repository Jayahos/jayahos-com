#!/usr/bin/env python3
"""Generate Nepali MP3 audio for Jayahos News Today using Gemini TTS."""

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


NEPALI_MONTHS = {
    1: "जनवरी", 2: "फेब्रुअरी", 3: "मार्च", 4: "अप्रिल",
    5: "मे", 6: "जुन", 7: "जुलाई", 8: "अगस्ट",
    9: "सेप्टेम्बर", 10: "अक्टोबर", 11: "नोभेम्बर", 12: "डिसेम्बर",
}


def _spoken_date(date_str: str) -> str:
    try:
        y, m, d = (int(x) for x in date_str.split("-"))
        return f"{y} {NEPALI_MONTHS.get(m, m)} {d}"
    except Exception:
        return date_str


def build_bulletin_script(day: dict) -> str:
    section_cues = {
        "North Carolina": "नर्थ क्यारोलाइनाबाट,",
        "USA": "अब अमेरिकाका प्रमुख समाचार,",
        "Nepal": "अनि नेपालबाट,",
    }
    all_items = [item for sec in day.get("sections", []) for item in sec.get("items", [])]
    teaser_parts = [item.get("headline", "") for item in all_items[:3] if item.get("headline")]
    teaser = " ".join(f"{t}।" for t in teaser_parts)

    lines = [
        "Read this Nepali news bulletin in a calm, warm, authoritative NPR / Apple News Today style. "
        "Do NOT read separate headlines or formal section headers; flow naturally between stories:\n",
        "नमस्कार।",
        teaser,
        f"आज {_spoken_date(day.get('date', ''))}। म सारा आचार्य। यो हो जयहोस न्युज टुडे।",
    ]
    for sec in day.get("sections", []):
        cue = section_cues.get(sec.get("name", ""), "")
        if cue:
            lines.append(cue)
        for item in sec.get("items", []):
            lines.append(item.get("summary", ""))
    lines.append("आजका लागि यति नै। भोलि फेरि भेटौँला। बिदा दिनुहोस्, नमस्ते।")
    return "\n".join(lines)


def _find_asset(stem: str) -> Path | None:
    audio_dir = ROOT / "assets" / "audio"
    for ext in (".mp3", ".mp4", ".m4a", ".wav"):
        p = audio_dir / f"{stem}{ext}"
        if p.exists():
            return p
    return None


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
        ["ffmpeg", "-y", "-f", "s16le", "-ar", "24000", "-ac", "1", "-i", str(pcm_path), "-filter:a", "atempo=0.94", str(voice_wav)],
        check=True,
        capture_output=True,
    )

    intro_asset = _find_asset("news-intro") or _find_asset("jayahos-news-intro")
    outro_asset = _find_asset("news-outro") or _find_asset("jayahos-news-outro")
    bg_custom = _find_asset("news-bg")

    bed_wav = out_mp3.with_suffix(".bed.wav")
    if bg_custom:
        subprocess.run(
            [
                "ffmpeg", "-y", "-i", str(voice_wav), "-i", str(bg_custom),
                "-filter_complex", "[1:a]aloop=loop=-1:size=2e+09,volume=0.18[bg];[0:a][bg]amix=inputs=2:duration=first:dropout_transition=2",
                str(bed_wav),
            ],
            check=True,
            capture_output=True,
        )
    else:
        bed_wav = voice_wav

    concat_parts = []
    if intro_asset:
        intro_wav = out_mp3.with_suffix(".intro.wav")
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(intro_asset), "-t", "5", "-af", "afade=t=out:st=3.5:d=1.5,volume=0.5", "-ar", "24000", "-ac", "1", str(intro_wav)],
            check=True,
            capture_output=True,
        )
        concat_parts.append(intro_wav)
    concat_parts.append(bed_wav)
    if outro_asset:
        outro_wav = out_mp3.with_suffix(".outro.wav")
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(outro_asset), "-t", "10", "-af", "afade=t=in:st=0:d=1.5,afade=t=out:st=7.5:d=2.5,volume=0.5", "-ar", "24000", "-ac", "1", str(outro_wav)],
            check=True,
            capture_output=True,
        )
        concat_parts.append(outro_wav)

    if len(concat_parts) == 1:
        subprocess.run(["ffmpeg", "-y", "-i", str(concat_parts[0]), "-b:a", "64k", str(out_mp3)], check=True, capture_output=True)
    else:
        inputs = []
        for p in concat_parts:
            inputs.extend(["-i", str(p)])
        fc = "".join(f"[{i}:a]" for i in range(len(concat_parts))) + f"concat=n={len(concat_parts)}:v=0:a=1[out]"
        subprocess.run(["ffmpeg", "-y", *inputs, "-filter_complex", fc, "-map", "[out]", "-b:a", "64k", str(out_mp3)], check=True, capture_output=True)

    for tmp in (pcm_path, voice_wav, bed_wav, out_mp3.with_suffix(".intro.wav"), out_mp3.with_suffix(".outro.wav")):
        tmp.unlink(missing_ok=True)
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
