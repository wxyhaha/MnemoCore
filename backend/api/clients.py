"""Client token management and dual-space ACL routes (admin-only)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Response, status

from backend.api.deps import get_container, get_current_client, require_admin
from backend.models.schemas import ClientCreate, ClientCreatedOut, ClientOut, ClientUpdate
from backend.runtime import AppContainer
from backend.services.auth import generate_token, hash_token

router = APIRouter(prefix="/api/v1/clients", tags=["clients"])


@router.get("/me", response_model=ClientOut)
def get_me(client: ClientOut = Depends(get_current_client)) -> ClientOut:
    """Return the authenticated client's profile and dual-space permissions."""
    return client


@router.get("", response_model=list[ClientOut])
def list_clients(
    _: ClientOut = Depends(require_admin),
    container: AppContainer = Depends(get_container),
) -> list[ClientOut]:
    """List all registered API/MCP clients."""
    return container.client_repo.list_clients()


@router.post("", response_model=ClientCreatedOut, status_code=status.HTTP_201_CREATED)
def create_client(
    payload: ClientCreate,
    _: ClientOut = Depends(require_admin),
    container: AppContainer = Depends(get_container),
) -> ClientCreatedOut:
    """Register a new client with specified space permissions and issue a one-time token."""
    if container.client_repo.get_by_name(payload.name) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Client '{payload.name}' already exists.",
        )
    raw_token = generate_token()
    client = container.client_repo.create_client(
        client_id=str(uuid.uuid4()),
        name=payload.name,
        token_hash=hash_token(raw_token),
        can_read_dev=payload.can_read_dev,
        can_write_dev=payload.can_write_dev,
        can_read_personal=payload.can_read_personal,
        can_write_personal=payload.can_write_personal,
        auto_approve_dev=payload.auto_approve_dev,
        auto_approve_personal=payload.auto_approve_personal,
        is_admin=payload.is_admin,
    )
    return ClientCreatedOut(client=client, token=raw_token)


@router.patch("/{client_id}", response_model=ClientOut)
def update_client(
    client_id: str,
    payload: ClientUpdate,
    _: ClientOut = Depends(require_admin),
    container: AppContainer = Depends(get_container),
) -> ClientOut:
    """Update a client's dual-space permissions or active flag."""
    updates = payload.model_dump(exclude_none=True)
    updated = container.client_repo.update_client(client_id, **updates)
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Client '{client_id}' not found.",
        )
    return updated


@router.delete("/{client_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_client(
    client_id: str,
    current_admin: ClientOut = Depends(require_admin),
    container: AppContainer = Depends(get_container),
) -> Response:
    """Delete a client token."""
    if client_id == current_admin.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot delete the currently authenticated admin client.",
        )
    deleted = container.client_repo.delete_client(client_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Client '{client_id}' not found.",
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
