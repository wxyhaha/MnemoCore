import {
  ExclamationCircleFilled,
  HistoryOutlined,
  RollbackOutlined,
  UserOutlined,
} from "@ant-design/icons";
import {
  App as AntdApp,
  Button,
  Card,
  Col,
  Empty,
  Modal,
  Row,
  Segmented,
  Space,
  Spin,
  Tag,
  Timeline,
  Typography,
} from "antd";
import { useMemo, useState } from "react";
import { api, type MemoryItem, type MemoryVersion } from "../api/client";

interface VersionHistoryModalProps {
  memory: MemoryItem | null;
  versions: MemoryVersion[];
  loading: boolean;
  onClose: () => void;
  onRestored: () => Promise<void> | void;
}

type DiffOp = { type: "equal" | "add" | "remove"; text: string };

const ACTION_META: Record<
  string,
  { label: string; tagColor: string; dotColor: string }
> = {
  create: { label: "初始创建", tagColor: "green", dotColor: "green" },
  update: { label: "编辑修订", tagColor: "blue", dotColor: "blue" },
  merge: { label: "融合更新", tagColor: "purple", dotColor: "purple" },
  supersede: { label: "版本替代", tagColor: "orange", dotColor: "orange" },
  approve: { label: "审批通过", tagColor: "cyan", dotColor: "cyan" },
  reject: { label: "审批拒绝", tagColor: "red", dotColor: "red" },
  archive: { label: "归档", tagColor: "default", dotColor: "gray" },
  restore: { label: "版本恢复", tagColor: "geekblue", dotColor: "blue" },
};

const REASON_LABELS: Record<string, string> = {
  auto_approved: "自动入库",
  queued_for_review: "进入收件箱待审",
  pinned_by_user: "用户点击置顶",
  unpinned_by_user: "用户取消置顶",
  batch_pin: "批量置顶",
  batch_unpin: "批量取消置顶",
  approved_by_user: "用户审批通过",
  rejected_by_user: "用户审批拒绝",
  batch_approve: "批量审批通过",
  batch_reject: "批量审批拒绝",
  llm_merge: "智能融合更新",
  llm_supersede: "智能替代更新",
};

const CATEGORY_LABELS: Record<string, string> = {
  profile: "画像 / 偏好",
  episodic: "情景 / 事件",
  procedural: "流程 / 规范",
};

const STATUS_LABELS: Record<string, string> = {
  active: "已生效",
  pending_review: "待审核",
  superseded: "已被替代",
  archived: "已归档",
};

const FIELD_LABELS: Record<string, string> = {
  category: "分类",
  project: "项目",
  tags: "标签",
  status: "状态",
  importance: "重要度",
  pinned: "置顶",
};

function tokenizeText(text: string): string[] {
  return text.match(/[\u4e00-\u9fff]|[^\u4e00-\u9fff\s]+|\s+/g) ?? [];
}

function computeDiff(prevText: string, nextText: string): DiffOp[] {
  const a = tokenizeText(prevText);
  const b = tokenizeText(nextText);
  if (a.length * b.length > 250000) {
    return [
      { type: "remove", text: prevText },
      { type: "add", text: nextText },
    ];
  }

  const m = a.length;
  const n = b.length;
  const dp: Uint16Array[] = Array.from({ length: m + 1 }, () => new Uint16Array(n + 1));

  for (let i = m - 1; i >= 0; i--) {
    for (let j = n - 1; j >= 0; j--) {
      if (a[i] === b[j]) {
        dp[i][j] = dp[i + 1][j + 1] + 1;
      } else {
        dp[i][j] = dp[i + 1][j] >= dp[i][j + 1] ? dp[i + 1][j] : dp[i][j + 1];
      }
    }
  }

  const ops: DiffOp[] = [];
  let i = 0;
  let j = 0;
  const pushOp = (type: DiffOp["type"], token: string) => {
    const last = ops[ops.length - 1];
    if (last && last.type === type) {
      last.text += token;
    } else {
      ops.push({ type, text: token });
    }
  };

  while (i < m && j < n) {
    if (a[i] === b[j]) {
      pushOp("equal", a[i]);
      i++;
      j++;
    } else if (dp[i + 1][j] >= dp[i][j + 1]) {
      pushOp("remove", a[i]);
      i++;
    } else {
      pushOp("add", b[j]);
      j++;
    }
  }
  while (i < m) {
    pushOp("remove", a[i++]);
  }
  while (j < n) {
    pushOp("add", b[j++]);
  }
  return ops;
}

function formatFieldValue(field: string, value: unknown): string {
  if (field === "pinned") return value ? "是" : "否";
  if (field === "category" && typeof value === "string") {
    return CATEGORY_LABELS[value] ?? value;
  }
  if (field === "status" && typeof value === "string") {
    return STATUS_LABELS[value] ?? value;
  }
  if (Array.isArray(value)) return value.length > 0 ? value.join(", ") : "无";
  if (value === null || value === undefined || value === "") return "无";
  return String(value);
}

