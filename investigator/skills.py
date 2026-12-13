"""Load `skills/<name>/SKILL.md` for each agent (SPEC §3.4, §4.5)."""

from pathlib import Path

from investigator.config import PROJECT_ROOT
from investigator.trace import Trace

SKILLS_DIR = PROJECT_ROOT / "skills"
AGENT_SKILLS: dict[str, tuple[str, ...]] = {
    "lead": ("revenue-investigation",),
    "analyst": ("data-discovery", "revenue-investigation"),
    "critic": ("evidence-validation",),
}


def strip_front_matter(text: str) -> str:
    """Remove a leading `---` ... `---` block; other text is returned unchanged."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return text.strip()
    for index, line in enumerate(lines[1:], start=1):
        if line.strip() == "---":
            return "\n".join(lines[index + 1 :]).strip()
    raise ValueError("Unterminated front matter in skill file")


def load_skill(name: str, skills_dir: Path = SKILLS_DIR) -> str:
    return strip_front_matter((skills_dir / name / "SKILL.md").read_text(encoding="utf-8"))


def load_skills(agent: str, trace: Trace, skills_dir: Path = SKILLS_DIR) -> str:
    """Return the joined skill text for an agent and record the names in the trace."""
    names = AGENT_SKILLS[agent]
    text = "\n\n".join(load_skill(name, skills_dir) for name in names)
    trace.write("skills_loaded", agent=agent, args={"skills": list(names)})
    return text
