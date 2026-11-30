#!/usr/bin/env bash
# 第一次使用時執行一次：./scripts/setup.sh
#
# 能自動做的都自動做；只有 Google 登入一定要本人在瀏覽器同意。
# 重複執行也沒關係：已經完成的步驟會自動跳過。

set -euo pipefail

# 不管從哪裡執行，都切到專案根目錄
cd "$(dirname "$0")/.."

# 1. 檢查必要工具
command -v uv >/dev/null 2>&1 || {
    echo "❌ 請先安裝 uv：https://docs.astral.sh/uv/getting-started/installation/"
    exit 1
}
command -v gcloud >/dev/null 2>&1 || {
    echo "❌ 請先安裝 gcloud：https://cloud.google.com/sdk/docs/install"
    echo "   macOS 可以用：brew install --cask google-cloud-sdk"
    exit 1
}

# 2. 安裝 Python 套件
echo "📦 安裝套件..."
uv sync

# 3. 建立 .env（已經存在就不覆蓋，避免蓋掉填好的 key）
if [ -f .env ]; then
    echo "✅ .env 已存在"
else
    cp .env.example .env
    echo "📝 已建立 .env，請打開它填入你自己的值"
fi

# 4. Google 登入（ADC）：已經登入過就跳過
if gcloud auth application-default print-access-token >/dev/null 2>&1; then
    echo "✅ Google 憑證已存在"
else
    echo "🔐 即將開啟瀏覽器，請用「對你的 GCP 專案有權限」的 Google 帳號登入"
    gcloud auth application-default login
fi

# 5. 最後用 preflight 檢查一次，告訴使用者還缺什麼
echo
if uv run python -c "
from ga_analysis_agent import preflight
problems = preflight.check()
for p in problems:
    print(f'  - {p}')
raise SystemExit(1 if problems else 0)
"; then
    echo "🎉 設定完成！開始使用：uv run python -m ga_analysis_agent"
else
    echo
    echo "⚠️  還差上面這些，處理完再執行一次 ./scripts/setup.sh 確認"
fi
