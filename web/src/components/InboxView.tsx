import { useCallback, useEffect, useState } from "react";
import { api, type MemoryItem, type Space } from "../api/client";

interface InboxViewProps {
  onNotify: (msg: string) => void;
  onCountChanged: (count: number) => void;
}

export function InboxView({ onNotify, onCountChanged }: InboxViewProps) {
  const [items, setItems] = useState<MemoryItem[]>([]);
  const [edits, setEdits] = useState<Record<string, string>>({});
  const [reasons, setReasons] = useState<Record<string, string>>({});
  const [spaceFilter, setSpaceFilter] = useState<Space | "">("");
  const [loading, setLoading] = useState(true);

  const loadInbox = useCallback(async () => {
    setLoading(true);
    try {
      const list = await api.listInbox(spaceFilter);
      setItems(list);
      onCountChanged(list.length);
      const nextEdits: Record<string, string> = {};
      for (const item of list) {
        nextEdits[item.id] = item.content;
      }
      setEdits(nextEdits);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "加载收件箱失败");
    } finally {
      setLoading(false);
    }
  }, [spaceFilter, onNotify, onCountChanged]);

  useEffect(() => {
    void loadInbox();
  }, [loadInbox]);

  const handleApprove = async (item: MemoryItem) => {
    try {
      const edited = edits[item.id]?.trim();
      const changed = edited && edited !== item.content ? edited : undefined;
      await api.approveInbox(item.id, changed, reasons[item.id]?.trim());
      onNotify("已批准并写入检索索引");
      await loadInbox();
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "批准失败");
    }
  };

  const handleReject = async (item: MemoryItem) => {
    try {
      await api.rejectInbox(item.id, reasons[item.id]?.trim());
      onNotify("已拒绝并归档");
      await loadInbox();
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "拒绝失败");
    }
  };

  return (
    <section className="stack">
      <div className="page-header">
        <div>
          <h1 className="page-title">待审核收件箱</h1>
          <p className="meta-line" style={{ margin: 0 }}>
            所有 personal 空间写入与人工复核变更会先停留在收件箱，批准前对任何 AI 均不可见
          </p>
        </div>
        <div className="row">
          <select
            aria-label="筛选收件箱空间"
            value={spaceFilter}
            onChange={(e) => setSpaceFilter(e.target.value as Space | "")}
            style={{ width: "auto" }}
          >
            <option value="">全部空间</option>
            <option value="personal">personal</option>
            <option value="dev">dev</option>
          </select>
          <button type="button" className="btn" onClick={() => void loadInbox()}>
            刷新
          </button>
        </div>
      </div>

      {loading ? (
        <div className="card meta-line">加载收件箱中...</div>
      ) : items.length === 0 ? (
        <div className="card meta-line">收件箱已清空，没有待审核的记忆。</div>
      ) : (
        <div className="stack">
          {items.map((item) => (
            <article key={item.id} className="card stack">
              <div className="row" style={{ justifyContent: "space-between" }}>
                <div className="row">
                  <span className={`badge ${item.space === "dev" ? "badge-dev" : "badge-personal"}`}>
                    {item.space}
                  </span>
                  <span className="badge badge-warn">pending_review</span>
                  <span className="badge badge-muted">{item.category}</span>
                  {item.tags.map((t) => (
                    <span key={t} className="badge badge-muted">
                      {t}
                    </span>
                  ))}
                </div>
                <span className="meta-line">
                  来源 {item.source_client || "unknown"} · {new Date(item.created_at).toLocaleString("zh-CN")}
                </span>
              </div>

              <div className="field" style={{ marginBottom: 0 }}>
                <label htmlFor={`inbox-edit-${item.id}`}>审核并按需润色内容</label>
                <textarea
                  id={`inbox-edit-${item.id}`}
                  value={edits[item.id] ?? item.content}
                  onChange={(e) => setEdits((prev) => ({ ...prev, [item.id]: e.target.value }))}
                />
              </div>

              <div className="row" style={{ justifyContent: "space-between" }}>
                <input
                  aria-label="审核备注（可选）"
                  type="text"
                  style={{ maxWidth: "360px" }}
                  value={reasons[item.id] || ""}
                  onChange={(e) => setReasons((prev) => ({ ...prev, [item.id]: e.target.value }))}
                  placeholder="审核备注（可选）"
                />
                <div className="row">
                  <button type="button" className="btn btn-danger" onClick={() => handleReject(item)}>
                    拒绝归档
                  </button>
                  <button type="button" className="btn btn-ok" onClick={() => handleApprove(item)}>
                    批准入库
                  </button>
                </div>
              </div>
            </article>
          ))}
        </div>
      )}
    </section>
  );
}
