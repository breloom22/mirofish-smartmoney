"""Graph paging utilities (Graphiti adapter).

Originally used Zep Cloud's UUID cursor pagination.
Now delegates to GraphitiClient which handles pagination internally via Neo4j queries.

The fetch_all_nodes / fetch_all_edges signatures are preserved for backward compatibility
with existing service code.
"""

from __future__ import annotations

from typing import Any, List

from .logger import get_logger

logger = get_logger('mirofish.graph_paging')


def fetch_all_nodes(client: Any, graph_id: str, **kwargs) -> List[Any]:
    """Fetch all nodes for a graph. Client is a GraphitiClient instance."""
    from .graphiti_client import GraphitiClient
    if isinstance(client, GraphitiClient):
        return client.get_nodes_by_group(graph_id)
    # Fallback: try calling as a GraphitiClient anyway
    return client.get_nodes_by_group(graph_id)


def fetch_all_edges(client: Any, graph_id: str, **kwargs) -> List[Any]:
    """Fetch all edges for a graph. Client is a GraphitiClient instance."""
    from .graphiti_client import GraphitiClient
    if isinstance(client, GraphitiClient):
        return client.get_edges_by_group(graph_id)
    return client.get_edges_by_group(graph_id)
