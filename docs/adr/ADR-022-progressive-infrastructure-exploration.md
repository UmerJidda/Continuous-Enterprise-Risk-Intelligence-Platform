# ADR-022: Progressive Infrastructure Exploration

## Status
Accepted

## Context

A graph visualisation can serve two different mental models: **complete map** (show everything, let the user filter down) or **incremental navigator** (start small, let the user drill in). These produce fundamentally different interaction designs and performance envelopes.

CERIP's Graph Explorer faces a specific problem: the audience is security engineers investigating infrastructure risk, not data analysts exploring an abstract graph. Their workflow is investigative — "does this compute instance have a public IP?", "which subnet is this Cloud SQL in?", "does this service account have project-level bindings?" — not cartographic. They start with a specific question and navigate from it, not with a global overview and filter down.

Two UX failure modes motivated formalising this decision:

1. **Global graph dumps destroy navigability.** A 243-node graph with 263 edges rendered simultaneously is not usable for investigation. The engineer cannot form a coherent mental model of the topology from the visual noise.

2. **Reload-on-expansion destroys navigation state.** If expanding a neighborhood causes a graph reload or re-layout, the engineer loses their place. Infrastructure investigation requires preserving the context of every navigation step — where they started, what they opened, how they got here.

## Options Considered

1. **Map model: render all, filter down.** Global graph with filter controls. Pros: complete information visible; cons: unreadable at scale, requires the engineer to know what to filter for, resets investigation state on every filter change. Discarded.

2. **Paginated list view with graph preview.** Show assets as a list; clicking an asset shows its local neighborhood. Pros: scales to any asset count; cons: loses the structural insight of seeing VPC→Subnet→VM hierarchy simultaneously; not an exploration tool. Discarded.

3. **Navigator model: budget initial render, expand incrementally (chosen).** Project node is the navigation root. Initial render shows topology skeleton (VPC/Subnet hierarchy). Engineer double-clicks any node to reveal its neighborhood. Single-click selects and opens the inspector. The graph accumulates navigation history without ever resetting. Collapse removes a neighborhood when an engineer wants to reduce visual clutter. This mirrors how engineers actually investigate infrastructure — they follow edges from known entry points, not scan a complete map.

## Decision

**The CERIP Graph Explorer behaves as an infrastructure navigator, not a graph visualisation.**

### Interaction model

| Interaction | Behaviour |
|---|---|
| Single click | Select node; open inspector panel with identity, relationships, and infrastructure context |
| Double click | Expand neighborhood; fetch neighbors from `/neighbors/{uuid}`; append unseen nodes and edges; position new nodes radially around expanded node |
| Toolbar "Collapse" | Remove nodes introduced by the last expansion of the selected node; preserve nodes that are also connected elsewhere |
| Toolbar "Collapse All" | Remove all expansion-introduced nodes; return to budget render |
| Search result select | If node is in graph: center viewport on it, pulse-highlight, open inspector; if not in graph: add it, expand its neighborhood, center viewport |
| Neighbor name in inspector | Navigate to that node in the graph (center + select) or add it if not present |

### Expansion invariants

- **Idempotent:** Expanding a node that has already been expanded is a no-op. The explorer tracks which UUIDs have been fetched in a `fetchedUuids` ref.
- **Non-destructive:** Expansion never reloads, re-layouts, or removes existing nodes. Only new nodes are added.
- **Position-preserving:** Dagre layout runs only on initial load and explicit "Reset Layout" action. Expansions use radial positioning relative to the expanded node.
- **Memory-efficient:** The full project graph is cached in client refs after the initial fetch. Expansions of budget-hidden nodes that were in the initial fetch require no additional network calls.

### Collapse invariants

- Collapse only removes nodes that were introduced by that specific expansion.
- If an introduced node has connections to nodes outside the expansion set (it was independently connected), it is preserved.
- Collapse does not affect the cached full-graph refs — the data remains available for re-expansion.

### Project as navigation root

The Project node is always the entry point. The initial budget render shows the project at the top of the Dagre hierarchy. All other nodes are reachable from it by following edges downward. An engineer can always return to orientation by clicking the Project node.

## Consequences

### This enables:
- Investigation workflows that mirror how engineers think: start from a known entry point, follow relationships, accumulate context
- Predictable navigation state: no graph resets during a session except explicit "Reset Layout"
- Scalability: the same interaction model works for a 30-node project and a 3,000-node project
- Collapse as context management: engineers can retract explored paths without losing the rest of their navigation state

### This makes harder:
- Overview-first workflows: engineers who want to see the entire graph topology must use Expand All (with confirmation) or reason about budget nodes
- Automated navigation: the progressive model is designed for human exploration; programmatic traversal is better served by the Cypher API directly

### This explicitly forecloses:
- Auto-layout on expansion (would destroy navigation state)
- Reload-on-filter (would destroy navigation state)
- Global "show all" as a default render (violates ADR-021 rendering budget)

---

## Skill Developed

Security tool UX design: the ability to distinguish between a visualisation tool (show me the complete picture) and an investigation tool (help me follow a specific path), and to encode the interaction contract — expand, collapse, select, navigate — in an ADR that makes the design decisions explicit and reviewable.

## Interview Angle

"Your graph explorer starts with 20 nodes even though the project has 243. How does an engineer find a specific Cloud SQL instance?"

The answer: they use search (250ms debounce, full-text across display names and resource types) to locate the node by name. Selecting the search result centers the viewport and opens the inspector. The inspector's Infrastructure Context section shows the node's neighbors by relationship type — the engineer can click a subnet name to navigate to it directly. The node is also reachable by expanding its parent subnet from the initial budget render. The progressive model means every node is reachable in at most two or three steps from the initial view.
