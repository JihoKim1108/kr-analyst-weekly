#!/usr/bin/env bash
# .env 의 키를 GitHub Actions Secrets 로 등록한다. 값은 화면에 출력하지 않는다.
# 사용: bash scripts/set_secrets.sh   (gh auth login 이 되어 있어야 함)
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f .env ] || { echo ".env 가 없다. cp .env.example .env 후 값을 채운다."; exit 1; }
repo=$(gh repo view --json nameWithOwner -q .nameWithOwner)
while IFS='=' read -r name value; do
  [[ -z "$name" || "$name" == \#* ]] && continue
  if [ -z "$value" ]; then echo "건너뜀: $name (값 없음)"; continue; fi
  printf '%s' "$value" | gh secret set "$name" --repo "$repo"
  echo "등록: $name"
done < .env
gh secret list --repo "$repo"
