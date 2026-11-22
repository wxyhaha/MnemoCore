"""FastAPI dependency injection and bearer token authentication."""

from __future__ import annotations

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from backend.models.schemas import ClientOut
from backend.runtime import AppContainer
from backend.services.auth import hash_token

_bearer_scheme = HTTPBearer(auto_error=False)


def get_container(request: Request) -> AppContainer:
    """Retrieve initialized AppContainer from FastAPI app state."""
    container: AppContainer | None = getattr(request.app.state, "container", None)
    if container is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="MnemoCore container is not initialized.",
        )
    return container


def get_current_client(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    container: AppContainer = Depends(get_container),
) -> ClientOut:
    """Authenticate caller via Bearer token and return active ClientOut."""
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing bearer token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token_hash = hash_token(credentials.credentials)
    client = container.client_repo.get_by_token_hash(token_hash)
    if client is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or revoked client token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return client


def require_admin(client: ClientOut = Depends(get_current_client)) -> ClientOut:
    """Ensure the authenticated client holds admin privileges."""
    if not client.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin privileges required.",
        )
    return client
