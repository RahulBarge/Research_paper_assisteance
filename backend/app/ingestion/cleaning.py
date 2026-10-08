"""Conservative text cleanup that preserves technical notation."""

import re
from collections import Counter


def clean_text(text: str) -> str:
    """Normalize extraction artifacts without rewriting document content."""
    text = text.replace("\x00", "").replace("\ufeff", "")
    text = re.sub(r"[\t\f\v ]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def remove_repeated_page_margins(pages: list[str]) -> list[str]:
    """Remove lines repeated in page margins, while retaining body repetitions."""
    if len(pages) < 3:
        return [clean_text(page) for page in pages]

    margins: Counter[str] = Counter()
    for page in pages:
        lines = [line.strip() for line in page.splitlines() if line.strip()]
        margins.update(set(lines[:2] + lines[-2:]))
    repeated = {line for line, count in margins.items() if count >= max(3, len(pages) // 2)}
    cleaned: list[str] = []
    for page in pages:
        lines = page.splitlines()
        cleaned.append(clean_text("\n".join(line for line in lines if line.strip() not in repeated)))
    return cleaned
