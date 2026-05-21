"""BBodog 카카오톡 챗봇 서버.

엔드포인트:
  POST /kakao        — 카카오 i 오픈빌더 스킬 콜백 (SimpleImage 응답)
  GET  /image/<id>   — 구글 드라이브 이미지 프록시 (카카오톡이 직접 받을 수 있게 함)
  GET  /health       — 헬스체크
"""
from __future__ import annotations

import os
import logging
from urllib.parse import urlparse

from dotenv import load_dotenv
from flask import Flask, Response, abort, jsonify, request

import drive_client

load_dotenv(override=True)

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("bbodog")


def _validate_public_base_url() -> str:
    """시작 시 PUBLIC_BASE_URL 형식·도메인을 점검해 .env 갱신 누락을 조기 감지.

    카카오 응답에는 이 URL이 그대로 박혀나가므로, ngrok 도메인이 바뀐 채
    .env 가 옛 값이면 챗봇이 무반응처럼 보인다(과거 실제 사례).
    """
    raw = os.environ.get("PUBLIC_BASE_URL", "").strip()
    if not raw:
        raise RuntimeError("PUBLIC_BASE_URL 환경변수가 비어 있습니다. .env 확인 필요.")
    parsed = urlparse(raw)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise RuntimeError(
            f"PUBLIC_BASE_URL 형식 오류: {raw!r} (예: https://xxx.ngrok-free.dev)"
        )
    if raw.endswith("/"):
        log.warning("PUBLIC_BASE_URL 끝에 '/' 가 있음 — 자동 strip 되지만 .env 정리 권장: %s", raw)
    normalized = raw.rstrip("/")
    log.info("PUBLIC_BASE_URL = %s", normalized)
    return normalized


# 시작 시 1회 검증. 잘못된 값이면 즉시 부팅 실패 → 운영 중 침묵 실패 방지.
_PUBLIC_BASE_URL = _validate_public_base_url()


app = Flask(__name__)


@app.after_request
def _add_common_headers(resp: Response) -> Response:
    """ngrok 무료 플랜 브라우저 경고 페이지가 카카오에 가지 않도록 헤더 부착."""
    resp.headers["ngrok-skip-browser-warning"] = "true"
    return resp


# 서버 시작 시 드라이브 파일 목록을 미리 캐싱해 콜드 응답 지연을 줄인다.
try:
    _warm = drive_client.list_image_files()
    log.info("드라이브 캐시 워밍업 완료 — 이미지 %d장", len(_warm))
except Exception as _e:
    log.warning("드라이브 캐시 워밍업 실패 (첫 요청에서 재시도): %s", _e)


def _public_base_url() -> str:
    # 시작 시 검증된 값을 그대로 반환. 런타임 환경변수 변경에는 반응하지 않음(의도).
    return _PUBLIC_BASE_URL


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


@app.get("/health")
def health():
    return {"status": "ok"}, 200


@app.post("/kakao")
def kakao_skill():
    """카카오 i 오픈빌더 스킬 콜백.

    요청 본문은 사용되지 않고, 랜덤 강아지 이미지 URL을 SimpleImage로 응답한다.
    """
    try:
        picked = drive_client.pick_random_image()
    except Exception as e:
        log.exception("드라이브 조회 실패")
        return jsonify(_simple_text(f"강아지 사진을 가져오지 못했어요 😢 ({e})")), 200

    if not picked:
        return jsonify(_simple_text("폴더에 사진이 없어요!")), 200

    file_id = picked["id"]
    # 카카오는 URL이 이미지 확장자로 끝나야 simpleImage를 안정적으로 렌더한다.
    name = picked.get("name", "")
    ext = os.path.splitext(name)[1].lower() or ".jpg"
    if ext not in {".jpg", ".jpeg", ".png", ".gif"}:
        ext = ".jpg"
    image_url = f"{_public_base_url()}/image/{file_id}{ext}"
    log.info("선택된 이미지: %s (%s)", picked.get("name"), file_id)
    return jsonify(_simple_image(image_url, alt=picked.get("name", "강아지"))), 200


@app.get("/image/<path:file_id>")
def image_proxy(file_id: str):
    """드라이브 이미지를 청크 스트리밍 — 카카오 서버가 직접 받게 한다.

    카카오 simpleImage 요구사항 때문에 URL이 `.jpg` 등으로 끝날 수 있어,
    들어온 file_id에서 확장자를 떼어낸 뒤 실제 드라이브 ID로 사용한다.
    """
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
