# 2025-XX-XX — Schema Merge Error: Conflating Templates with Instances, and Implicit Data Authority
Type: mistake

## What happened / what I decided

During Phase 0 review, two related errors were identified in the initial graph schema design and caught before any code was written.

**Error 1: Template/instance conflation.** The original `AttackPath` node carried a `pattern_id` property (e.g., `"AP-06"`) that referenced the abstract pattern definition. The original `ThreatScenario` node carried `name`, `stride_category`, `description`, and `mitre_mapping` properties — the template-level data — alongside `likelihood` and `impact` — the instance-level, asset-specific values. Both designs merged two conceptually distinct things into one node type: the static, curated definition of what a pattern *is*, and the dynamic, per-scan record of where that pattern *was found in this specific environment*.

**Error 2: Implicit data authority.** The architecture description said "PostgreSQL stores what Neo4j references by ID" without answering: what happens when a sync fails partway through and the two stores have different values for the same EC2 property? Which store wins? How does a security engineer debug a discrepancy? The silence on these questions wasn't an oversight I noticed — I thought the statement was complete. It wasn't.

The fix was: introduce `AttackPattern` and `ThreatLibraryEntry` as explicit template nodes, connect instances to templates via `INSTANCE_OF` relationships, move all template-level properties off the instance nodes, and write ADR-009 to state the authority model explicitly.

## What I understood before

I understood conceptually that "static" and "dynamic" data should be kept separate. I've read enough about data modeling to know this. But I applied it inconsistently.

For `AttackPath`, I thought `pattern_id` was just a useful property for filtering — "which paths matched AP-06?" — without recognizing that what I actually needed was a traversal: "which pattern does this instance belong to?" I was thinking like a SQL developer (add a foreign-key-ish column) rather than a graph modeler (add a relationship to the thing it references).

For data authority, I thought the sentence "PostgreSQL stores what Neo4j references by ID" was sufficient because it implied direction. It wasn't sufficient — implication is not a specification, and in a dual-write system, an unspecified edge case becomes a production incident.

## What I understand now

**On template/instance conflation:** A property whose value is just an identifier for another conceptually distinct entity is a code smell in a graph schema. In a relational database, a foreign key column is correct — that's the relational model. In a graph database, a foreign key property is a missed relationship. The test: "would I want to traverse from this node to the thing this property identifies?" If yes, it should be an edge, not a property. `AttackPath.pattern_id = "AP-06"` fails this test immediately: yes, I want to traverse from an `AttackPath` instance to its `AttackPattern` template to read the template's `graph_pattern_cypher_sketch` and `base_likelihood`. That's a traversal — which means `INSTANCE_OF` is the right model.

The deeper issue: conflating template and instance data inflates the per-instance storage cost (every `AttackPath` carries a full copy of the pattern description even though it never changes), makes it impossible to update a pattern definition without updating every instance, and obscures the cardinality difference (10 templates, potentially thousands of instances). Separation is correct on every dimension.

**On data authority:** In any system with two stores that hold overlapping data, "which one wins?" must be answered explicitly, not implied. The answer for CERIP is: PostgreSQL wins for raw discovery data (it's the source of record, it's append-only, it can always be used to rebuild the graph); Neo4j wins for analytical findings (they don't exist in PostgreSQL at all, so there's no conflict to resolve). The only conflict zone is asset properties on Neo4j nodes — and the rule there is: Neo4j asset properties are a derived projection refreshed from PostgreSQL, not independently authoritative, and divergence is resolved by re-sync, never by manual Neo4j edit.

Saying "PostgreSQL stores what Neo4j references by ID" without the above authority rules is a statement about topology, not about authority. Topology and authority are different things.

## What surprised me

I was surprised that both errors had the same underlying cause: I was describing *structure* (what nodes and stores exist, what they point to) without describing *semantics* (what each node represents at what cardinality, which store owns which values, what happens when there's a conflict). Structure without semantics produces a schema that looks complete but has invisible ambiguities that only surface during implementation — or production incidents.

I was also surprised that the template/instance error was only visible when I asked "what happens when I want to update the description of AP-06 pattern?" The original schema had no good answer: I'd have to update every `AttackPath` instance that carried the description. That's the wrong answer. Noticing you can't answer a basic operational question is a reliable signal that the model is wrong.

## How this will show up in an interview

Two likely questions:

**"Walk me through a schema design mistake you made and how you caught it."** I can describe this exactly: I conflated static pattern definitions with dynamic instance data in the original `AttackPath` node, using a property-encoded reference instead of an explicit `INSTANCE_OF` relationship. I caught it during Phase 0 review before any code was written. The fix introduced `AttackPattern` as a template node with 10 static entries, and `AttackPath` as an instance node that grows with every scan. The conceptual test I now apply: "is this property a foreign key to another conceptually distinct entity? If so, it should be a graph relationship, not a property."

**"How do you handle the dual-write problem in a system that uses both a relational and a graph database?"** The answer is ADR-009: explicit authority by data type, not by store. PostgreSQL owns raw discovery payloads (authoritative, append-only). Neo4j owns relationships and analytical findings (no PostgreSQL equivalent). Neo4j asset properties are derived projections refreshed on sync — not authoritative. Divergence resolves toward PostgreSQL via re-sync, never manual Neo4j edit. The staleness guard in the Attack Path Engine prevents it from running against a graph that hasn't been synced within the configured window.
