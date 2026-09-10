"""Neo4j driver factory. Reads NEO4J_URI, NEO4J_USER, NEO4J_PASSWORD from env."""

from __future__ import annotations

import os

from neo4j import Driver, GraphDatabase

_driver: Driver | None = None


def get_neo4j_driver() -> Driver:
    global _driver
    if _driver is None:
        uri = os.environ.get("NEO4J_URI", "bolt://localhost:7687")
        user = os.environ.get("NEO4J_USER", "neo4j")
        password = os.environ.get("NEO4J_PASSWORD", "")
        _driver = GraphDatabase.driver(uri, auth=(user, password))
    return _driver


def close_driver() -> None:
    global _driver
    if _driver is not None:
        _driver.close()
        _driver = None


def is_neo4j_configured() -> bool:
    return bool(os.environ.get("NEO4J_URI"))
