# SETUP — 사람이 할 일

이 순서대로 하면 첫 보고서가 발행된다. 코드는 고칠 필요가 없다. 키 발급 승인에 하루 이상 걸리는 곳이 있으니 1단계를 먼저 시작한다.

## 1. API 키 발급 (데이터 4개 + LLM 인증 1개)

| # | Secret 이름 | 발급처 | 신청할 서비스 | 비고 |
|---|---|---|---|---|
| 1 | `ECOS_API_KEY` | 한국은행 ECOS Open API — https://ecos.bok.or.kr/api/ → 인증키 신청 | (서비스 단위 신청 없음) | 회원가입 후 즉시 발급 |
| 2 | `KRX_API_KEY` | KRX OPEN API — https://openapi.krx.co.kr → 회원가입 → 인증키 신청 | **서비스별로 각각 이용신청**: ① 지수 › **KOSPI 시리즈 일별시세정보** ② 주식 › **유가증권 일별매매정보** | 승인까지 시간이 걸릴 수 있다. 키 유효기간 1년(갱신 필요), 키당 하루 10,000건 |
| 3 | `DART_API_KEY` | OpenDART — https://opendart.fss.or.kr → 인증키 신청 | (전체 API 공통 키) | 하루 20,000건 |
| 4 | `DATA_GO_KR_KEY` | 공공데이터포털 — https://www.data.go.kr → "관세청_품목별 수출입실적" 검색 → **활용신청** | 관세청 품목별 수출입실적(국가 구분 없는 품목별 API) | 마이페이지의 **일반 인증키(Decoding)** 값을 쓴다. 승인 후 키가 동작하기까지 1~2시간 걸릴 수 있다 |
| 5 | `CLAUDE_CODE_OAUTH_TOKEN` **(권장: 구독 플랜)** | Claude Pro/Max 구독 — 터미널에서 `claude setup-token` 실행 → 브라우저 로그인 → 출력된 토큰 | — | API 키 없이 구독 사용량 안에서 돈다(Claude Code CLI `claude -p`로 호출). 토큰 유효기간 1년. 한 번 실행에 약 10~18회 호출 |
| 5′ | `ANTHROPIC_API_KEY` (대안) | https://console.anthropic.com → API Keys | — | 종량 과금. 이 값이 있으면 구독 토큰보다 우선한다(`LLM_BACKEND=cli`로 강제 가능) |

KRX 약관상 이 사이트는 **비상업적**으로만 운영해야 한다(광고·유료화 금지). README의 "라이선스·약관 준수 설계"를 한 번 읽는다.

## 2. 키를 로컬에 보관하고 GitHub Secrets에 등록

```bash
cp .env.example .env        # .env 는 .gitignore 에 있어 커밋되지 않는다
# .env 에 데이터 키 4개 + CLAUDE_CODE_OAUTH_TOKEN(또는 ANTHROPIC_API_KEY)을 채운다
bash scripts/set_secrets.sh # .env 의 값을 GitHub Actions Secrets 로 등록(값은 출력하지 않음)
```

로컬에서 `python -m kraw run`/`doctor`를 돌리면 `.env`를 자동으로 읽는다. 로컬에서는 토큰 없이도 `claude` CLI에 로그인돼 있으면 구독 플랜으로 돈다.

> 구독 플랜 사용은 Claude 사용량 한도 안에서 이뤄진다. 주 1회 실행이라 부담은 작지만, 한도에 걸리면 그 주 실행이 실패하고 Issue가 열린다.

## 3. GitHub 저장소 설정

1. (이미 완료) 저장소 https://github.com/JihoKim1108/kr-analyst-weekly
2. 위 스크립트를 쓰지 않으면 **Settings › Secrets and variables › Actions › Secrets** 에 같은 이름으로 직접 등록한다.
3. (선택) 같은 화면의 **Variables** 탭에 `WRITER_MODEL`, `CRITIC_MODEL`을 등록하면 모델을 바꿀 수 있다. 비워 두면 `claude-opus-5-5` / `claude-sonnet-5-5`.
4. (이미 완료) Pages 소스 = **GitHub Actions** → https://jihokim1108.github.io/kr-analyst-weekly/
5. (이미 완료) Workflow permissions = **Read and write** (보고서 산출물 커밋과 Issue 생성에 필요)

## 4. 연결 점검 (doctor)

**Actions › doctor › Run workflow** 를 누른다. 끝나면 "doctor: …" Issue가 열린다. 확인할 것:

- 데이터 키 4개가 ✅ 이고, LLM 항목에서 두 모델이 응답하는가.
- KRX가 `HTTP 401 Unauthorized API Call`이면 키는 있으나 **서비스별 이용신청이 승인되지 않은 것**이다. KRX OPEN API 마이페이지에서 ① KOSPI 시리즈 일별시세정보 ② 유가증권 일별매매정보의 신청 상태를 확인한다.
- **KRX 업종명 매핑 불일치**가 0개인가. 불일치가 있으면 로컬에서 아래를 실행해 실제 업종명 목록을 받고, `config/sectors.yaml`의 `krx_name`을 그 목록에 맞게 고친다(맞춘 항목은 `verified: true`로 바꾼다).

  ```bash
  pip install -e '.[dev]'
  KRX_API_KEY=발급받은키 python -m kraw sectors
  ```

- 심층 종목(삼성전자, SK하이닉스, 한미반도체, DB하이텍)이 "미확인"으로 나오지 않는가. 4~5번째 종목은 KRX 반도체 지수 구성종목 중 시가총액 상위로 바꿔도 된다(`sectors.yaml`의 `stocks`).
- 관세청 HS 8542, 854232가 ✅ 인가. ❌ 이고 오류가 "스키마 위반"이면 응답 필드명이 명세와 다른 것이다 — Issue 내용을 개발자에게 전달한다.

doctor가 모두 정상이면 `series.yaml`·`sectors.yaml`의 `verified: false` 항목을 `true`로 바꿔 커밋해 둔다(선택).

## 5. 첫 보고서 수동 실행

**Actions › weekly report › Run workflow** 를 누른다(날짜 입력은 비워 둔다 → 실행일 직전 평일 기준).

- 성공하면 `reports/YYYY-Www/`가 main에 커밋되고, Pages 주소(Settings › Pages 상단)에 보고서가 뜬다.
- 검증 경고가 있으면 발행은 되고 "검증 경고: …" Issue가 열린다. 해당 섹션 위에 경고 배지가 붙는다.
- ECOS와 KRX가 동시에 실패하면 발행하지 않고 "주간 보고서 실패" Issue가 열린다.

이후로는 매주 토요일 09:00(KST)에 자동 실행되고, 매월 1일 doctor가 돈다.

## 6. 운영 중 할 일

- **KRX 키는 1년마다 갱신**해야 한다. 만료 전에 OPEN API 사이트에서 연장하고 Secret을 바꾼다.
- doctor Issue에 ❌ 가 뜨면 그 달 안에 확인한다(API 변경을 보고서 실패 전에 잡는 장치다).
- ECOS 이용 조건(출처표시·재배포 범위)을 한 번 직접 확인한다. 재배포 제한이 있으면 해당 지표를 `config/series.yaml`에서 지운다.

## 로컬에서 미리 보기 (선택)

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e '.[dev]'
python -m kraw dry-run      # 합성 데이터로 .dryrun/site/index.html 생성 (키 불필요)
open .dryrun/site/index.html
```
