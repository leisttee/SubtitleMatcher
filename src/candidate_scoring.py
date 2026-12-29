"""
Tekstitysehdokkaiden pisteytys ja release-ryhmän tunnistus.

Keskeinen idea: pisteytys perustuu tiedostonimen rakenteeseen ja
metadataan (kieli, latausmäärä, SDH/forced), ei kovakoodattuun listaan.
"""

import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple


# Formaattitunnisteet, jotka EIVÄT ole release-ryhmiä.
_NON_GROUP_TOKENS = {
    "X264", "X265", "H264", "H265", "HEVC", "AVC", "AAC", "AC3", "DTS",
    "MP3", "DD5", "DD51", "DD71", "WEB", "WEBRIP", "WEBDL", "BLURAY",
    "BDRIP", "BRRIP", "HDRIP", "DVDRIP", "HDTV", "PDTV", "SDTV",
    "1080P", "720P", "480P", "2160P", "4K", "UHD", "HDR", "SDR",
    "PROPER", "REPACK", "REMUX", "COMPLETE", "INTERNAL", "LIMITED",
    "YIFY", "YTS", "RARBG", "EZTV", "TBS", "BSG", "FUM", "NTB",
    "AMZN", "NF", "HMAX", "DSNP", "ATVP", "HULU", "PCOK",
    "10BIT", "8BIT", "DUAL", "AUDIO", "SUB", "FIX", "DVD",
}


def get_subtitle_name(sub: Dict) -> str:
    """
    Hae tekstityksen näytettävä nimi SubDL:n vastauksesta.

    SubDL käyttää eri kenttiä eri versioissa / eri vastaustyypeissä:
      - 'name'          (yleisin SubDL API:ssa)
      - 'release_name'
      - 'filename'
      - 'file_name'
      - 'sub_filename'
    """
    if not sub:
        return "Unknown"
    for key in ("name", "release_name", "filename", "file_name", "sub_filename"):
        val = sub.get(key)
        if val and isinstance(val, str) and val.strip():
            return val.strip()
    return "Unknown"


def get_subtitle_downloads(sub: Dict) -> int:
    """Hae latausmäärä useista mahdollisista kentistä."""
    if not sub:
        return 0
    for key in ("download_count", "downloads", "downloads_count"):
        val = sub.get(key)
        if isinstance(val, (int, float)):
            return int(val)
    return 0


def get_subtitle_language(sub: Dict) -> str:
    """Hae kieli useista mahdollisista kentistä."""
    if not sub:
        return ""
    for key in ("language", "lang", "language_code"):
        val = sub.get(key)
        if val and isinstance(val, str):
            return val.strip()
    return ""


def extract_release_group(filename: str) -> Optional[str]:
    """
    Tunnista release-ryhmä tiedostonimestä.

    Tyypillisiä muotoja:
        Movie.2020.1080p.BluRay.x264-GROUP.mkv
        Movie.2020.1080p.WEB-DL.x264-GROUP.srt
        Movie.2020.1080p.BluRay.x264.[GROUP].mkv
        Movie 2020 1080p BluRay x264-GROUP.mkv

    Palauttaa None, jos ryhmää ei voi tunnistaa luotettavasti.
    """
    if not filename:
        return None

    stem = Path(filename).stem

    # 1) Viimeinen -GROUP tai .GROUP ennen tiedostopäätettä
    m = re.search(r"[-.]([A-Za-z][A-Za-z0-9]{1,14})$", stem)
    if m:
        candidate = m.group(1)
        if candidate.upper() not in _NON_GROUP_TOKENS:
            return candidate

    # 2) [GROUP] tai (GROUP) lopussa
    m = re.search(r"[\[\(]([A-Za-z][A-Za-z0-9]{1,14})[\]\)]\s*$", stem)
    if m:
        candidate = m.group(1)
        if candidate.upper() not in _NON_GROUP_TOKENS:
            return candidate

    return None


def score_subtitle(
    sub: Dict,
    video_filename: Optional[str] = None,
    preferred_language: Optional[str] = None,
) -> float:
    """
    Pisteytä yksittäinen tekstitysehdokas.

    Korkeampi = parempi. Palauttaa float-arvon (voi olla negatiivinen).
    """
    score = 0.0
    sub_filename = get_subtitle_name(sub)
    sub_lower = sub_filename.lower()

    # 1) Release-ryhmä täsmää videon kanssa
    if video_filename:
        v_group = extract_release_group(video_filename)
        s_group = extract_release_group(sub_filename)
        if v_group and s_group and v_group.lower() == s_group.lower():
            score += 15.0
        elif s_group:
            score += 1.0

    # 2) SDH (hearing impaired) — ei oletuksena parempi
    if sub.get("hearing_impaired"):
        score -= 0.5

    # 3) Forced/foreign — lähes aina väärä oletusvalinta
    if "forced" in sub_lower or "foreign" in sub_lower:
        score -= 20.0

    # 4) Latausmäärä — pieni paino
    downloads = get_subtitle_downloads(sub)
    score += min(downloads / 5000.0, 3.0)

    # 5) Ladattavuus
    if sub.get("url") or sub.get("unpack_files"):
        score += 1.0

    # 6) Kieli
    if preferred_language:
        sub_lang = get_subtitle_language(sub).lower()
        if sub_lang and sub_lang.startswith(preferred_language.lower()):
            score += 5.0

    return score


def rank_subtitles(
    subtitles: List[Dict],
    video_filename: Optional[str] = None,
    preferred_language: Optional[str] = None,
) -> List[Tuple[float, Dict]]:
    """
    Palauta kaikki ehdokkaat pisteytettynä, parhain ensin.
    """
    ranked = [
        (score_subtitle(s, video_filename, preferred_language), s)
        for s in subtitles
    ]
    ranked.sort(key=lambda x: x[0], reverse=True)
    return ranked