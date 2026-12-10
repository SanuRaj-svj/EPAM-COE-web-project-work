from pathlib import Path


PROMPT_VERSION = "policy-attribute-v1"
_PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"


def build_clause_extraction_prompt(
    *,
    clause_text: str,
    clause_number: str | None = None,
    section_heading: str | None = None,
) -> str:
    if not clause_text.strip():
        raise ValueError("Clause text is empty.")

    template = (_PROMPTS_DIR / f"{PROMPT_VERSION}.txt").read_text(
        encoding="utf-8"
    )
    context = (
        f"Clause number: {clause_number or 'Not available'}\n"
        f"Section heading: {section_heading or 'Not available'}"
    )
    return (
        f"{template}\n\n"
        f"CONTEXT\n{context}\n\n"
        f"<source_clause>\n{clause_text}\n</source_clause>"
    )
