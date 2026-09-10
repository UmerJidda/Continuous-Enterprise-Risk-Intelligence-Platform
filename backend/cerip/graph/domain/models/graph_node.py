from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from cerip.graph.domain.enums.node_label import NodeLabel


@dataclass
class GraphNode:
    asset_uuid: str
    label: NodeLabel
    provider: str
    resource_type: str
    display_name: str
    project_id: str
    region: str
    last_seen_at: datetime

    def to_properties(self) -> dict:
        return {
            "asset_uuid": self.asset_uuid,
            "provider": self.provider,
            "resource_type": self.resource_type,
            "display_name": self.display_name,
            "project_id": self.project_id,
            "region": self.region,
            "last_seen_at": self.last_seen_at.isoformat(),
        }
