# 2025-XX-XX — Why I Chose a Graph Database Over Relational Tables for CERIP
Type: decision

## What happened / what I decided

I was sketching out the data model for CERIP and kept running into the same problem: every interesting security question I wanted to answer involved following a chain of connected things across multiple types of resources. "Can an attacker get from this GitHub user to this S3 bucket?" That question requires traversing a User → Repo → Pipeline → EC2 → Role → S3Bucket chain. In a relational model, that's six JOINs across six tables with foreign keys I'd have to define and maintain for every possible pair of connected asset types.

I spent an afternoon writing out what the PostgreSQL schema would look like for just the AP-06 pattern. I ended up with a `user_repo_access` junction table, a `pipeline_deploy_targets` table, an `ec2_instance_profiles` table, and a `role_resource_permissions` table — and that was before I wrote the actual query. The recursive CTE to find all 6-hop paths was 80 lines long. And that was for *one* of the 10 attack patterns I planned to detect.

I decided to use Neo4j. The same traversal in Cypher is:

```cypher
MATCH p = (u:User)-[:CAN_ACCESS]->(repo:GitHubRepo)
          -[:DEPLOYS_TO]->(pipeline:Pipeline)
          -[:DEPLOYS_TO]->(ec2:EC2 {public_ip: true})
          -[:CAN_ASSUME]->(role:Role)
          -[:CAN_ACCESS]->(bucket:S3Bucket)
          -[:STORES]->(data:SensitiveData)
RETURN p
```

That's 7 lines. It reads like the thing it describes.

## What I understood before

I understood that graph databases exist and are good for "highly connected data." I'd heard this said in conference talks and blog posts. I understood it abstractly: when you have lots of relationships, use a graph database.

What I did NOT understand was the concrete operational impact on query complexity. I thought "highly connected" was a quantitative threshold — like, once you have more than X relationships per table, switch to a graph DB. I also thought the choice was primarily about performance, not about query expressiveness.

## What I understand now

The key insight is not performance — it's **query expressiveness and cognitive overhead**. The relational model forces me to think about joins, foreign keys, and recursive CTEs to express what is fundamentally a path traversal problem. The graph model lets me express the traversal directly in the query language. The model and the query are structurally isomorphic — the Cypher query literally looks like the attack path diagram I'd draw on a whiteboard.

The second insight is about **schema evolution**. In the relational model, adding a new asset type (say, GCE instances) requires new tables and new junction tables for every relationship type that GCE can participate in. In the graph model, I just create nodes with the `:GCE` label and add whatever relationships they participate in. No migration scripts for every new asset type.

The third insight is about **what I'm actually building**. CERIP's core questions ("what is my highest-risk attack path?", "what paths run through this EC2 instance?") are *graph questions*. The data doesn't just happen to have connections — the connections *are* the data. The whole analytical value of the system is in the relationships, not the individual node properties. Using a relational database for this would be like using a key-value store for a document search engine — technically possible, operationally painful, and wrong at the architectural level.

## What surprised me

I was surprised by how different the *cognitive model* is between relational and graph thinking. When I design a relational schema, I think "what tables do I need?" and "what are the foreign keys?" When I design the graph schema, I think "what is the attack path?" and "what nodes and edges does the attacker traverse?" The graph schema matches how security professionals think about attack paths — not accidentally, but because graph data modeling is *the right abstraction* for this domain.

I was also surprised by how quickly I could validate the schema decision by trying to write the query I actually needed. The 80-line recursive CTE was a clear signal that the relational model was fighting the problem. The 7-line Cypher was a clear signal the graph model was aligned with it. When the model is right, the code is short.

I was NOT surprised by the tradeoff: Neo4j is additional infrastructure. Running PostgreSQL + Neo4j is more complex than just PostgreSQL. The extra complexity is real. I accept it because the alternative — writing and maintaining 10 complex recursive CTEs — is more complexity, just hidden inside the application layer instead of the infrastructure layer.

## How this will show up in an interview

The question will be: "Walk me through a significant architectural decision you made — why did you choose a graph database?" The trap is answering with "graph databases are good for connected data." That's too abstract to be convincing.

The answer I can now give: "I started with a relational model and wrote out the schema for the AP-06 attack path detection query. The recursive CTE was 80 lines long for one of 10 patterns I needed to implement. The equivalent Cypher is 7 lines. That's not a performance argument — it's a cognitive overhead argument. The relational model was forcing me to express a path traversal problem as a join problem. The graph model lets the query look like the attack path diagram. When the model and the domain are structurally isomorphic, the code is shorter, more readable, and easier to maintain. That's the real argument for a graph database in this context."

I should also be ready to explain the tradeoffs I accepted: additional infrastructure, the need to learn Cypher, and the acknowledged limitation that historical graph state (bitemporal graphs) is not supported in v1. Showing that I understand what I gave up is as important as showing why I made the choice.
