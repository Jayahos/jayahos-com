#!/usr/bin/env python3
"""Generate Nepali MP3 audio for Jayahos News using Azure Speech TTS."""

import html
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
DEFAULT_VOICE = "ne-NP-HemkalaNeural"


SECTION_LABELS = {
    "North Carolina": "नर्थ क्यारोलाइनाबाट",
    "USA": "अमेरिकाका प्रमुख समाचार",
    "Nepal": "अब नेपालका समाचार",
}


def build_bulletin_chunks(day: dict, max_chars: int = 2400) -> list[str]:
    lines = [f"जयहोस दैनिक समाचारमा स्वागत छ। आज {day.get('date', '')} का मुख्य समाचारहरू।"]
    for sec in day.get("sections", []):
        sec_label = SECTION_LABELS.get(sec.get("name", ""), sec.get("name", ""))
        lines.append(f"{sec_label}।")
        for item in sec.get("items", []):
            lines.append(f"{item.get('headline', '')}। {item.get('summary', '')}")
    lines.append("आजका लागि जयहोस दैनिक समाचार यत्ति नै। सुन्नुभएकोमा धन्यवाद।")

    chunks, cur = [], ""
    for line in lines:
        cand = f"{cur}\n{line}".strip() if cur else line
        if len(cand) <= max_chars:
            cur = cand
        else:
            if cur:
                chunks.append(cur)
            cur = line
    if cur:
        chunks.append(cur)
    return chunks


def synthesize_azure(text: str, key: str, region: str, voice: str = DEFAULT_VOICE) -> bytes:
    parts = [f"{html.escape(p)}<break time='650ms'/>" for p in text.splitlines() if p.strip()]
    ssml = (
        f"<speak version='1.0' xml:lang='ne-NP'>"
        f"<voice xml:lang='ne-NP' name='{voice}'><prosody rate='0.96'>{''.join(parts)}</prosody></voice>"
        f"</speak>"
    ).encode("utf-8")
    url = f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1"
    req = request.Request(
        url,
        data=ssml,
        method="POST",
        headers={
            "Ocp-Apim-Subscription-Key": key,
            "Content-Type": "application/ssml+xml",
            "X-Microsoft-OutputFormat": "audio-16khz-64kbitrate-mono-mp3",
            "User-Agent": "jayahos-news-tts",
        },
    )
    with request.urlopen(req, timeout=60) as resp:
        return resp.read()


def upload_to_release(mp3_path: Path) -> str:
    check = subprocess.run(
        ["gh", "release", "view", RELEASE_TAG],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    if check.returncode != 0:
        subprocess.run(
            ["gh", "release", "create", RELEASE_TAG, "--title", "Jayahos News Audio", "--notes", "Automated daily news MP3s"],
            cwd=ROOT,
            check=True,
        )
    subprocess.run(
        ["gh", "release", "upload", RELEASE_TAG, str(mp3_path), "--clobber"],
        cwd=ROOT,
        check=True,
    )
    return f"https://github.com/Jayahos/jayahos-com/releases/download/{RELEASE_TAG}/{mp3_path.name}"


def main() -> int:
    key = os.environ.get("AZURE_SPEECH_KEY", "").strip()
    region = os.environ.get("AZURE_SPEECH_REGION", "").strip()
    if not key or not region:
        print("AZURE_SPEECH_KEY or AZURE_SPEECH_REGION not set; skipping TTS.")
        return 0

    TMP_AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    for json_path in sorted(CONTENT_DIR.glob("*.json"), reverse=True):
        day = json.loads(json_path.read_text(encoding="utf-8"))
        if day.get("audio_url"):
            continue
        date_str = day["date"]
        chunks = build_bulletin_chunks(day)
        mp3_bytes = b"".join(synthesize_azure(c, key, region) for c in chunks)
        mp3_path = TMP_AUDIO_DIR / f"{date_str}.mp3"
        mp3_path.write_bytes(mp3_bytes)
        url = upload_to_release(mp3_path)
        day["audio_url"] = url
        day["audio_bytes"] = len(mp3_bytes)
        json_path.write_text(json.dumps(day, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"Generated & uploaded {mp3_path.name} ({len(mp3_bytes)} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
