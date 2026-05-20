"""구글 드라이브 공개 폴더에서 이미지 목록을 조회하고 랜덤으로 한 장을 골라온다.

API Key 방식 사용 — 폴더가 "링크가 있는 모든 사용자에게 공개" 상태여야 동작한다.
"""
from __future__ import annotations

import os
import random
import time
from typing import Optional

import requests

DRIVE_API_BASE = "https://www.googleapis.com/drive/v3"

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

    while True:
        params = {
            "q": q,
            "key": _api_key(),
            "fields": "nextPageToken, files(id, name, mimeType)",
            "pageSize": 1000,
        }
        if page_token:
            params["pageToken"] = page_token

        resp = requests.get(f"{DRIVE_API_BASE}/files", params=params, timeout=10)
        resp.raise_for_status()
        data = resp.json()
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


def download_image(file_id: str) -> tuple[bytes, str]:
    """파일 바이트와 mimeType을 반환. (alt=media 다운로드)"""
    params = {"alt": "media", "key": _api_key()}
    url = f"{DRIVE_API_BASE}/files/{file_id}"
    resp = requests.get(url, params=params, timeout=15, stream=True)
    resp.raise_for_status()
    mime = resp.headers.get("Content-Type", "image/jpeg")
    return resp.content, mime
