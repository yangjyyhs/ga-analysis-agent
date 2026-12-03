"""互動式設定：make setup（或 make start 發現設定不完整時自動執行）。

一步一步問使用者需要的值，每一步當場驗證，通過才寫進 .env：
  1. LLM 供應商和模型
  2. API key（呼叫供應商的「列出模型」API 驗證，不會產生費用）
  3. Google 登入（ADC，需要本人在瀏覽器同意）
  4. GCP 專案（對公開資料集做一次 dry run 驗證，不會產生費用）
  5. Langfuse（選填）

重複執行也沒關係：已經有的值按 Enter 就保留。金鑰輸入時不會顯示在畫面上，也不會印出來。
"""

import getpass
import shutil
import subprocess
import sys
from pathlib import Path

from dotenv import dotenv_values, set_key

ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = ROOT / ".env"
ENV_EXAMPLE = ROOT / ".env.example"

PROVIDERS = {
    "anthropic": {
        "label": "Claude（Anthropic）",
        "key": "ANTHROPIC_API_KEY",
        "default_model": "claude-sonnet-5-5",
        "key_url": "https://console.anthropic.com/settings/keys",
    },
    "gemini": {
        "label": "Gemini（Google AI Studio，有免費額度）",
        "key": "GOOGLE_API_KEY",
        "default_model": "gemini-3.5-flash-lite",
        "key_url": "https://aistudio.google.com/apikey",
    },
}

LANGFUSE_REGIONS = {
    "1": "https://cloud.langfuse.com",
    "2": "https://us.cloud.langfuse.com",
}

TEST_TABLE = "bigquery-public-data.ga4_obfuscated_sample_ecommerce.events_20210131"


# ---------- 畫面 ----------

def _step(n: int, title: str) -> None:
    print(f"\n━━━ 步驟 {n}/5　{title} ━━━")


def _ok(msg: str) -> None:
    print(f"  ✅ {msg}")


def _fail(msg: str) -> None:
    print(f"  ❌ {msg}")


def _mask(secret: str) -> str:
    return f"…{secret[-4:]}" if len(secret) > 8 else "（已設定）"


def _ask(prompt: str, default: str = "") -> str:
    hint = f" [{default}]" if default else ""
    value = input(f"  {prompt}{hint}：").strip()
    return value or default


def _ask_secret(prompt: str, current: str = "") -> str:
    hint = f"（按 Enter 保留目前的 {_mask(current)}）" if current else ""
    value = getpass.getpass(f"  {prompt}{hint}：").strip()
    return value or current


def _yes(prompt: str, default: bool) -> bool:
    hint = "Y/n" if default else "y/N"
    value = input(f"  {prompt}（{hint}）：").strip().lower()
    return default if not value else value.startswith("y")


# ---------- 驗證（都不會產生費用） ----------

def _check_llm(provider: str, api_key: str, model: str) -> str | None:
    """回傳錯誤訊息；None = 金鑰有效，而且這個模型存在。"""
    try:
        if provider == "anthropic":
            import anthropic

            anthropic.Anthropic(api_key=api_key).models.retrieve(model)
        else:
            from google import genai

            client = genai.Client(api_key=api_key)  # 要先存成變數，不然 client 會被回收、連線被關掉
            client.models.get(model=model)
    except Exception as e:  # noqa: BLE001 —— 各家的錯誤型別不同，統一轉成一句話
        text = str(e)
        if any(s in text for s in ("401", "403", "API_KEY_INVALID", "authentication", "PERMISSION_DENIED")):
            return "API key 無效，或沒有權限"
        if "404" in text or "NOT_FOUND" in text or "not_found" in text:
            return f"找不到模型「{model}」，請確認名稱"
        return f"無法連線驗證：{text[:160]}"
    return None


def _has_google_credentials() -> bool:
    import google.auth
    from google.auth.exceptions import DefaultCredentialsError

    try:
        google.auth.default()
    except DefaultCredentialsError:
        return False
    return True


def _gcloud_default_project() -> str:
    if not shutil.which("gcloud"):
        return ""
    result = subprocess.run(
        ["gcloud", "config", "get-value", "project"], capture_output=True, text=True, check=False
    )
    value = result.stdout.strip()
    return "" if value in ("", "(unset)") else value


