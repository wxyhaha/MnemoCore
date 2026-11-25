import { ExportOutlined, ReloadOutlined } from "@ant-design/icons";
import {
  Alert,
  App as AntdApp,
  Button,
  Card,
  Col,
  Descriptions,
  Row,
  Space,
  Statistic,
  Tag,
  Typography,
} from "antd";
import { useCallback, useEffect, useState } from "react";
import { api, type ExportResponse, type HealthInfo } from "../api/client";

interface SystemViewProps {
  isAdmin: boolean;
}

export function SystemView({ isAdmin }: SystemViewProps) {
  const { message } = AntdApp.useApp();

  const [health, setHealth] = useState<HealthInfo | null>(null);
  const [exportInfo, setExportInfo] = useState<ExportResponse | null>(null);
  const [exporting, setExporting] = useState(false);

  const loadHealth = useCallback(async () => {
    try {
      setHealth(await api.health());
    } catch (err) {
      message.error(err instanceof Error ? err.message : "读取系统状态失败");
    }
  }, [message]);

  useEffect(() => {
    void loadHealth();
  }, [loadHealth]);

  const handleExport = async () => {
    setExporting(true);
    try {
      const res = await api.exportMarkdown();
      setExportInfo(res);
      message.success(`已导出 ${res.memories_exported} 条记忆到 ${res.files_written} 个 Markdown 文件`);
    } catch (err) {
      message.error(err instanceof Error ? err.message : "导出失败");
    } finally {
      setExporting(false);
    }
  };

  return (
    <Space direction="vertical" size="middle" style={{ width: "100%" }}>
      <Row justify="space-between" align="middle" gutter={[12, 12]}>
        <Col>
          <Typography.Title level={3} style={{ margin: 0 }}>
            系统状态与备份
          </Typography.Title>
          <Typography.Text type="secondary">
            本地模型引擎状态、Markdown 镜像导出与手机局域网 PWA 接入指南
          </Typography.Text>
        </Col>
        <Col>
          <Button icon={<ReloadOutlined />} onClick={() => void loadHealth()}>
            刷新状态
          </Button>
        </Col>
      </Row>

      {health && (
        <>
          <Row gutter={[12, 12]}>
            <Col xs={12} md={6}>
              <Card size="small">
                <Statistic title="活跃记忆" value={health.active_memories} />
              </Card>
            </Col>
            <Col xs={12} md={6}>
              <Card size="small">
                <Statistic title="待审核收件箱" value={health.pending_review_memories} />
              </Card>
            </Col>
            <Col xs={12} md={6}>
              <Card size="small">
                <Statistic title="后台队列任务" value={health.pending_governance_jobs} />
              </Card>
            </Col>
            <Col xs={12} md={6}>
              <Card size="small">
                <Statistic title="服务状态" value={health.status.toUpperCase()} />
              </Card>
            </Col>
          </Row>

          <Card size="small" title="引擎与存储配置">
            <Descriptions column={{ xs: 1, sm: 2 }} size="small">
              <Descriptions.Item label="Embedding 引擎">
                <Tag color="blue">{health.embedding_provider}</Tag>
              </Descriptions.Item>
              <Descriptions.Item label="Reranker 重排">
                <Tag>{health.rerank_provider}</Tag>
              </Descriptions.Item>
              <Descriptions.Item label="本地 LLM 提炼">
                <Tag color="purple">{health.llm_provider}</Tag>
              </Descriptions.Item>
              <Descriptions.Item label="SQLite 路径">
                <Typography.Text code copyable>
                  {health.db_path}
                </Typography.Text>
              </Descriptions.Item>
            </Descriptions>
          </Card>
        </>
      )}

      {isAdmin && (
        <Card size="small" title="Markdown 人类可读备份">
          <Space direction="vertical" style={{ width: "100%" }}>
            <Row justify="space-between" align="middle" gutter={[12, 12]}>
              <Col>
                <Typography.Text type="secondary">
                  按空间与分类导出所有活跃记忆，可直接放入 Obsidian 或 Git 仓库备份
                </Typography.Text>
              </Col>
              <Col>
                <Button
                  type="primary"
                  icon={<ExportOutlined />}
                  loading={exporting}
                  onClick={() => void handleExport()}
                >
                  立即导出 Markdown
                </Button>
              </Col>
            </Row>
            {exportInfo && (
              <Alert
                type="success"
                showIcon
                message={`已写入 ${exportInfo.files_written} 个文件（共 ${exportInfo.memories_exported} 条），目录：${exportInfo.export_dir}`}
              />
            )}
          </Space>
        </Card>
      )}

      <Card size="small" title="手机同 Wi-Fi 局域网访问（PWA）">
        <Space direction="vertical" style={{ width: "100%" }}>
          <Typography.Text type="secondary">
            1. 桌面 MnemoCore 图标默认已监听 <code>0.0.0.0:8765</code>（或终端手动运行以下命令）：
          </Typography.Text>
          <Typography.Paragraph copyable code style={{ marginBottom: 4 }}>
            .\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 0.0.0.0 --port 8765
          </Typography.Paragraph>
          <Typography.Text type="secondary">
            2. 手机连接同一 Wi-Fi，用浏览器打开{" "}
            <code>http://&lt;电脑局域网IP&gt;:8765</code>，输入 Token 即可像原生 App 一样“添加到主屏幕”。
          </Typography.Text>
        </Space>
      </Card>
    </Space>
  );
}
