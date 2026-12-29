"""
Paikallisten tekstitystiedostojen etsintä videotiedoston vierestä.
"""

from pathlib import Path
from typing import Optional, List

_SUBTITLE_EXTENSIONS = (".srt", ".ass", ".ssa", ".vtt", ".sub")


def find_local_subtitle(video_path: Path) -> Optional[Path]:
    """
    Etsi videon vierestä samanniminen tekstitys.

    Prioriteetti:
      1. <stem>.srt
      2. <stem>.<lang>.srt  (esim. .fi.srt, .en.srt)
      3. <stem>*.srt
      4. muut tekstitysmuodot
    """
    if not video_path:
        return None
    video_path = Path(video_path)
    parent = video_path.parent
    if not parent.exists():
        return None

    stem = video_path.stem

    # 1) Tarkka osuma
    exact = parent / f"{stem}.srt"
    if exact.exists():
        return exact

    # 2) Kieli mukana nimessä: <stem>.<lang>.srt
    lang_matches = sorted(parent.glob(f"{stem}.*.srt"))
    if lang_matches:
        # Suosi .fi.srt jos useita? Ei — palauta ensimmäinen, UI näyttää listan
        return lang_matches[0]

    # 3) Alku täsmää: <stem>*.srt
    loose = sorted(parent.glob(f"{stem}*.srt"))
    if loose:
        return loose[0]

    # 4) Muut muodot
    for ext in _SUBTITLE_EXTENSIONS:
        if ext == ".srt":
            continue
        candidate = parent / f"{stem}{ext}"
        if candidate.exists():
            return candidate
        loose = sorted(parent.glob(f"{stem}*{ext}"))
        if loose:
            return loose[0]

    return None


def find_all_local_subtitles(video_path: Path) -> List[Path]:
    """Palauta kaikki videon viereiset tekstitystiedostot."""
    if not video_path:
        return []
    video_path = Path(video_path)
    parent = video_path.parent
    if not parent.exists():
        return []
    stem = video_path.stem
    results: List[Path] = []
    for ext in _SUBTITLE_EXTENSIONS:
        results.extend(sorted(parent.glob(f"{stem}*{ext}")))
    # Poista duplikaatit, säilytä järjestys
    seen = set()
    out: List[Path] = []
    for p in results:
        if p not in seen:
            seen.add(p)
            out.append(p)
    return out