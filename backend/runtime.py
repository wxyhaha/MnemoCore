"""Shared application container wiring DB, providers, and services for API and MCP."""

from __future__ import annotations

from dataclasses import dataclass

from backend.config import Settings, get_settings
from backend.db.database import Database
from backend.db.repository import ClientRepository, MemoryRepository
from backend.models.schemas import ClientOut
from backend.providers.base import EmbeddingProvider, RerankProvider
from backend.providers.embedding import create_embedding_provider
from backend.providers.llm import (
    LLMProvider,
    OpenAICompatibleCloudLLMProvider,
    create_cloud_llm_provider,
    create_llm_provider,
)
from backend.providers.reranker import create_rerank_provider
from backend.services.auth import bootstrap_default_clients
from backend.services.governance_service import GovernanceService
from backend.services.memory_service import MemoryService
from backend.services.search_service import SearchService


@dataclass
class AppContainer:
    """Wired runtime dependencies for MnemoCore."""

    settings: Settings
    db: Database
    embedder: EmbeddingProvider
    reranker: RerankProvider
    llm_provider: LLMProvider
    cloud_llm_provider: OpenAICompatibleCloudLLMProvider | None
    memory_repo: MemoryRepository
    client_repo: ClientRepository
    memory_service: MemoryService
    search_service: SearchService
    governance_service: GovernanceService
    admin_client: ClientOut
    initial_admin_token: str | None


def build_container(
    settings: Settings | None = None,
    *,
    embedder: EmbeddingProvider | None = None,
    reranker: RerankProvider | None = None,
    llm_provider: LLMProvider | None = None,
    cloud_llm_provider: OpenAICompatibleCloudLLMProvider | None = None,
) -> AppContainer:
    """Initialize SQLite schema, providers, repositories, services, and default clients."""
    cfg = settings or get_settings()
    resolved_embedder = embedder or create_embedding_provider(cfg)
    resolved_reranker = reranker or create_rerank_provider(cfg)
    resolved_llm = llm_provider or create_llm_provider(cfg)
    resolved_cloud_llm = cloud_llm_provider if cloud_llm_provider is not None else create_cloud_llm_provider(cfg)

    db = Database(cfg.db_path)
    db.init_schema(
        embedding_dim=resolved_embedder.dim,
        embedding_model=cfg.embedding_model,
    )

    memory_repo = MemoryRepository(db)
    client_repo = ClientRepository(db)
    admin_client, initial_admin_token = bootstrap_default_clients(client_repo, cfg)

    memory_service = MemoryService(repo=memory_repo, embedder=resolved_embedder)
    search_service = SearchService(
        repo=memory_repo,
        embedder=resolved_embedder,
        reranker=resolved_reranker,
    )
    governance_service = GovernanceService(
        memory_service=memory_service,
        search_service=search_service,
        llm_provider=resolved_llm,
        cloud_llm_provider=resolved_cloud_llm,
        cloud_threshold_chars=cfg.cloud_threshold_chars,
        allow_cloud_for_personal=cfg.allow_cloud_for_personal,
    )

    return AppContainer(
        settings=cfg,
        db=db,
        embedder=resolved_embedder,
        reranker=resolved_reranker,
        llm_provider=resolved_llm,
        cloud_llm_provider=resolved_cloud_llm,
        memory_repo=memory_repo,
        client_repo=client_repo,
        memory_service=memory_service,
        search_service=search_service,
        governance_service=governance_service,
        admin_client=admin_client,
        initial_admin_token=initial_admin_token,
    )
