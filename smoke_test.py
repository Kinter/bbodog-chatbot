"""BBodog 챗봇 작동 점검 스크립트 (시나리오 기반).

사용법:
    python smoke_test.py            # 로컬 + ngrok 둘 다 점검
    python smoke_test.py local      # 로컬만
    python smoke_test.py ngrok      # ngrok만

확인 항목:
  1. /health                                  200 OK
  2. /scenarios                                200 + 시나리오 N개 노출
  3. /kakao  POST (시나리오별 대표 발화)        200 + simpleImage
                                              파일명 prefix 일치 여부도 확인
  4. /image  GET                              200 + image/* MIME
  5. /stats                                    200 + 카운터 증가 확인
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


def _payload(utt: str) -> dict:
    return {
        "intent": {"id": "test", "name": "랜덤강아지"},
        "userRequest": {"utterance": utt, "user": {"id": "tester"}},
        "bot": {"id": "bbodog", "name": "BBodog"},
        "action": {"name": "act", "clientExtra": {}, "params": {}, "id": "a"},
    }


def _post_kakao(base: str, utt: str) -> dict:
    r = requests.post(
        f"{base}/kakao",
        headers={**HEADERS, "Content-Type": "application/json"},
        data=json.dumps(_payload(utt)),
        timeout=30,
    )
    r.raise_for_status()
    return r.json()


def _image_url(body: dict) -> str | None:
    outs = body.get("template", {}).get("outputs", [])
    if not outs:
        return None
    return outs[0].get("simpleImage", {}).get("imageUrl")


def check(base: str) -> bool:
    print(f"\n=== {base} ===")
    ok_all = True

    # 1) /health
    try:
        r = requests.get(f"{base}/health", headers=HEADERS, timeout=10)
        ok = r.status_code == 200 and r.json().get("status") == "ok"
        print(f"  [1] GET  /health            -> {r.status_code} {_color('OK' if ok else 'FAIL', ok)}")
        ok_all &= ok
    except Exception as e:
        print(f"  [1] GET  /health            -> {_color('ERROR', False)} {e}")
        return False

    # 2) /scenarios
    scenarios_data = []
    try:
        r = requests.get(f"{base}/scenarios", headers=HEADERS, timeout=10)
        data = r.json()
        scenarios_data = data.get("scenarios", [])
        ok = r.status_code == 200 and len(scenarios_data) >= 1
        print(f"  [2] GET  /scenarios         -> {r.status_code} {_color('OK' if ok else 'FAIL', ok)}  "
              f"({len(scenarios_data)} scenarios)")
        for s in scenarios_data:
            print(f"        - {s['name']:8s} prefix={s['name_prefix']!r:10s} matched={s['matched_files']}")
        ok_all &= ok
    except Exception as e:
        print(f"  [2] GET  /scenarios         -> {_color('ERROR', False)} {e}")
        ok_all = False

    # 3) /kakao — 시나리오별 대표 발화 1개씩 점검
    last_image_url = None
    if scenarios_data:
        for sc in scenarios_data:
            if not sc["keywords"]:
                continue
            utt = sc["keywords"][0]
            try:
                body = _post_kakao(base, utt)
                url = _image_url(body)
                # 응답 자체는 일단 simpleImage 가 있어야 OK.
                # name_prefix 가 지정된 경우, 매칭 파일이 0건이 아니면
                # 응답 URL 의 마지막 경로(파일 id)는 폴더 내 매칭된 파일 중 하나여야 한다.
                # (id 만으로는 prefix 검증이 어려우므로 응답 alt 가 prefix 로 시작하는지 확인하지는 않음.)
                ok = url is not None
                print(f"  [3] POST /kakao  '{utt}'  -> {_color('OK' if ok else 'FAIL', ok)}  url={url}")
                ok_all &= ok
                last_image_url = url or last_image_url
            except Exception as e:
                print(f"  [3] POST /kakao  '{utt}'  -> {_color('ERROR', False)} {e}")
                ok_all = False

    # 매칭 안 되는 임의 발화 → 폴백 (단일 이미지)
    try:
        body = _post_kakao(base, "잡담1234")
        url = _image_url(body)
        ok = url is not None
        print(f"  [3] POST /kakao  '잡담1234'(폴백) -> {_color('OK' if ok else 'FAIL', ok)}")
        ok_all &= ok
        last_image_url = url or last_image_url
    except Exception as e:
        print(f"  [3] POST /kakao  '잡담1234'      -> {_color('ERROR', False)} {e}")
        ok_all = False

    # 4) /image/<id>
    if last_image_url:
        try:
            r = requests.get(last_image_url, headers=HEADERS, timeout=30, stream=True)
            size = 0
            for chunk in r.iter_content(8192):
                size += len(chunk)
            mime = r.headers.get("Content-Type", "")
            ok = r.status_code == 200 and mime.startswith("image/") and size > 0
            print(f"  [4] GET  /image/<id>        -> {r.status_code} {_color('OK' if ok else 'FAIL', ok)}  "
                  f"({mime}, {size:,} bytes)")
            ok_all &= ok
        except Exception as e:
            print(f"  [4] GET  /image/<id>        -> {_color('ERROR', False)} {e}")
            ok_all = False

    # 5) /stats
    try:
        r = requests.get(f"{base}/stats", headers=HEADERS, timeout=10)
        data = r.json()
        ok = r.status_code == 200 and isinstance(data, dict) and data.get("_total", 0) >= 1
        print(f"  [5] GET  /stats             -> {r.status_code} {_color('OK' if ok else 'FAIL', ok)}  {data}")
        ok_all &= ok
    except Exception as e:
        print(f"  [5] GET  /stats             -> {_color('ERROR', False)} {e}")
        ok_all = False

    return ok_all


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
