# BBodog 카카오톡 챗봇

구글 드라이브 폴더에 올려둔 강아지 사진 중 한 장을 랜덤으로 보내주는 카카오톡 i 오픈빌더 챗봇.

## 구조

```
사용자 → 카카오톡 → 카카오 i 오픈빌더 스킬
    → POST {ngrok_url}/kakao  (이 서버)
        → 구글 드라이브 API로 폴더 내 이미지 목록 조회 → 랜덤 1장 선택
        → SimpleImage(imageUrl={ngrok_url}/image/{file_id}) 응답
    → 카카오 서버가 /image/{file_id} 를 다시 GET
        → 이 서버가 구글 드라이브에서 이미지를 받아 그대로 스트리밍
```

이미지 프록시를 거치는 이유: 구글 드라이브의 `drive.google.com/uc?...` 직접 링크는
리디렉션과 권한 검사 때문에 카카오 i 오픈빌더에서 종종 깨진다. 자체 서버에서
받아서 바이트로 흘려주는 게 가장 안정적이다.

## 사전 준비

1. **구글 드라이브 폴더 공개**
   - 강아지 사진을 모은 폴더에서 공유 설정 → "링크가 있는 모든 사용자 (뷰어)"
   - 폴더 URL의 마지막 부분이 `DRIVE_FOLDER_ID`

2. **구글 API Key 발급**
   - Google Cloud Console → APIs & Services → Library → "Google Drive API" 사용 설정
   - Credentials → Create credentials → API key
   - (권장) 키 제한: HTTP referrers 또는 IP 제한, Drive API만 허용

3. **ngrok 실행**
   ```
   ngrok http 5000
   ```
   - 발급된 https URL을 `.env`의 `PUBLIC_BASE_URL`에 넣는다.

## 실행

```bash
pip install -r requirements.txt
cp .env.example .env
# .env 파일을 열어 실제 값으로 채우기
python app.py
```

## 카카오 i 오픈빌더 스킬 등록

1. 오픈빌더 → 봇 → 스킬 → 생성
2. URL: `https://{ngrok-url}/kakao`
3. 메서드: POST
4. 시나리오에서 발화(예: "강아지", "뽀독")에 이 스킬을 연결

## 동작 확인

```bash
# 헬스체크
curl https://{ngrok-url}/health

# 카카오 페이로드 모사 (응답에 imageUrl이 들어오면 성공)
curl -X POST https://{ngrok-url}/kakao \
     -H "Content-Type: application/json" \
     -d '{}'
```

## 환경변수

| 이름 | 설명 |
|---|---|
| `GOOGLE_API_KEY` | 구글 Drive API Key |
| `DRIVE_FOLDER_ID` | 강아지 사진이 들어있는 공개 폴더 ID |
| `PUBLIC_BASE_URL` | 외부에서 접근하는 베이스 URL (예: ngrok 주소) |
| `PORT` | Flask 서버 포트 (기본 5000) |

## 참고

- 응답 포맷: Kakao i 오픈빌더 SimpleImage 스펙 (출처: Kakao i 오픈빌더 공식 문서, 2024)
- API: Google Drive API v3 `files.list` / `files.get?alt=media` (출처: Google Drive API 문서, 2024)