export function VersionHistoryModal({
  memory,
  versions,
  loading,
  onClose,
  onRestored,
}: VersionHistoryModalProps) {
  const { message, modal } = AntdApp.useApp();
  const [viewMode, setViewMode] = useState<"diff" | "split">("diff");
  const [sortOrder, setSortOrder] = useState<"desc" | "asc">("desc");
  const [restoringId, setRestoringId] = useState<string | null>(null);

  const orderedVersions = useMemo(() => {
    if (sortOrder === "desc") return versions;
    return [...versions].reverse();
  }, [versions, sortOrder]);

  const handleRestore = (version: MemoryVersion) => {
    if (!memory) return;
    modal.confirm({
      title: "确认恢复到此历史版本？",
      icon: <ExclamationCircleFilled style={{ color: "#1677ff" }} />,
      content: (
        <Space direction="vertical" size={6} style={{ width: "100%" }}>
          <Typography.Text>
            将把当前记忆正文替换为{" "}
            <Typography.Text strong>
              {new Date(version.created_at).toLocaleString("zh-CN")}
            </Typography.Text>{" "}
            的版本内容，并自动新增一条「版本恢复」记录。
          </Typography.Text>
          <Typography.Paragraph
            type="secondary"
            ellipsis={{ rows: 3 }}
            style={{
              margin: 0,
              padding: "6px 10px",
              borderRadius: 6,
              background: "rgba(128,128,128,0.08)",
            }}
          >
            {version.new_content}
          </Typography.Paragraph>
        </Space>
      ),
      okText: "确认恢复",
      cancelText: "取消",
      autoFocusButton: "cancel",
      onOk: async () => {
        setRestoringId(version.id);
        try {
          await api.restoreVersion(memory.id, version.id);
          message.success("已恢复到选定版本");
          await onRestored();
        } catch (err) {
          message.error(err instanceof Error ? err.message : "恢复失败");
        } finally {
          setRestoringId(null);
        }
      },
    });
  };

  return (
    <Modal
      open={Boolean(memory)}
      width={780}
      title={
        <Space>
          <HistoryOutlined />
          <span>记忆修改历史</span>
          {versions.length > 0 && <Tag>{versions.length} 条记录</Tag>}
        </Space>
      }
      onCancel={onClose}
      footer={
        <Button type="primary" onClick={onClose}>
          关闭
        </Button>
      }
    >
      {loading ? (
        <div style={{ textAlign: "center", padding: 32 }}>
          <Spin />
        </div>
      ) : versions.length === 0 ? (
        <Empty description="暂无版本记录" />
      ) : (
        <Space direction="vertical" size="middle" style={{ width: "100%" }}>
          <div
            style={{
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
              flexWrap: "wrap",
              gap: 8,
            }}
          >
            <Segmented
              size="small"
              value={viewMode}
              onChange={(val) => setViewMode(val as "diff" | "split")}
              options={[
                { label: "差异高亮", value: "diff" },
                { label: "修改前后对照", value: "split" },
              ]}
            />
            <Segmented
              size="small"
              value={sortOrder}
              onChange={(val) => setSortOrder(val as "desc" | "asc")}
              options={[
                { label: "最新优先", value: "desc" },
                { label: "从创建到最新", value: "asc" },
              ]}
            />
          </div>

          <Timeline
            style={{ marginTop: 8, maxHeight: "62vh", overflowY: "auto", paddingRight: 6 }}
            items={orderedVersions.map((v, idx) => {
              const meta = ACTION_META[v.action] ?? {
                label: v.action,
                tagColor: "default",
                dotColor: "gray",
              };
              const reasonText = v.reason ? REASON_LABELS[v.reason] ?? v.reason : null;
              const isContentUnchanged =
                v.prev_content !== null && v.prev_content === v.new_content;
              const canRestore = Boolean(memory && v.new_content !== memory.content);
              const changeEntries = v.changes ? Object.entries(v.changes) : [];
              const stepNumber =
                sortOrder === "desc" ? orderedVersions.length - idx : idx + 1;

              return {
                color: meta.dotColor,
                children: (
                  <Card size="small" style={{ marginBottom: 4 }}>
                    <Space direction="vertical" size={8} style={{ width: "100%" }}>
                      <div
                        style={{
                          display: "flex",
                          justifyContent: "space-between",
                          alignItems: "center",
                          flexWrap: "wrap",
                          gap: 8,
                        }}
                      >
                        <Space size={6} wrap>
                          <Tag color={meta.tagColor} style={{ marginInlineEnd: 0 }}>
                            #{stepNumber} {meta.label}
                          </Tag>
                          {v.actor && (
                            <Tag icon={<UserOutlined />} style={{ marginInlineEnd: 0 }}>
                              {v.actor}
                            </Tag>
                          )}
                          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                            {new Date(v.created_at).toLocaleString("zh-CN")}
                          </Typography.Text>
                        </Space>
                        {canRestore && (
                          <Button
                            size="small"
                            type="link"
                            icon={<RollbackOutlined />}
                            loading={restoringId === v.id}
                            onClick={() => handleRestore(v)}
                            style={{ paddingInline: 4 }}
                          >
                            恢复此版本
                          </Button>
                        )}
                      </div>

                      {reasonText && (
                        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                          原因：{reasonText}
                        </Typography.Text>
                      )}

                      {v.prev_content === null ? (
                        <div
                          style={{
                            padding: "8px 10px",
                            borderRadius: 6,
                            background: "rgba(82, 196, 26, 0.08)",
                            border: "1px solid rgba(82, 196, 26, 0.25)",
                            whiteSpace: "pre-wrap",
                            wordBreak: "break-word",
                          }}
                        >
                          {v.new_content}
                        </div>
                      ) : isContentUnchanged ? (
                        <Typography.Text type="secondary" italic style={{ fontSize: 12 }}>
                          {changeEntries.length === 0 && !v.actor
                            ? "正文内容未变更（早期记录未保存属性变更明细）"
                            : "正文内容未变更"}
                        </Typography.Text>
                      ) : viewMode === "diff" ? (
                        <div
                          style={{
                            padding: "8px 10px",
                            borderRadius: 6,
                            background: "rgba(128, 128, 128, 0.06)",
                            border: "1px solid rgba(128, 128, 128, 0.18)",
                            whiteSpace: "pre-wrap",
                            wordBreak: "break-word",
                            lineHeight: 1.7,
                          }}
                        >
                          {computeDiff(v.prev_content, v.new_content).map((op, opIdx) => {
                            if (op.type === "remove") {
                              return (
                                <span
                                  key={opIdx}
                                  style={{
                                    backgroundColor: "rgba(255, 77, 79, 0.18)",
                                    color: "#cf1322",
                                    textDecoration: "line-through",
                                    borderRadius: 3,
                                    padding: "0 2px",
                                  }}
                                >
                                  {op.text}
                                </span>
                              );
                            }
                            if (op.type === "add") {
                              return (
                                <span
                                  key={opIdx}
                                  style={{
                                    backgroundColor: "rgba(82, 196, 26, 0.2)",
                                    color: "#389e0d",
                                    borderRadius: 3,
                                    padding: "0 2px",
                                  }}
                                >
                                  {op.text}
                                </span>
                              );
                            }
                            return <span key={opIdx}>{op.text}</span>;
                          })}
                        </div>
                      ) : (
                        <Row gutter={[8, 8]}>
                          <Col xs={24} md={12}>
                            <div
                              style={{
                                padding: "8px 10px",
                                borderRadius: 6,
                                background: "rgba(255, 77, 79, 0.06)",
                                border: "1px solid rgba(255, 77, 79, 0.22)",
                                height: "100%",
                              }}
                            >
                              <Typography.Text
                                type="secondary"
                                style={{ fontSize: 11, display: "block", marginBottom: 4 }}
                              >
                                修改前
                              </Typography.Text>
                              <div style={{ whiteSpace: "pre-wrap", wordBreak: "break-word" }}>
                                {v.prev_content}
                              </div>
                            </div>
                          </Col>
                          <Col xs={24} md={12}>
                            <div
                              style={{
                                padding: "8px 10px",
                                borderRadius: 6,
                                background: "rgba(82, 196, 26, 0.06)",
                                border: "1px solid rgba(82, 196, 26, 0.22)",
                                height: "100%",
                              }}
                            >
                              <Typography.Text
                                type="secondary"
                                style={{ fontSize: 11, display: "block", marginBottom: 4 }}
                              >
                                修改后
                              </Typography.Text>
                              <div style={{ whiteSpace: "pre-wrap", wordBreak: "break-word" }}>
                                {v.new_content}
                              </div>
                            </div>
                          </Col>
                        </Row>
                      )}

                      {changeEntries.length > 0 && (
                        <Space size={[6, 6]} wrap>
                          {changeEntries.map(([field, diff]) => (
                            <Tag key={field} style={{ marginInlineEnd: 0, fontSize: 12 }}>
                              {FIELD_LABELS[field] ?? field}:{" "}
                              {formatFieldValue(field, diff.old)} →{" "}
                              {formatFieldValue(field, diff.new)}
                            </Tag>
                          ))}
                        </Space>
                      )}
                    </Space>
                  </Card>
                ),
              };
            })}
          />
        </Space>
      )}
    </Modal>
  );
}
