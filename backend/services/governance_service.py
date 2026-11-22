"""Async and synchronous memory extraction & conflict governance orchestrator."""

from __future__ import annotations

import asyncio
import logging

from backend.models.schemas import (
    ClientOut,
    ConversationIngestOut,
    ConversationIngestRequest,
    IngestOut,
    IngestRequest,
    MemoryCreate,
    MemoryUpdate,
    SearchRequest,
)
from backend.providers.llm import LLMProvider, NoopLLMProvider, OpenAICompatibleCloudLLMProvider
from backend.services.auth import can_read_space, can_write_space, should_auto_approve
from backend.services.extraction_gate import evaluate_extraction_gate, strip_injected_memory_block
from backend.services.memory_service import MemoryService
from backend.services.search_service import SearchService

logger = logging.getLogger(__name__)


class GovernanceService:
    """Coordinates LLM distillation, conflict resolution, and background queueing."""

    def __init__(
        self,
        memory_service: MemoryService,
        search_service: SearchService,
        llm_provider: LLMProvider,
        cloud_llm_provider: OpenAICompatibleCloudLLMProvider | None = None,
        cloud_threshold_chars: int = 20000,
        allow_cloud_for_personal: bool = False,
    ) -> None:
        self.memory_service = memory_service
        self.search_service = search_service
        self.llm_provider = llm_provider
        self.cloud_llm_provider = cloud_llm_provider
        self.cloud_threshold_chars = cloud_threshold_chars
        self.allow_cloud_for_personal = allow_cloud_for_personal
        self._queue: asyncio.Queue[tuple[ClientOut, IngestRequest]] | None = None
        self._worker_task: asyncio.Task[None] | None = None

    @property
    def pending_jobs(self) -> int:
        """Number of queued background governance tasks."""
        return self._queue.qsize() if self._queue is not None else 0

    async def start(self) -> None:
        """Start the background governance worker inside an active asyncio loop."""
        if self._queue is None:
            self._queue = asyncio.Queue()
        if self._worker_task is None or self._worker_task.done():
            self._worker_task = asyncio.create_task(self._worker_loop(), name="mnemocore-governance")

    async def stop(self) -> None:
        """Gracefully cancel the background governance worker on shutdown."""
        if self._worker_task is not None and not self._worker_task.done():
            self._worker_task.cancel()
            try:
                await self._worker_task
            except asyncio.CancelledError:
                pass
        self._worker_task = None

    async def _worker_loop(self) -> None:
        assert self._queue is not None
        while True:
            client, req = await self._queue.get()
            try:
                await asyncio.to_thread(self.ingest_sync, client, req)
            except Exception as exc:
                logger.exception("Background governance failed for client %s: %s", client.name, exc)
            finally:
                self._queue.task_done()

    async def enqueue(self, client: ClientOut, req: IngestRequest) -> IngestOut:
        """Validate permissions and fast gate synchronously, then queue for async LLM governance."""
        if not can_write_space(client, req.space):
            raise PermissionError(
                f"Client '{client.name}' is not allowed to write to space '{req.space}'."
            )
        cleaned = strip_injected_memory_block(req.raw_text)
        should_extract, skip_reason = evaluate_extraction_gate(cleaned)
        if not should_extract:
            return IngestOut(
                status="skipped",
                action="NOOP",
                memory=None,
                reason=skip_reason,
            )
        await self.start()
        assert self._queue is not None
        await self._queue.put((client, IngestRequest(raw_text=cleaned, space=req.space, project=req.project, async_mode=True)))
        return IngestOut(status="queued_background", reason="queued_for_local_llm")

    def ingest_sync(self, client: ClientOut, req: IngestRequest) -> IngestOut:
        """Distill raw text, detect conflicts against Top-5 candidates, and apply or queue."""
        if not can_write_space(client, req.space):
            raise PermissionError(
                f"Client '{client.name}' is not allowed to write to space '{req.space}'."
            )

        cleaned_text = strip_injected_memory_block(req.raw_text)
        should_extract, skip_reason = evaluate_extraction_gate(cleaned_text)
        if not should_extract:
            return IngestOut(
                status="skipped",
                action="NOOP",
                memory=None,
                reason=skip_reason,
            )

        candidates = []
        if can_read_space(client, req.space):
            hits = self.search_service.search(
                client,
                SearchRequest(
                    query=cleaned_text[:1000],
                    spaces=[req.space],
                    project=req.project,
                    top_k=5,
                ),
            )
            candidates = [h.memory for h in hits]

        proposal = self.llm_provider.extract_and_classify(cleaned_text, req.space, candidates)
        if proposal.action == "NOOP":
            return IngestOut(
                status="skipped",
                action="NOOP",
                memory=None,
                reason=proposal.reason or "duplicate_or_trivial",
            )

        candidate_ids = {c.id for c in candidates}
        has_valid_target = bool(proposal.target_memory_id and proposal.target_memory_id in candidate_ids)

        if proposal.action in {"UPDATE", "SUPERSEDE"} and has_valid_target:
            assert proposal.target_memory_id is not None
            if should_auto_approve(client, req.space):
                reason_text = f"{proposal.action.lower()}: {proposal.reason}" if proposal.reason else proposal.action.lower()
                updated = self.memory_service.update_memory(
                    client,
                    proposal.target_memory_id,
                    MemoryUpdate(
                        content=proposal.content,
                        category=proposal.category,
                        project=req.project,
                        tags=proposal.tags,
                        importance=proposal.importance,
                        reason=reason_text,
                    ),
                )
                return IngestOut(
                    status="applied",
                    action=proposal.action,
                    memory=updated,
                    reason=proposal.reason,
                )

            target_tag = f"target:{proposal.target_memory_id}"
            tags = list(dict.fromkeys([*proposal.tags, target_tag]))
            queued = self.memory_service.create_memory(
                client,
                MemoryCreate(
                    content=proposal.content,
                    space=req.space,
                    category=proposal.category,
                    project=req.project,
                    tags=tags,
                    importance=proposal.importance,
                ),
            )
            return IngestOut(
                status="queued_for_review",
                action=proposal.action,
                memory=queued,
                reason=proposal.reason,
            )

        created = self.memory_service.create_memory(
            client,
            MemoryCreate(
                content=proposal.content,
                space=req.space,
                category=proposal.category,
                project=req.project,
                tags=proposal.tags,
                importance=proposal.importance,
            ),
        )
        out_status = "applied" if created.status == "active" else "queued_for_review"
        return IngestOut(
            status=out_status,
            action="ADD",
            memory=created,
            reason=proposal.reason,
        )

    async def ingest_conversation(
        self,
        client: ClientOut,
        req: ConversationIngestRequest,
    ) -> ConversationIngestOut:
        """Route conversation extraction to local chunking or cloud long-context LLM."""
        if not can_write_space(client, req.space):
            raise PermissionError(
                f"Client '{client.name}' is not allowed to write to space '{req.space}'."
            )

        cleaned_turns: list[tuple[str, str]] = []
        total_chars = 0
        for msg in req.messages:
            if msg.role == "system":
                continue
            text = strip_injected_memory_block(msg.content)
            if not text:
                continue
            cleaned_turns.append((msg.role, text))
            total_chars += len(text)

        cloud_allowed = (req.space == "dev") or (
            req.allow_cloud if req.allow_cloud is not None else self.allow_cloud_for_personal
        )
        should_try_cloud = bool(
            self.cloud_llm_provider is not None
            and cloud_allowed
            and (
                req.space == "personal"
                or total_chars > self.cloud_threshold_chars
                or isinstance(self.llm_provider, NoopLLMProvider)
            )
        )

        if should_try_cloud:
            assert self.cloud_llm_provider is not None
            transcript_lines = [
                f"{'用户' if role == 'user' else '助手'}: {text}" for role, text in cleaned_turns
            ]
            transcript = "\n\n".join(transcript_lines)
            proposals = await asyncio.to_thread(
                self.cloud_llm_provider.extract_many_from_conversation,
                transcript,
                req.space,
            )

            if proposals:
                results: list[IngestOut] = []
                seen_contents: set[str] = set()
                for prop in proposals:
                    norm = prop.content.strip()
                    if not norm or norm in seen_contents:
                        continue
                    seen_contents.add(norm)
                    ok, _ = evaluate_extraction_gate(norm)
                    if not ok:
                        continue
                    created = self.memory_service.create_memory(
                        client,
                        MemoryCreate(
                            content=norm,
                            space=req.space,
                            category=prop.category,
                            project=req.project,
                            tags=prop.tags,
                            importance=prop.importance,
                        ),
                    )
                    out_status = "applied" if created.status == "active" else "queued_for_review"
                    results.append(
                        IngestOut(
                            status=out_status,
                            action="ADD",
                            memory=created,
                            reason=prop.reason,
                        )
                    )
                return ConversationIngestOut(
                    status="completed",
                    engine_used="cloud",
                    chunks_submitted=len(results),
                    results=results,
                )

        if isinstance(self.llm_provider, NoopLLMProvider):
            raise ValueError(
                "未启用本地提炼模型（当前 llm_provider=noop）。请先安装 Ollama 并设置 MNEMOCORE_LLM_PROVIDER=ollama，或配置云端 API 并在超长对话时启用。"
            )

        chunks: list[str] = []
        pending_user: str | None = None
        for role, text in cleaned_turns:
            if role == "user":
                if pending_user is not None and evaluate_extraction_gate(pending_user)[0]:
                    chunks.append(f"用户: {pending_user[:800]}")
                pending_user = text
            elif role == "assistant":
                if pending_user is not None:
                    if evaluate_extraction_gate(pending_user)[0]:
                        chunks.append(f"用户: {pending_user[:600]}\n助手总结: {text[:600]}")
                    pending_user = None
                else:
                    chunks.append(f"助手总结: {text[:800]}")
        if pending_user is not None and evaluate_extraction_gate(pending_user)[0]:
            chunks.append(f"用户: {pending_user[:800]}")

        chunks = chunks[-req.max_chunks :]

        if req.async_mode:
            submitted = 0
            for chunk in chunks:
                res = await self.enqueue(
                    client,
                    IngestRequest(
                        raw_text=chunk,
                        space=req.space,
                        project=req.project,
                        async_mode=True,
                    ),
                )
                if res.status == "queued_background":
                    submitted += 1
            return ConversationIngestOut(
                status="queued_background",
                engine_used="local",
                chunks_submitted=submitted,
            )

        results: list[IngestOut] = []
        for chunk in chunks:
            results.append(
                self.ingest_sync(
                    client,
                    IngestRequest(
                        raw_text=chunk,
                        space=req.space,
                        project=req.project,
                        async_mode=False,
                    ),
                )
            )
        return ConversationIngestOut(
            status="completed",
            engine_used="local",
            chunks_submitted=len(chunks),
            results=results,
        )
