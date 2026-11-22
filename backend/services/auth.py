"""Client token management, bootstrapping, and dual-space ACL helpers."""

from __future__ import annotations

import hashlib
import logging
import secrets
import sys
import uuid

from backend.config import Settings
from backend.db.repository import ClientRepository
from backend.models.schemas import ClientOut, Space

logger = logging.getLogger(__name__)

DEFAULT_MCP_CLIENT_NAME = "mcp-dev-default"


def generate_token() -> str:
    """Generate a high-entropy bearer token prefixed with 'mc_'."""
    return f"mc_{secrets.token_urlsafe(32)}"


def hash_token(token: str) -> str:
    """Return SHA-256 hex digest of a bearer token."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def allowed_read_spaces(client: ClientOut) -> list[Space]:
    """Return spaces the client is permitted to read."""
    spaces: list[Space] = []
    if client.can_read_dev:
        spaces.append("dev")
    if client.can_read_personal:
        spaces.append("personal")
    return spaces


def can_read_space(client: ClientOut, space: Space) -> bool:
    """Return True if client can read from the given space."""
    if space == "dev":
        return client.can_read_dev
    if space == "personal":
        return client.can_read_personal
    return False


def can_write_space(client: ClientOut, space: Space) -> bool:
    """Return True if client can write to the given space."""
    if space == "dev":
        return client.can_write_dev
    if space == "personal":
        return client.can_write_personal
    return False


def should_auto_approve(client: ClientOut, space: Space) -> bool:
    """Return True if writes from this client to the space skip the pending_review inbox."""
    if space == "dev":
        return client.auto_approve_dev
    if space == "personal":
        return client.auto_approve_personal
    return False


def bootstrap_default_clients(repo: ClientRepository, settings: Settings) -> tuple[ClientOut, str | None]:
    """Ensure an admin client and safe dev-only MCP default client exist.

    Returns (admin_client, plaintext_admin_token_if_newly_created).
    """
    created_admin_token: str | None = None
    admin_client = repo.get_by_name("admin")
    if admin_client is None:
        raw_token = settings.admin_token.strip() or generate_token()
        created_admin_token = raw_token
        admin_client = repo.create_client(
            client_id=str(uuid.uuid4()),
            name="admin",
            token_hash=hash_token(raw_token),
            can_read_dev=True,
            can_write_dev=True,
            can_read_personal=True,
            can_write_personal=True,
            auto_approve_dev=True,
            auto_approve_personal=False,
            is_admin=True,
        )
        if not settings.admin_token.strip():
            logger.warning("Generated initial MnemoCore admin token (save this): %s", raw_token)
            print(f"[MnemoCore] Initial admin token (save this): {raw_token}", file=sys.stderr)
    elif settings.admin_token.strip():
        # If user explicitly configured MNEMOCORE_ADMIN_TOKEN, synchronize it into DB
        expected_hash = hash_token(settings.admin_token.strip())
        with repo.db.session() as conn:
            conn.execute(
                "UPDATE clients SET token_hash = ?, is_active = 1 WHERE name = 'admin'",
                (expected_hash,),
            )
        admin_client = repo.get_by_name("admin")
        assert admin_client is not None

    ensure_default_mcp_client(repo)
    return admin_client, created_admin_token


def ensure_default_mcp_client(repo: ClientRepository) -> ClientOut:
    """Ensure the built-in dev-only fallback MCP client exists."""
    existing = repo.get_by_name(DEFAULT_MCP_CLIENT_NAME)
    if existing is not None:
        return existing
    return repo.create_client(
        client_id=str(uuid.uuid4()),
        name=DEFAULT_MCP_CLIENT_NAME,
        token_hash=hash_token(generate_token()),
        can_read_dev=True,
        can_write_dev=True,
        can_read_personal=False,
        can_write_personal=False,
        auto_approve_dev=True,
        auto_approve_personal=False,
        is_admin=False,
    )
