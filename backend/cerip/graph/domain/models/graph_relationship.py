from __future__ import annotations

from dataclasses import dataclass, field

from cerip.graph.domain.enums.relationship_type import RelationshipType


@dataclass
class GraphRelationship:
    source_uuid: str
    target_uuid: str
    relationship_type: RelationshipType
    properties: dict = field(default_factory=dict)
