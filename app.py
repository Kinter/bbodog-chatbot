"""BBodog 카카오톡 챗봇 서버.

엔드포인트:
  POST /kakao        — 카카오 i 오픈빌더 스킬 콜백
                       발화(userRequest.utterance)에 따라 시나리오 매칭 →
                       해당 시나리오의 name_prefix 로 필터링된 파일 중 1장 응답
  GET  /image/<id>   — 구글 드라이브 이미지 프록시
  GET  /health       — 헬스체크
  GET  /stats        — 시나리오별 호출 카운터 (메모리)
  GET  /scenarios    — 현재 등록된 시나리오 목록 + 폴더 내 매칭 파일 수

시나리오 추가는 scenarios.py 한 곳만 수정.
"""
from __future__ import annotations

import os
import logging
import threading
from collections import Counter
from urllib.parse import urlparse

from dotenv import load_dotenv
from flask import Flask, Response, abort, jsonify, request
from werkzeug.middleware.proxy_fix import ProxyFix

import drive_client
import scenarios

load_dotenv(override=True)

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("bbodog")

# ---------------------------------------------------------------------------
# 통계 / 최근 중복 방지
# ---------------------------------------------------------------------------

_stats_lock = threading.Lock()
_stats: Counter[str] = Counter()


def _bump(name: str) -> None:
    with _stats_lock:
        _stats[name] += 1


_RECENT_MAX = 10
_recent_ids: list[str] = []
_recent_lock = threading.Lock()


def _record_recent(file_id: str) -> None:
    with _recent_lock:
        if file_id in _recent_ids:
            _recent_ids.remove(file_id)
        _recent_ids.append(file_id)
        del _recent_ids[:-_RECENT_MAX]


# ---------------------------------------------------------------------------
# 환경변수 검증
# ---------------------------------------------------------------------------


def _validate_public_base_url() -> str:
    """PUBLIC_BASE_URL 검증. 비어 있으면 빈 문자열 반환 (런타임에 request.host_url 폴백)."""
    raw = os.environ.get("PUBLIC_BASE_URL", "").strip()
    if not raw:
        # Cloud Run 같은 환경에선 서비스 URL을 사전에 모르므로 비워둬도 됨.
        # _image_url()에서 요청 host로 자동 폴백한다.
        log.info("PUBLIC_BASE_URL 미설정 — 요청 host 기반 자동 폴백 모드")
        return ""
    parsed = urlparse(raw)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise RuntimeError(
            f"PUBLIC_BASE_URL 형식 오류: {raw!r} (예: https://xxx.ngrok-free.dev)"
        )
    if raw.endswith("/"):
        log.warning("PUBLIC_BASE_URL 끝에 '/' 가 있음 — 자동 strip 됨: %s", raw)
    normalized = raw.rstrip("/")
    log.info("PUBLIC_BASE_URL = %s", normalized)
    return normalized


_PUBLIC_BASE_URL = _validate_public_base_url()

app = Flask(__name__)
# Cloud Run / ngrok 등 프록시 뒤에서 동작 시 X-Forwarded-Proto/Host 를 신뢰해야
# request.url_root 가 https 로 잡힌다. (출처: Flask docs "Tell Flask it is Behind a Proxy", 2025)
app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1, x_host=1)


@app.after_request
def _add_common_headers(resp: Response) -> Response:
    """ngrok 무료 플랜 브라우저 경고가 카카오에 가지 않도록."""
    resp.headers["ngrok-skip-browser-warning"] = "true"
    return resp


# 시작 시 드라이브 캐시 워밍업 + 시나리오 별 매칭 파일 수 점검
try:
    _warm = drive_client.list_image_files()
    log.info("드라이브 캐시 워밍업 — 이미지 %d장", len(_warm))
    for _sc in scenarios.SCENARIOS:
        _count = len(drive_client.filter_by_prefix(_sc.name_prefix))
        if _sc.name_prefix and _count == 0:
            log.warning("시나리오 %r prefix=%r 매칭 파일 0건 — 폴더 확인 필요",
                        _sc.name, _sc.name_prefix)
        else:
            log.info("시나리오 %-8s prefix=%-8s 매칭=%d장",
                     _sc.name, repr(_sc.name_prefix), _count)
except Exception as _e:
    log.warning("드라이브 캐시 워밍업 실패 (첫 요청에서 재시도): %s", _e)


# ---------------------------------------------------------------------------
# Kakao 응답 빌더
# ---------------------------------------------------------------------------


def _image_url(file_id: str, name: str = "") -> str:
    """Kakao simpleImage는 확장자로 끝나는 URL이 가장 안정적.

    PUBLIC_BASE_URL 환경변수가 설정돼 있으면 그걸 우선 사용 (ngrok 로컬 테스트).
    비어 있으면 현재 요청의 host_url 을 기반으로 자동 생성 (Cloud Run 등).
    """
    ext = os.path.splitext(name)[1].lower() or ".jpg"
    if ext not in {".jpg", ".jpeg", ".png", ".gif"}:
        ext = ".jpg"
    base = _PUBLIC_BASE_URL or request.host_url.rstrip("/")
    return f"{base}/image/{file_id}{ext}"


