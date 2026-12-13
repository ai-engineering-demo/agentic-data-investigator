import json
from pathlib import Path

from investigator.skills import AGENT_SKILLS, load_skills, strip_front_matter
from investigator.trace import Trace


def test_agent_mapping() -> None:
    assert AGENT_SKILLS == {
        "lead": ("revenue-investigation",),
        "analyst": ("data-discovery", "revenue-investigation"),
        "critic": ("evidence-validation",),
    }


def test_front_matter_is_stripped() -> None:
    assert strip_front_matter("---\nname: a\n---\n# Title\n\n---\nbody\n") == "# Title\n\n---\nbody"
    assert strip_front_matter("# Title\n") == "# Title"


def test_real_skills_load_and_are_traced(tmp_path: Path) -> None:
    trace = Trace(tmp_path / "trace.jsonl", "run-1", "dummy")
    text = load_skills("analyst", trace)
    assert text.startswith("# Data discovery")
    assert "# Revenue investigation" in text
    assert "description:" not in text
    record = json.loads(trace.path.read_text(encoding="utf-8"))
    assert record["event"] == "skills_loaded"
    assert record["args"] == {"skills": ["data-discovery", "revenue-investigation"]}
    for agent in AGENT_SKILLS:
        assert load_skills(agent, trace)
