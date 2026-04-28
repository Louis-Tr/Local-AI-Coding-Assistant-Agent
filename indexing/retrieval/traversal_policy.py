from __future__ import annotations
import logging
from collections import deque
from indexing.storage.read_view import IndexReadView
from .models import EntityRef, ExpansionResult, TraversalPolicy
logger = logging.getLogger(__name__)

class TraversalPolicyEngine:
    def expand(self, seeds: list[EntityRef], read_view: IndexReadView, policy: TraversalPolicy) -> ExpansionResult:
        logger.info("Traversal expand started seeds=%s edge_types=%s depth=%s", len(seeds), policy.edge_types, policy.max_depth)
        seen = {s.entity_id for s in seeds}; reasons = {s.entity_id: "seed" for s in seeds}
        q = deque((s.entity_id, 0) for s in seeds)
        while q and len(seen) < policy.max_nodes:
            entity_id, depth = q.popleft()
            if depth >= policy.max_depth: continue
            edges = read_view.get_edges_from(entity_id, list(policy.edge_types) or None)
            if policy.include_reverse:
                edges += read_view.get_edges_to(entity_id, list(policy.edge_types) or None)
            for edge in edges:
                nxt = edge.to_entity_id if edge.from_entity_id == entity_id else edge.from_entity_id
                if nxt in seen: continue
                seen.add(nxt); reasons[nxt] = f"{edge.edge_type} depth={depth+1}"; q.append((nxt, depth+1))
                if len(seen) >= policy.max_nodes: break
        logger.info("Traversal expand completed nodes=%s", len(seen))
        return ExpansionResult(tuple(seen), reasons)
