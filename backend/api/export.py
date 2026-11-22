"""Markdown export API route."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from backend.api.deps import get_container, require_admin
from backend.models.schemas import ClientOut, ExportOut
from backend.runtime import AppContainer

router = APIRouter(prefix="/api/v1/export", tags=["export"])


@router.post("/markdown", response_model=ExportOut)
def export_markdown(
    client: ClientOut = Depends(require_admin),
    container: AppContainer = Depends(get_container),
) -> ExportOut:
    """Export all active memories into grouped human-readable Markdown files."""
    return container.memory_service.export_markdown(client, container.settings.export_dir)
