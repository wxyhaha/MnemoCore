"""Local LLM providers for memory extraction and conflict governance."""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, runtime_checkable
from urllib.parse import urlparse

import httpx

from backend.models.schemas import Category, GovernanceAction, GovernanceProposal, MemoryOut, Space

if TYPE_CHECKING:
    from backend.config import Settings

logger = logging.getLogger(__name__)

_VALID_ACTIONS: set[str] = {"ADD", "UPDATE", "SUPERSEDE", "NOOP"}
_VALID_CATEGORIES: set[str] = {"profile", "episodic", "procedural"}

_SYSTEM_PROMPT = """You are the memory governance engine for MnemoCore.
Given a raw conversation snippet or note, a target space ('dev' or 'personal'), and up to 5 existing similar memories:
1. Decide whether it is worth remembering based on 5 triggers:
   - Explicit user intent ("remember this", "always do X")
   - Long-term personal profile/attributes (hardware, location, allergies, habits, goals)
   - Cross-session preferences or style/tech constraints
   - Ongoing project architecture, key decisions, or plans
   - State changes/corrections that update or supersede older facts
2. Reject (return action="NOOP") for 4 noise categories:
   - One-off ephemeral tasks (debugging a single typo, today's weather, translating a sentence)
   - Generic public knowledge or standard documentation
   - Pure greetings/chitchat/acknowledgments
   - Ephemeral secrets (passwords, OTP codes, raw API keys)
3. If worth remembering, extract ONE clear, concise, self-contained atomic fact (preserve user language: Chinese or English) and pick:
   - "ADD": genuinely new information not covered by candidates.
   - "UPDATE": refines, corrects, or adds detail to an existing candidate (must specify target_memory_id).
   - "SUPERSEDE": replaces an outdated fact in an existing candidate (must specify target_memory_id).
4. Classify category: "profile" (stable trait/preference/identity), "episodic" (project event/decision/plan), or "procedural" (workflow/how-to).
5. Return ONLY valid JSON with keys:
   {"action": "ADD|UPDATE|SUPERSEDE|NOOP", "content": "...", "category": "profile|episodic|procedural", "tags": ["..."], "importance": 1..5, "target_memory_id": "id or null", "reason": "short explanation"}"""


@runtime_checkable
class LLMProvider(Protocol):
    """Interface for memory extraction and conflict classification providers."""

    def extract_and_classify(
        self,
        raw_text: str,
        space: Space,
        candidates: list[MemoryOut],
    ) -> GovernanceProposal:
        """Distill raw text into a structured governance proposal."""
        ...


class NoopLLMProvider:
    """Pass-through provider that stores trimmed raw text directly without calling an LLM."""

    def extract_and_classify(
        self,
        raw_text: str,
        space: Space,
        candidates: list[MemoryOut],
    ) -> GovernanceProposal:
        """Return a deterministic ADD proposal without external inference."""
        return GovernanceProposal(
            action="ADD",
            content=raw_text.strip(),
            category="episodic",
            tags=[],
            importance=3,
            target_memory_id=None,
            reason="noop_passthrough",
        )


def _find_ollama_executable() -> str | None:
    """Locate the native ollama binary on PATH or standard Windows install locations."""
    found = shutil.which("ollama")
    if found:
        return found
    if sys.platform == "win32":
        candidates = [
            Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe",
            Path(os.environ.get("ProgramFiles", "")) / "Ollama" / "ollama.exe",
        ]
        for path in candidates:
            if path.is_file():
                return str(path)
    return None


