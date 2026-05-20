"""BBodog 카카오톡 챗봇 서버.

엔드포인트:
  POST /kakao        — 카카오 i 오픈빌더 스킬 콜백 (SimpleImage 응답)
  GET  /image/<id>   — 구글 드라이브 이미지 프록시 (카카오톡이 직접 받을 수 있게 함)
  GET  /health       — 헬스체크
"""
from __future__ import annotations

import os
import logging

from dotenv import load_dotenv
from flask import Flask, Response, abort, jsonify, request

import drive_client

load_dotenv()

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("bbodog")

app = Flask(__name__)


def _public_base_url() -> str:
    base = os.environ.get("PUBLIC_BASE_URL", "").rstrip("/")
    if not base:
        raise RuntimeError("PUBLIC_BASE_URL 환경변수가 비어 있습니다.")
    return base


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
    image_url = f"{_public_base_url()}/image/{file_id}"
    log.info("선택된 이미지: %s (%s)", picked.get("name"), file_id)
    return jsonify(_simple_image(image_url, alt=picked.get("name", "강아지"))), 200


@app.get("/image/<file_id>")
def image_proxy(file_id: str):
    """드라이브 이미지를 그대로 스트리밍 — 카카오 서버가 직접 받게 한다."""
    try:
        content, mime = drive_client.download_image(file_id)
    except Exception as e:
        log.exception("이미지 다운로드 실패: %s", file_id)
        abort(404, description=str(e))
    return Response(content, mimetype=mime)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    # 운영에서는 gunicorn/uwsgi 권장. 개발/ngrok 테스트 용도.
    app.run(host="0.0.0.0", port=port, debug=False)
