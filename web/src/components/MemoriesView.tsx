import { useCallback, useEffect, useId, useState, type FormEvent } from "react";
import {
  api,
  type Category,
  type ClientInfo,
  type MemoryItem,
  type MemoryVersion,
  type SearchResultItem,
  type Space,
} from "../api/client";
import { NativeDialog } from "./NativeDialog";

interface MemoriesViewProps {
  client: ClientInfo;
  onNotify: (msg: string) => void;
  onInboxChanged: () => void;
}

export function MemoriesView({ client, onNotify, onInboxChanged }: MemoriesViewProps) {
  const [memories, setMemories] = useState<MemoryItem[]>([]);
  const [searchResults, setSearchResults] = useState<SearchResultItem[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [query, setQuery] = useState("");
  const [spaceFilter, setSpaceFilter] = useState<Space | "">("");
  const [categoryFilter, setCategoryFilter] = useState<Category | "">("");
  const [projectFilter, setProjectFilter] = useState("");

  // Create / Smart Ingest dialog
  const [createOpen, setCreateOpen] = useState(false);
  const [ingestMode, setIngestMode] = useState<"direct" | "smart">("direct");
  const [newContent, setNewContent] = useState("");
  const [newSpace, setNewSpace] = useState<Space>(client.can_write_dev ? "dev" : "personal");
  const [newCategory, setNewCategory] = useState<Category>("episodic");
  const [newProject, setNewProject] = useState("");
  const [newTags, setNewTags] = useState("");
  const [newImportance, setNewImportance] = useState(3);
  const [newPinned, setNewPinned] = useState(false);
  const [asyncIngest, setAsyncIngest] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  // Edit dialog
  const [editing, setEditing] = useState<MemoryItem | null>(null);
  const [editContent, setEditContent] = useState("");
  const [editCategory, setEditCategory] = useState<Category>("episodic");
  const [editProject, setEditProject] = useState("");
  const [editTags, setEditTags] = useState("");
  const [editImportance, setEditImportance] = useState(3);
  const [editReason, setEditReason] = useState("");

  // Version history dialog
  const [historyTarget, setHistoryTarget] = useState<MemoryItem | null>(null);
  const [versions, setVersions] = useState<MemoryVersion[]>([]);

  const searchId = useId();
  const spaceSelectId = useId();
  const catSelectId = useId();
  const projFilterId = useId();

  const loadMemories = useCallback(async () => {
    setLoading(true);
    try {
      const list = await api.listMemories({
        space: spaceFilter,
        category: categoryFilter,
        project: projectFilter.trim() || undefined,
      });
      setMemories(list);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "加载记忆列表失败");
    } finally {
      setLoading(false);
    }
  }, [spaceFilter, categoryFilter, projectFilter, onNotify]);

  useEffect(() => {
    if (!query.trim()) {
      setSearchResults(null);
      void loadMemories();
    }
  }, [loadMemories, query]);

  const handleSearch = async (e: FormEvent) => {
    e.preventDefault();
    const q = query.trim();
    if (!q) {
      setSearchResults(null);
      await loadMemories();
      return;
    }
    setLoading(true);
    try {
      const res = await api.searchMemories({
        query: q,
        spaces: spaceFilter ? [spaceFilter] : undefined,
        category: categoryFilter || null,
        project: projectFilter.trim() || null,
        top_k: 20,
      });
      setSearchResults(res);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "检索失败");
    } finally {
      setLoading(false);
    }
  };

  const handleCreateSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!newContent.trim()) return;
    setSubmitting(true);
    try {
      if (ingestMode === "smart") {
        const res = await api.ingestMemory({
          raw_text: newContent.trim(),
          space: newSpace,
          project: newProject.trim() || null,
          async_mode: asyncIngest,
        });
        if (res.status === "queued_background") {
          onNotify("已进入后台 LLM 提炼队列");
        } else if (res.status === "queued_for_review") {
          onNotify(`提炼完成（${res.action}），已送入待审核收件箱`);
          onInboxChanged();
        } else if (res.status === "skipped") {
          onNotify(`已跳过（${res.reason || "重复或无实质信息"}）`);
        } else {
          onNotify(`智能入库成功（${res.action}）`);
        }
      } else {
        const tags = newTags
          .split(/[,，]/)
          .map((t) => t.trim())
          .filter(Boolean);
        const created = await api.createMemory({
          content: newContent.trim(),
          space: newSpace,
          category: newCategory,
          project: newProject.trim() || null,
          tags,
          importance: newImportance,
          pinned: newPinned,
        });
        if (created.status === "pending_review") {
          onNotify("已提交到待审核收件箱（personal 空间需确认后生效）");
          onInboxChanged();
        } else {
          onNotify("记忆已保存并建立索引");
        }
      }
      setCreateOpen(false);
      setNewContent("");
      setNewTags("");
      setNewPinned(false);
      await loadMemories();
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "保存失败");
    } finally {
      setSubmitting(false);
    }
  };

  const openEdit = (mem: MemoryItem) => {
    setEditing(mem);
    setEditContent(mem.content);
    setEditCategory(mem.category);
    setEditProject(mem.project || "");
    setEditTags(mem.tags.join(", "));
    setEditImportance(mem.importance);
    setEditReason("");
  };

  const handleEditSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!editing) return;
    setSubmitting(true);
    try {
      const tags = editTags
        .split(/[,，]/)
        .map((t) => t.trim())
        .filter(Boolean);
      await api.updateMemory(editing.id, {
        content: editContent.trim(),
        category: editCategory,
        project: editProject.trim() || null,
        tags,
        importance: editImportance,
        reason: editReason.trim() || null,
      });
      setEditing(null);
      onNotify("记忆已更新并记录版本历史");
      if (searchResults && query.trim()) {
        const refreshed = await api.searchMemories({
          query: query.trim(),
          spaces: spaceFilter ? [spaceFilter] : undefined,
          category: categoryFilter || null,
          project: projectFilter.trim() || null,
          top_k: 20,
        });
        setSearchResults(refreshed);
      } else {
        await loadMemories();
      }
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "更新失败");
    } finally {
      setSubmitting(false);
    }
  };

  const togglePin = async (mem: MemoryItem) => {
    try {
      const updated = await api.updateMemory(mem.id, {
        pinned: !mem.pinned,
        reason: !mem.pinned ? "pinned_by_user" : "unpinned_by_user",
      });
      setMemories((prev) => prev.map((m) => (m.id === mem.id ? updated : m)));
      if (searchResults) {
        setSearchResults((prev) =>
          prev ? prev.map((r) => (r.memory.id === mem.id ? { ...r, memory: updated } : r)) : null
        );
      }
      onNotify(updated.pinned ? "已置顶" : "已取消置顶");
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "操作失败");
    }
  };

  const handleDelete = async (mem: MemoryItem) => {
    try {
      await api.deleteMemory(mem.id);
      setMemories((prev) => prev.filter((m) => m.id !== mem.id));
      if (searchResults) {
        setSearchResults((prev) => prev?.filter((r) => r.memory.id !== mem.id) ?? null);
      }
      onNotify("已删除记忆");
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "删除失败");
    }
  };

  const openVersions = async (mem: MemoryItem) => {
    setHistoryTarget(mem);
    setVersions([]);
    try {
      const list = await api.listVersions(mem.id);
      setVersions(list);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "加载历史版本失败");
    }
  };

  const itemsToRender: Array<{ memory: MemoryItem; searchMeta?: SearchResultItem }> = searchResults
    ? searchResults.map((r) => ({ memory: r.memory, searchMeta: r }))
    : memories.map((m) => ({ memory: m }));

  return (
    <section className="stack">
      <div className="page-header">
        <div>
          <h1 className="page-title">记忆库</h1>
          <p className="meta-line" style={{ margin: 0 }}>
            BM25 + 向量混合检索，支持 dev（工作）与 personal（私人）双空间隔离
          </p>
        </div>
        {(client.can_write_dev || client.can_write_personal) && (
          <button type="button" className="btn btn-primary" onClick={() => setCreateOpen(true)}>
            + 新增 / 智能提炼
          </button>
        )}
      </div>

      <search className="card">
        <form onSubmit={handleSearch} className="search-bar">
          <div className="field search-input-wrap" style={{ marginBottom: 0 }}>
            <label htmlFor={searchId}>关键词或语义搜索</label>
            <input
              id={searchId}
              name="q"
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="例如：SQLite 向量检索、硬件配置、过敏偏好..."
              autoCorrect="off"
              autoCapitalize="none"
              spellCheck={false}
            />
          </div>

          <div className="field" style={{ marginBottom: 0 }}>
            <label htmlFor={spaceSelectId}>空间</label>
            <select
              id={spaceSelectId}
              value={spaceFilter}
              onChange={(e) => setSpaceFilter(e.target.value as Space | "")}
            >
              <option value="">全部可见</option>
              {client.can_read_dev && <option value="dev">dev</option>}
              {client.can_read_personal && <option value="personal">personal</option>}
            </select>
          </div>

          <div className="field" style={{ marginBottom: 0 }}>
            <label htmlFor={catSelectId}>分类</label>
            <select
              id={catSelectId}
              value={categoryFilter}
              onChange={(e) => setCategoryFilter(e.target.value as Category | "")}
            >
              <option value="">全部</option>
              <option value="profile">profile</option>
              <option value="episodic">episodic</option>
              <option value="procedural">procedural</option>
            </select>
          </div>

          <div className="field" style={{ marginBottom: 0 }}>
            <label htmlFor={projFilterId}>项目</label>
            <input
              id={projFilterId}
              type="text"
              value={projectFilter}
              onChange={(e) => setProjectFilter(e.target.value)}
              placeholder="可选项目名"
              autoCorrect="off"
              autoCapitalize="none"
              spellCheck={false}
            />
          </div>

          <button type="submit" className="btn btn-primary">
            检索
          </button>
        </form>
      </search>

      {loading ? (
        <div className="card meta-line">加载记忆中...</div>
      ) : itemsToRender.length === 0 ? (
        <div className="card meta-line">
          {searchResults ? "未检索到匹配的记忆。" : "当前筛选条件下暂无记忆，点击右上角创建第一条记忆。"}
        </div>
      ) : (
        <div className="stack">
          {itemsToRender.map(({ memory: mem, searchMeta }) => (
            <article key={mem.id} className="card">
              <div className="row" style={{ justifyContent: "space-between" }}>
                <div className="row">
                  <span className={`badge ${mem.space === "dev" ? "badge-dev" : "badge-personal"}`}>
                    {mem.space}
                  </span>
                  <span className="badge badge-muted">{mem.category}</span>
                  {mem.project && <span className="badge badge-muted">#{mem.project}</span>}
                  {mem.pinned && <span className="badge badge-warn">置顶</span>}
                  {searchMeta && (
                    <span className="badge badge-ok">
                      score {searchMeta.score.toFixed(3)}
                      {searchMeta.bm25_rank ? ` · BM25#${searchMeta.bm25_rank}` : ""}
                      {searchMeta.vec_rank ? ` · Vec#${searchMeta.vec_rank}` : ""}
                    </span>
                  )}
                </div>
                <span className="meta-line">
                  重要度 {mem.importance}/5 · 引用 {mem.access_count} 次
                </span>
              </div>

              <p className="memory-content">{mem.content}</p>

              <div className="row" style={{ justifyContent: "space-between", marginTop: "0.75rem" }}>
                <div className="row">
                  {mem.tags.map((t) => (
                    <span key={t} className="badge badge-muted">
                      {t}
                    </span>
                  ))}
                  <span className="meta-line">
                    更新于 {new Date(mem.updated_at).toLocaleString("zh-CN")}
                    {mem.source_client ? ` · 来源 ${mem.source_client}` : ""}
                  </span>
                </div>

                <div className="row">
                  <button type="button" className="btn btn-sm" onClick={() => togglePin(mem)}>
                    {mem.pinned ? "取消置顶" : "置顶"}
                  </button>
                  <button type="button" className="btn btn-sm" onClick={() => openEdit(mem)}>
                    编辑
                  </button>
                  <button type="button" className="btn btn-sm" onClick={() => openVersions(mem)}>
                    历史
                  </button>
                  <button type="button" className="btn btn-sm btn-danger" onClick={() => handleDelete(mem)}>
                    删除
                  </button>
                </div>
              </div>
            </article>
          ))}
        </div>
      )}

      {/* Create / Smart Ingest Dialog */}
      <NativeDialog
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        title="新增记忆"
      >
        <div className="row">
          <button
            type="button"
            className={`btn btn-sm ${ingestMode === "direct" ? "btn-primary" : ""}`}
            onClick={() => setIngestMode("direct")}
          >
            直接录入
          </button>
          <button
            type="button"
            className={`btn btn-sm ${ingestMode === "smart" ? "btn-primary" : ""}`}
            onClick={() => setIngestMode("smart")}
          >
            本地 LLM 智能提炼 & 去重
          </button>
        </div>

        <form onSubmit={handleCreateSubmit} className="stack">
          <div className="field">
            <label htmlFor="new-mem-content">
              {ingestMode === "smart" ? "原始对话或随手记（自动提炼并检测冲突）" : "记忆内容"}
            </label>
            <textarea
              id="new-mem-content"
              value={newContent}
              onChange={(e) => setNewContent(e.target.value)}
              placeholder={
                ingestMode === "smart"
                  ? "粘贴一段聊天或随想，后台模型会自动浓缩为原子记忆并与相似记录合并..."
                  : "输入简洁明确的原子事实或偏好..."
              }
              required
              autoFocus
            />
          </div>

          <div className="grid-2">
            <div className="field" style={{ marginBottom: 0 }}>
              <label htmlFor="new-mem-space">空间</label>
              <select
                id="new-mem-space"
                value={newSpace}
                onChange={(e) => setNewSpace(e.target.value as Space)}
              >
                {client.can_write_dev && <option value="dev">dev（工作开发）</option>}
                {client.can_write_personal && <option value="personal">personal（私人生活·需审核）</option>}
              </select>
            </div>

            <div className="field" style={{ marginBottom: 0 }}>
              <label htmlFor="new-mem-project">所属项目（可选）</label>
              <input
                id="new-mem-project"
                type="text"
                value={newProject}
                onChange={(e) => setNewProject(e.target.value)}
                placeholder="如 MnemoCore"
                autoCorrect="off"
                autoCapitalize="none"
                spellCheck={false}
              />
            </div>
          </div>

          {ingestMode === "direct" ? (
            <>
              <div className="grid-2">
                <div className="field" style={{ marginBottom: 0 }}>
                  <label htmlFor="new-mem-category">分类</label>
                  <select
                    id="new-mem-category"
                    value={newCategory}
                    onChange={(e) => setNewCategory(e.target.value as Category)}
                  >
                    <option value="profile">profile（长期偏好/画像）</option>
                    <option value="episodic">episodic（项目/事件决策）</option>
                    <option value="procedural">procedural（流程/排查规范）</option>
                  </select>
                </div>

                <div className="field" style={{ marginBottom: 0 }}>
                  <label htmlFor="new-mem-importance">重要度 (1-5)</label>
                  <select
                    id="new-mem-importance"
                    value={newImportance}
                    onChange={(e) => setNewImportance(Number(e.target.value))}
                  >
                    <option value={1}>1 - 随手记</option>
                    <option value={2}>2 - 一般</option>
                    <option value={3}>3 - 标准</option>
                    <option value={4}>4 - 重要</option>
                    <option value={5}>5 - 核心</option>
                  </select>
                </div>
              </div>

              <div className="field" style={{ marginBottom: 0 }}>
                <label htmlFor="new-mem-tags">标签（逗号分隔）</label>
                <input
                  id="new-mem-tags"
                  type="text"
                  value={newTags}
                  onChange={(e) => setNewTags(e.target.value)}
                  placeholder="python, fastapi, preferences"
                />
              </div>

              <div className="checkbox-row">
                <input
                  id="new-mem-pin"
                  type="checkbox"
                  checked={newPinned}
                  onChange={(e) => setNewPinned(e.target.checked)}
                />
                <label htmlFor="new-mem-pin">置顶核心记忆</label>
              </div>
            </>
          ) : (
            <div className="checkbox-row">
              <input
                id="new-mem-async"
                type="checkbox"
                checked={asyncIngest}
                onChange={(e) => setAsyncIngest(e.target.checked)}
              />
              <label htmlFor="new-mem-async">放入后台队列异步执行（零等待）</label>
            </div>
          )}

          <div className="row" style={{ justifyContent: "flex-end" }}>
            <button type="button" className="btn" onClick={() => setCreateOpen(false)}>
              取消
            </button>
            <button type="submit" className="btn btn-primary" disabled={submitting}>
              {submitting ? "处理中..." : ingestMode === "smart" ? "开始提炼入库" : "保存记忆"}
            </button>
          </div>
        </form>
      </NativeDialog>

      {/* Edit Memory Dialog */}
      <NativeDialog
        open={Boolean(editing)}
        onClose={() => setEditing(null)}
        title="编辑记忆"
      >
        <form onSubmit={handleEditSubmit} className="stack">
          <div className="field">
            <label htmlFor="edit-mem-content">记忆内容</label>
            <textarea
              id="edit-mem-content"
              value={editContent}
              onChange={(e) => setEditContent(e.target.value)}
              required
              autoFocus
            />
          </div>
          <div className="grid-2">
            <div className="field" style={{ marginBottom: 0 }}>
              <label htmlFor="edit-mem-category">分类</label>
              <select
                id="edit-mem-category"
                value={editCategory}
                onChange={(e) => setEditCategory(e.target.value as Category)}
              >
                <option value="profile">profile</option>
                <option value="episodic">episodic</option>
                <option value="procedural">procedural</option>
              </select>
            </div>
            <div className="field" style={{ marginBottom: 0 }}>
              <label htmlFor="edit-mem-importance">重要度</label>
              <select
                id="edit-mem-importance"
                value={editImportance}
                onChange={(e) => setEditImportance(Number(e.target.value))}
              >
                {[1, 2, 3, 4, 5].map((n) => (
                  <option key={n} value={n}>
                    {n}
                  </option>
                ))}
              </select>
            </div>
          </div>
          <div className="field">
            <label htmlFor="edit-mem-project">项目</label>
            <input
              id="edit-mem-project"
              type="text"
              value={editProject}
              onChange={(e) => setEditProject(e.target.value)}
            />
          </div>
          <div className="field">
            <label htmlFor="edit-mem-tags">标签</label>
            <input
              id="edit-mem-tags"
              type="text"
              value={editTags}
              onChange={(e) => setEditTags(e.target.value)}
            />
          </div>
          <div className="field">
            <label htmlFor="edit-mem-reason">修改原因（写入版本历史）</label>
            <input
              id="edit-mem-reason"
              type="text"
              value={editReason}
              onChange={(e) => setEditReason(e.target.value)}
              placeholder="可选，如：设备更换"
            />
          </div>
          <div className="row" style={{ justifyContent: "flex-end" }}>
            <button type="button" className="btn" onClick={() => setEditing(null)}>
              取消
            </button>
            <button type="submit" className="btn btn-primary" disabled={submitting}>
              {submitting ? "保存中..." : "保存更改"}
            </button>
          </div>
        </form>
      </NativeDialog>

      {/* Version History Dialog */}
      <NativeDialog
        open={Boolean(historyTarget)}
        onClose={() => setHistoryTarget(null)}
        title="记忆修改历史"
      >
        {versions.length === 0 ? (
          <p className="meta-line">加载版本记录中或暂无记录...</p>
        ) : (
          <div className="stack" style={{ overflowY: "auto" }}>
            {versions.map((v) => (
              <div key={v.id} className="card">
                <div className="row" style={{ justifyContent: "space-between" }}>
                  <span className="badge badge-muted">{v.action}</span>
                  <span className="meta-line">{new Date(v.created_at).toLocaleString("zh-CN")}</span>
                </div>
                {v.reason && <p className="meta-line" style={{ margin: "0.35rem 0" }}>原因：{v.reason}</p>}
                {v.prev_content && (
                  <p className="meta-line" style={{ margin: "0.25rem 0" }}>
                    原内容：{v.prev_content}
                  </p>
                )}
                <p style={{ margin: "0.35rem 0 0" }}>新内容：{v.new_content}</p>
              </div>
            ))}
          </div>
        )}
      </NativeDialog>
    </section>
  );
}
