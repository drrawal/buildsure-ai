"""The agents and skills described in AGENT.md and SKILL.md.

They are the parts of a fixed pipeline, not a language model choosing its own steps. Each skill names the functions that
do its work, and a test checks that those functions exist, so the descriptions cannot drift away from the code.
"""

from dataclasses import dataclass
from functools import cache
from pathlib import Path

AGENTS = Path(__file__).parent
SKILLS = AGENTS.parent / "skills"


@dataclass(frozen=True)
class Skill:
    name: str
    description: str
    uses: tuple[str, ...]  # "module:function"
    instructions: str


@dataclass(frozen=True)
class Agent:
    name: str
    title: str
    description: str
    skills: tuple[str, ...]
    instructions: str


def _read(path: Path) -> tuple[dict[str, str], str]:
    _, head, body = path.read_text(encoding="utf-8").split("---\n", 2)
    return dict(line.split(": ", 1) for line in head.strip().splitlines()), body.strip()


def _list(text: str) -> tuple[str, ...]:
    return tuple(part.strip() for part in text.split(","))


@cache
def skills() -> dict[str, Skill]:
    found = {}
    for path in sorted(SKILLS.glob("*/SKILL.md")):
        head, body = _read(path)
        found[head["name"]] = Skill(head["name"], head["description"], _list(head["uses"]), body)
    return found


@cache
def agents() -> dict[str, Agent]:
    found = {}
    for name in ("supervisor", "document_agent", "verification_agent", "hvac_compliance_agent"):
        head, body = _read(AGENTS / name / "AGENT.md")
        found[name] = Agent(head["name"], head["title"], head["description"], _list(head["skills"]), body)
    return found