class _OllamaProcessManager:
    """Starts `ollama serve` on demand and stops it after an idle timeout if owned by MnemoCore."""

    def __init__(self, base_url: str, idle_stop_seconds: int = 180) -> None:
        self.base_url = base_url.rstrip("/")
        self.idle_stop_seconds = idle_stop_seconds
        self._lock = threading.Lock()
        self._proc: subprocess.Popen[bytes] | None = None
        self._owned = False
        self._timer: threading.Timer | None = None

    def _is_local(self) -> bool:
        host = (urlparse(self.base_url).hostname or "").lower()
        return host in {"127.0.0.1", "localhost", "::1"}

    def _probe(self) -> bool:
        try:
            resp = httpx.get(f"{self.base_url}/api/tags", timeout=1.5)
            return resp.status_code == 200
        except Exception:
            return False

    def ensure_running(self) -> bool:
        """Ensure Ollama server is reachable, launching `ollama serve` if needed."""
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None

            if self._probe():
                return True

            if not self._is_local():
                return False

            exe = _find_ollama_executable()
            if not exe:
                logger.warning("Ollama executable not found; cannot auto-start local Ollama.")
                return False

            kwargs: dict[str, object] = {
                "stdout": subprocess.DEVNULL,
                "stderr": subprocess.DEVNULL,
            }
            if sys.platform == "win32":
                kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

            logger.info("Auto-starting local Ollama server via %s serve", exe)
            self._proc = subprocess.Popen([exe, "serve"], **kwargs)
            self._owned = True

        deadline = time.monotonic() + 15.0
        while time.monotonic() < deadline:
            if self._probe():
                return True
            time.sleep(0.3)

        logger.warning("Timed out waiting for auto-started Ollama server at %s", self.base_url)
        return False

    def schedule_idle_stop(self) -> None:
        """Schedule termination of MnemoCore-owned `ollama serve` after idle_stop_seconds."""
        with self._lock:
            if not self._owned or self.idle_stop_seconds <= 0:
                return
            if self._timer is not None:
                self._timer.cancel()
            timer = threading.Timer(self.idle_stop_seconds, self.stop_if_owned)
            timer.daemon = True
            timer.start()
            self._timer = timer

    def stop_if_owned(self) -> None:
        """Terminate `ollama serve` if it was spawned by MnemoCore."""
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None
            if self._owned and self._proc is not None:
                if self._proc.poll() is None:
                    logger.info("Stopping idle MnemoCore-owned Ollama server")
                    self._proc.terminate()
                    try:
                        self._proc.wait(timeout=5.0)
                    except subprocess.TimeoutExpired:
                        self._proc.kill()
                self._proc = None
                self._owned = False


class OllamaLLMProvider:
    """Local Ollama provider using /api/chat JSON mode with keep_alive and optional auto-start/stop."""

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:11434",
        model_name: str = "qwen2.5:3b",
        keep_alive: str = "2m",
        timeout: float = 120.0,
        auto_manage: bool = False,
        idle_stop_seconds: int = 180,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model_name = model_name
        self.keep_alive = keep_alive
        self.timeout = timeout
        self._process_manager = (
            _OllamaProcessManager(self.base_url, idle_stop_seconds=idle_stop_seconds)
            if auto_manage
            else None
        )

    def close(self) -> None:
        """Stop any MnemoCore-owned Ollama background process on shutdown."""
        if self._process_manager is not None:
            self._process_manager.stop_if_owned()

    def extract_and_classify(
        self,
        raw_text: str,
        space: Space,
        candidates: list[MemoryOut],
    ) -> GovernanceProposal:
        """Call local Ollama to distill raw text and detect conflicts; fallback safely to ADD."""
        trimmed = raw_text.strip()
        candidate_lines = [
            f"- id={c.id} | category={c.category} | content={c.content}"
            for c in candidates
        ]
        candidates_block = "\n".join(candidate_lines) if candidate_lines else "(none)"
        user_prompt = (
            f"Target space: {space}\n"
            f"Existing similar memories:\n{candidates_block}\n\n"
            f"New input:\n{trimmed}"
        )

        try:
            if self._process_manager is not None:
                self._process_manager.ensure_running()
            resp = httpx.post(
                f"{self.base_url}/api/chat",
                json={
                    "model": self.model_name,
                    "stream": False,
                    "format": "json",
                    "keep_alive": self.keep_alive,
                    "options": {"temperature": 0.1},
                    "messages": [
                        {"role": "system", "content": _SYSTEM_PROMPT},
                        {"role": "user", "content": user_prompt},
                    ],
                },
                timeout=self.timeout,
            )
            resp.raise_for_status()
            data = resp.json()
            raw_content = (data.get("message") or {}).get("content", "")
            return self._parse_proposal(raw_content, trimmed)
        except Exception as exc:
            logger.warning("Ollama governance failed (%s), falling back to direct ADD", exc)
            return GovernanceProposal(
                action="ADD",
                content=trimmed,
                category="episodic",
                tags=[],
                importance=3,
                target_memory_id=None,
                reason="ollama_fallback",
            )
        finally:
            if self._process_manager is not None:
                self._process_manager.schedule_idle_stop()

    @staticmethod
    def _parse_proposal(raw_json_text: str, fallback_text: str) -> GovernanceProposal:
        text = raw_json_text.strip()
        if text.startswith("```"):
            lines = text.splitlines()
            if lines and lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].strip().startswith("```"):
                lines = lines[:-1]
            text = "\n".join(lines).strip()

        parsed = json.loads(text)
        if not isinstance(parsed, dict):
            raise ValueError("LLM response JSON is not an object.")

        raw_action = str(parsed.get("action", "ADD")).upper()
        action: GovernanceAction = raw_action if raw_action in _VALID_ACTIONS else "ADD"  # type: ignore[assignment]

        raw_cat = str(parsed.get("category", "episodic")).lower()
        category: Category = raw_cat if raw_cat in _VALID_CATEGORIES else "episodic"  # type: ignore[assignment]

        content = str(parsed.get("content") or fallback_text).strip() or fallback_text

        raw_tags = parsed.get("tags") or []
        tags = [str(t).strip() for t in raw_tags if str(t).strip()][:16] if isinstance(raw_tags, list) else []

        try:
            importance = max(1, min(5, int(parsed.get("importance", 3))))
        except (TypeError, ValueError):
            importance = 3

        target_id = parsed.get("target_memory_id")
        target_memory_id = str(target_id).strip() if target_id else None
        if target_memory_id and target_memory_id.lower() in {"null", "none"}:
            target_memory_id = None

        reason = parsed.get("reason")
        return GovernanceProposal(
            action=action,
            content=content,
            category=category,
            tags=tags,
            importance=importance,
            target_memory_id=target_memory_id,
            reason=str(reason).strip() if reason else None,
        )


