import {
  DeleteOutlined,
  EditOutlined,
  ExclamationCircleFilled,
  HistoryOutlined,
  PlusOutlined,
  PushpinFilled,
  PushpinOutlined,
  SearchOutlined,
} from "@ant-design/icons";
import {
  App as AntdApp,
  Button,
  Card,
  Checkbox,
  Col,
  Empty,
  Form,
  Input,
  Modal,
  Row,
  Segmented,
  Select,
  Space,
  Spin,
  Switch,
  Tag,
  Typography,
} from "antd";
import { useCallback, useEffect, useState } from "react";
import { VersionHistoryModal } from "./VersionHistoryModal";
import {
  api,
  type Category,
  type ClientInfo,
  type MemoryItem,
  type MemoryVersion,
  type SearchResultItem,
  type Space as SpaceType,
} from "../api/client";

interface MemoriesViewProps {
  client: ClientInfo;
  onInboxChanged: () => void;
}

export function MemoriesView({ client, onInboxChanged }: MemoriesViewProps) {
  const { message, modal } = AntdApp.useApp();

  const [memories, setMemories] = useState<MemoryItem[]>([]);
  const [searchResults, setSearchResults] = useState<SearchResultItem[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [query, setQuery] = useState("");
  const [spaceFilter, setSpaceFilter] = useState<SpaceType | "">("");
  const [categoryFilter, setCategoryFilter] = useState<Category | "">("");
  const [projectFilter, setProjectFilter] = useState("");

  // Batch selection
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());

  // Create / Smart Ingest modal
  const [createOpen, setCreateOpen] = useState(false);
  const [ingestMode, setIngestMode] = useState<"direct" | "smart">("direct");
  const [submitting, setSubmitting] = useState(false);
  const [createForm] = Form.useForm();

  // Edit modal
  const [editing, setEditing] = useState<MemoryItem | null>(null);
  const [editForm] = Form.useForm();

  // Version history modal
  const [historyTarget, setHistoryTarget] = useState<MemoryItem | null>(null);
  const [versions, setVersions] = useState<MemoryVersion[]>([]);
  const [versionsLoading, setVersionsLoading] = useState(false);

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
      message.error(err instanceof Error ? err.message : "加载记忆列表失败");
    } finally {
      setLoading(false);
    }
  }, [spaceFilter, categoryFilter, projectFilter, message]);

  useEffect(() => {
    if (!query.trim()) {
      setSearchResults(null);
      void loadMemories();
    }
  }, [loadMemories, query]);

  const handleSearch = async (value?: string) => {
    const q = (value ?? query).trim();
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
      message.error(err instanceof Error ? err.message : "检索失败");
    } finally {
      setLoading(false);
    }
  };

  const handleCreateSubmit = async (values: {
    content: string;
    space: SpaceType;
    category?: Category;
    project?: string;
    tags?: string;
    importance?: number;
    pinned?: boolean;
    async_mode?: boolean;
  }) => {
    setSubmitting(true);
    try {
      if (ingestMode === "smart") {
        const res = await api.ingestMemory({
          raw_text: values.content.trim(),
          space: values.space,
          project: values.project?.trim() || null,
          async_mode: Boolean(values.async_mode),
        });
        if (res.status === "queued_background") {
          message.success("已进入后台 LLM 提炼队列");
        } else if (res.status === "queued_for_review") {
          message.info(`提炼完成（${res.action}），已送入待审核收件箱`);
          onInboxChanged();
        } else if (res.status === "skipped") {
          message.warning(`已跳过（${res.reason || "重复或无实质信息"}）`);
        } else {
          message.success(`智能入库成功（${res.action}）`);
        }
      } else {
        const tags = (values.tags || "")
          .split(/[,，]/)
          .map((t) => t.trim())
          .filter(Boolean);
        const created = await api.createMemory({
          content: values.content.trim(),
          space: values.space,
          category: values.category || "episodic",
          project: values.project?.trim() || null,
          tags,
          importance: values.importance ?? 3,
          pinned: Boolean(values.pinned),
        });
        if (created.status === "pending_review") {
          message.info("已提交到待审核收件箱（personal 空间需确认后生效）");
          onInboxChanged();
        } else {
          message.success("记忆已保存并建立索引");
        }
      }
      setCreateOpen(false);
      createForm.resetFields();
      await loadMemories();
    } catch (err) {
      message.error(err instanceof Error ? err.message : "保存失败");
    } finally {
      setSubmitting(false);
    }
  };

  const openEdit = (mem: MemoryItem) => {
    setEditing(mem);
    editForm.setFieldsValue({
      content: mem.content,
      category: mem.category,
      project: mem.project || "",
      tags: mem.tags.join(", "),
      importance: mem.importance,
      reason: "",
    });
  };

  const handleEditSubmit = async (values: {
    content: string;
    category: Category;
    project?: string;
    tags?: string;
    importance: number;
    reason?: string;
  }) => {
    if (!editing) return;
    setSubmitting(true);
    try {
      const tags = (values.tags || "")
        .split(/[,，]/)
        .map((t) => t.trim())
        .filter(Boolean);
      await api.updateMemory(editing.id, {
        content: values.content.trim(),
        category: values.category,
        project: values.project?.trim() || null,
        tags,
        importance: values.importance,
        reason: values.reason?.trim() || null,
      });
      setEditing(null);
      message.success("记忆已更新并记录版本历史");
      if (searchResults && query.trim()) {
        await handleSearch(query);
      } else {
        await loadMemories();
      }
    } catch (err) {
      message.error(err instanceof Error ? err.message : "更新失败");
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
      message.success(updated.pinned ? "已置顶" : "已取消置顶");
    } catch (err) {
      message.error(err instanceof Error ? err.message : "操作失败");
    }
  };

  const confirmSingleDelete = (mem: MemoryItem) => {
    modal.confirm({
      title: "确认永久删除这条记忆？",
      icon: <ExclamationCircleFilled />,
      content: (
        <div>
          <Typography.Paragraph type="secondary" style={{ marginBottom: 8 }}>
            删除后将从记忆库与检索索引中永久移除，无法恢复：
          </Typography.Paragraph>
          <Card size="small">
            <Typography.Text>
              {mem.content.length > 160 ? `${mem.content.slice(0, 160)}...` : mem.content}
            </Typography.Text>
          </Card>
        </div>
      ),
      okText: "确认永久删除",
      okType: "danger",
      cancelText: "取消",
      autoFocusButton: "cancel",
      onOk: async () => {
        await api.deleteMemory(mem.id);
        setMemories((prev) => prev.filter((m) => m.id !== mem.id));
        if (searchResults) {
          setSearchResults((prev) => prev?.filter((r) => r.memory.id !== mem.id) ?? null);
        }
        setSelectedIds((prev) => {
          const next = new Set(prev);
          next.delete(mem.id);
          return next;
        });
        message.success("已删除记忆");
      },
    });
  };

  const openVersions = async (mem: MemoryItem) => {
    setHistoryTarget(mem);
    setVersions([]);
    setVersionsLoading(true);
    try {
      setVersions(await api.listVersions(mem.id));
    } catch (err) {
      message.error(err instanceof Error ? err.message : "加载历史版本失败");
    } finally {
      setVersionsLoading(false);
    }
  };

  const itemsToRender: Array<{ memory: MemoryItem; searchMeta?: SearchResultItem }> = searchResults
    ? searchResults.map((r) => ({ memory: r.memory, searchMeta: r }))
    : memories.map((m) => ({ memory: m }));

  const toggleSelect = (id: string, checked: boolean) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (checked) next.add(id);
      else next.delete(id);
      return next;
    });
  };

  const allVisibleSelected =
    itemsToRender.length > 0 && itemsToRender.every((item) => selectedIds.has(item.memory.id));

  const toggleSelectAll = (checked: boolean) => {
    if (checked) {
      setSelectedIds(new Set(itemsToRender.map((item) => item.memory.id)));
    } else {
      setSelectedIds(new Set());
    }
  };

  const runBatchAction = async (action: "delete" | "pin" | "unpin") => {
    const ids = Array.from(selectedIds);
    if (!ids.length) return;
    try {
      const res = await api.batchMemories(action, ids);
      const idSet = new Set(ids);
      if (action === "delete") {
        setMemories((prev) => prev.filter((m) => !idSet.has(m.id)));
        if (searchResults) {
          setSearchResults((prev) => prev?.filter((r) => !idSet.has(r.memory.id)) ?? null);
        }
        message.success(`已批量删除 ${res.processed} 条记忆`);
      } else {
        const pinnedVal = action === "pin";
        setMemories((prev) => prev.map((m) => (idSet.has(m.id) ? { ...m, pinned: pinnedVal } : m)));
        if (searchResults) {
          setSearchResults((prev) =>
            prev
              ? prev.map((r) =>
                  idSet.has(r.memory.id) ? { ...r, memory: { ...r.memory, pinned: pinnedVal } } : r
                )
              : null
          );
        }
        message.success(pinnedVal ? `已批量置顶 ${res.processed} 条` : `已批量取消置顶 ${res.processed} 条`);
      }
      setSelectedIds(new Set());
    } catch (err) {
      message.error(err instanceof Error ? err.message : "批量操作失败");
    }
  };

  const confirmBatchDelete = () => {
    modal.confirm({
      title: `确认批量删除 ${selectedIds.size} 条记忆？`,
      icon: <ExclamationCircleFilled />,
      content: "删除后将从记忆库与检索索引中永久移除，此操作无法撤销。",
      okText: `确认删除 (${selectedIds.size})`,
      okType: "danger",
      cancelText: "取消",
      autoFocusButton: "cancel",
      onOk: () => runBatchAction("delete"),
    });
  };

  return (
    <Space direction="vertical" size="middle" style={{ width: "100%" }}>
      <Row justify="space-between" align="middle" gutter={[12, 12]}>
        <Col>
          <Typography.Title level={3} style={{ margin: 0 }}>
            记忆库
          </Typography.Title>
          <Typography.Text type="secondary">
            BM25 + 向量混合检索，支持 dev（工作）与 personal（私人）双空间隔离
          </Typography.Text>
        </Col>
        <Col>
          {(client.can_write_dev || client.can_write_personal) && (
            <Button
              type="primary"
              icon={<PlusOutlined />}
              onClick={() => {
                createForm.setFieldsValue({
                  space: client.can_write_dev ? "dev" : "personal",
                  category: "episodic",
                  importance: 3,
                  pinned: false,
                  async_mode: false,
                });
                setCreateOpen(true);
              }}
            >
              新增 / 智能提炼
            </Button>
          )}
        </Col>
      </Row>

      <Card size="small">
        <Row gutter={[10, 10]} align="middle">
          <Col xs={24} md={11}>
            <Input.Search
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onSearch={(val) => void handleSearch(val)}
              placeholder="输入关键词或语义问题，如：SQLite 向量检索、硬件配置..."
              enterButton={
                <span>
                  <SearchOutlined /> 检索
                </span>
              }
              allowClear
            />
          </Col>
          <Col xs={12} md={4}>
            <Select
              style={{ width: "100%" }}
              value={spaceFilter}
              onChange={(val) => setSpaceFilter(val)}
              options={[
                { value: "", label: "全部可见空间" },
                ...(client.can_read_dev ? [{ value: "dev", label: "dev" }] : []),
                ...(client.can_read_personal ? [{ value: "personal", label: "personal" }] : []),
              ]}
            />
          </Col>
          <Col xs={12} md={4}>
            <Select
              style={{ width: "100%" }}
              value={categoryFilter}
              onChange={(val) => setCategoryFilter(val)}
              options={[
                { value: "", label: "全部分类" },
                { value: "profile", label: "profile" },
                { value: "episodic", label: "episodic" },
                { value: "procedural", label: "procedural" },
              ]}
            />
          </Col>
          <Col xs={24} md={5}>
            <Input
              value={projectFilter}
              onChange={(e) => setProjectFilter(e.target.value)}
              placeholder="按项目过滤（可选）"
              allowClear
            />
          </Col>
        </Row>
      </Card>

      {itemsToRender.length > 0 && (
        <Card size="small">
          <Row justify="space-between" align="middle" gutter={[8, 8]}>
            <Col>
              <Space>
                <Checkbox
                  checked={allVisibleSelected}
                  indeterminate={selectedIds.size > 0 && !allVisibleSelected}
                  onChange={(e) => toggleSelectAll(e.target.checked)}
                >
                  全选当前 ({itemsToRender.length})
                </Checkbox>
                {selectedIds.size > 0 && (
                  <Tag color="processing">已选 {selectedIds.size} 条</Tag>
                )}
              </Space>
            </Col>
            {selectedIds.size > 0 && (
              <Col>
                <Space wrap>
                  <Button
                    size="small"
                    icon={<PushpinOutlined />}
                    onClick={() => void runBatchAction("pin")}
                  >
                    批量置顶
                  </Button>
                  <Button size="small" onClick={() => void runBatchAction("unpin")}>
                    取消置顶
                  </Button>
                  <Button
                    size="small"
                    danger
                    icon={<DeleteOutlined />}
                    onClick={confirmBatchDelete}
                  >
                    批量删除 ({selectedIds.size})
                  </Button>
                </Space>
              </Col>
            )}
          </Row>
        </Card>
      )}

      {loading ? (
        <Card style={{ textAlign: "center", padding: 32 }}>
          <Spin tip="加载记忆中..." />
        </Card>
      ) : itemsToRender.length === 0 ? (
        <Card>
          <Empty
            description={
              searchResults ? "未检索到匹配的记忆" : "当前筛选条件下暂无记忆，点击右上角创建第一条记忆"
            }
          />
        </Card>
      ) : (
        <Space direction="vertical" size="small" style={{ width: "100%" }}>
          {itemsToRender.map(({ memory: mem, searchMeta }) => (
            <Card key={mem.id} size="small" hoverable>
              <Row justify="space-between" align="middle" gutter={[8, 8]}>
                <Col>
                  <Space wrap size={[6, 6]}>
                    <Checkbox
                      aria-label={`选择记忆 ${mem.id}`}
                      checked={selectedIds.has(mem.id)}
                      onChange={(e) => toggleSelect(mem.id, e.target.checked)}
                    />
                    <Tag color={mem.space === "dev" ? "blue" : "purple"}>{mem.space}</Tag>
                    <Tag>{mem.category}</Tag>
                    {mem.source_client && <Tag color="geekblue">来源: {mem.source_client}</Tag>}
                    {mem.project && <Tag>#{mem.project}</Tag>}
                    {mem.pinned && (
                      <Tag icon={<PushpinFilled />} color="gold">
                        置顶
                      </Tag>
                    )}
                    {searchMeta && (
                      <Tag color="green">
                        score {searchMeta.score.toFixed(3)}
                        {searchMeta.bm25_rank ? ` · BM25#${searchMeta.bm25_rank}` : ""}
                        {searchMeta.vec_rank ? ` · Vec#${searchMeta.vec_rank}` : ""}
                      </Tag>
                    )}
                  </Space>
                </Col>
                <Col>
                  <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                    重要度 {mem.importance}/5 · 引用 {mem.access_count} 次
                  </Typography.Text>
                </Col>
              </Row>

              <Typography.Paragraph style={{ margin: "10px 0", whiteSpace: "pre-wrap" }}>
                {mem.content}
              </Typography.Paragraph>

              <Row justify="space-between" align="middle" gutter={[8, 8]}>
                <Col>
                  <Space wrap size={[4, 4]}>
                    {mem.tags.map((t) => (
                      <Tag key={t} bordered={false}>
                        {t}
                      </Tag>
                    ))}
                    <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                      更新于 {new Date(mem.updated_at).toLocaleString("zh-CN")}
                    </Typography.Text>
                  </Space>
                </Col>
                <Col>
                  <Space size="small">
                    <Button
                      size="small"
                      icon={mem.pinned ? <PushpinFilled /> : <PushpinOutlined />}
                      onClick={() => void togglePin(mem)}
                    >
                      {mem.pinned ? "取消置顶" : "置顶"}
                    </Button>
                    <Button size="small" icon={<EditOutlined />} onClick={() => openEdit(mem)}>
                      编辑
                    </Button>
                    <Button size="small" icon={<HistoryOutlined />} onClick={() => void openVersions(mem)}>
                      历史
                    </Button>
                    <Button
                      size="small"
                      danger
                      icon={<DeleteOutlined />}
                      onClick={() => confirmSingleDelete(mem)}
                    >
                      删除
                    </Button>
                  </Space>
                </Col>
              </Row>
            </Card>
          ))}
        </Space>
      )}

      {/* Create / Smart Ingest Modal */}
      <Modal
        open={createOpen}
        title="新增记忆"
        onCancel={() => setCreateOpen(false)}
        onOk={() => createForm.submit()}
        okText={ingestMode === "smart" ? "开始提炼入库" : "保存记忆"}
        cancelText="取消"
        confirmLoading={submitting}
        destroyOnClose
      >
        <Segmented
          block
          style={{ marginBottom: 16 }}
          value={ingestMode}
          onChange={(val) => setIngestMode(val as "direct" | "smart")}
          options={[
            { label: "直接录入", value: "direct" },
            { label: "本地 LLM 智能提炼 & 去重", value: "smart" },
          ]}
        />

        <Form form={createForm} layout="vertical" onFinish={handleCreateSubmit}>
          <Form.Item
            name="content"
            label={ingestMode === "smart" ? "原始对话或随手记（自动提炼并检测冲突）" : "记忆内容"}
            rules={[{ required: true, message: "请输入内容" }]}
          >
            <Input.TextArea
              rows={4}
              placeholder={
                ingestMode === "smart"
                  ? "粘贴一段聊天或随想，模型会自动浓缩为原子记忆并与相似记录合并..."
                  : "输入简洁明确的原子事实或偏好..."
              }
            />
          </Form.Item>

          <Row gutter={12}>
            <Col span={12}>
              <Form.Item name="space" label="空间">
                <Select
                  options={[
                    ...(client.can_write_dev ? [{ value: "dev", label: "dev（工作开发）" }] : []),
                    ...(client.can_write_personal
                      ? [{ value: "personal", label: "personal（私人·需审核）" }]
                      : []),
                  ]}
                />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="project" label="所属项目（可选）">
                <Input placeholder="如 MnemoCore" />
              </Form.Item>
            </Col>
          </Row>

          {ingestMode === "direct" ? (
            <>
              <Row gutter={12}>
                <Col span={12}>
                  <Form.Item name="category" label="分类">
                    <Select
                      options={[
                        { value: "profile", label: "profile（长期偏好/画像）" },
                        { value: "episodic", label: "episodic（项目/事件决策）" },
                        { value: "procedural", label: "procedural（流程/规范）" },
                      ]}
                    />
                  </Form.Item>
                </Col>
                <Col span={12}>
                  <Form.Item name="importance" label="重要度 (1-5)">
                    <Select
                      options={[
                        { value: 1, label: "1 - 随手记" },
                        { value: 2, label: "2 - 一般" },
                        { value: 3, label: "3 - 标准" },
                        { value: 4, label: "4 - 重要" },
                        { value: 5, label: "5 - 核心" },
                      ]}
                    />
                  </Form.Item>
                </Col>
              </Row>
              <Form.Item name="tags" label="标签（逗号分隔）">
                <Input placeholder="python, fastapi, preferences" />
              </Form.Item>
              <Form.Item name="pinned" valuePropName="checked" style={{ marginBottom: 0 }}>
                <Checkbox>置顶核心记忆</Checkbox>
              </Form.Item>
            </>
          ) : (
            <Form.Item name="async_mode" label="放入后台队列异步执行（零等待）" valuePropName="checked">
              <Switch />
            </Form.Item>
          )}
        </Form>
      </Modal>

      {/* Edit Modal */}
      <Modal
        open={Boolean(editing)}
        title="编辑记忆"
        onCancel={() => setEditing(null)}
        onOk={() => editForm.submit()}
        okText="保存更改"
        cancelText="取消"
        confirmLoading={submitting}
      >
        <Form form={editForm} layout="vertical" onFinish={handleEditSubmit}>
          <Form.Item name="content" label="记忆内容" rules={[{ required: true, message: "内容不能为空" }]}>
            <Input.TextArea rows={4} />
          </Form.Item>
          <Row gutter={12}>
            <Col span={12}>
              <Form.Item name="category" label="分类">
                <Select
                  options={[
                    { value: "profile", label: "profile" },
                    { value: "episodic", label: "episodic" },
                    { value: "procedural", label: "procedural" },
                  ]}
                />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="importance" label="重要度">
                <Select options={[1, 2, 3, 4, 5].map((n) => ({ value: n, label: String(n) }))} />
              </Form.Item>
            </Col>
          </Row>
          <Form.Item name="project" label="项目">
            <Input />
          </Form.Item>
          <Form.Item name="tags" label="标签">
            <Input />
          </Form.Item>
          <Form.Item name="reason" label="修改原因（写入版本历史）" style={{ marginBottom: 0 }}>
            <Input placeholder="可选，如：设备更换" />
          </Form.Item>
        </Form>
      </Modal>

      <VersionHistoryModal
        memory={historyTarget}
        versions={versions}
        loading={versionsLoading}
        onClose={() => setHistoryTarget(null)}
        onRestored={async () => {
          await loadMemories();
          if (historyTarget) {
            const freshVersions = await api.listVersions(historyTarget.id);
            setVersions(freshVersions);
            setHistoryTarget((prev) =>
              prev && freshVersions[0]
                ? { ...prev, content: freshVersions[0].new_content }
                : prev,
            );
          }
        }}
      />
    </Space>
  );
}
