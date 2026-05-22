# BBodog 카카오톡 챗봇

구글 드라이브 폴더에 올려둔 강아지 사진 중 한 장을 랜덤으로 보내주는
카카오톡 i 오픈빌더 챗봇. **Google Cloud Run** 에 배포되어 운영 중.

```
사용자 ─► 카카오톡 ─► 카카오 i 오픈빌더 스킬
                      │
                      ▼
              POST  {base}/kakao         ← 이 서버 (Cloud Run)
                      │
                      ├─ Drive API v3 로 폴더 이미지 목록 조회
                      ├─ 시나리오 매칭 → name_prefix 로 후보 필터
                      ├─ 랜덤 1장 선택
                      └─ SimpleImage(imageUrl = {base}/image/{file_id}.jpg)
                      ▼
              카카오 서버 ─► GET  {base}/image/{file_id}
                              │
                              └─ Drive 이미지를 청크 스트리밍 반환
```

> 이미지 프록시를 거치는 이유: 구글 드라이브의 `drive.google.com/uc?...` 직접 링크는
> 리디렉션과 권한 검사 때문에 카카오 i 오픈빌더에서 종종 깨진다. 자체 서버에서
> 받아서 바이트로 흘려주는 게 가장 안정적이다.

---

## 디렉토리

```
.
├── app.py              # Flask 서버 (엔드포인트 정의)
├── drive_client.py     # Google Drive API 호출 (urllib3 직접 사용 — 아래 노트 참조)
├── scenarios.py        # 발화 → 파일 prefix 매칭 규칙
├── smoke_test.py       # /health /scenarios /kakao /image /stats 종합 점검
├── diag_tls.py         # urllib vs requests vs urllib3 TLS 거동 진단
├── Procfile            # Cloud Run / Heroku-style gunicorn 기동 명령
├── requirements.txt
├── .env.example        # 환경변수 템플릿
└── .gcloudignore       # Cloud Run 배포 시 업로드 제외 목록
```

---

## 사전 준비

1. **구글 드라이브 폴더 공개**
   - 강아지 사진을 모은 폴더 → 공유 설정 → "링크가 있는 모든 사용자 (뷰어)"
   - 폴더 URL 의 마지막 부분이 `DRIVE_FOLDER_ID`

2. **구글 API Key 발급**
   - Google Cloud Console → APIs & Services → Library → Google Drive API 사용 설정
   - Credentials → API key 생성
   - 권장: 키 제한을 Drive API 로만 한정 (출처: Google Cloud API key best practices, 2025)

3. **환경변수 파일 작성**
   ```
   cp .env.example .env
   # .env 를 열어 GOOGLE_API_KEY, DRIVE_FOLDER_ID 채우기
   ```

---

## 로컬 개발

```bash
python -m venv .venv
.\.venv\Scripts\Activate.ps1     # PowerShell
pip install -r requirements.txt
python app.py
```

기본 포트 `5000`. 외부에서 카카오가 호출하게 하려면 ngrok 같은 터널이 필요하다.

```bash
ngrok http 5000
# 발급된 https URL 을 .env 의 PUBLIC_BASE_URL 에 넣는다.
```

---

## Cloud Run 배포

```powershell
gcloud run deploy bbodog-chatbot `
  --source . `
  --region asia-northeast3 `
  --allow-unauthenticated `
  --min-instances 1 `
  --max-instances 3 `
  --memory 512Mi `
  --timeout 30s `
  --set-env-vars "GOOGLE_API_KEY=...,DRIVE_FOLDER_ID=..."
```

배포 후 출력되는 `Service URL` 을 카카오 i 오픈빌더 스킬의 URL (`{Service URL}/kakao`) 에
입력하면 끝. `PUBLIC_BASE_URL` 은 **줄 필요 없다** — 서버가 요청의 host 헤더에서
자동으로 폴백한다.

코드 변경 후 재배포는 같은 명령에서 `--set-env-vars` 만 빼고 다시 실행하면 된다
(기존 환경변수는 유지). 자세한 함정·요금 관련은 작업 메모리 참고.

> 첫 배포 시 신규 프로젝트(2024-05 이후) 에서 Compute 기본 서비스 계정에
> `storage.objects.get` 권한이 없어 빌드가 실패할 수 있다. 해결:
> ```
> gcloud projects add-iam-policy-binding <PROJECT_ID> ^
>   --member="serviceAccount:<PROJECT_NUMBER>-compute@developer.gserviceaccount.com" ^
>   --role="roles/cloudbuild.builds.builder"
> ```
> (출처: Google Cloud Build "Service account changes" 공지, 2024-05)

---

## 시나리오 (발화 → 파일 매칭)

