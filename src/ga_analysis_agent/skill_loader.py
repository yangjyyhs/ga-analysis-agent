"""Skill 和 Reference 的載入（漸進式揭露，SPEC 第 6 節）。

三層，用到才讀：
1. 目錄：每個 SKILL.md 開頭的 name + description。程式啟動時自動掃描 skills/，放進 system prompt
2. SKILL.md 全文：LLM 判斷需要時，呼叫 load_skill 工具才讀
3. references/ 裡的檔案：SKILL.md 叫它讀、或要算指標時，呼叫 read_reference 工具才讀

新增 Skill 只要在 skills/ 底下開一個資料夾、放一份 SKILL.md，重新啟動就會出現在目錄裡，不用改程式。
"""

from pathlib import Path

import yaml

SKILLS_DIR = Path(__file__).parent / "skills"
REFERENCES_DIR = SKILLS_DIR / "references"


def _split_frontmatter(text: str) -> tuple[dict, str]:
    """把 SKILL.md 拆成（開頭 --- 之間的 YAML, 本文）。沒有 frontmatter 時回傳空的 dict。"""
    if not text.startswith("---"):
        return {}, text
    _, meta, body = text.split("---", 2)
    return yaml.safe_load(meta) or {}, body.strip()


def _scan_skills() -> dict[str, dict]:
    """掃描 skills/*/SKILL.md，回傳 {name: {"description": ..., "path": ...}}。"""
    skills = {}
    for path in sorted(SKILLS_DIR.glob("*/SKILL.md")):
        meta, _ = _split_frontmatter(path.read_text(encoding="utf-8"))
        name, description = meta.get("name"), meta.get("description")
        if not name or not description:
            raise ValueError(f"{path} 開頭要有 name 和 description")
        if name in skills:
            raise ValueError(f"Skill 名稱重複：{name}")
        skills[name] = {"description": " ".join(str(description).split()), "path": path}
    return skills


# 啟動時掃描一次：目錄放在 system prompt 的開頭部分，要固定不變（第 2 章：KV Cache 要開頭穩定）
SKILLS = _scan_skills()
REFERENCES = sorted(p.name for p in REFERENCES_DIR.glob("*.md"))


def catalog() -> str:
    """給 system prompt 用的目錄：Skill 的 name + description，以及可以讀的 Reference 檔名。"""
    lines = ["可以載入的 Skill（用 load_skill 載入）："]
    lines += [f"- {name}：{info['description']}" for name, info in SKILLS.items()] or ["- （目前沒有）"]
    lines += ["", "可以讀的 Reference（用 read_reference 讀取）："]
    lines += [f"- {name}" for name in REFERENCES] or ["- （目前沒有）"]
    return "\n".join(lines)


def skill_body(name: str) -> str:
    """回傳 SKILL.md 本文（不含 frontmatter）。名稱不存在時丟出 KeyError。"""
    _, body = _split_frontmatter(SKILLS[name]["path"].read_text(encoding="utf-8"))
    return body


def reference_text(name: str) -> str:
    """回傳 references/ 裡某個檔案的內容。只能讀 REFERENCES 清單裡的檔名，不能用路徑讀其他檔案。"""
    if name not in REFERENCES:
        raise KeyError(name)
    return (REFERENCES_DIR / name).read_text(encoding="utf-8")
