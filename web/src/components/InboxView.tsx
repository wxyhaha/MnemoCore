import {
  CheckOutlined,
  CloseOutlined,
  ExclamationCircleFilled,
  ReloadOutlined,
} from "@ant-design/icons";
import {
  App as AntdApp,
  Button,
  Card,
  Checkbox,
  Col,
  Empty,
  Input,
  Row,
  Select,
  Space,
  Spin,
  Tag,
  Typography,
} from "antd";
import { useCallback, useEffect, useState } from "react";
import { api, type MemoryItem, type Space as MemorySpace } from "../api/client";

interface InboxViewProps {
  onCountChanged: (count: number) => void;
}

export function InboxView({ onCountChanged }: InboxViewProps) {
  const { message, modal } = AntdApp.useApp();

  const [items, setItems] = useState<MemoryItem[]>([]);
  const [edits, setEdits] = useState<Record<string, string>>({});
  const [reasons, setReasons] = useState<Record<string, string>>({});
  const [spaceFilter, setSpaceFilter] = useState<MemorySpace | "">("");
  const [loading, setLoading] = useState(true);
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());

  const loadInbox = useCallback(async () => {
    setLoading(true);
    try {
      const list = await api.listInbox(spaceFilter);
      setItems(list);
      onCountChanged(list.length);
      setSelectedIds(new Set());
      const nextEdits: Record<string, string> = {};
      for (const item of list) {
        nextEdits[item.id] = item.content;
      }
      setEdits(nextEdits);
    } catch (err) {
      message.error(err instanceof Error ? err.message : "加载收件箱失败");
    } finally {
      setLoading(false);
    }
  }, [spaceFilter, message, onCountChanged]);

  useEffect(() => {
    void loadInbox();
  }, [loadInbox]);

  const handleApprove = async (item: MemoryItem) => {
    try {
      const edited = edits[item.id]?.trim();
      const changed = edited && edited !== item.content ? edited : undefined;
      await api.approveInbox(item.id, changed, reasons[item.id]?.trim());
      message.success("已批准并写入检索索引");
      await loadInbox();
    } catch (err) {
      message.error(err instanceof Error ? err.message : "批准失败");
    }
  };

  const confirmRejectSingle = (item: MemoryItem) => {
    modal.confirm({
      title: "确认拒绝并归档这条记忆？",
      icon: <ExclamationCircleFilled />,
      content: (
        <div>
          <Typography.Paragraph type="secondary" style={{ marginBottom: 8 }}>
            拒绝后将标记为归档，不会进入检索索引：
          </Typography.Paragraph>
          <Card size="small">
            <Typography.Text>
              {item.content.length > 160 ? `${item.content.slice(0, 160)}...` : item.content}
            </Typography.Text>
          </Card>
        </div>
      ),
      okText: "确认拒绝归档",
      okType: "danger",
      cancelText: "取消",
      autoFocusButton: "cancel",
      onOk: async () => {
        await api.rejectInbox(item.id, reasons[item.id]?.trim());
        message.success("已拒绝并归档");
        await loadInbox();
      },
    });
  };

  const toggleSelect = (id: string, checked: boolean) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (checked) next.add(id);
      else next.delete(id);
      return next;
    });
  };

  const allSelected = items.length > 0 && items.every((i) => selectedIds.has(i.id));

  const runBatchInbox = async (action: "approve" | "reject") => {
    const ids = Array.from(selectedIds);
    if (!ids.length) return;
    try {
      const res = await api.batchInbox(action, ids, `batch_${action}`);
      message.success(
        action === "approve"
          ? `已批量批准入库 ${res.processed} 条`
          : `已批量拒绝归档 ${res.processed} 条`
      );
      await loadInbox();
    } catch (err) {
      message.error(err instanceof Error ? err.message : "批量操作失败");
    }
  };

  const confirmBatchReject = () => {
    modal.confirm({
      title: `确认批量拒绝并归档 ${selectedIds.size} 条记忆？`,
      icon: <ExclamationCircleFilled />,
      content: "拒绝后这些待审核记忆将归档，不会进入检索索引。",
      okText: `确认拒绝 (${selectedIds.size})`,
      okType: "danger",
      cancelText: "取消",
      autoFocusButton: "cancel",
      onOk: () => runBatchInbox("reject"),
    });
  };

  return (
    <Space direction="vertical" size="middle" style={{ width: "100%" }}>
      <Row justify="space-between" align="middle" gutter={[12, 12]}>
        <Col>
          <Typography.Title level={3} style={{ margin: 0 }}>
            待审核收件箱
          </Typography.Title>
          <Typography.Text type="secondary">
            所有 personal 空间写入与人工复核变更会先停留在收件箱，批准前对任何 AI 均不可见
          </Typography.Text>
        </Col>
        <Col>
          <Space>
            <Select
              style={{ width: 130 }}
              value={spaceFilter}
              onChange={(val) => setSpaceFilter(val)}
              options={[
                { value: "", label: "全部空间" },
                { value: "personal", label: "personal" },
                { value: "dev", label: "dev" },
              ]}
            />
            <Button icon={<ReloadOutlined />} onClick={() => void loadInbox()}>
              刷新
            </Button>
          </Space>
        </Col>
      </Row>

      {items.length > 0 && (
        <Card size="small">
          <Row justify="space-between" align="middle" gutter={[8, 8]}>
            <Col>
              <Space>
                <Checkbox
                  checked={allSelected}
                  indeterminate={selectedIds.size > 0 && !allSelected}
                  onChange={(e) =>
                    setSelectedIds(e.target.checked ? new Set(items.map((i) => i.id)) : new Set())
                  }
                >
                  全选 ({items.length})
                </Checkbox>
                {selectedIds.size > 0 && <Tag color="processing">已选 {selectedIds.size} 条</Tag>}
              </Space>
            </Col>
            {selectedIds.size > 0 && (
              <Col>
                <Space>
                  <Button
                    size="small"
                    danger
                    icon={<CloseOutlined />}
                    onClick={confirmBatchReject}
                  >
                    批量拒绝 ({selectedIds.size})
                  </Button>
                  <Button
                    size="small"
                    type="primary"
                    icon={<CheckOutlined />}
                    onClick={() => void runBatchInbox("approve")}
                  >
                    批量批准入库 ({selectedIds.size})
                  </Button>
                </Space>
              </Col>
            )}
          </Row>
        </Card>
      )}

      {loading ? (
        <Card style={{ textAlign: "center", padding: 32 }}>
          <Spin tip="加载收件箱中..." />
        </Card>
      ) : items.length === 0 ? (
        <Card>
          <Empty description="收件箱已清空，没有待审核的记忆" />
        </Card>
      ) : (
        <Space direction="vertical" size="small" style={{ width: "100%" }}>
          {items.map((item) => (
            <Card key={item.id} size="small">
              <Space direction="vertical" size="small" style={{ width: "100%" }}>
                <Row justify="space-between" align="middle" gutter={[8, 8]}>
                  <Col>
                    <Space wrap size={[6, 6]}>
                      <Checkbox
                        aria-label={`选择收件箱记忆 ${item.id}`}
                        checked={selectedIds.has(item.id)}
                        onChange={(e) => toggleSelect(item.id, e.target.checked)}
                      />
                      <Tag color={item.space === "dev" ? "blue" : "purple"}>{item.space}</Tag>
                      <Tag color="gold">pending_review</Tag>
                      <Tag>{item.category}</Tag>
                      {item.tags.map((t) => (
                        <Tag key={t} bordered={false}>
                          {t}
                        </Tag>
                      ))}
                    </Space>
                  </Col>
                  <Col>
                    <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                      来源 {item.source_client || "unknown"} ·{" "}
                      {new Date(item.created_at).toLocaleString("zh-CN")}
                    </Typography.Text>
                  </Col>
                </Row>

                <Input.TextArea
                  rows={3}
                  value={edits[item.id] ?? item.content}
                  onChange={(e) => setEdits((prev) => ({ ...prev, [item.id]: e.target.value }))}
                />

                <Row justify="space-between" align="middle" gutter={[8, 8]}>
                  <Col xs={24} sm={12}>
                    <Input
                      value={reasons[item.id] || ""}
                      onChange={(e) => setReasons((prev) => ({ ...prev, [item.id]: e.target.value }))}
                      placeholder="审核备注（可选）"
                    />
                  </Col>
                  <Col>
                    <Space>
                      <Button danger icon={<CloseOutlined />} onClick={() => confirmRejectSingle(item)}>
                        拒绝归档
                      </Button>
                      <Button
                        type="primary"
                        icon={<CheckOutlined />}
                        onClick={() => void handleApprove(item)}
                      >
                        批准入库
                      </Button>
                    </Space>
                  </Col>
                </Row>
              </Space>
            </Card>
          ))}
        </Space>
      )}
    </Space>
  );
}
