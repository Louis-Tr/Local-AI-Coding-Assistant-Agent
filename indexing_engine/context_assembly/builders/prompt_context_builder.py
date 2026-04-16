from __future__ import annotations

from ..models import ContextBundle, PromptContext


class PromptContextBuilder:
    def build(self, bundle: ContextBundle) -> PromptContext:
        system_context = (
            "Use the provided repository context only as supporting evidence. "
            "Prefer exact code over summaries when conflicts exist."
        )

        repo_lines = [
            f"intent: {bundle.intent}",
            f"target_symbols: {', '.join(bundle.target_symbols) if bundle.target_symbols else '-'}",
            f"total_tokens: {bundle.total_tokens}",
        ]
        repo_context = "\n".join(repo_lines)

        section_blocks: list[str] = []
        for section in bundle.sections:
            block_lines = [f"# Section: {section.name}"]
            for item in section.items:
                block_lines.append(item.text)
            section_blocks.append("\n\n".join(block_lines))

        task_context = "\n\n".join(section_blocks)
        return PromptContext(
            system_context=system_context,
            repo_context=repo_context,
            task_context=task_context,
        )
