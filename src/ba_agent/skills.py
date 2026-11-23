"""Skills：按需載入的做事手冊（書第 2 章，漸進式披露）。

每個 Skill 是 skills/<name>/SKILL.md，開頭用 YAML frontmatter 寫 name 和 description。
平常只把「名稱 + 簡介」放進上下文；判斷用得到時才載入全文。
"""

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

from .config import settings


@dataclass(frozen=True)
class Skill:
    name: str
    description: str
    body: str


def parse_skill(text: str) -> Skill:
    if not text.startswith("---"):
        raise ValueError("SKILL.md 必須以 YAML frontmatter（---）開頭")
    _, meta, body = text.split("---", 2)
    data = yaml.safe_load(meta) or {}
    return Skill(name=data["name"], description=data["description"], body=body.strip())


@lru_cache(maxsize=1)
def load_skills(root: Path = settings.skills_dir) -> dict[str, Skill]:
    skills = {}
    for path in sorted(root.glob("*/SKILL.md")):
        skill = parse_skill(path.read_text(encoding="utf-8"))
        skills[skill.name] = skill
    return skills


def index_text(skills: dict[str, Skill] | None = None) -> str:
    """常駐在上下文裡的部分：只有名稱和簡介。"""
    skills = skills if skills is not None else load_skills()
    return "\n".join(f"- {s.name}：{s.description}" for s in skills.values()) or "（目前沒有 Skill）"


def load_bodies(names: list[str], skills: dict[str, Skill] | None = None) -> str:
    skills = skills if skills is not None else load_skills()
    picked = [skills[n] for n in names if n in skills]
    return "\n\n".join(f"# Skill：{s.name}\n{s.body}" for s in picked)
