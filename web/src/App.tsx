import { useCallback, useEffect, useState } from "react";
import { api, clearStoredToken, getStoredToken, type ClientInfo } from "./api/client";
import { ClientsView } from "./components/ClientsView";
import { InboxView } from "./components/InboxView";
import { MemoriesView } from "./components/MemoriesView";
import { SystemView } from "./components/SystemView";
import { TokenLogin } from "./components/TokenLogin";

type Tab = "memories" | "inbox" | "clients" | "system";

export function App() {
  const [client, setClient] = useState<ClientInfo | null>(null);
  const [checkingAuth, setCheckingAuth] = useState(true);
  const [authError, setAuthError] = useState("");
  const [tab, setTab] = useState<Tab>("memories");
  const [inboxCount, setInboxCount] = useState(0);
  const [toast, setToast] = useState("");

  const notify = useCallback((msg: string) => {
    setToast(msg);
  }, []);

  useEffect(() => {
    if (!toast) return;
    const id = window.setTimeout(() => setToast(""), 3600);
    return () => window.clearTimeout(id);
  }, [toast]);

  const refreshInboxCount = useCallback(async (isAdmin: boolean) => {
    if (!isAdmin) return;
    try {
      const items = await api.listInbox();
      setInboxCount(items.length);
    } catch {
      // ignore badge polling error
    }
  }, []);

  useEffect(() => {
    const token = getStoredToken();
    if (!token) {
      setCheckingAuth(false);
      return;
    }
    api
      .me()
      .then((me) => {
        setClient(me);
        void refreshInboxCount(me.is_admin);
      })
      .catch(() => {
        clearStoredToken();
        setAuthError("保存的 Token 已失效，请重新输入。");
      })
      .finally(() => setCheckingAuth(false));
  }, [refreshInboxCount]);

  const handleAuthenticated = (me: ClientInfo) => {
    setClient(me);
    setAuthError("");
    void refreshInboxCount(me.is_admin);
  };

  const handleLogout = () => {
    clearStoredToken();
    setClient(null);
    setTab("memories");
  };

  if (checkingAuth) {
    return (
      <div className="login-wrapper">
        <div className="card meta-line">正在连接 MnemoCore...</div>
      </div>
    );
  }

  if (!client) {
    return <TokenLogin onAuthenticated={handleAuthenticated} initialError={authError} />;
  }

  const allNavItems: Array<{ id: Tab; label: string; badge?: number; adminOnly?: boolean }> = [
    { id: "memories", label: "记忆库" },
    { id: "inbox", label: "收件箱", badge: inboxCount, adminOnly: true },
    { id: "clients", label: "客户端", adminOnly: true },
    { id: "system", label: "系统" },
  ];
  const navItems = allNavItems.filter((item) => !item.adminOnly || client.is_admin);

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <img src="/icons/icon-192.png" alt="MnemoCore" />
          <div>
            <div className="brand-title">MnemoCore</div>
            <div className="brand-sub">本地永久记忆中枢</div>
          </div>
        </div>

        <nav className="nav-list" aria-label="主导航">
          {navItems.map((item) => (
            <button
              key={item.id}
              type="button"
              className="nav-btn"
              aria-current={tab === item.id ? "page" : undefined}
              onClick={() => setTab(item.id)}
            >
              <span>{item.label}</span>
              {item.badge !== undefined && item.badge > 0 ? (
                <span className="badge badge-warn">{item.badge}</span>
              ) : null}
            </button>
          ))}
        </nav>

        <div className="sidebar-footer">
          <div>
            当前身份：<strong>{client.name}</strong>
          </div>
          <div className="row">
            {client.can_read_dev && <span className="badge badge-dev">dev</span>}
            {client.can_read_personal && <span className="badge badge-personal">personal</span>}
          </div>
          <button type="button" className="btn btn-sm" onClick={handleLogout}>
            切换 Token
          </button>
        </div>
      </aside>

      <main className="main-content">
        {tab === "memories" && (
          <MemoriesView
            client={client}
            onNotify={notify}
            onInboxChanged={() => void refreshInboxCount(client.is_admin)}
          />
        )}
        {tab === "inbox" && client.is_admin && (
          <InboxView onNotify={notify} onCountChanged={setInboxCount} />
        )}
        {tab === "clients" && client.is_admin && (
          <ClientsView currentClientId={client.id} onNotify={notify} />
        )}
        {tab === "system" && <SystemView isAdmin={client.is_admin} onNotify={notify} />}
      </main>

      <nav className="mobile-nav" aria-label="移动端导航">
        {navItems.map((item) => (
          <button
            key={item.id}
            type="button"
            aria-current={tab === item.id ? "page" : undefined}
            onClick={() => setTab(item.id)}
          >
            <span>
              {item.label}
              {item.badge ? ` (${item.badge})` : ""}
            </span>
          </button>
        ))}
      </nav>

      {toast && (
        <div className="toast" role="status" aria-live="polite">
          {toast}
        </div>
      )}
    </div>
  );
}
