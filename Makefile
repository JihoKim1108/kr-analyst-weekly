# 검증 한 번에: 단위·통합 테스트, 디자인 시스템 해시, 합성 데이터 전체 실행, 생성 사이트 검사
PY ?= .venv/bin/python

.PHONY: verify test ui-sync dry-run check-site
verify: test ui-sync dry-run check-site
test:
	$(PY) -m pytest -q
ui-sync:
	$(PY) scripts/check_ui_sync.py
dry-run:
	rm -rf .dryrun && $(PY) -m kraw dry-run --mock-llm
check-site:
	$(PY) -m kraw check-site --site .dryrun/site
