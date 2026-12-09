from pathlib import Path

PROMPTS_DIR = Path(__file__).resolve().parent


def load_prompt(agent: str, version: str = "v1") -> tuple[str, str]:
    path = PROMPTS_DIR / f"{agent}.{version}.md"
    if not path.exists():
        raise FileNotFoundError(f"Prompt template not found: {path}")
    return path.read_text(encoding="utf-8"), f"{agent}.{version}"
