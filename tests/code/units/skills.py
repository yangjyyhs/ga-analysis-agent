"""Skill 和 Reference 的載入：目錄、白名單、找不到時的回覆。"""

import pytest

from ga_analysis_agent import skill_loader
from ga_analysis_agent.prompts import SYSTEM_PROMPT
from ga_analysis_agent.tools import load_skill, read_reference


def test_catalog_lists_skills_and_references():
    """目錄列出Skill和Reference。"""
    catalog = skill_loader.catalog()

    assert "- purchase-funnel：" in catalog
    assert "- metrics.md" in catalog
    assert "- metrics-sql.md" in catalog


def test_catalog_is_in_system_prompt():
    """目錄放進了 system prompt。"""
    assert skill_loader.catalog() in SYSTEM_PROMPT


def test_catalog_has_no_skill_body():
    """目錄只有名稱和描述，沒有全文。"""
    body = skill_loader.skill_body("purchase-funnel")
    assert body[:200] not in SYSTEM_PROMPT  # 全文要等 load_skill 才讀


def test_load_skill_returns_body_without_frontmatter():
    """載入Skill，拿到全文，不含開頭的name和description。"""
    body = load_skill.invoke({"name": "purchase-funnel"})

    assert not body.startswith("---")
    assert "漏斗" in body


def test_unknown_skill_lists_available_ones():
    """載入不存在的Skill，告訴LLM有哪些可以選。"""
    reply = load_skill.invoke({"name": "retention"})

    assert "找不到 Skill「retention」" in reply
    assert "purchase-funnel" in reply


@pytest.mark.parametrize("name", ["../../../.env", "../SKILL.md", "/etc/passwd", "metrics"])
def test_only_whitelisted_references_can_be_read(name):
    """只能讀白名單裡的檔名。"""
    with pytest.raises(KeyError):
        skill_loader.reference_text(name)
    assert "找不到" in read_reference.invoke({"name": name})


def test_skill_without_name_fails_at_startup(tmp_path, monkeypatch):
    """SKILL.md 少了 name，啟動時就報錯。"""
    (tmp_path / "broken").mkdir()
    (tmp_path / "broken" / "SKILL.md").write_text("---\ndescription: 沒有名稱\n---\n本文", encoding="utf-8")
    monkeypatch.setattr(skill_loader, "SKILLS_DIR", tmp_path)

    with pytest.raises(ValueError, match="name 和 description"):
        skill_loader._scan_skills()


def test_duplicate_skill_names_fail_at_startup(tmp_path, monkeypatch):
    """兩個Skill同名，啟動時就報錯。"""
    for folder in ("a", "b"):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "SKILL.md").write_text("---\nname: same\ndescription: x\n---\n", encoding="utf-8")
    monkeypatch.setattr(skill_loader, "SKILLS_DIR", tmp_path)

    with pytest.raises(ValueError, match="重複"):
        skill_loader._scan_skills()
