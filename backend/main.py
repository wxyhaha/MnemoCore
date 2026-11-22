"""FastAPI entrypoint for MnemoCore."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.api import clients, export, inbox, memories
from backend.config import Settings, get_settings
from backend.models.schemas import HealthOut
from backend.providers.base import EmbeddingProvider, RerankProvider
from backend.providers.llm import LLMProvider, OpenAICompatibleCloudLLMProvider
from backend.runtime import AppContainer, build_container


def create_app(
    settings: Settings | None = None,
    *,
    embedder: EmbeddingProvider | None = None,
    reranker: RerankProvider | None = None,
    llm_provider: LLMProvider | None = None,
    cloud_llm_provider: OpenAICompatibleCloudLLMProvider | None = None,
) -> FastAPI:
    """Create and configure the MnemoCore FastAPI application."""
    cfg = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        container = build_container(
            cfg,
            embedder=embedder,
            reranker=reranker,
            llm_provider=llm_provider,
            cloud_llm_provider=cloud_llm_provider,
        )
        await container.governance_service.start()
        app.state.container = container
        try:
            yield
        finally:
            await container.governance_service.stop()
            close_llm = getattr(container.llm_provider, "close", None)
            if callable(close_llm):
                close_llm()
            container.db.close()

    app = FastAPI(
        title="MnemoCore",
        description="Local-first permanent memory hub with dual-space ACL and hybrid retrieval",
        version="0.1.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(PermissionError)
    async def permission_error_handler(_: Request, exc: PermissionError) -> JSONResponse:
        return JSONResponse(status_code=status.HTTP_403_FORBIDDEN, content={"detail": str(exc)})

    @app.exception_handler(KeyError)
    async def key_error_handler(_: Request, exc: KeyError) -> JSONResponse:
        detail = exc.args[0] if exc.args else str(exc)
        return JSONResponse(status_code=status.HTTP_404_NOT_FOUND, content={"detail": detail})

    @app.exception_handler(ValueError)
    async def value_error_handler(_: Request, exc: ValueError) -> JSONResponse:
        return JSONResponse(status_code=status.HTTP_400_BAD_REQUEST, content={"detail": str(exc)})

    @app.get("/health", response_model=HealthOut, tags=["system"])
    def health(request: Request) -> HealthOut:
        container: AppContainer = request.app.state.container
        counts = container.memory_repo.count_by_status()
        return HealthOut(
            status="ok",
            db_path=str(container.settings.db_path),
            embedding_provider=container.settings.embedding_provider,
            rerank_provider=container.settings.rerank_provider,
            llm_provider=container.settings.llm_provider,
            active_memories=counts.get("active", 0),
            pending_review_memories=counts.get("pending_review", 0),
            pending_governance_jobs=container.governance_service.pending_jobs,
        )

    app.include_router(memories.router)
    app.include_router(inbox.router)
    app.include_router(clients.router)
    app.include_router(export.router)

    web_dist = Path(cfg.web_dist_dir).resolve()
    index_file = web_dist / "index.html"
    if index_file.is_file():
        assets_dir = web_dist / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="web-assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        def serve_spa(full_path: str):
            clean = full_path.lstrip("/")
            if clean == "api" or clean.startswith("api/") or clean in {"docs", "redoc", "openapi.json", "health"}:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")
            if clean:
                candidate = (web_dist / clean).resolve()
                if candidate.is_relative_to(web_dist) and candidate.is_file():
                    return FileResponse(candidate)
            return FileResponse(index_file)

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    cfg = get_settings()
    uvicorn.run("backend.main:app", host=cfg.host, port=cfg.port, reload=False)
