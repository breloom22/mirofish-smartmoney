"""
Graphiti Client Adapter
Replaces Zep Cloud SDK with self-hosted Graphiti (graphiti-core) + Neo4j.

Provides a compatibility layer that matches the Zep SDK interface used
throughout MiroFish, while delegating to graphiti-core under the hood.
"""

import asyncio
import os
import time
import uuid as uuid_mod
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from ..config import Config
from .logger import get_logger

logger = get_logger('mirofish.graphiti_client')


import threading

# Persistent event loop running in a background thread.
# Neo4j async driver binds connections to the loop that created them,
# so we must reuse the same loop for every call.
_loop: Optional[asyncio.AbstractEventLoop] = None
_loop_thread: Optional[threading.Thread] = None
_loop_lock = threading.Lock()


def _get_loop() -> asyncio.AbstractEventLoop:
    global _loop, _loop_thread
    if _loop is not None and _loop.is_running():
        return _loop
    with _loop_lock:
        if _loop is not None and _loop.is_running():
            return _loop
        _loop = asyncio.new_event_loop()
        _loop_thread = threading.Thread(target=_loop.run_forever, daemon=True)
        _loop_thread.start()
    return _loop


def _run_async(coro):
    """Run an async coroutine synchronously on a persistent background event loop."""
    import concurrent.futures
    loop = _get_loop()
    future = asyncio.run_coroutine_threadsafe(coro, loop)
    return future.result()


@dataclass
class GraphitiNodeData:
    """Node data wrapper matching Zep node interface."""
    uuid_: str
    name: str
    labels: List[str]
    summary: str
    attributes: Dict[str, Any]
    created_at: Optional[datetime] = None

    @property
    def uuid(self):
        return self.uuid_


@dataclass
class GraphitiEdgeData:
    """Edge data wrapper matching Zep edge interface."""
    uuid_: str
    name: str
    fact: str
    source_node_uuid: str
    target_node_uuid: str
    attributes: Dict[str, Any]
    episodes: Optional[List[str]] = None
    created_at: Optional[datetime] = None
    valid_at: Optional[datetime] = None
    invalid_at: Optional[datetime] = None
    expired_at: Optional[datetime] = None

    @property
    def uuid(self):
        return self.uuid_


@dataclass
class GraphitiEpisodeResult:
    """Episode add result."""
    uuid_: str
    processed: bool = True

    @property
    def uuid(self):
        return self.uuid_