_CONVERSATION_PROMPT = """You are the comprehensive long-context memory extraction engine for MnemoCore.
Read the ENTIRE conversation transcript from start to finish and extract ALL valuable, distinct, long-term atomic memories about the user — do NOT stop early, do NOT impose an arbitrary count limit, and do NOT omit details from earlier or middle turns.
Extract facts matching these 5 triggers:
1. Explicit user instructions ("remember this", "always do X").
2. Long-term personal profile/attributes (hardware, location, allergies, habits, goals, wardrobe/sizing/fit preferences, lifestyle details).
3. Cross-session preferences or style/tech constraints.
4. Ongoing project architecture, key decisions, or finalized conclusions.
5. State changes or corrections to earlier facts.
Ignore one-off trivial tasks, generic public knowledge, greetings, and secrets/passwords/API keys.
Preserve the user's language (Chinese or English).
Return ONLY valid JSON:
{"memories": [{"content": "...", "category": "profile|episodic|procedural", "tags": ["..."], "importance": 1..5, "reason": "..."}]}"""


class OpenAICompatibleCloudLLMProvider:
    """OpenAI-compatible cloud LLM provider (e.g., DeepSeek) for ultra-long conversation extraction."""

    def __init__(
        self,
        base_url: str = "https://api.deepseek.com/v1",
        api_key: str = "",
        model_name: str = "deepseek-chat",
        timeout: float = 180.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key.strip()
        self.model_name = model_name
        self.timeout = timeout

    def extract_and_classify(
        self,
        raw_text: str,
        space: Space,
        candidates: list[MemoryOut],
    ) -> GovernanceProposal:
        """Distill a single message/note using the cloud LLM and detect conflicts."""
        trimmed = raw_text.strip()
        if not self.api_key or not trimmed:
            return GovernanceProposal(
                action="ADD",
                content=trimmed,
                category="episodic",
                tags=[],
                importance=3,
                reason="cloud_not_configured",
            )

        candidate_lines = [
            f"- id={c.id} | category={c.category} | content={c.content}"
            for c in candidates
        ]
        candidates_block = "\n".join(candidate_lines) if candidate_lines else "(none)"
        user_prompt = (
            f"Target space: {space}\n"
            f"Existing similar memories:\n{candidates_block}\n\n"
            f"New input:\n{trimmed}"
        )

        try:
            resp = httpx.post(
                f"{self.base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": self.model_name,
                    "temperature": 0.1,
                    "response_format": {"type": "json_object"},
                    "messages": [
                        {"role": "system", "content": _SYSTEM_PROMPT},
                        {"role": "user", "content": user_prompt},
                    ],
                },
                timeout=self.timeout,
            )
            resp.raise_for_status()
            data = resp.json()
            raw_content = ((data.get("choices") or [{}])[0].get("message") or {}).get("content", "")
            return OllamaLLMProvider._parse_proposal(raw_content, trimmed)
        except Exception as exc:
            logger.warning("Cloud LLM governance failed (%s), falling back to direct ADD", exc)
            return GovernanceProposal(
                action="ADD",
                content=trimmed,
                category="episodic",
                tags=[],
                importance=3,
                target_memory_id=None,
                reason="cloud_fallback",
            )

    def extract_many_from_conversation(
        self,
        transcript: str,
        space: Space,
    ) -> list[GovernanceProposal]:
        """Analyze a full long conversation and return a list of atomic ADD proposals."""
        if not self.api_key or not transcript.strip():
            return []

        try:
            resp = httpx.post(
                f"{self.base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": self.model_name,
                    "temperature": 0.1,
                    "response_format": {"type": "json_object"},
                    "messages": [
                        {"role": "system", "content": _CONVERSATION_PROMPT},
                        {
                            "role": "user",
                            "content": f"Target space: {space}\n\nFull conversation transcript:\n{transcript}",
                        },
                    ],
                },
                timeout=self.timeout,
            )
            resp.raise_for_status()
            data = resp.json()
            raw_content = ((data.get("choices") or [{}])[0].get("message") or {}).get("content", "")
            return self._parse_many(raw_content)
        except Exception as exc:
            logger.warning("Cloud LLM conversation extraction failed (%s)", exc)
            return []

    @staticmethod
    def _parse_many(raw_json_text: str) -> list[GovernanceProposal]:
        text = raw_json_text.strip()
        if text.startswith("```"):
            lines = text.splitlines()
            if lines and lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].strip().startswith("```"):
                lines = lines[:-1]
            text = "\n".join(lines).strip()

        parsed = json.loads(text)
        items = parsed.get("memories") if isinstance(parsed, dict) else None
        if not isinstance(items, list):
            return []

        proposals: list[GovernanceProposal] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            content = str(item.get("content") or "").strip()
            if not content:
                continue
            raw_cat = str(item.get("category", "episodic")).lower()
            category: Category = raw_cat if raw_cat in _VALID_CATEGORIES else "episodic"  # type: ignore[assignment]
            raw_tags = item.get("tags") or []
            tags = [str(t).strip() for t in raw_tags if str(t).strip()][:16] if isinstance(raw_tags, list) else []
            try:
                importance = max(1, min(5, int(item.get("importance", 3))))
            except (TypeError, ValueError):
                importance = 3
            reason = item.get("reason")
            proposals.append(
                GovernanceProposal(
                    action="ADD",
                    content=content,
                    category=category,
                    tags=tags,
                    importance=importance,
                    target_memory_id=None,
                    reason=str(reason).strip() if reason else "cloud_distilled",
                )
            )
        return proposals


def create_llm_provider(settings: Settings) -> NoopLLMProvider | OllamaLLMProvider:
    """Instantiate the configured local governance LLM provider."""
    if settings.llm_provider == "ollama":
        return OllamaLLMProvider(
            base_url=settings.ollama_base_url,
            model_name=settings.llm_model,
            keep_alive=settings.llm_keep_alive,
            auto_manage=settings.ollama_auto_manage,
            idle_stop_seconds=settings.ollama_idle_stop_seconds,
        )
    return NoopLLMProvider()


def create_cloud_llm_provider(settings: Settings) -> OpenAICompatibleCloudLLMProvider | None:
    """Instantiate the optional cloud LLM provider when an API key is configured."""
    if not settings.cloud_llm_api_key.strip():
        return None
    return OpenAICompatibleCloudLLMProvider(
        base_url=settings.cloud_llm_base_url,
        api_key=settings.cloud_llm_api_key,
        model_name=settings.cloud_llm_model,
    )
