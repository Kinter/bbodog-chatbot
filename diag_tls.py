"""urllib vs requests TLS 비교 — googleapis.com 한정 진단 스크립트."""
from __future__ import annotations

import urllib.request
import urllib.error

URL = "https://www.googleapis.com/"

print(f"=== {URL} ===")

# 1) urllib (Python stdlib)
try:
    r = urllib.request.urlopen(URL, timeout=10)
    print(f"  urllib   -> HTTP {r.status} (TLS OK)")
except urllib.error.HTTPError as e:
    print(f"  urllib   -> HTTP {e.code} (TLS OK)")
except Exception as e:
    print(f"  urllib   -> {type(e).__name__}: {e}")

# 2) requests (urllib3)
try:
    import requests
    r = requests.get(URL, timeout=10)
    print(f"  requests -> HTTP {r.status_code} (TLS OK)")
except Exception as e:
    print(f"  requests -> {type(e).__name__}: {e}")

# 3) 참고: urllib3 직접 호출 (requests 우회)
try:
    import urllib3
    http = urllib3.PoolManager()
    r = http.request("GET", URL, timeout=10.0)
    print(f"  urllib3  -> HTTP {r.status} (TLS OK)")
except Exception as e:
    print(f"  urllib3  -> {type(e).__name__}: {e}")
