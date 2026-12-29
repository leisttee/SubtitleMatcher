# api_clients/subdl.py
import requests
import time
import json
from typing import Optional, List, Dict, Any
from pathlib import Path
import zipfile
import io


class SubDLClient:
    def __init__(self, api_key: str, base_url: str = "https://api.subdl.com/api/v1"):
        self.api_key = api_key
        self.base_url = base_url
        self.session = requests.Session()
        self.session.headers.update({
            "Content-Type": "application/json",
            "User-Agent": "SubtitleMatcher v1.0",
            "Accept": "application/json"
        })
        self.last_request_time = 0
        self.min_request_interval = 0.5

        self._cancelled = False
        self._cancel_lock = False

    def cancel(self):
        self._cancelled = True
        print("⏹️ SubDL: Peruutetaan...")

    def reset_cancel(self):
        self._cancelled = False

    def is_cancelled(self) -> bool:
        return self._cancelled

    def _rate_limit(self):
        if self.is_cancelled():
            return
        current_time = time.time()
        time_since_last = current_time - self.last_request_time
        if time_since_last < self.min_request_interval:
            time.sleep(self.min_request_interval - time_since_last)
        self.last_request_time = time.time()

    def _request_with_retry(self, url: str, params: Optional[Dict] = None,
                           timeout: int = 20, stream: bool = False,
                           headers: Optional[Dict] = None) -> Optional[requests.Response]:
        """Tee HTTP GET uudelleenyrityksellä (DNS-, timeout-, 5xx-virheet)."""
        last_exc = None
        for attempt in range(3):
            if self.is_cancelled():
                return None
            try:
                response = self.session.get(
                    url, params=params, timeout=timeout,
                    stream=stream, headers=headers
                )
                response.raise_for_status()
                return response
            except requests.exceptions.RequestException as e:
                last_exc = e
                if self.is_cancelled():
                    return None
                err_text = str(e)
                if attempt < 2:
                    wait = 1.5 * (attempt + 1)
                    if "NameResolution" in err_text or "getaddrinfo" in err_text:
                        print(f"  ⚠️ SubDL DNS failed (attempt {attempt+1}/3), retry in {wait:.1f}s...")
                    elif "Timeout" in err_text or "Read timed out" in err_text:
                        print(f"  ⚠️ SubDL timeout (attempt {attempt+1}/3), retry in {wait:.1f}s...")
                    elif hasattr(e, 'response') and e.response is not None:
                        status = e.response.status_code
                        if status in (429, 500, 502, 503, 504):
                            print(f"  ⚠️ SubDL HTTP {status} (attempt {attempt+1}/3), retry in {wait:.1f}s...")
                        else:
                            print(f"  ❌ SubDL HTTP {status} (no retry)")
                            return None
                    else:
                        print(f"  ⚠️ SubDL error (attempt {attempt+1}/3), retry in {wait:.1f}s...")
                    time.sleep(wait)
                else:
                    print(f"❌ SubDL error after 3 attempts: {e}")
        return None

    def search_subtitles(self,
                        imdb_id: Optional[str] = None,
                        tmdb_id: Optional[int] = None,
                        season: Optional[int] = None,
                        episode: Optional[int] = None,
                        language: str = "en") -> List[Dict[str, Any]]:
        if self.is_cancelled():
            return []
        if not self.api_key:
            print("❌ SubDL API key is missing!")
            return []
        if not imdb_id and not tmdb_id:
            print("❌ Either IMDB ID or TMDB ID must be provided")
            return []

        self._rate_limit()

        params = {
            "api_key": self.api_key,
            "languages": language.upper(),
            "unpack": 1,
        }
        if imdb_id:
            if not imdb_id.startswith("tt"):
                imdb_id = f"tt{imdb_id}"
            params["imdb_id"] = imdb_id
        elif tmdb_id:
            params["tmdb_id"] = tmdb_id
        if season is not None:
            params["season_number"] = season
        if episode is not None:
            params["episode_number"] = episode

        url = f"{self.base_url}/subtitles"
        print(f"🔍 Searching SubDL: {params}")

        response = self._request_with_retry(url, params=params, timeout=20)
        if response is None:
            return []

        if self.is_cancelled():
            return []

        try:
            data = response.json()
        except json.JSONDecodeError as e:
            print(f"❌ Error parsing API response: {e}")
            print(f"  Response: {response.text[:200]}")
            return []

        if data.get("status") is False:
            print(f"❌ SubDL API error: {data.get('error', 'Unknown error')}")
            return []

        subtitles = data.get("subtitles", [])
        if subtitles:
            print(f"✅ Found {len(subtitles)} subtitles from SubDL")
            if len(subtitles) > 0:
                first = subtitles[0]
                print(f"  First subtitle: {first.get('language', '')} - {first.get('title', '')}")
                unpack_files = first.get("unpack_files", [])
                if unpack_files:
                    print(f"  Found {len(unpack_files)} unpacked files")
                    first_file = unpack_files[0]
                    print(f"  First file URL: {first_file.get('url', 'N/A')}")
                elif first.get("url"):
                    print(f"  Download URL: {first.get('url')[:50]}...")
                else:
                    print("  ⚠️ No URL found - check if unpack=1 is working")
            return subtitles
        else:
            print("❌ No subtitles found")
            return []

    def search_subtitles_by_title(self, title: str, year: Optional[int] = None,
                                   language: str = "en") -> List[Dict[str, Any]]:
        """Fallback: hae tekstitykset nimellä jos IMDb ID puuttuu."""
        if self.is_cancelled():
            return []
        if not self.api_key:
            print("❌ SubDL API key is missing!")
            return []
        if not title:
            return []

        self._rate_limit()

        params = {
            "api_key": self.api_key,
            "languages": language.upper(),
            "unpack": 1,
            "query": title,
        }
        if year:
            params["year"] = year

        url = f"{self.base_url}/subtitles"
        print(f"🔍 Searching SubDL by title: {title} ({year})")

        response = self._request_with_retry(url, params=params, timeout=20)
        if response is None:
            return []

        try:
            data = response.json()
        except json.JSONDecodeError as e:
            print(f"❌ Error parsing API response: {e}")
            return []

        if data.get("status") is False:
            print(f"❌ SubDL API error: {data.get('error', 'Unknown error')}")
            return []

        subtitles = data.get("subtitles", [])
        if subtitles:
            print(f"✅ Found {len(subtitles)} subtitles from SubDL (by title)")
        else:
            print("❌ No subtitles found by title")
        return subtitles

    def download_subtitle(self, subtitle: Dict[str, Any]) -> Optional[bytes]:
        if self.is_cancelled():
            return None
        if not subtitle:
            print("❌ No subtitle data provided")
            return None

        unpack_files = subtitle.get("unpack_files", [])
        if unpack_files:
            first_file = unpack_files[0]
            file_url = first_file.get("url")
            if file_url:
                if file_url.startswith("/"):
                    full_url = f"https://dl.subdl.com{file_url}"
                else:
                    full_url = f"https://dl.subdl.com/{file_url}"
                return self._download_from_url(full_url, f"file: {first_file.get('name', 'unknown')}")
            else:
                print("⚠️ No URL in unpack_files")

        download_url = subtitle.get("url")
        if download_url:
            return self._download_from_url(download_url, "subtitle URL")

        n_id = subtitle.get("nId") or subtitle.get("sd_id")
        if n_id:
            print(f"⚠️ No URL found, trying download by nId: {n_id}")
            return self._download_by_id(n_id)

        print("❌ No download URL or ID found")
        print(f"  Available keys: {list(subtitle.keys())}")
        return None

    def _download_from_url(self, download_url: str, label: str = "") -> Optional[bytes]:
        if self.is_cancelled():
            return None

        if not download_url.startswith("http"):
            if download_url.startswith("/"):
                download_url = f"https://dl.subdl.com{download_url}"
            else:
                download_url = f"https://dl.subdl.com/{download_url}"

        if "?" in download_url:
            url_with_key = f"{download_url}&api_key={self.api_key}"
        else:
            url_with_key = f"{download_url}?api_key={self.api_key}"

        self._rate_limit()
        if self.is_cancelled():
            return None

        print(f"⬇️ Downloading {label}...")

        response = self._request_with_retry(url_with_key, timeout=30, stream=True)
        if response is None:
            return None

        try:
            if self.is_cancelled():
                response.close()
                return None

            status = response.status_code
            if status == 200:
                content = response.content

                if len(content) < 50:
                    print(f"⚠️ Suspiciously small file: {len(content)} bytes")
                    return None

                if content.startswith(b'PK'):
                    try:
                        zip_file = zipfile.ZipFile(io.BytesIO(content))
                        srt_files = [f for f in zip_file.namelist() if f.endswith('.srt')]
                        if srt_files:
                            with zip_file.open(srt_files[0]) as f:
                                content = f.read()
                            print(f"✅ Extracted {len(content)} bytes from zip")
                        else:
                            ass_files = [f for f in zip_file.namelist() if f.endswith('.ass')]
                            if ass_files:
                                with zip_file.open(ass_files[0]) as f:
                                    content = f.read()
                                print(f"✅ Extracted {len(content)} bytes from zip (ASS)")
                            else:
                                print("⚠️ No .srt or .ass file found in zip, returning raw content")
                    except zipfile.BadZipFile:
                        print("⚠️ File is not a valid zip, returning as is")
                    except Exception as e:
                        print(f"⚠️ Error extracting zip: {e}")
                else:
                    print(f"✅ Downloaded {len(content)} bytes")

                return content

            elif status == 402:
                print("  💰 SubDL Pro required for downloads")
                return None
            elif status == 404:
                print("  ❌ Download URL not found (404)")
                return None
            elif status == 403:
                print("  ❌ Access forbidden (403) - check API key or permissions")
                return None
            elif status == 429:
                print("  ❌ Rate limit exceeded. Please wait.")
                return None
            else:
                print(f"  ❌ Download failed: {status}")
                if len(response.content) < 500:
                    print(f"  Response: {response.text[:200]}")
                return None
        finally:
            try:
                response.close()
            except Exception:
                pass

    def _download_by_id(self, n_id: str) -> Optional[bytes]:
        if self.is_cancelled():
            return None
        if not n_id:
            return None

        n_id = str(n_id)
        download_url = f"https://dl.subdl.com/subtitle/{n_id}.zip"

        self._rate_limit()
        if self.is_cancelled():
            return None

        print(f"⬇️ Trying download by ID: {n_id}...")
        url_with_key = f"{download_url}?api_key={self.api_key}"

        response = self._request_with_retry(url_with_key, timeout=30)
        if response is None:
            return None

        if response.status_code == 200:
            content = response.content
            if len(content) > 100:
                if content.startswith(b'PK'):
                    try:
                        zip_file = zipfile.ZipFile(io.BytesIO(content))
                        srt_files = [f for f in zip_file.namelist() if f.endswith('.srt')]
                        if srt_files:
                            with zip_file.open(srt_files[0]) as f:
                                subtitle_content = f.read()
                            print(f"✅ Extracted {len(subtitle_content)} bytes from zip")
                            return subtitle_content
                    except zipfile.BadZipFile:
                        pass
                print(f"✅ Downloaded {len(content)} bytes")
                return content
            else:
                print(f"⚠️ Small file: {len(content)} bytes")
                return None
        else:
            print(f"  Download by ID failed: {response.status_code}")
            return None

    def download_and_extract_subtitle(self, subtitle: Dict[str, Any],
                                     output_path: Optional[str] = None) -> Optional[str]:
        if self.is_cancelled():
            return None
        content = self.download_subtitle(subtitle)
        if not content:
            return None
        if output_path:
            output_file = Path(output_path)
        else:
            lang = subtitle.get("language", "en")
            title = subtitle.get("title", "subtitle")
            title = "".join(c for c in title if c.isalnum() or c in " ._-")
            title = title.replace(" ", "_")
            output_file = Path(f"{title}.{lang}.srt")
        try:
            output_file.write_bytes(content)
            print(f"✅ Saved subtitle to: {output_file}")
            return str(output_file)
        except Exception as e:
            print(f"❌ Error saving subtitle: {e}")
            return None

    def format_subtitle_for_display(self, subtitle: Dict[str, Any]) -> str:
        lang = subtitle.get("language", "Unknown")
        title = subtitle.get("title", "Unknown title")
        year = subtitle.get("year", "")
        name = subtitle.get("name", "")
        download_count = subtitle.get("download_count", 0)
        rating = subtitle.get("rating", "")
        if year:
            title = f"{title} ({year})"
        if name:
            title = f"{title} - {name}"
        rating_str = f" ⭐{rating}" if rating else ""
        return f"{title} [{lang}]{rating_str} ({download_count} downloads)"