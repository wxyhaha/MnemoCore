import {
  DeleteOutlined,
  ExclamationCircleFilled,
  PlusOutlined,
} from "@ant-design/icons";
import {
  App as AntdApp,
  Button,
  Card,
  Checkbox,
  Col,
  Form,
  Input,
  Modal,
  Row,
  Space,
  Spin,
  Switch,
  Tag,
  Typography,
} from "antd";
import { useCallback, useEffect, useState } from "react";
import { api, type ClientCreated, type ClientInfo } from "../api/client";

interface ClientsViewProps {
  currentClientId: string;
}

export function ClientsView({ currentClientId }: ClientsViewProps) {
  const { message, modal } = AntdApp.useApp();

  const [clients, setClients] = useState<ClientInfo[]>([]);
  const [loading, setLoading] = useState(true);
  const [createOpen, setCreateOpen] = useState(false);
  const [createdResult, setCreatedResult] = useState<ClientCreated | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [form] = Form.useForm();

  const loadClients = useCallback(async () => {
    setLoading(true);
    try {
      setClients(await api.listClients());
    } catch (err) {
      message.error(err instanceof Error ? err.message : "加载客户端列表失败");
    } finally {
      setLoading(false);
    }
  }, [message]);

  useEffect(() => {
    void loadClients();
  }, [loadClients]);

  const handleCreate = async (values: {
    name: string;
    can_read_dev: boolean;
    can_write_dev: boolean;
    auto_approve_dev: boolean;
    can_read_personal: boolean;
    can_write_personal: boolean;
    auto_approve_personal: boolean;
    is_admin: boolean;
  }) => {
    setSubmitting(true);
    try {
      const res = await api.createClient({
        name: values.name.trim(),
        can_read_dev: values.can_read_dev,
        can_write_dev: values.can_write_dev,
        can_read_personal: values.can_read_personal,
        can_write_personal: values.can_write_personal,
        auto_approve_dev: values.auto_approve_dev,
        auto_approve_personal: values.auto_approve_personal,
        is_admin: values.is_admin,
      });
      setCreatedResult(res);
      setCreateOpen(false);
      form.resetFields();
      await loadClients();
    } catch (err) {
      message.error(err instanceof Error ? err.message : "创建客户端失败");
    } finally {
      setSubmitting(false);
    }
  };

  const toggleActive = async (c: ClientInfo, checked: boolean) => {
    try {
      await api.updateClient(c.id, { is_active: checked });
      message.success(checked ? `已启用 ${c.name}` : `已禁用 ${c.name}`);
      await loadClients();
    } catch (err) {
      message.error(err instanceof Error ? err.message : "更新失败");
    }
  };

  const confirmDelete = (c: ClientInfo) => {
    modal.confirm({
      title: `确认删除客户端「${c.name}」？`,
      icon: <ExclamationCircleFilled />,
      content: "删除后该客户端持有的 Token 将立即永久失效。",
      okText: "确认删除",
      okType: "danger",
      cancelText: "取消",
      autoFocusButton: "cancel",
      onOk: async () => {
        await api.deleteClient(c.id);
        message.success(`已删除客户端 ${c.name}`);
        await loadClients();
      },
    });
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
    <Space direction="vertical" size="middle" style={{ width: "100%" }}>
      <Row justify="space-between" align="middle" gutter={[12, 12]}>
        <Col>
          <Typography.Title level={3} style={{ margin: 0 }}>
            接入客户端与空间权限
          </Typography.Title>
          <Typography.Text type="secondary">
            为 Antigravity、DeepSeek Harness、浏览器插件或手机端单独签发 Token，精确控制 dev / personal 可见性
          </Typography.Text>
        </Col>
        <Col>
          <Button
            type="primary"
            icon={<PlusOutlined />}
            onClick={() => {
              form.setFieldsValue({
                can_read_dev: true,
                can_write_dev: true,
                auto_approve_dev: true,
                can_read_personal: false,
                can_write_personal: false,
                auto_approve_personal: false,
                is_admin: false,
              });
              setCreateOpen(true);
            }}
          >
            创建客户端 Token
          </Button>
        </Col>
      </Row>

      {loading ? (
        <Card style={{ textAlign: "center", padding: 32 }}>
          <Spin tip="加载客户端列表中..." />
        </Card>
      ) : (
        <Space direction="vertical" size="small" style={{ width: "100%" }}>
          {clients.map((c) => (
            <Card key={c.id} size="small">
              <Row justify="space-between" align="middle" gutter={[12, 12]}>
                <Col>
                  <Space wrap>
                    <Typography.Text strong>{c.name}</Typography.Text>
                    {c.is_admin && <Tag color="gold">admin</Tag>}
                    <Tag color={c.is_active ? "green" : "default"}>
                      {c.is_active ? "active" : "disabled"}
                    </Tag>
                    <Tag color={c.can_read_dev || c.can_write_dev ? "blue" : "default"}>
                      dev: {c.can_read_dev ? "R" : "-"}/{c.can_write_dev ? "W" : "-"}
                      {c.auto_approve_dev ? " (直通)" : " (审核)"}
                    </Tag>
                    <Tag color={c.can_read_personal || c.can_write_personal ? "purple" : "default"}>
                      personal: {c.can_read_personal ? "R" : "-"}/{c.can_write_personal ? "W" : "-"}
                      {c.auto_approve_personal ? " (直通)" : " (收件箱)"}
                    </Tag>
                  </Space>
                </Col>
                <Col>
                  {c.id !== currentClientId && (
                    <Space>
                      <Switch
                        checked={c.is_active}
                        checkedChildren="启用"
                        unCheckedChildren="禁用"
                        onChange={(checked) => void toggleActive(c, checked)}
                      />
                      <Button
                        size="small"
                        danger
                        icon={<DeleteOutlined />}
                        onClick={() => confirmDelete(c)}
                      >
                        删除
                      </Button>
                    </Space>
                  )}
                </Col>
              </Row>
            </Card>
          ))}
        </Space>
      )}

      <Modal
        open={createOpen}
        title="新建客户端 Token"
        onCancel={() => setCreateOpen(false)}
        onOk={() => form.submit()}
        okText="签发 Token"
        cancelText="取消"
        confirmLoading={submitting}
      >
        <Form form={form} layout="vertical" onFinish={handleCreate}>
          <Form.Item
            name="name"
            label="客户端名称"
            rules={[{ required: true, message: "请输入客户端名称" }]}
          >
            <Input placeholder="例如：cursor-dev / edge-extension / my-phone" />
          </Form.Item>

          <Card size="small" title="dev 空间权限（工作开发）" style={{ marginBottom: 12 }}>
            <Space wrap>
              <Form.Item name="can_read_dev" valuePropName="checked" noStyle>
                <Checkbox>允许读取</Checkbox>
              </Form.Item>
              <Form.Item name="can_write_dev" valuePropName="checked" noStyle>
                <Checkbox>允许写入</Checkbox>
              </Form.Item>
              <Form.Item name="auto_approve_dev" valuePropName="checked" noStyle>
                <Checkbox>自动生效</Checkbox>
              </Form.Item>
            </Space>
          </Card>

          <Card size="small" title="personal 空间权限（私人生活）" style={{ marginBottom: 12 }}>
            <Space wrap>
              <Form.Item name="can_read_personal" valuePropName="checked" noStyle>
                <Checkbox>允许读取</Checkbox>
              </Form.Item>
              <Form.Item name="can_write_personal" valuePropName="checked" noStyle>
                <Checkbox>允许写入</Checkbox>
              </Form.Item>
              <Form.Item name="auto_approve_personal" valuePropName="checked" noStyle>
                <Checkbox>跳过收件箱</Checkbox>
              </Form.Item>
            </Space>
          </Card>

          <Form.Item name="is_admin" valuePropName="checked" style={{ marginBottom: 0 }}>
            <Checkbox>授予管理员权限（仅限本人管理设备）</Checkbox>
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        open={Boolean(createdResult)}
        title="客户端 Token 已生成（仅展示一次）"
        onCancel={() => setCreatedResult(null)}
        footer={
          <Button type="primary" onClick={() => setCreatedResult(null)}>
            完成
          </Button>
        }
      >
        {createdResult && (
          <Space direction="vertical" style={{ width: "100%" }}>
            <Typography.Text>
              客户端 <Typography.Text strong>{createdResult.client.name}</Typography.Text> 的 Bearer Token：
            </Typography.Text>
            <Typography.Paragraph copyable code style={{ marginBottom: 8 }}>
              {createdResult.token}
            </Typography.Paragraph>

            <Typography.Text type="secondary">
              MCP 配置片段（可直接贴入 Antigravity / Cursor / Claude Desktop）：
            </Typography.Text>
            <Typography.Paragraph copyable style={{ marginBottom: 0 }}>
              <pre style={{ margin: 0, overflowX: "auto", fontSize: 12 }}>{mcpSnippet}</pre>
            </Typography.Paragraph>
          </Space>
        )}
      </Modal>
    </Space>
  );
}