def _simple_text(text: str) -> dict:
    return {
        "version": "2.0",
        "template": {"outputs": [{"simpleText": {"text": text}}]},
    }


def _simple_image(image_url: str, alt: str = "랜덤 강아지") -> dict:
    return {
        "version": "2.0",
        "template": {
            "outputs": [{"simpleImage": {"imageUrl": image_url, "altText": alt}}]
        },
    }


def _extract_utterance(payload: dict | None) -> str:
    if not isinstance(payload, dict):
        return ""
    return (
        payload.get("userRequest", {}).get("utterance")
        or payload.get("action", {}).get("params", {}).get("utterance")
        or ""
    )


# ---------------------------------------------------------------------------
# 엔드포인트
# ---------------------------------------------------------------------------


@app.get("/health")
def health():
    return {"status": "ok"}, 200


@app.get("/stats")
def stats():
    """시나리오별 호출 횟수 (프로세스 메모리 기준 — 재시작 시 초기화)."""
    with _stats_lock:
        data = dict(_stats)
    data["_total"] = sum(v for k, v in data.items() if not k.startswith("_"))
    return jsonify(data), 200


@app.get("/scenarios")
def scenarios_list():
    """등록된 시나리오 + 각 시나리오 prefix로 매칭되는 폴더 내 파일 수."""
    try:
        items = []
        for sc in scenarios.SCENARIOS:
            items.append(
                {
                    **{
                        "name": sc.name,
                        "keywords": list(sc.keywords),
                        "name_prefix": sc.name_prefix,
                        "description": sc.description,
                    },
                    "matched_files": len(drive_client.filter_by_prefix(sc.name_prefix)),
                }
            )
        return jsonify({"scenarios": items}), 200
    except Exception as e:
        log.exception("/scenarios 실패")
        return jsonify({"error": str(e)}), 500


@app.post("/kakao")
def kakao_skill():
    """카카오 i 오픈빌더 스킬 콜백.

    동작:
      1) 발화 추출
      2) scenarios.match() 로 시나리오 결정 (없으면 폴백 = 전체 랜덤)
      3) name_prefix 로 후보 파일 필터링 → 랜덤 1장
      4) prefix 매칭 0건이면 전체에서 폴백 (사용자에겐 무응답이 최악이므로)
    """
    payload = request.get_json(silent=True) or {}
    utterance = _extract_utterance(payload)
    sc = scenarios.match(utterance)

    try:
        if sc is None:
            # 어느 시나리오에도 매칭 안 됨 → 전체에서 랜덤
            picked = drive_client.pick_random_image()
            chosen_name = "unmatched"
            log.info("발화=%r → 시나리오 매칭 없음, 전체 랜덤", utterance)
        else:
            picked = drive_client.pick_random_image_by_prefix(sc.name_prefix)
            if picked is None and sc.name_prefix:
                # prefix로 0건 매칭 → 전체에서 폴백 (운영 중 침묵 회피)
                log.warning("시나리오 %r prefix=%r 매칭 0건 — 전체에서 폴백",
                            sc.name, sc.name_prefix)
                picked = drive_client.pick_random_image()
                chosen_name = f"{sc.name}:fallback"
            else:
                chosen_name = sc.name
            log.info("발화=%r → 시나리오=%s", utterance, sc.name)
    except Exception as e:
        log.exception("드라이브 조회 실패")
        _bump("error")
        return jsonify(_simple_text(f"강아지 사진을 가져오지 못했어요 😢 ({e})")), 200

    if not picked:
        _bump("empty")
        return jsonify(_simple_text("폴더에 사진이 없어요!")), 200

    url = _image_url(picked["id"], picked.get("name", ""))
    _record_recent(picked["id"])
    _bump(chosen_name)
    log.info("선택된 이미지: %s (%s)", picked.get("name"), picked["id"])
    return jsonify(_simple_image(url, alt=picked.get("name", "강아지"))), 200


@app.get("/image/<path:file_id>")
def image_proxy(file_id: str):
    """드라이브 이미지를 청크 스트리밍 — 카카오 서버가 직접 받게 한다."""
    file_id = os.path.splitext(file_id)[0]
    try:
        stream, mime = drive_client.stream_image(file_id)
    except Exception as e:
        log.exception("이미지 다운로드 실패: %s", file_id)
        abort(404, description=str(e))
    return Response(stream, mimetype=mime)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    # 운영에서는 gunicorn/uwsgi 권장. 개발/ngrok 테스트 용도.
    app.run(host="0.0.0.0", port=port, debug=False)
