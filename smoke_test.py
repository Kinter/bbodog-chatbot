"""BBodog 챗봇 작동 점검 스크립트.

사용법:
    python smoke_test.py            # 로컬 + ngrok 둘 다 점검
    python smoke_test.py local      # 로컬만
    python smoke_test.py ngrok      # ngrok만

확인 항목:
  1. /health         200 OK
  2. /kakao   POST   200 + SimpleImage JSON
  3. /image   GET    200 + image/* MIME (응답 본문 크기까지 측정)
"""
from __future__ import annotations

import json
import os
import sys
from urllib.parse import urlparse

import requests
from dotenv import load_dotenv

load_dotenv(override=True)

HEADERS = {"ngrok-skip-browser-warning": "true"}


def _color(s: str, ok: bool) -> str:
    return f"\033[92m{s}\033[0m" if ok else f"\033[91m{s}\033[0m"


def check(base: str) -> bool:
    print(f"\n=== {base} ===")
    all_ok = True

    # 1) /health
    try:
        r = requests.get(f"{base}/health", headers=HEADERS, timeout=10)
        ok = r.status_code == 200 and r.json().get("status") == "ok"
        print(f"  [1] GET  /health           -> {r.status_code} {_color('OK' if ok else 'FAIL', ok)}")
        all_ok &= ok
    except Exception as e:
        print(f"  [1] GET  /health           -> {_color('ERROR', False)} {e}")
        return False

    # 2) /kakao  (오픈빌더 스킬 콜백 흉내)
    try:
        payload = {
            "intent": {"id": "test", "name": "랜덤강아지"},
            "userRequest": {"utterance": "강아지", "user": {"id": "tester"}},
            "bot": {"id": "bbodog", "name": "BBodog"},
            "action": {"name": "act", "clientExtra": {}, "params": {}, "id": "a"},
        }
        r = requests.post(
            f"{base}/kakao",
            headers={**HEADERS, "Content-Type": "application/json"},
            data=json.dumps(payload),
            timeout=20,
        )
        body = r.json()
        outputs = body.get("template", {}).get("outputs", [])
        image_url = (outputs[0].get("simpleImage", {}).get("imageUrl")
                     if outputs else None)
        ok = r.status_code == 200 and bool(image_url)
        print(f"  [2] POST /kakao            -> {r.status_code} {_color('OK' if ok else 'FAIL', ok)}")
        if image_url:
            print(f"        imageUrl = {image_url}")
        else:
            print(f"        body = {body}")
        all_ok &= ok
    except Exception as e:
        print(f"  [2] POST /kakao            -> {_color('ERROR', False)} {e}")
        return False

    # 3) /image/<id>   ← /kakao 응답에서 받은 URL 그대로 호출
    if image_url:
        try:
            r = requests.get(image_url, headers=HEADERS, timeout=30, stream=True)
            size = 0
            for chunk in r.iter_content(8192):
                size += len(chunk)
            mime = r.headers.get("Content-Type", "")
            ok = r.status_code == 200 and mime.startswith("image/") and size > 0
            print(f"  [3] GET  /image/<id>       -> {r.status_code} {_color('OK' if ok else 'FAIL', ok)}  "
                  f"({mime}, {size:,} bytes)")
            all_ok &= ok
        except Exception as e:
            print(f"  [3] GET  /image/<id>       -> {_color('ERROR', False)} {e}")
            all_ok = False

    return all_ok


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "all"

    targets = []
    if mode in ("local", "all"):
        port = os.environ.get("PORT", "5000")
        targets.append(f"http://127.0.0.1:{port}")
    if mode in ("ngrok", "all"):
        public = os.environ.get("PUBLIC_BASE_URL", "").rstrip("/")
        if public:
            targets.append(public)
        else:
            print("PUBLIC_BASE_URL 비어 있어 ngrok 점검은 건너뜁니다.")

    results = {t: check(t) for t in targets}

    print("\n=== 요약 ===")
    for t, ok in results.items():
        host = urlparse(t).netloc
        print(f"  {host:40s} {_color('PASS' if ok else 'FAIL', ok)}")

    sys.exit(0 if all(results.values()) else 1)


if __name__ == "__main__":
    main()