def _check_bigquery(project_id: str) -> str | None:
    from google.cloud import bigquery

    try:
        client = bigquery.Client(project=project_id)
        config = bigquery.QueryJobConfig(dry_run=True, use_query_cache=False)
        client.query(f"SELECT event_name FROM `{TEST_TABLE}` LIMIT 1", job_config=config)
    except Exception as e:  # noqa: BLE001
        text = str(e)
        if "has not been used" in text or "is disabled" in text or "SERVICE_DISABLED" in text:
            return (
                "這個專案還沒啟用 BigQuery API，請到這裡啟用後再試："
                f"https://console.cloud.google.com/apis/library/bigquery.googleapis.com?project={project_id}"
            )
        if "403" in text or "Access Denied" in text or "permission" in text.lower():
            return "登入的 Google 帳號在這個專案沒有權限（需要 BigQuery Job User）"
        if "404" in text or "not found" in text.lower() or "ProjectId" in text or "Invalid project" in text:
            return "找不到這個專案，請確認專案 ID（不是專案名稱）"
        return f"BigQuery 驗證失敗：{text[:160]}"
    return None


def _check_langfuse(public_key: str, secret_key: str, base_url: str) -> str | None:
    try:
        from langfuse import Langfuse

        ok = Langfuse(public_key=public_key, secret_key=secret_key, base_url=base_url).auth_check()
    except Exception as e:  # noqa: BLE001
        return f"Langfuse 驗證失敗：{str(e)[:160]}"
    return None if ok else "Langfuse 金鑰無效，或區域（EU / US）選錯"


# ---------- 寫入 .env ----------

def _save(key: str, value: str) -> None:
    set_key(ENV_FILE, key, value, quote_mode="never")


def _prepare_env_file() -> dict[str, str]:
    if not ENV_FILE.exists():
        ENV_FILE.write_text(ENV_EXAMPLE.read_text(encoding="utf-8"), encoding="utf-8")
    ENV_FILE.chmod(0o600)  # 只有自己能讀
    return {k: v or "" for k, v in dotenv_values(ENV_FILE).items()}


# ---------- 五個步驟 ----------

def _setup_llm(env: dict[str, str]) -> None:
    _step(1, "選擇 LLM")
    names = list(PROVIDERS)
    current = env.get("GA_AGENT_PROVIDER", "") or "anthropic"
    for i, name in enumerate(names, 1):
        mark = "（目前）" if name == current else ""
        print(f"  {i}. {PROVIDERS[name]['label']}{mark}")
    default_choice = str(names.index(current) + 1) if current in names else "1"
    while (choice := _ask("請選擇", default_choice)) not in ("1", "2"):
        _fail("請輸入 1 或 2")
    provider = names[int(choice) - 1]
    info = PROVIDERS[provider]

    current_model = env.get("GA_AGENT_MODEL", "")
    if not current_model or provider != current:
        current_model = info["default_model"]

    _step(2, f"{info['label']} 的 API key")
    print(f"  還沒有的話，到這裡建立：{info['key_url']}")
    api_key = env.get(info["key"], "")
    while True:
        api_key = _ask_secret("貼上 API key（輸入時不會顯示）", api_key)
        model = _ask("模型名稱", current_model)
        if not api_key:
            _fail("API key 不能是空的")
            continue
        print("  驗證中…")
        if (error := _check_llm(provider, api_key, model)) is None:
            break
        _fail(error)
        api_key = ""  # 驗證失敗就不保留，下一輪重新輸入

    _save("GA_AGENT_PROVIDER", provider)
    _save("GA_AGENT_MODEL", model)
    _save(info["key"], api_key)
    _ok(f"{info['label']} 可以使用，模型：{model}")


def _setup_google_login() -> None:
    _step(3, "登入 Google（讓 Agent 可以查 BigQuery）")
    if _has_google_credentials():
        _ok("已經登入過了")
        return
    if not shutil.which("gcloud"):
        _fail("需要 gcloud 才能登入：https://cloud.google.com/sdk/docs/install")
        print("     macOS：brew install --cask google-cloud-sdk")
        print("     安裝好之後重新執行 make setup")
        raise SystemExit(1)
    print("  即將開啟瀏覽器，請用「對你的 GCP 專案有權限」的 Google 帳號登入並同意授權")
    input("  準備好了按 Enter…")
    subprocess.run(["gcloud", "auth", "application-default", "login"], check=False)
    if not _has_google_credentials():
        _fail("還是找不到 Google 憑證，請重新執行 make setup")
        raise SystemExit(1)
    _ok("登入完成")


