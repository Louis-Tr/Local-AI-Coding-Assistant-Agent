from __future__ import annotations


def truncate_text(text: str, max_tokens: int, strategy: str = "tail") -> str:
    words = text.split()
    if len(words) <= max_tokens:
        return text

    if strategy == "head":
        return " ".join(words[:max_tokens])

    if strategy == "middle":
        half = max_tokens // 2
        return " ".join(
            words[:half] + ["..."] + words[-max(1, max_tokens - half - 1) :]
        )

    return " ".join(words[-max_tokens:])
