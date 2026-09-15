"""
All Cypher query strings for the graph layer.

No Cypher may appear outside this file or neo4j_repository.py.
Labels and relationship types are interpolated from enum values (not user input),
so f-string interpolation is safe here.
"""

from __future__ import annotations


def upsert_node_query(label: str) -> str:
    """MERGE a node with both :Asset and the resource-specific label."""
    return f"""
MERGE (n:Asset:{label} {{asset_uuid: $asset_uuid}})
SET n += $properties
"""


def upsert_relationship_query(rel_type: str) -> str:
    """MERGE a directed relationship between two Asset nodes by asset_uuid."""
    return f"""
MATCH (src:Asset {{asset_uuid: $source_uuid}})
MATCH (tgt:Asset {{asset_uuid: $target_uuid}})
MERGE (src)-[r:{rel_type}]->(tgt)
SET r += $properties
"""


def delete_relationship_query(rel_type: str) -> str:
    """Delete a specific typed relationship between two nodes."""
    return f"""
MATCH (src:Asset {{asset_uuid: $source_uuid}})-[r:{rel_type}]->(tgt:Asset {{asset_uuid: $target_uuid}})
DELETE r
"""


DELETE_NODE = """
MATCH (n:Asset {asset_uuid: $asset_uuid})
DETACH DELETE n
"""

GET_UUIDS_FOR_PROJECT = """
MATCH (n:Asset {project_id: $project_id})
RETURN n.asset_uuid AS asset_uuid
"""

NODE_EXISTS = """
MATCH (n:Asset {asset_uuid: $asset_uuid})
RETURN count(n) > 0 AS exists
"""

GET_NODE_COUNT = """
MATCH (n:Asset)
RETURN count(n) AS count
"""

GET_RELATIONSHIP_COUNT = """
MATCH ()-[r]->()
RETURN count(r) AS count
"""

GET_LABEL_COUNTS = """
MATCH (n)
UNWIND labels(n) AS label
RETURN label, count(n) AS count
"""

GET_RELATIONSHIP_TYPE_COUNTS = """
MATCH ()-[r]->()
RETURN type(r) AS rel_type, count(r) AS count
"""

HEALTH_CHECK = "RETURN 1 AS ok"

# ---------------------------------------------------------------------------
# Explorer query strings
# ---------------------------------------------------------------------------

GET_PROJECTS = """
MATCH (p:Asset {resource_type: 'gcp_project'})
RETURN p.asset_uuid AS asset_uuid,
       p.project_id  AS project_id,
       p.display_name AS display_name
ORDER BY p.display_name
"""

GET_PROJECT_GRAPH_NODES = """
MATCH (n:Asset {project_id: $project_id})
RETURN n.asset_uuid    AS asset_uuid,
       n.resource_type AS resource_type,
       n.display_name  AS display_name,
       n.provider      AS provider,
       n.project_id    AS project_id,
       n.region        AS region,
       n.last_seen_at  AS last_seen_at,
       labels(n)       AS labels
UNION
MATCH (n:Asset {asset_uuid: $project_uuid})
RETURN n.asset_uuid    AS asset_uuid,
       n.resource_type AS resource_type,
       n.display_name  AS display_name,
       n.provider      AS provider,
       n.project_id    AS project_id,
       n.region        AS region,
       n.last_seen_at  AS last_seen_at,
       labels(n)       AS labels
"""

GET_PROJECT_GRAPH_RELS = """
MATCH (a:Asset {project_id: $project_id})-[r]->(b:Asset)
RETURN a.asset_uuid AS source_uuid,
       b.asset_uuid AS target_uuid,
       type(r)      AS rel_type
"""

GET_NODE = """
MATCH (n:Asset {asset_uuid: $asset_uuid})
RETURN n.asset_uuid    AS asset_uuid,
       n.resource_type AS resource_type,
       n.display_name  AS display_name,
       n.provider      AS provider,
       n.project_id    AS project_id,
       n.region        AS region,
       n.last_seen_at  AS last_seen_at,
       labels(n)       AS labels
"""

GET_NEIGHBORS = """
MATCH (n:Asset {asset_uuid: $asset_uuid})-[r]-(neighbor:Asset)
RETURN neighbor.asset_uuid    AS asset_uuid,
       neighbor.resource_type AS resource_type,
       neighbor.display_name  AS display_name,
       neighbor.provider      AS provider,
       neighbor.project_id    AS project_id,
       neighbor.region        AS region,
       neighbor.last_seen_at  AS last_seen_at,
       labels(neighbor)       AS labels,
       type(r)                AS rel_type,
       startNode(r).asset_uuid AS source_uuid,
       endNode(r).asset_uuid   AS target_uuid
"""

SEARCH_NODES = """
MATCH (n:Asset)
WHERE toLower(n.display_name) CONTAINS toLower($query)
   OR toLower(n.resource_type) CONTAINS toLower($query)
   OR toLower(n.project_id) CONTAINS toLower($query)
RETURN n.asset_uuid    AS asset_uuid,
       n.resource_type AS resource_type,
       n.display_name  AS display_name,
       n.provider      AS provider,
       n.project_id    AS project_id,
       n.region        AS region,
       n.last_seen_at  AS last_seen_at,
       labels(n)       AS labels
LIMIT $limit
"""

GET_RELATIONSHIP_COUNTS_FOR_NODE = """
MATCH (n:Asset {asset_uuid: $asset_uuid})-[r]-()
RETURN type(r) AS rel_type, count(r) AS count
"""

SETUP_CONSTRAINTS: list[str] = [
    "CREATE CONSTRAINT asset_uuid_unique IF NOT EXISTS FOR (n:Asset) REQUIRE n.asset_uuid IS UNIQUE",
    "CREATE INDEX asset_provider IF NOT EXISTS FOR (n:Asset) ON (n.provider)",
    "CREATE INDEX asset_resource_type IF NOT EXISTS FOR (n:Asset) ON (n.resource_type)",
    "CREATE INDEX asset_project_id IF NOT EXISTS FOR (n:Asset) ON (n.project_id)",
    "CREATE INDEX asset_display_name IF NOT EXISTS FOR (n:Asset) ON (n.display_name)",
]
