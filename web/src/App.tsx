import {
  DatabaseOutlined,
  InboxOutlined,
  KeyOutlined,
  LogoutOutlined,
  SettingOutlined,
} from "@ant-design/icons";
import {
  App as AntdApp,
  Badge,
  Button,
  ConfigProvider,
  Layout,
  Menu,
  Space,
  Spin,
  Tag,
  Typography,
  theme,
} from "antd";
import zhCN from "antd/locale/zh_CN";
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { api, clearStoredToken, getStoredToken, type ClientInfo } from "./api/client";
import { ClientsView } from "./components/ClientsView";
import { InboxView } from "./components/InboxView";
import { MemoriesView } from "./components/MemoriesView";
import { SystemView } from "./components/SystemView";
import { TokenLogin } from "./components/TokenLogin";

type Tab = "memories" | "inbox" | "clients" | "system";

function usePrefersDark(): boolean {
  const [isDark, setIsDark] = useState(() =>
    typeof window !== "undefined"
      ? window.matchMedia("(prefers-color-scheme: dark)").matches
      : true
  );

  useEffect(() => {
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const onChange = (e: MediaQueryListEvent) => setIsDark(e.matches);
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);

  return isDark;
}

export function App() {
  const isDark = usePrefersDark();

  const [client, setClient] = useState<ClientInfo | null>(null);
  const [checkingAuth, setCheckingAuth] = useState(true);
  const [authError, setAuthError] = useState("");
  const [tab, setTab] = useState<Tab>("memories");
  const [inboxCount, setInboxCount] = useState(0);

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

  const navItems: Array<{ key: Tab; icon: ReactNode; label: ReactNode; adminOnly?: boolean }> = [
    { key: "memories", icon: <DatabaseOutlined />, label: "记忆库" },
    {
      key: "inbox",
      icon: <InboxOutlined />,
      label: (
        <Space size={6}>
          <span>收件箱</span>
          {inboxCount > 0 && <Badge count={inboxCount} size="small" />}
        </Space>
      ),
      adminOnly: true,
    },
    { key: "clients", icon: <KeyOutlined />, label: "客户端", adminOnly: true },
    { key: "system", icon: <SettingOutlined />, label: "系统" },
  ];

  const visibleNavItems = navItems.filter((item) => !item.adminOnly || client?.is_admin);

  return (
    <ConfigProvider
      locale={zhCN}
      theme={{
        algorithm: isDark ? theme.darkAlgorithm : theme.defaultAlgorithm,
        token: {
          colorPrimary: "#4f46e5",
          borderRadius: 10,
        },
      }}
    >
      <AntdApp>
        {checkingAuth ? (
          <div style={{ minHeight: "100dvh", display: "grid", placeItems: "center" }}>
            <Spin size="large" tip="正在连接 MnemoCore..." />
          </div>
        ) : !client ? (
          <TokenLogin onAuthenticated={handleAuthenticated} initialError={authError} />
        ) : (
          <Layout style={{ minHeight: "100dvh" }}>
            <Layout.Sider
              className="mc-sider"
              width={236}
              theme={isDark ? "dark" : "light"}
              style={{
                borderInlineEnd: "1px solid rgba(128,128,128,0.16)",
                position: "sticky",
                top: 0,
                height: "100dvh",
              }}
            >
              <div style={{ display: "flex", flexDirection: "column", height: "100%", padding: 14 }}>
                <Space align="center" size={10} style={{ padding: "4px 6px 16px" }}>
                  <img
                    src="/icons/icon-192.png"
                    alt="MnemoCore"
                    style={{ width: 34, height: 34, borderRadius: 8 }}
                  />
                  <div>
                    <Typography.Text strong style={{ fontSize: 16, display: "block" }}>
                      MnemoCore
                    </Typography.Text>
                    <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                      本地永久记忆中枢
                    </Typography.Text>
                  </div>
                </Space>

                <Menu
                  mode="inline"
                  selectedKeys={[tab]}
                  onClick={(info) => setTab(info.key as Tab)}
                  items={visibleNavItems.map(({ key, icon, label }) => ({ key, icon, label }))}
                  style={{ borderInlineEnd: "none", flex: 1, background: "transparent" }}
                />

                <Space
                  direction="vertical"
                  size={8}
                  style={{
                    paddingTop: 12,
                    borderTop: "1px solid rgba(128,128,128,0.16)",
                  }}
                >
                  <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                    当前身份：<Typography.Text strong>{client.name}</Typography.Text>
                  </Typography.Text>
                  <Space size={4}>
                    {client.can_read_dev && <Tag color="blue">dev</Tag>}
                    {client.can_read_personal && <Tag color="purple">personal</Tag>}
                  </Space>
                  <Button block size="small" icon={<LogoutOutlined />} onClick={handleLogout}>
                    切换 Token
                  </Button>
                </Space>
              </div>
            </Layout.Sider>

            <Layout.Content
              className="mc-main-content"
              style={{ padding: "24px 28px 48px", maxWidth: 1120, width: "100%", marginInline: "auto" }}
            >
              {tab === "memories" && (
                <MemoriesView
                  client={client}
                  onInboxChanged={() => void refreshInboxCount(client.is_admin)}
                />
              )}
              {tab === "inbox" && client.is_admin && (
                <InboxView onCountChanged={setInboxCount} />
              )}
              {tab === "clients" && client.is_admin && (
                <ClientsView currentClientId={client.id} />
              )}
              {tab === "system" && <SystemView isAdmin={client.is_admin} />}
            </Layout.Content>

            <div className="mc-mobile-nav">
              <Menu
                mode="horizontal"
                selectedKeys={[tab]}
                onClick={(info) => setTab(info.key as Tab)}
                items={visibleNavItems.map(({ key, icon, label }) => ({ key, icon, label }))}
                style={{ width: "100%", justifyContent: "space-around", borderBottom: "none" }}
              />
            </div>
          </Layout>
        )}
      </AntdApp>
    </ConfigProvider>
  );
}
