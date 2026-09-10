from __future__ import annotations

from dataclasses import dataclass, field

from cerip.graph.domain.models.graph_node import GraphNode
from cerip.graph.domain.models.graph_relationship import GraphRelationship


@dataclass
class ProjectionOutput:
    node: GraphNode
    relationships: list[GraphRelationship] = field(default_factory=list)