class GraphitiClient:
    """
    Drop-in replacement for Zep Cloud client.
    Uses graphiti-core library to interact with a self-hosted Neo4j backend.
    """

    def __init__(self):
        from graphiti_core import Graphiti
        from graphiti_core.llm_client import LLMConfig

        neo4j_uri = Config.GRAPHITI_NEO4J_URI
        neo4j_user = Config.GRAPHITI_NEO4J_USER
        neo4j_password = Config.GRAPHITI_NEO4J_PASSWORD

        # Configure LLM for Graphiti's internal entity extraction
        llm_client = self._create_llm_client()
        embedder = self._create_embedder()
        cross_encoder = self._create_cross_encoder()

        self._graphiti = Graphiti(
            uri=neo4j_uri,
            user=neo4j_user,
            password=neo4j_password,
            llm_client=llm_client,
            embedder=embedder,
            cross_encoder=cross_encoder,
        )

        # Initialize database indices
        _run_async(self._graphiti.build_indices_and_constraints())

        logger.info(f"GraphitiClient initialized: neo4j={neo4j_uri}")

    def _create_llm_client(self):
        """Create LLM client for Graphiti's internal use."""
        from graphiti_core.llm_client import LLMConfig

        graphiti_llm_provider = Config.GRAPHITI_LLM_PROVIDER
        graphiti_llm_model = Config.GRAPHITI_LLM_MODEL

        if graphiti_llm_provider == "anthropic":
            try:
                from graphiti_core.llm_client import AnthropicClient
                return AnthropicClient(
                    config=LLMConfig(
                        model=graphiti_llm_model,
                        api_key=os.environ.get('ANTHROPIC_API_KEY', ''),
                    )
                )
            except ImportError:
                logger.warning("AnthropicClient not available in this graphiti-core version, falling back to OpenAI")
                # Fall through to OpenAI
                graphiti_llm_provider = "openai"

        if graphiti_llm_provider == "openai":
            from graphiti_core.llm_client import OpenAIClient
            # Graphiti uses structured output (JSON schema) which requires OpenAI directly.
            # Always use OPENAI_API_KEY here, not LLM_API_KEY (which may be DeepSeek).
            return OpenAIClient(
                config=LLMConfig(
                    model=graphiti_llm_model,
                    api_key=os.environ.get('OPENAI_API_KEY', '') or Config.LLM_API_KEY,
                )
            )
        else:
            # Default: OpenAI compatible
            from graphiti_core.llm_client import OpenAIClient
            return OpenAIClient(
                config=LLMConfig(
                    model=graphiti_llm_model,
                    api_key=os.environ.get('OPENAI_API_KEY', '') or Config.LLM_API_KEY,
                )
            )

    def _create_embedder(self):
        """Create embedder for Graphiti. Always uses OpenAI directly (not DeepSeek)."""
        from graphiti_core.embedder import OpenAIEmbedder, OpenAIEmbedderConfig

        return OpenAIEmbedder(
            config=OpenAIEmbedderConfig(
                api_key=os.environ.get('OPENAI_API_KEY', ''),
            )
        )

    def _create_cross_encoder(self):
        """Create cross-encoder (reranker) for Graphiti search. Always uses OpenAI directly."""
        from graphiti_core.cross_encoder.openai_reranker_client import OpenAIRerankerClient
        from graphiti_core.llm_client import LLMConfig

        return OpenAIRerankerClient(
            config=LLMConfig(
                api_key=os.environ.get('OPENAI_API_KEY', ''),
            )
        )

    @property
    def graphiti(self):
        """Access the underlying Graphiti instance."""
        return self._graphiti

    # ---- Graph management (Zep-compatible interface) ----

    def create_graph(self, graph_id: str, name: str, description: str = "") -> str:
        """
        Create a logical graph namespace.
        In Graphiti, this maps to a group_id. No explicit creation needed,
        but we store metadata for tracking.
        """
        logger.info(f"Graph created (group_id): {graph_id} - {name}")
        return graph_id

    def delete_graph(self, graph_id: str):
        """Delete all data in a graph group."""
        from graphiti_core.nodes import EntityNode
        _run_async(EntityNode.delete_by_group_id(
            self._graphiti.driver, graph_id
        ))
        logger.info(f"Graph deleted: {graph_id}")

    # ---- Episode/Text ingestion ----

    def add_text(self, graph_id: str, text: str, source_description: str = "seed_document") -> GraphitiEpisodeResult:
        """
        Add text data to the graph (equivalent to Zep's graph.add(type="text")).
        Graphiti will automatically extract entities and relationships.
        """
        ep_uuid = str(uuid_mod.uuid4())
        _run_async(self._graphiti.add_episode(
            name=f"episode_{ep_uuid[:8]}",
            episode_body=text,
            source_description=source_description,
            reference_time=datetime.now(timezone.utc),
            group_id=graph_id,
        ))
        return GraphitiEpisodeResult(uuid_=ep_uuid, processed=True)

    def add_text_batch(self, graph_id: str, texts: List[str], source_description: str = "seed_document") -> List[GraphitiEpisodeResult]:
        """Add multiple text episodes."""
        from graphiti_core.utils.bulk_utils import RawEpisode
        from graphiti_core.nodes import EpisodeType

        episodes = []
        results = []
        for text in texts:
            ep_uuid = str(uuid_mod.uuid4())
            episodes.append(RawEpisode(
                name=f"episode_{ep_uuid[:8]}",
                body=text,
                source_description=source_description,
                reference_time=datetime.now(timezone.utc),
                source=EpisodeType.text,
            ))
            results.append(GraphitiEpisodeResult(uuid_=ep_uuid, processed=True))

        _run_async(self._graphiti.add_episode_bulk(
            bulk_episodes=episodes,
            group_id=graph_id,
        ))
        return results

    # ---- Node/Edge retrieval ----

    def get_nodes_by_group(self, graph_id: str, limit: int = 2000) -> List[GraphitiNodeData]:
        """Get all nodes in a graph (equivalent to Zep's node.get_by_graph_id)."""
        from graphiti_core.nodes import EntityNode as GEntityNode
        nodes = _run_async(GEntityNode.get_by_group_ids(
            self._graphiti.driver, [graph_id], limit=limit
        ))
        return [self._wrap_node(n) for n in nodes]

    def get_edges_by_group(self, graph_id: str, limit: int = 5000) -> List[GraphitiEdgeData]:
        """Get all edges in a graph (equivalent to Zep's edge.get_by_graph_id)."""
        from graphiti_core.edges import EntityEdge as GEntityEdge
        edges = _run_async(GEntityEdge.get_by_group_ids(
            self._graphiti.driver, [graph_id], limit=limit
        ))
        return [self._wrap_edge(e) for e in edges]

    def get_node(self, node_uuid: str) -> Optional[GraphitiNodeData]:
        """Get a single node by UUID."""
        from graphiti_core.nodes import EntityNode as GEntityNode
        try:
            node = _run_async(GEntityNode.get_by_uuid(self._graphiti.driver, node_uuid))
            return self._wrap_node(node) if node else None
        except Exception as e:
            logger.warning(f"Failed to get node {node_uuid}: {e}")
            return None

    def get_node_edges(self, node_uuid: str) -> List[GraphitiEdgeData]:
        """Get all edges connected to a node."""
        from graphiti_core.edges import EntityEdge as GEntityEdge
        try:
            edges = _run_async(GEntityEdge.get_by_node_uuid(
                self._graphiti.driver, node_uuid
            ))
            return [self._wrap_edge(e) for e in edges]
        except Exception as e:
            logger.warning(f"Failed to get edges for node {node_uuid}: {e}")
            return []

    # ---- Search ----

    def search(self, graph_id: str, query: str, limit: int = 10) -> Dict[str, List]:
        """
        Search the graph (equivalent to Zep's graph.search).
        Returns dict with 'edges' and 'nodes' keys.
        """
        edges = _run_async(self._graphiti.search(
            query=query,
            group_ids=[graph_id],
            num_results=limit,
        ))
        return {
            "edges": [self._wrap_edge(e) for e in edges],
            "nodes": [],
        }

    # ---- Internal helpers ----

    def _wrap_node(self, node) -> GraphitiNodeData:
        """Convert graphiti-core EntityNode to our data wrapper."""
        return GraphitiNodeData(
            uuid_=node.uuid,
            name=node.name or "",
            labels=node.labels or [],
            summary=node.summary or "",
            attributes=node.attributes or {},
            created_at=getattr(node, 'created_at', None),
        )

    def _wrap_edge(self, edge) -> GraphitiEdgeData:
        """Convert graphiti-core EntityEdge to our data wrapper."""
        return GraphitiEdgeData(
            uuid_=edge.uuid,
            name=edge.name or "",
            fact=edge.fact or "",
            source_node_uuid=edge.source_node_uuid or "",
            target_node_uuid=edge.target_node_uuid or "",
            attributes={},
            episodes=getattr(edge, 'episodes', None) or [],
            created_at=getattr(edge, 'created_at', None),
            valid_at=getattr(edge, 'valid_at', None),
            invalid_at=getattr(edge, 'invalid_at', None),
            expired_at=getattr(edge, 'expired_at', None),
        )

    def close(self):
        """Close the Graphiti connection."""
        _run_async(self._graphiti.close())


# Singleton instance
_client_instance: Optional[GraphitiClient] = None


def get_graphiti_client() -> GraphitiClient:
    """Get or create the global GraphitiClient singleton."""
    global _client_instance
    if _client_instance is None:
        _client_instance = GraphitiClient()
    return _client_instance
