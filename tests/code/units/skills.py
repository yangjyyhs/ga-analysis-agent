"""Skill 和 Reference 的載入：目錄、白名單、找不到時的回覆。"""

import pytest

from ga_analysis_agent import skill_loader
from ga_analysis_agent.prompts import SYSTEM_PROMPT
from ga_analysis_agent.tools import load_skill, read_reference


def test_目錄列出Skill和Reference():
    catalog = skill_loader.catalog()

    assert "- purchase-funnel：" in catalog
    assert "- metrics.md" in catalog
    assert "- metrics-sql.md" in catalog


def test_目錄放進了system_prompt():
    assert skill_loader.catalog() in SYSTEM_PROMPT


def test_目錄只有名稱和描述_沒有全文():
    body = skill_loader.skill_body("purchase-funnel")
    assert body[:200] not in SYSTEM_PROMPT  # 全文要等 load_skill 才讀


def test_載入Skill_拿到全文_不含開頭的name和description():
    body = load_skill.invoke({"name": "purchase-funnel"})

    assert not body.startswith("---")
    assert "漏斗" in body


def test_載入不存在的Skill_告訴LLM有哪些可以選():
    reply = load_skill.invoke({"name": "retention"})

    assert "找不到 Skill「retention」" in reply
    assert "purchase-funnel" in reply


@pytest.mark.parametrize("name", ["../../../.env", "../SKILL.md", "/etc/passwd", "metrics"])
def test_只能讀白名單裡的檔名(name):
    with pytest.raises(KeyError):
        skill_loader.reference_text(name)
    assert "找不到" in read_reference.invoke({"name": name})


def test_SKILL_md少了name_啟動時就報錯(tmp_path, monkeypatch):
    (tmp_path / "broken").mkdir()
    (tmp_path / "broken" / "SKILL.md").write_text("---\ndescription: 沒有名稱\n---\n本文", encoding="utf-8")
    monkeypatch.setattr(skill_loader, "SKILLS_DIR", tmp_path)

    with pytest.raises(ValueError, match="name 和 description"):
        skill_loader._scan_skills()


def test_兩個Skill同名_啟動時就報錯(tmp_path, monkeypatch):
    for folder in ("a", "b"):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "SKILL.md").write_text("---\nname: same\ndescription: x\n---\n", encoding="utf-8")
    monkeypatch.setattr(skill_loader, "SKILLS_DIR", tmp_path)

    with pytest.raises(ValueError, match="重複"):
        skill_loader._scan_skills()
