import { useCallback, useEffect, useState, type FormEvent } from "react";
import { api, type ClientCreated, type ClientInfo } from "../api/client";
import { NativeDialog } from "./NativeDialog";

interface ClientsViewProps {
  currentClientId: string;
  onNotify: (msg: string) => void;
}

export function ClientsView({ currentClientId, onNotify }: ClientsViewProps) {
  const [clients, setClients] = useState<ClientInfo[]>([]);
  const [loading, setLoading] = useState(true);
  const [createOpen, setCreateOpen] = useState(false);
  const [createdResult, setCreatedResult] = useState<ClientCreated | null>(null);

  const [name, setName] = useState("");
  const [canReadDev, setCanReadDev] = useState(true);
  const [canWriteDev, setCanWriteDev] = useState(true);
  const [canReadPersonal, setCanReadPersonal] = useState(false);
  const [canWritePersonal, setCanWritePersonal] = useState(false);
  const [autoApproveDev, setAutoApproveDev] = useState(true);
  const [autoApprovePersonal, setAutoApprovePersonal] = useState(false);
  const [isAdmin, setIsAdmin] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  const loadClients = useCallback(async () => {
    setLoading(true);
    try {
      setClients(await api.listClients());
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "加载客户端列表失败");
    } finally {
      setLoading(false);
    }
  }, [onNotify]);

  useEffect(() => {
    void loadClients();
  }, [loadClients]);

  const handleCreate = async (e: FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return;
    setSubmitting(true);
    try {
      const res = await api.createClient({
        name: name.trim(),
        can_read_dev: canReadDev,
        can_write_dev: canWriteDev,
        can_read_personal: canReadPersonal,
        can_write_personal: canWritePersonal,
        auto_approve_dev: autoApproveDev,
        auto_approve_personal: autoApprovePersonal,
        is_admin: isAdmin,
      });
      setCreatedResult(res);
      setCreateOpen(false);
      setName("");
      await loadClients();
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "创建客户端失败");
    } finally {
      setSubmitting(false);
    }
  };

  const toggleActive = async (c: ClientInfo) => {
    try {
      await api.updateClient(c.id, { is_active: !c.is_active });
      onNotify(c.is_active ? `已禁用 ${c.name}` : `已启用 ${c.name}`);
      await loadClients();
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "更新失败");
    }
  };

  const handleDelete = async (c: ClientInfo) => {
    try {
      await api.deleteClient(c.id);
      onNotify(`已删除客户端 ${c.name}`);
      await loadClients();
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "删除失败");
    }
  };

  const copyText = async (text: string, label: string) => {
    try {
      await navigator.clipboard.writeText(text);
      onNotify(`${label}已复制到剪贴板`);
    } catch {
      onNotify("复制失败，请手动选中复制");
    }
  };

  const mcpSnippet = createdResult
    ? JSON.stringify(
        {
          mcpServers: {
            mnemocore: {
              command: "d:\\personProject\\MnemoCore\\.venv\\Scripts\\python.exe",
              args: ["-m", "backend.mcp_server.server"],
              cwd: "d:\\personProject\\MnemoCore",
              env: {
                MNEMOCORE_CLIENT_TOKEN: createdResult.token,
              },
            },
          },
        },
        null,
        2
      )
    : "";

  return (
    <section className="stack">
      <div className="page-header">
        <div>
          <h1 className="page-title">接入客户端与空间权限</h1>
          <p className="meta-line" style={{ margin: 0 }}>
            为 Cursor、Antigravity、浏览器插件或手机端单独签发 Token，精确控制 dev / personal 可见性
          </p>
        </div>
        <button type="button" className="btn btn-primary" onClick={() => setCreateOpen(true)}>
          + 创建客户端 Token
        </button>
      </div>

      {loading ? (
        <div className="card meta-line">加载中...</div>
      ) : (
        <div className="stack">
          {clients.map((c) => (
            <article key={c.id} className="card">
              <div className="row" style={{ justifyContent: "space-between" }}>
                <div className="row">
                  <strong>{c.name}</strong>
                  {c.is_admin && <span className="badge badge-warn">admin</span>}
                  <span className={`badge ${c.is_active ? "badge-ok" : "badge-muted"}`}>
                    {c.is_active ? "active" : "disabled"}
                  </span>
                </div>
                <div className="row">
                  {c.id !== currentClientId && (
                    <>
                      <button type="button" className="btn btn-sm" onClick={() => toggleActive(c)}>
                        {c.is_active ? "禁用" : "启用"}
                      </button>
                      <button type="button" className="btn btn-sm btn-danger" onClick={() => handleDelete(c)}>
                        删除
                      </button>
                    </>
                  )}
                </div>
              </div>

              <div className="row" style={{ marginTop: "0.625rem" }}>
                <span className={`badge ${c.can_read_dev || c.can_write_dev ? "badge-dev" : "badge-muted"}`}>
                  dev: {c.can_read_dev ? "R" : "-"}/{c.can_write_dev ? "W" : "-"}
                  {c.auto_approve_dev ? " (直通)" : " (审核)"}
                </span>
                <span className={`badge ${c.can_read_personal || c.can_write_personal ? "badge-personal" : "badge-muted"}`}>
                  personal: {c.can_read_personal ? "R" : "-"}/{c.can_write_personal ? "W" : "-"}
                  {c.auto_approve_personal ? " (直通)" : " (收件箱)"}
                </span>
              </div>
            </article>
          ))}
        </div>
      )}

      <NativeDialog open={createOpen} onClose={() => setCreateOpen(false)} title="新建客户端 Token">
        <form onSubmit={handleCreate} className="stack">
          <div className="field">
            <label htmlFor="client-name">客户端名称</label>
            <input
              id="client-name"
              type="text"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="例如：cursor-dev / edge-extension / my-phone"
              autoCorrect="off"
              autoCapitalize="none"
              spellCheck={false}
              required
              autoFocus
            />
          </div>

          <fieldset style={{ border: "1px solid var(--border)", borderRadius: "0.625rem", padding: "0.75rem" }}>
            <legend style={{ fontWeight: 600, fontSize: "0.875rem", paddingInline: "0.35rem" }}>
              dev 空间权限（工作开发）
            </legend>
            <div className="row">
              <div className="checkbox-row">
                <input id="c-r-dev" type="checkbox" checked={canReadDev} onChange={(e) => setCanReadDev(e.target.checked)} />
                <label htmlFor="c-r-dev">允许读取</label>
              </div>
              <div className="checkbox-row">
                <input id="c-w-dev" type="checkbox" checked={canWriteDev} onChange={(e) => setCanWriteDev(e.target.checked)} />
                <label htmlFor="c-w-dev">允许写入</label>
              </div>
              <div className="checkbox-row">
                <input id="c-a-dev" type="checkbox" checked={autoApproveDev} onChange={(e) => setAutoApproveDev(e.target.checked)} />
                <label htmlFor="c-a-dev">自动生效</label>
              </div>
            </div>
          </fieldset>

          <fieldset style={{ border: "1px solid var(--border)", borderRadius: "0.625rem", padding: "0.75rem" }}>
            <legend style={{ fontWeight: 600, fontSize: "0.875rem", paddingInline: "0.35rem" }}>
              personal 空间权限（私人生活）
            </legend>
            <div className="row">
              <div className="checkbox-row">
                <input id="c-r-per" type="checkbox" checked={canReadPersonal} onChange={(e) => setCanReadPersonal(e.target.checked)} />
                <label htmlFor="c-r-per">允许读取</label>
              </div>
              <div className="checkbox-row">
                <input id="c-w-per" type="checkbox" checked={canWritePersonal} onChange={(e) => setCanWritePersonal(e.target.checked)} />
                <label htmlFor="c-w-per">允许写入</label>
              </div>
              <div className="checkbox-row">
                <input id="c-a-per" type="checkbox" checked={autoApprovePersonal} onChange={(e) => setAutoApprovePersonal(e.target.checked)} />
                <label htmlFor="c-a-per">跳过收件箱</label>
              </div>
            </div>
          </fieldset>

          <div className="checkbox-row">
            <input id="c-admin" type="checkbox" checked={isAdmin} onChange={(e) => setIsAdmin(e.target.checked)} />
            <label htmlFor="c-admin">授予管理员权限（仅限本人管理设备）</label>
          </div>

          <div className="row" style={{ justifyContent: "flex-end" }}>
            <button type="button" className="btn" onClick={() => setCreateOpen(false)}>
              取消
            </button>
            <button type="submit" className="btn btn-primary" disabled={submitting}>
              {submitting ? "签发中..." : "签发 Token"}
            </button>
          </div>
        </form>
      </NativeDialog>

      <NativeDialog
        open={Boolean(createdResult)}
        onClose={() => setCreatedResult(null)}
        title="客户端 Token 已生成（仅展示一次）"
      >
        {createdResult && (
          <div className="stack">
            <p className="meta-line" style={{ margin: 0 }}>
              客户端 <strong>{createdResult.client.name}</strong> 的 Bearer Token：
            </p>
            <pre className="code-block">{createdResult.token}</pre>
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => copyText(createdResult.token, "Token")}
            >
              复制 Token
            </button>

            <p className="meta-line" style={{ margin: "0.25rem 0 0" }}>
              MCP 配置片段（可直接贴入 Antigravity / Cursor / Claude Desktop）：
            </p>
            <pre className="code-block">{mcpSnippet}</pre>
            <button
              type="button"
              className="btn"
              onClick={() => copyText(mcpSnippet, "MCP 配置")}
            >
              复制 MCP JSON
            </button>
          </div>
        )}
      </NativeDialog>
    </section>
  );
}
