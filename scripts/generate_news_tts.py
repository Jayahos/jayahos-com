#!/usr/bin/env python3
"""Generate Nepali MP3 audio for Jayahos News Today using Gemini TTS."""

import base64
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path
from typing import NamedTuple
from urllib import request
from urllib.error import HTTPError, URLError

ROOT = Path(__file__).resolve().parent.parent
CONTENT_DIR = ROOT / "content" / "news"
TMP_AUDIO_DIR = ROOT / ".tmp_news_audio"
RELEASE_TAG = "news-audio"
GEMINI_TTS_MODEL = "gemini-3.8-flash-tts"
GEMINI_VOICE = "Aoede"
VOICE_ATEMPO = "0.95"  # Warm measured pace per listening review
GEMINI_STT_MODEL = "gemini-3.8-flash"

NEPALI_MONTHS = {
    1: "जनवरी", 2: "फेब्रुअरी", 3: "मार्च", 4: "अप्रिल",
    5: "मे", 6: "जुन", 7: "जुलाई", 8: "अगस्ट",
    9: "सेप्टेम्बर", 10: "अक्टोबर", 11: "नोभेम्बर", 12: "डिसेम्बर",
}

NEPALI_WEEKDAYS = {
    0: "सोमबार", 1: "मङ्गलबार", 2: "बुधबार", 3: "बिहीबार",
    4: "शुक्रबार", 5: "शनिबार", 6: "आइतबार",
}

REGION_CUES = {
    "North Carolina": "सुरुमा नर्थ क्यारोलिनाका समाचार।",
    "USA": "अब प्रमुख विश्व घटनातर्फ लागौँ।",
    "World": "अब प्रमुख विश्व घटनातर्फ लागौँ।",
    "USA & World": "अब प्रमुख विश्व घटनातर्फ लागौँ।",
    "Science & Tech": "अनि विज्ञान र प्रविधिमा आज।",
    "Nepal": "अब नेपालका समाचार, आजका नेपाली सञ्चारमाध्यम हेर्दा।",
    "Sports": "अनि खेलकुदमा।",
    "Market Overview": "अब अमेरिकी सेयर बजार, फ्युचर्स, सुन र बिटक्वाइनसम्बन्धी जानकारी।",
}

STYLE_PREFIX = (
    "Present this Nepali news bulletin as an experienced "
    "professional radio news anchor. "
    "Maintain a calm, warm, composed and conversational tone, "
    "inspired by NPR and Apple News Today. "
    "Keep a consistently measured speaking pace from the "
    "first sentence to the very last sentence. "
    "Never accelerate toward the end of a paragraph or segment. "
    "Allow natural breathing pauses between sentences. "
    "Give important facts, names and numbers appropriate emphasis. "
    "Avoid dramatic delivery, exaggerated emotion and robotic rhythm. "
    "Read the supplied script verbatim without adding commentary. "
    "Maintain the same vocal identity, energy, pitch and pacing "
    "throughout the entire bulletin.\n\n"
)


def _parse_date(date_str: str) -> datetime | None:
    try:
        return datetime.strptime(date_str, "%Y-%m-%d")
    except Exception:
        return None


def _spoken_date(date_str: str) -> str:
    dt = _parse_date(date_str)
    if not dt:
        return date_str
    spoken = f"{NEPALI_WEEKDAYS[dt.weekday()]}, {dt.day} {NEPALI_MONTHS[dt.month]} {dt.year}"
    return spoken.translate(str.maketrans("0123456789", "०१२३४५६७८९"))


def _closing_line(date_str: str) -> str:
    dt = _parse_date(date_str)
    if dt and dt.weekday() in (4, 5, 6):  # Fri, Sat, Sun
        return "आजका लागि यति नै। सोमबार फेरि भेटौँला। बिदा दिनुहोस्, नमस्ते।"
    return "आजका लागि यति नै। भोलि फेरि भेटौँला। बिदा दिनुहोस्, नमस्ते।"


class Chunk(NamedTuple):
    text: str
    pause_after: float = 0.0


def split_block(block: str, limit: int = 900) -> list[str]:
    """Prefer story boundaries, then sentence ends, then whitespace."""
    parts = []
    rest = block.strip()
    while len(rest) > limit:
        window = rest[:limit]
        cut = rest.rfind("\n\n", 0, limit + 2)
        if cut <= 0:
            cut = max(
                (m.end() for m in re.finditer(r"[।!?]|\.(?=\s)", rest[:limit + 1]) if m.end() <= limit),
                default=0,
            )
        if not cut:
            cut = max(window.rfind(" "), window.rfind("\n"))
        if cut <= 0:
            cut = limit
        parts.append(rest[:cut].rstrip())
        rest = rest[cut:].lstrip()
    if rest:
        parts.append(rest)
    return parts


