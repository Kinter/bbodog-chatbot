"""구글 드라이브 공개 폴더에서 이미지 목록을 조회하고 랜덤으로 한 장을 골라온다.

API Key 방식 사용 — 폴더가 "링크가 있는 모든 사용자에게 공개" 상태여야 동작한다.

NOTE: 이 모듈은 의도적으로 `requests` 대신 `urllib3` 를 직접 사용한다.
이 환경(Windows Store Python 3.13 + requests 2.x)에서 requests 경로가
googleapis.com 으로의 TLS 핸드셰이크에서 SSLEOFError 를 일관되게 일으키는
이슈가 확인됐고, 동일 PC·동일 네트워크에서 urllib3 직접 호출은 정상 동작한다.
"""
from __future__ import annotations

import json
import os
import random
import time
from typing import Optional

import urllib3

DRIVE_API_BASE = "https://www.googleapis.com/drive/v3"

# 모듈 전역 PoolManager — 커넥션 재사용으로 콜드 지연 감소.
# maxsize: 호스트당 풀 크기. 기본 1이면 동시 요청 시 잉여 커넥션이 즉시 폐기돼
#   "Connection pool is full, discarding connection" 경고가 뜬다.
# block=False: 풀이 가득 차도 새 커넥션을 만들되 재사용 못 하고 폐기. 안전한 디폴트.
_http = urllib3.PoolManager(
    timeout=urllib3.Timeout(connect=5.0, read=15.0),
    maxsize=10,
    block=False,
)

# 메타데이터 캐시 (파일 목록은 자주 안 바뀌므로 짧게 캐싱)
_CACHE: dict = {"files": None, "ts": 0.0}
_CACHE_TTL_SEC = 300  # 5분


def _api_key() -> str:
    key = os.environ.get("GOOGLE_API_KEY")
    if not key:
        raise RuntimeError("GOOGLE_API_KEY 환경변수가 비어 있습니다.")
    return key


def _folder_id() -> str:
    fid = os.environ.get("DRIVE_FOLDER_ID")
    if not fid:
        raise RuntimeError("DRIVE_FOLDER_ID 환경변수가 비어 있습니다.")
    return fid


def _raise_for_status(resp: "urllib3.BaseHTTPResponse", url: str) -> None:
    if resp.status >= 400:
        body_preview = resp.data[:300].decode("utf-8", errors="replace") if resp.data else ""
        raise RuntimeError(f"Drive API {resp.status} for {url}: {body_preview}")


def list_image_files(force_refresh: bool = False) -> list[dict]:
    """폴더 내 이미지 파일 목록을 반환한다. (id, name, mimeType)"""
    now = time.time()
    if (
        not force_refresh
        and _CACHE["files"] is not None
        and now - _CACHE["ts"] < _CACHE_TTL_SEC
    ):
        return _CACHE["files"]

    files: list[dict] = []
    page_token: Optional[str] = None
    q = (
        f"'{_folder_id()}' in parents "
        "and mimeType contains 'image/' "
        "and trashed = false"
    )

    url = f"{DRIVE_API_BASE}/files"
    while True:
        fields = {
            "q": q,
            "key": _api_key(),
            "fields": "nextPageToken, files(id, name, mimeType)",
            "pageSize": "1000",
        }
        if page_token:
            fields["pageToken"] = page_token

        # GET 요청 — fields 가 쿼리스트링으로 인코딩된다.
        resp = _http.request("GET", url, fields=fields)
        _raise_for_status(resp, url)
        data = json.loads(resp.data.decode("utf-8"))
        files.extend(data.get("files", []))

        page_token = data.get("nextPageToken")
        if not page_token:
            break

    _CACHE["files"] = files
    _CACHE["ts"] = now
    return files


def pick_random_image() -> Optional[dict]:
    """랜덤한 이미지 한 장을 골라 dict로 반환. 폴더가 비었으면 None."""
    files = list_image_files()
    if not files:
        return None
    return random.choice(files)


def filter_by_prefix(prefix: Optional[str]) -> list[dict]:
    """파일명이 prefix 로 시작하는 파일만 반환 (대소문자 무시).

    prefix 가 None / 빈 문자열이면 전체 파일 반환.
    """
    files = list_image_files()
    if not prefix:
        return files
    p = prefix.lower()
    return [f for f in files if f.get("name", "").lower().startswith(p)]


def pick_random_image_by_prefix(prefix: Optional[str]) -> Optional[dict]:
    """파일명 prefix 매칭되는 파일 중 랜덤 1장. 매칭 0건이면 None."""
    candidates = filter_by_prefix(prefix)
    if not candidates:
        return None
    return random.choice(candidates)


def pick_random_images(n: int, exclude_ids: Optional[set[str]] = None) -> list[dict]:
    """중복 없이 랜덤 이미지 N장을 반환.

    - 폴더에 N장보다 적으면 가능한 만큼만 반환한다.
    - exclude_ids에 포함된 id는 후보에서 제외 (직전 응답 중복 방지에 사용).
    - 폴더가 비었거나 후보가 0개면 빈 리스트.
    """
    if n <= 0:
        return []
    files = list_image_files()
    if not files:
        return []
    candidates = [f for f in files if not exclude_ids or f["id"] not in exclude_ids]
    # 후보가 부족하면 제외 규칙을 풀어 가능한 만큼 채워준다.
    if len(candidates) < n:
        candidates = files
    k = min(n, len(candidates))
    return random.sample(candidates, k)


def download_image(file_id: str) -> tuple[bytes, str]:
    """파일 바이트와 mimeType을 반환. (alt=media 다운로드)"""
    url = f"{DRIVE_API_BASE}/files/{file_id}"
    resp = _http.request("GET", url, fields={"alt": "media", "key": _api_key()})
    _raise_for_status(resp, url)
    mime = resp.headers.get("Content-Type", "image/jpeg")
    return resp.data, mime


def stream_image(file_id: str, chunk_size: int = 8192):
    """드라이브 이미지를 청크 단위로 흘려보낸다. (제너레이터, mimeType) 반환."""
    url = f"{DRIVE_API_BASE}/files/{file_id}"
    resp = _http.request(
        "GET",
        url,
        fields={"alt": "media", "key": _api_key()},
        preload_content=False,
    )
    # 스트리밍이라 status만 빠르게 검사 (4xx/5xx면 즉시 해제)
    if resp.status >= 400:
        body_preview = resp.read(300).decode("utf-8", errors="replace")
        resp.release_conn()
        raise RuntimeError(f"Drive API {resp.status} for {url}: {body_preview}")
    mime = resp.headers.get("Content-Type", "image/jpeg")

    def _gen():
        try:
            for chunk in resp.stream(chunk_size):
                if chunk:
                    yield chunk
        finally:
            resp.release_conn()

    return _gen(), mime
