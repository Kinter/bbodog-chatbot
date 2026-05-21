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

3. **ngrok static domain 발급 & 실행**
   - ngrok 대시보드 → Domains → 무료 static domain 1개 발급
     (예: `fancy-tasting-upheld.ngrok-free.dev`)
   - 실행 (Flask 가 5000 포트에서 떠있는 상태에서):
     ```
     ngrok http --url=fancy-tasting-upheld.ngrok-free.dev 5000
     ```
   - 같은 도메인을 `.env`의 `PUBLIC_BASE_URL`과 카카오 오픈빌더 스킬 URL에 모두 사용.
   - static domain을 쓰면 ngrok을 재시작해도 URL이 바뀌지 않아 매번 수정할 필요가 없다.
   - (대안) 임시 URL이라도 무방하면 `ngrok http 5000` 만 실행 — 재시작 시마다 URL이 바뀌므로
     `.env` 와 카카오 스킬 URL 양쪽을 매번 갱신해야 한다.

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
5. **봇 배포** 단계까지 완료해야 카카오톡 채널에서 작동

> 카카오 simpleImage 는 imageUrl 이 `.jpg/.png/.gif/.jpeg` 등 이미지 확장자