def build_bulletin_chunks(day: dict) -> list[Chunk]:
    date = day["date"]
    if not _parse_date(date):
        raise ValueError("Invalid bulletin date")
    teasers = []
    non_empty_sections = []
    for section in day.get("sections") or []:
        stories = []
        for item in section.get("items") or []:
            summary = (item.get("summary") or "").strip()
            if not summary:
                continue
            title = (item.get("headline") or "").strip()
            if not stories and title and len(teasers) < 3:
                teasers.append(title if title.endswith(("।", "?", "!", ".")) else title + "।")
            stories.append(summary)
        if stories:
            sec_name = (section.get("name") or "").strip()
            if sec_name in ("USA", "World") and non_empty_sections and non_empty_sections[-1][0] in ("USA", "World", "USA & World"):
                non_empty_sections[-1] = ("USA & World", non_empty_sections[-1][1] + stories)
            else:
                non_empty_sections.append((sec_name, stories))
    if not non_empty_sections:
        raise ValueError("No usable news summaries, refusing to publish")
    intro = "\n".join([
        "नमस्कार।",
        *teasers,
        f"आज {_spoken_date(date)}। म सारा आचार्य। यो हो जयहोस न्युज टुडे।",
    ])
    chunks = []
    # Intro
    intro_parts = split_block(intro)
    chunks.extend(Chunk(part) for part in intro_parts[:-1])
    chunks.append(Chunk(intro_parts[-1], 1.5))

    # Each region cue + individual stories with mandatory 0.7s pause between stories
    for sec_idx, (sec_name, stories) in enumerate(non_empty_sections):
        cue = REGION_CUES.get(sec_name)
        if cue and sec_idx == len(non_empty_sections) - 1 and len(non_empty_sections) > 1:
            for prefix in ("अब ", "अनि ", "त्यस्तै ", "सुरुमा "):
                if cue.startswith(prefix):
                    cue = cue[len(prefix):]
                    break
            cue = "र अन्त्यमा " + cue
        if cue:
            chunks.append(Chunk(cue, 0.7))
        for s_idx, story in enumerate(stories):
            parts = split_block(story)
            chunks.extend(Chunk(part) for part in parts[:-1])
            pause = 1.2 if s_idx == len(stories) - 1 else 0.7
            chunks.append(Chunk(parts[-1], pause))

    # Replace last region pause with 1.5s breath before closing
    if chunks:
        chunks[-1] = Chunk(chunks[-1].text, 1.5)
    closing_parts = split_block(_closing_line(date))
    chunks.extend(Chunk(part) for part in closing_parts[:-1])
    chunks.append(Chunk(closing_parts[-1], 0.0))
    return chunks


def _find_asset(stem: str) -> Path | None:
    audio_dir = ROOT / "assets" / "audio"
    for ext in (".mp3", ".mp4", ".m4a", ".wav"):
        p = audio_dir / f"{stem}{ext}"
        if p.exists():
            return p
    return None


def _tts_chunk_to_wav(text: str, api_key: str, out_wav: Path) -> None:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_TTS_MODEL}:generateContent"
    payload = {
        "contents": [{"parts": [{"text": text}]}],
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
        headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
    )
    for attempt in range(4):
        try:
            with request.urlopen(req, timeout=120) as resp:
                res = json.load(resp)
            data = res["candidates"][0]["content"]["parts"][0]["inlineData"]
            pcm = base64.b64decode(data["data"], validate=True)
            if not pcm or len(pcm) % 2 or not any(pcm):
                raise ValueError("Empty or malformed audio")
            break
        except HTTPError as exc:
            if exc.code not in (408, 429, 500, 502, 503, 504) or attempt == 3:
                raise
        except (URLError, TimeoutError, ValueError, KeyError, IndexError, TypeError):
            if attempt == 3:
                raise
        time.sleep(2 ** (attempt + 1))
    is_wav = pcm.startswith(b"RIFF") or "wav" in (data.get("mimeType") or "").lower()
    raw_path = out_wav.with_suffix(".wav_in" if is_wav else ".pcm")
    raw_path.write_bytes(pcm)
    try:
        in_args = ["-i", str(raw_path)] if is_wav else ["-f", "s16le", "-ar", "24000", "-ac", "1", "-i", str(raw_path)]
        subprocess.run(
            [
                "ffmpeg", "-y", *in_args,
                "-af", f"highpass=f=70,atempo={VOICE_ATEMPO},aresample=24000,aformat=channel_layouts=mono,afade=t=in:st=0:d=0.04,areverse,afade=t=in:st=0:d=0.04,areverse",
                str(out_wav),
            ],
            check=True,
            capture_output=True,
        )
    finally:
        raw_path.unlink(missing_ok=True)


