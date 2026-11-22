import { useCallback, useEffect, useState } from "react";
import { api, type ExportResponse, type HealthInfo } from "../api/client";

interface SystemViewProps {
  isAdmin: boolean;
  onNotify: (msg: string) => void;
}

export function SystemView({ isAdmin, onNotify }: SystemViewProps) {
  const [health, setHealth] = useState<HealthInfo | null>(null);
  const [exportInfo, setExportInfo] = useState<ExportResponse | null>(null);
  const [exporting, setExporting] = useState(false);

  const loadHealth = useCallback(async () => {
    try {
      setHealth(await api.health());
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "读取系统状态失败");
    }
  }, [onNotify]);

  useEffect(() => {
    void loadHealth();
  }, [loadHealth]);

  const handleExport = async () => {
    setExporting(true);
    try {
      const res = await api.exportMarkdown();
      setExportInfo(res);
      onNotify(`已导出 ${res.memories_exported} 条记忆到 ${res.files_written} 个 Markdown 文件`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "导出失败");
    } finally {
      setExporting(false);
    }
  };

  return (
    <section className="stack">
      <div className="page-header">
        <div>
          <h1 className="page-title">系统状态与备份</h1>
          <p className="meta-line" style={{ margin: 0 }}>
            本地模型引擎状态、Markdown 镜像导出与手机局域网 PWA 接入指南
          </p>
        </div>
        <button type="button" className="btn" onClick={() => void loadHealth()}>
          刷新状态
        </button>
      </div>

      {health && (
        <div className="grid-2">
          <div className="card">
            <div className="meta-line">活跃记忆</div>
            <div style={{ fontSize: "1.75rem", fontWeight: 700 }}>{health.active_memories}</div>
          </div>
          <div className="card">
            <div className="meta-line">待审核收件箱</div>
            <div style={{ fontSize: "1.75rem", fontWeight: 700 }}>{health.pending_review_memories}</div>
          </div>
          <div className="card">
            <div className="meta-line">本地模型配置</div>
            <div style={{ fontSize: "0.95rem", marginTop: "0.25rem" }}>
              Embedding: <code>{health.embedding_provider}</code>
              <br />
              Reranker: <code>{health.rerank_provider}</code>
              <br />
              LLM 提炼: <code>{health.llm_provider}</code>（队列 {health.pending_governance_jobs}）
            </div>
          </div>
          <div className="card">
            <div className="meta-line">SQLite 数据库路径</div>
            <pre className="code-block">{health.db_path}</pre>
          </div>
        </div>
      )}

      {isAdmin && (
        <div className="card stack">
          <div className="row" style={{ justifyContent: "space-between" }}>
            <div>
              <strong>Markdown 人类可读备份</strong>
              <p className="meta-line" style={{ margin: "0.2rem 0 0" }}>
                按空间与分类导出所有活跃记忆，可直接放入 Obsidian 或 Git 仓库备份
              </p>
            </div>
            <button type="button" className="btn btn-primary" onClick={handleExport} disabled={exporting}>
              {exporting ? "导出中..." : "立即导出 Markdown"}
            </button>
          </div>
          {exportInfo && (
            <div className="badge badge-ok" style={{ borderRadius: "0.5rem", padding: "0.5rem 0.75rem" }}>
              已写入 {exportInfo.files_written} 个文件（共 {exportInfo.memories_exported} 条），目录：{exportInfo.export_dir}
            </div>
          )}
        </div>
      )}

      <div className="card stack">
        <strong>手机同 Wi-Fi 局域网访问（PWA）</strong>
        <p className="meta-line" style={{ margin: 0 }}>
          1. 在 Windows 启动服务时监听局域网网卡：
        </p>
        <pre className="code-block">
          .\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 0.0.0.0 --port 8765
        </pre>
        <p className="meta-line" style={{ margin: 0 }}>
          2. 手机连同一 Wi-Fi，用浏览器打开 <code>http://&lt;电脑局域网IP&gt;:8765</code>，输入 Token 即可像原生 App 一样“添加到主屏幕”。
        </p>
      </div>
    </section>
  );
}
