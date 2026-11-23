from ba_agent import knowledge, skills


def test_tokenize_handles_chinese_and_english():
    tokens = knowledge.tokenize("轉換率 ga_session_id")
    assert "轉換" in tokens and "換率" in tokens
    assert "ga_session_id" in tokens


def test_search_finds_metric_definition():
    hits = knowledge.search("轉換率怎麼算", k=3)
    assert hits, "知識庫應該要找得到轉換率的定義"
    assert any("轉換率" in h.text for h in hits)


def test_search_can_filter_by_doc_type():
    hits = knowledge.search("session", k=5, doc_type="examples")
    assert hits and all(h.doc_type == "examples" for h in hits)


def test_skills_load_with_frontmatter():
    loaded = skills.load_skills()
    assert {"funnel-analysis", "period-comparison"} <= set(loaded)
    assert "funnel-analysis" in skills.index_text(loaded)
    body = skills.load_bodies(["funnel-analysis"], loaded)
    assert "步驟" in body


def test_parse_skill_requires_frontmatter():
    import pytest

    with pytest.raises(ValueError):
        skills.parse_skill("沒有 frontmatter")