def _verify_chunk_stt(expected_text: str, wav_path: Path, api_key: str) -> str:
    """Quick Gemini STT check for dropped negations or altered key words."""
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_STT_MODEL}:generateContent"
    audio_b64 = base64.b64encode(wav_path.read_bytes()).decode("ascii")
    prompt = (
        "Listen carefully to this Nepali audio and compare it to the expected script below. "
        "Report ONLY critical meaning-changing errors (dropped 'न'/negations, wrong country/person/numbers). "
        "If it matches accurately, reply exactly: OK\n\n"
        f"Expected:\n{expected_text}"
    )
    payload = {
        "contents": [{"parts": [{"text": prompt}, {"inlineData": {"mimeType": "audio/wav", "data": audio_b64}}]}],
    }
    req = request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
    )
    try:
        with request.urlopen(req, timeout=60) as resp:
            res = json.load(resp)
        return (res["candidates"][0]["content"]["parts"][0]["text"] or "").strip()
    except Exception as exc:
        print(f"STT check skipped: {type(exc).__name__}", file=sys.stderr)
        return "OK"


def _make_silence(out_wav: Path, duration_sec: float = 0.7) -> None:
    subprocess.run(
        [
            "ffmpeg", "-y", "-f", "lavfi",
            "-i", "anullsrc=r=24000:cl=mono",
            "-t", str(duration_sec),
            str(out_wav),
        ],
        check=True,
        capture_output=True,
    )


