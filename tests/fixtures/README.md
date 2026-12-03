# 테스트 픽스처

| 파일 | 출처 | 비고 |
|---|---|---|
| `ecos_*.json` | **실제 응답 녹화** — ECOS Open API `sample` 키, 2026-12-03 | 키 없음(sample) |
| `ecos_badkey.json` | 실제 응답(잘못된 키) | 키 값은 응답에 없음 |
| `krx_*.json` | 공식 문서 필드명 기반 작성(키 미발급) | `verified: false`. 키 등록 후 실제 응답으로 교체할 것 |
| `dart_*.json` | OpenDART 개발가이드 필드명 기반 작성 / `dart_badkey`는 실제 오류 형식 | |
| `customs_*.xml` | 공공데이터포털 명세 필드명 기반 작성 / `customs_badkey`는 실제 오류 응답 | |
| `fake_api.py` | 결정적 합성 데이터를 내는 가짜 HTTP 세션 | `dry-run`·통합 테스트 전용. 값은 가상 |

녹화 응답에는 인증키를 넣지 않는다. 새로 녹화할 때 URL·응답에서 키를 지운다.
