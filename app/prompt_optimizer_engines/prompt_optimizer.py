from schemas import PromptInput


class PromptOptimizer:
    def __init__(self) -> None:
        # later inject services here
        # self.context_resolver = ...
        # self.extractor = ...
        # self.optimizer = ...
        pass

    def run(self, raw_prompt: str) -> dict:
        """
        Full pipeline:
        raw -> context -> extraction -> structured -> optimized
        """

        # Stage 1: intake
        prompt_input = PromptInput(raw_prompt=raw_prompt)

        # Stage 2: resolve context (stub)
        context = self._resolve_context(prompt_input)

        # Stage 3: extract semantics (stub)
        extracted = self._extract(prompt_input, context)

        # Stage 4: build structured prompt (stub)
        structured = self._build_prompt(prompt_input, extracted)

        # Stage 5: optimize prompt (stub)
        optimized = self._optimize(structured)

        return {
            "raw": raw_prompt,
            "structured": structured,
            "optimized": optimized,
        }

    # ---- internal stages (stub for now) ----

    def _resolve_context(self, prompt_input: PromptInput):
        return []

    def _extract(self, prompt_input: PromptInput, context):
        return {}

    def _build_prompt(self, prompt_input: PromptInput, extracted):
        return {
            "instruction": prompt_input.raw_prompt,
            "context": extracted.get("context", []),
            "constraints": extracted.get("constraints", []),
        }

    def _optimize(self, structured):
        return f"[Optimized]\n{structured['instruction']}"