def _setup_gcp_project(env: dict[str, str]) -> None:
    _step(4, "GCP 專案")
    print("  查詢費用會算在這個專案上（資料本身是 Google 的公開資料集；每月前 1 TB 免費）")
    print("  還沒有專案的話：https://console.cloud.google.com/projectcreate（沙盒模式不用信用卡）")
    project_id = env.get("GCP_PROJECT_ID", "") or _gcloud_default_project()
    while True:
        project_id = _ask("專案 ID", project_id)
        if not project_id:
            _fail("專案 ID 不能是空的")
            continue
        print("  驗證中（dry run，不會產生費用）…")
        if (error := _check_bigquery(project_id)) is None:
            break
        _fail(error)
    _save("GCP_PROJECT_ID", project_id)
    _ok("可以查詢 GA4 範例資料集")


def _setup_langfuse(env: dict[str, str]) -> None:
    _step(5, "Langfuse 追蹤（選填）")
    print("  記錄每一次 LLM 呼叫和工具呼叫，方便除錯和看成本。不設定也可以正常使用。")
    has_keys = bool(env.get("LANGFUSE_PUBLIC_KEY") and env.get("LANGFUSE_SECRET_KEY"))
    if not _yes("要設定 Langfuse 嗎", default=has_keys):
        _save("LANGFUSE_PUBLIC_KEY", "")
        _save("LANGFUSE_SECRET_KEY", "")
        _ok("略過，不追蹤")
        return
    print("  到 Langfuse 專案的 Settings → API Keys 建立金鑰：https://cloud.langfuse.com")
    public_key = env.get("LANGFUSE_PUBLIC_KEY", "")
    secret_key = env.get("LANGFUSE_SECRET_KEY", "")
    current_url = env.get("LANGFUSE_BASE_URL", "") or LANGFUSE_REGIONS["1"]
    while True:
        public_key = _ask("Public key（pk-lf-…）", public_key)
        secret_key = _ask_secret("Secret key（sk-lf-…，輸入時不會顯示）", secret_key)
        print(f"  區域：1. EU {LANGFUSE_REGIONS['1']}　2. US {LANGFUSE_REGIONS['2']}")
        default_region = "2" if current_url == LANGFUSE_REGIONS["2"] else "1"
        base_url = LANGFUSE_REGIONS.get(_ask("請選擇", default_region), current_url)
        print("  驗證中…")
        if (error := _check_langfuse(public_key, secret_key, base_url)) is None:
            break
        _fail(error)
        if not _yes("要再試一次嗎（選 n 就略過 Langfuse）", default=True):
            return
        secret_key = ""
    _save("LANGFUSE_PUBLIC_KEY", public_key)
    _save("LANGFUSE_SECRET_KEY", secret_key)
    _save("LANGFUSE_BASE_URL", base_url)
    _ok("Langfuse 已連線")


def run() -> None:
    print("GA Analysis Agent 設定")
    print(f"設定會存在 {ENV_FILE.name}（不會被 git 提交）。已經有的值按 Enter 就保留。")
    env = _prepare_env_file()
    _setup_llm(env)
    _setup_google_login()
    _setup_gcp_project(env)
    _setup_langfuse(env)
    print("\n🎉 設定完成！開始使用：make start")


def ensure_configured() -> None:
    """make start / ga-agent 用：設定完整就什麼都不做；不完整就先跑設定。"""
    from ga_analysis_agent import preflight

    problems = preflight.check()
    if not problems:
        return
    print("第一次使用（或設定不完整），先完成設定：")
    for p in problems:
        print(f"  - {p}")
    main()
    # 寫好的 .env 讀進這個程序，接著啟動對話時才拿得到新的值
    from dotenv import load_dotenv

    load_dotenv(ENV_FILE, override=True)
    import importlib

    from ga_analysis_agent import config

    importlib.reload(config)


def main() -> None:
    try:
        run()
    except (KeyboardInterrupt, EOFError):
        print("\n\n已中斷。已經驗證過的值都存好了，下次執行 make setup 會從頭再確認一次。")
        raise SystemExit(130) from None


if __name__ == "__main__":
    if "--if-needed" in sys.argv:
        ensure_configured()
    else:
        main()