`scenarios.py` 의 규칙대로 발화를 매칭하고, 매칭된 시나리오의 `name_prefix` 로
파일명을 필터링해 그 안에서 랜덤 1장을 보낸다.

| 시나리오 | 매칭 발화 (부분일치) | 파일명 prefix | 응답 |
|---|---|---|---|
| `뽀식` | `뽀식`, `김뽀식`, `야김뽀식` | `뽀식*` | 해당 prefix 파일 중 랜덤 1장 |
| `코코` | `코코`, `도코코`, `똥개` | `코코*` | 해당 prefix 파일 중 랜덤 1장 |
| `멍멍` | `멍멍`, `멍멍이`, `강아지`, `강쥐`, `갱얼쥐` | (없음) | 폴더 전체에서 랜덤 1장 |
| (폴백) | 위 어느 시나리오에도 매칭 안 됨 | (없음) | 폴더 전체에서 랜덤 1장 |

### 시나리오 추가

`scenarios.py` 의 `SCENARIOS` 리스트에 한 줄만 추가하면 된다.

```python
SCENARIOS = [
    Scenario(
        name="누렁이",
        keywords=("누렁이", "누렁", "노랭이"),
        name_prefix="누렁",
        description="누렁이 사진",
    ),
    # ...
]
```

매칭 우선순위는 위에서 아래로. 구체적인 이름을 위에, 포괄 키워드(예: 강아지)는
아래에 둔다. prefix 매칭이 0건이면 폴더 전체에서 자동 폴백 — 운영 중 무응답 회피용.

> 최근 전송한 이미지(최대 10장)는 다음 호출에서 후보에서 제외되어 중복 전송을 줄인다.

---

## 엔드포인트

| 메서드 | 경로 | 설명 |
|---|---|---|
| `POST` | `/kakao` | 카카오 i 오픈빌더 스킬 콜백 |
| `GET` | `/image/<file_id>` | 드라이브 이미지 청크 프록시 |
| `GET` | `/health` | 헬스체크 |
| `GET` | `/scenarios` | 등록 시나리오 + 각 prefix 매칭 파일 수 |
| `GET` | `/stats` | 시나리오별 호출 카운터 (메모리, 재시작 시 초기화) |

### 동작 확인

```powershell
$base = "https://bbodog-chatbot-<NUMBER>.asia-northeast3.run.app"

# 헬스체크
Invoke-WebRequest "$base/health" -UseBasicParsing

# 시나리오 매칭 파일 수 (각 항목 matched_files 가 0 이면 폴더에 prefix 파일 없음)
Invoke-WebRequest "$base/scenarios" -UseBasicParsing

# 통합 스모크 테스트
$env:PUBLIC_BASE_URL = $base
python smoke_test.py ngrok
```

---

## 환경변수

| 이름 | 필수 | 설명 |
|---|---|---|
| `GOOGLE_API_KEY` | ✅ | 구글 Drive API Key |
| `DRIVE_FOLDER_ID` | ✅ | 강아지 사진이 들어있는 공개 폴더 ID |
| `PUBLIC_BASE_URL` |  | 외부 베이스 URL. 비워두면 요청 host 에서 자동 폴백 (Cloud Run 권장) |
| `PORT` |  | Flask/gunicorn 포트. Cloud Run 이 자동 주입, 로컬은 5000 기본 |

---

## drive_client 가 `requests` 가 아니라 `urllib3` 를 직접 쓰는 이유

특정 로컬 환경 (Windows Store Python 3.13 + OpenSSL 3.0.19) 에서 `requests` 로
`googleapis.com` 호출 시 `ssl.SSLEOFError: UNEXPECTED_EOF_WHILE_READING` 가
일관되게 발생했다. PowerShell `Invoke-WebRequest` / Python `urllib` / Python
`urllib3` 직접 호출은 모두 정상이라 **requests + googleapis.com 한정 이슈**로
진단했다. `drive_client.py` 의 공개 시그니처는 그대로 두고 내부만
`urllib3.PoolManager` 로 교체했다. Cloud Run 의 리눅스 환경에서도 안전한
디폴트라 그대로 유지한다.

---

## 참고

- 응답 포맷: Kakao i 오픈빌더 SimpleImage 스펙 (출처: Kakao i 오픈빌더 공식 문서, 2024)
- API: Google Drive API v3 `files.list` / `files.get?alt=media` (출처: Google Drive API 문서, 2024)
- Cloud Run 가격: Free tier — 월 200만 요청 / 360,000 GB-초 메모리 / 180,000 vCPU-초 (출처: Cloud Run pricing, 2025)

## 라이선스

[MIT](LICENSE)
