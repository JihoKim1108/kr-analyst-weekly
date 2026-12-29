# kr-analyst-weekly

한국 경제지표, 업종 흐름, 반도체를 매주 정리하는 보고서. 패키지 이름은 `kraw`. 자세한 내용은 `README.md`, 설정은 `SETUP.md`.

## 작업 규칙

- **시작 전에 허락받기.** 무엇을 어떻게 바꿀지 계획을 먼저 보여주고, 사용자가 허락한 뒤에 파일을 고친다. main에 push하거나 배포하는 일도 계획에 적어 함께 허락받는다. 읽기, 조사, 테스트 실행은 그냥 해도 된다.
- 작업 전에 `git pull`로 최신 상태를 받는다. 여러 세션이 같은 레포를 고친다.
- API 키와 토큰 값은 출력하거나 커밋하지 않는다. 시크릿은 사용자가 직접 등록한다.
- 화면 문장은 쉬운 한국어로 쓴다.
- 비중은 코드만 정한다. AI는 반대 의견만 쓴다. 규칙을 바꾸려면 `docs/decision/PREREGISTRATION.md`에 이유와 기준을 먼저 적고 검증한다.
- 주간 보고서는 사실만 전한다(`opinion: false`). 섹터 의견이나 비중을 넣지 않는다.
- `data/explorer.json`은 탐색기의 지난 값이다. 자동 실행이 갱신하니 직접 고치지 않는다.
- `reports/decisions/`의 지난 결정은 고치지 않는다.
- `site/decision.json`은 홈페이지 레포의 `/portfolio/`가 읽는다.
- 모의 LLM(`dry-run`, `--mock-llm`) 결과는 공개하지 않는다.

## 레포 네 개

| 레포 | 맡는 것 | 주소 |
|---|---|---|
| `jihokim1108.github.io` | 랜딩페이지, 공통 디자인 원본 | https://jihokim1108.github.io/ |
| `us-market-council` | 미국 증시(AI 투자위원회, 매주) | /us-market-council/ |
| `kr-analyst-weekly` | 한국 증시(주간 보고서, 매주) | /kr-analyst-weekly/ |
| `apt` | 아파트(갈아타기 계산기, 매일) | /apt/ |

서로 다른 프로젝트이고 랜딩페이지가 카드로 모아 보여준다. 공통 이름은 "투자 노트"다.

위쪽 메뉴는 네 레포가 같다: 홈 · 포트폴리오(`/portfolio/`, 비중 자료와 성과·지난 비중 화면은 `kr-analyst-weekly`가 만든다) · 투자 분석(한국, 미국. 첫 화면은 주간 보고서) · 부동산. 메뉴를 바꾸려면 `partials/site-header.html`을 고치고 네 레포에 모두 복사한다.

## 명령

- 사이트 다시 만들기: `python -m kraw render --explorer`, 검사: `python -m kraw check-site`
- 이번 달 비중 다시 계산: `python -m kraw decide`(ECOS·KRX 키 필요, `--no-llm`이면 AI 반대 의견 없이)
- 테스트: `python -m pytest -q` (네트워크 없이 통과)

## 배포

main에 push하면 테스트(`ci.yml`)만 돈다. 사이트는 `weekly.yml`이 정기 실행되거나, 직접 `mode=site_only`로 실행할 때 배포된다.

## 공통 디자인 (research-ui v2)

원본은 `jihokim1108.github.io`의 `assets/research-ui/v2/`다. 이 레포의 `vendor/research-ui/v2/`는 복사본이니 직접 고치지 않는다. 원본을 고친 뒤 폴더째 복사하고 `python scripts/check_ui_sync.py`로 확인한다.
