import { KeyOutlined, LockOutlined } from "@ant-design/icons";
import { Alert, Button, Card, Form, Input, Space, Typography } from "antd";
import { useState } from "react";
import { api, clearStoredToken, setStoredToken, type ClientInfo } from "../api/client";

interface TokenLoginProps {
  onAuthenticated: (client: ClientInfo) => void;
  initialError?: string;
}

export function TokenLogin({ onAuthenticated, initialError = "" }: TokenLoginProps) {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(initialError);

  const handleFinish = async (values: { token: string }) => {
    const cleaned = values.token.trim();
    if (!cleaned) return;
    setLoading(true);
    setError("");
    try {
      setStoredToken(cleaned);
      const client = await api.me();
      onAuthenticated(client);
    } catch (err) {
      clearStoredToken();
      setError(err instanceof Error ? err.message : "Token 验证失败，请检查是否正确。");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div
      style={{
        minHeight: "100dvh",
        display: "grid",
        placeItems: "center",
        padding: 20,
      }}
    >
      <Card style={{ width: "100%", maxWidth: 440 }}>
        <Space direction="vertical" size="large" style={{ width: "100%" }}>
          <Space align="center" size="middle">
            <img
              src="/icons/icon-192.png"
              alt="MnemoCore"
              style={{ width: 42, height: 42, borderRadius: 10 }}
            />
            <div>
              <Typography.Title level={4} style={{ margin: 0 }}>
                MnemoCore
              </Typography.Title>
              <Typography.Text type="secondary">本地离线永久记忆中枢</Typography.Text>
            </div>
          </Space>

          <Form layout="vertical" onFinish={handleFinish} requiredMark={false}>
            <Form.Item
              name="token"
              label="访问 Token（Bearer Token）"
              extra="可在 .env 的 MNEMOCORE_ADMIN_TOKEN 或首次启动终端日志中找到。"
              rules={[{ required: true, message: "请输入客户端或管理员 Token" }]}
            >
              <Input.Password
                size="large"
                prefix={<LockOutlined />}
                placeholder="mc_... 或 123456"
                autoComplete="current-password"
                autoFocus
                onChange={() => {
                  if (error) setError("");
                }}
              />
            </Form.Item>

            {error && (
              <Form.Item>
                <Alert type="error" showIcon message={error} />
              </Form.Item>
            )}

            <Form.Item style={{ marginBottom: 0 }}>
              <Button
                type="primary"
                htmlType="submit"
                size="large"
                block
                loading={loading}
                icon={<KeyOutlined />}
              >
                进入 MnemoCore
              </Button>
            </Form.Item>
          </Form>
        </Space>
      </Card>
    </div>
  );
}