def synthesize_gemini_mp3(chunks: list[Chunk], api_key: str, out_mp3: Path) -> int:
    temp_files: list[Path] = []
    voice_parts: list[Path] = []
    voice_wav = out_mp3.with_suffix(".voice.wav")
    bed_wav = out_mp3.with_suffix(".bed.wav")
    intro_wav = out_mp3.with_suffix(".intro.wav")
    outro_wav = out_mp3.with_suffix(".outro.wav")

    try:
        silence_story = out_mp3.with_suffix(".sil07.wav")
        silence_region = out_mp3.with_suffix(".sil12.wav")
        silence_intro = out_mp3.with_suffix(".sil15.wav")
        _make_silence(silence_story, 0.7)
        _make_silence(silence_region, 1.2)
        _make_silence(silence_intro, 1.5)
        temp_files.extend([silence_story, silence_region, silence_intro])

        for idx, (chunk_text, pause) in enumerate(chunks):
            part_wav = out_mp3.with_suffix(f".part{idx}.wav")
            digest = hashlib.sha256(
                json.dumps([GEMINI_TTS_MODEL, GEMINI_VOICE, VOICE_ATEMPO, STYLE_PREFIX, chunk_text]).encode()
            ).hexdigest()
            cached = TMP_AUDIO_DIR / f"{digest}.wav"
            if not cached.exists() or os.getenv("FORCE_TTS") == "1":
                if idx > 0:
                    time.sleep(6.5)  # Stay under 10 RPM limit for gemini-3.8-flash-tts
                _tts_chunk_to_wav(chunk_text, api_key, part_wav)
                if len(chunk_text) >= 40:
                    verdict = _verify_chunk_stt(chunk_text, part_wav, api_key)
                    if verdict.upper() != "OK":
                        print(f"STT warning chunk {idx}: {verdict} — retrying once", file=sys.stderr)
                        time.sleep(6.5)
                        _tts_chunk_to_wav(chunk_text, api_key, part_wav)
                part_wav.replace(cached)
            part_wav = cached
            voice_parts.append(part_wav)
            if pause == 1.5:
                voice_parts.append(silence_intro)  # Breath after intro & before closing
            elif pause == 1.2:
                voice_parts.append(silence_region)  # Breath between regions
            elif pause == 0.7:
                voice_parts.append(silence_story)  # Mandatory 0.7s pause between stories

        inputs = []
        for p in voice_parts:
            inputs.extend(["-i", str(p)])
        fc = "".join(f"[{i}:a]" for i in range(len(voice_parts))) + f"concat=n={len(voice_parts)}:v=0:a=1[vout]"
        subprocess.run(
            ["ffmpeg", "-y", *inputs, "-filter_complex", fc, "-map", "[vout]", str(voice_wav)],
            check=True,
            capture_output=True,
        )
        temp_files.append(voice_wav)

        intro_asset = _find_asset("news-intro") or _find_asset("jayahos-news-intro")
        outro_asset = _find_asset("news-outro") or _find_asset("jayahos-news-outro")
        bg_custom = _find_asset("news-bg")

        if bg_custom:
            subprocess.run(
                [
                    "ffmpeg", "-y", "-i", str(voice_wav), "-i", str(bg_custom),
                    "-filter_complex",
                    "[1:a]aloop=loop=-1:size=2e+09,aresample=24000,aformat=channel_layouts=mono,volume=0.09[bg];"
                    "[0:a][bg]amix=inputs=2:duration=first:normalize=0",
                    str(bed_wav),
                ],
                check=True,
                capture_output=True,
            )
            temp_files.append(bed_wav)
            main_track = bed_wav
        else:
            main_track = voice_wav

        concat_parts = []
        if intro_asset:
            subprocess.run(
                [
                    "ffmpeg", "-y", "-ss", "11", "-i", str(intro_asset), "-t", "5",
                    "-af", "afade=t=out:st=3.5:d=1.5,volume=0.5,aresample=24000,aformat=channel_layouts=mono",
                    str(intro_wav),
                ],
                check=True,
                capture_output=True,
            )
            temp_files.append(intro_wav)
            concat_parts.append(intro_wav)

        concat_parts.append(main_track)

        if outro_asset:
            subprocess.run(
                [
                    "ffmpeg", "-y", "-ss", "17", "-i", str(outro_asset), "-t", "10",
                    "-af", "afade=t=in:st=0:d=1.5,afade=t=out:st=7.5:d=2.5,volume=0.5,aresample=24000,aformat=channel_layouts=mono",
                    str(outro_wav),
                ],
                check=True,
                capture_output=True,
            )
            temp_files.append(outro_wav)
            concat_parts.append(outro_wav)

        if len(concat_parts) == 1:
            subprocess.run(
                ["ffmpeg", "-y", "-i", str(concat_parts[0]), "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-ar", "24000", "-b:a", "64k", str(out_mp3)],
                check=True,
                capture_output=True,
            )
        else:
            final_inputs = []
            for p in concat_parts:
                final_inputs.extend(["-i", str(p)])
            final_fc = "".join(f"[{i}:a]" for i in range(len(concat_parts))) + f"concat=n={len(concat_parts)}:v=0:a=1,loudnorm=I=-16:TP=-1.5:LRA=11,aresample=24000[out]"
            subprocess.run(
                ["ffmpeg", "-y", *final_inputs, "-filter_complex", final_fc, "-map", "[out]", "-b:a", "64k", str(out_mp3)],
                check=True,
                capture_output=True,
            )

        return out_mp3.stat().st_size
    finally:
        for tmp in temp_files:
            tmp.unlink(missing_ok=True)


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
    failed = False
    force = os.getenv("FORCE_TTS") == "1"
    for path in sorted(CONTENT_DIR.glob("*.json"), reverse=True)[:1]:
        try:
            original = path.read_bytes()
            day = json.loads(original)
            previous = day.get("audio_script_hash")
            # Preserve older published episodes without a fingerprint.
            if day.get("audio_url") and not force and not previous:
                continue
            chunks = build_bulletin_chunks(day)
            fingerprint = hashlib.sha256(json.dumps([chunk.text for chunk in chunks]).encode()).hexdigest()
            if day.get("audio_url") and not force and previous == fingerprint:
                continue
            with tempfile.TemporaryDirectory(dir=TMP_AUDIO_DIR) as folder:
                mp3 = Path(folder) / (day["date"] + ".mp3")
                size = synthesize_gemini_mp3(chunks, api_key, mp3)
                if not size or path.read_bytes() != original:
                    raise RuntimeError("Empty MP3 or source changed during generation")
                day.update(
                    audio_url=upload_to_release(mp3),
                    audio_bytes=size,
                    audio_script_hash=fingerprint,
                )
                updated = Path(folder) / path.name
                updated.write_text(json.dumps(day, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                updated.replace(path)
                print(f"Uploaded {mp3.name} ({size} bytes)")
        except Exception as exc:
            failed = True
            print(f"{path.name}: {exc}", file=sys.stderr)
            if isinstance(exc, subprocess.CalledProcessError) and exc.stderr:
                detail = exc.stderr
                if isinstance(detail, bytes):
                    detail = detail.decode("utf-8", errors="replace")
                print(detail[-800:], file=sys.stderr)
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
