from __future__ import annotations
import logging
from indexing.assembly.context_assembler import ContextAssembler
from indexing.assembly.models import AssembledContext, ContextBudget
from indexing.storage.read_view import IndexReadView
from .models import RetrievalRequest
from .retrieval_engine import RetrievalEngine
logger = logging.getLogger(__name__)


class EndpointContextService:
    def __init__(self, retrieval_engine: RetrievalEngine, assembler: ContextAssembler, read_view: IndexReadView) -> None:
        self.retrieval_engine = retrieval_engine
        self.assembler = assembler
        self.read_view = read_view

    def build_endpoint_context(self, route_key: str, budget: ContextBudget) -> AssembledContext:
        result = self.retrieval_engine.retrieve(
            RetrievalRequest(
                query=route_key,
                mode="endpoint",
                seed_entity_keys=(route_key,),
                edge_types=("route_handler", "calls", "uses_schema", "input_schema", "output_schema", "imports", "uses_external"),
                max_depth=3,
            )
        )
        return self.assembler.assemble(result, self.read_view, budget)
