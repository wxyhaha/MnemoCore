# MnemoCore — 系统级本地永久记忆中枢

**MnemoCore** 是一个**本地优先、隐私可控、跨 AI/Agent 共享**的个人永久记忆管理系统，旨在将原本锁死在各个 AI 平台里的上下文解放出来，变成归你所有、统一治理、按需注入的“外部海马体”。

## 核心特性

* **SQLite 单库混合检索**：单文件承载主表、`FTS5`（基于 `jieba` 中英分词的 BM25 全文检索）与 `sqlite-vec`（余弦向量检索），支持 RRF 融合排序与可插拔重排（Reranker）。
* **双空间权限隔离（`dev` / `personal`）**：
  * `dev`（工作开发）：编程偏好、项目架构、排错经验，默认自动入库生效。
  * `personal`（私人生活）：生活习惯、健康备忘、人际与个人决策，默认进入**待审核收件箱**，人工批准前对任何 AI 均不可见；可按接入客户端单独签发 Token 控制空间读写权限。
* **本地 + 云端混合提炼引擎**：
  * 日常单条消息与短对话走本地 **Ollama（`qwen2.5:3b`）**，支持**按需静默拉起、2 分钟卸载显存、空闲 3 分钟自动关闭进程**。
  * 提取网页端 `personal` 历史对话或超长对话（默认超过 `20,000` 字）时，可自动路由至配置的 OpenAI 兼容长上下文大模型（如 DeepSeek）一次性通读全篇提炼，随后仍由本地统一入库与审核。
* **多端全覆盖**：
  * **Web / 手机局域网 PWA 管理台**：记忆搜索、编辑、置顶、版本历史追溯、收件箱审核、客户端 Token 签发、一键导出分组 Markdown（兼容 Obsidian / Git）。
  * **MCP Server**：原生接入 Antigravity、Cursor、Claude Desktop 等工具（未传 Token 时默认仅限 `dev` 空间，安全隔离私人记忆）。
  * **Chrome / Edge MV3 浏览器插件**：适配 ChatGPT / Claude / Gemini 网页版，支持页面悬浮胶囊（`Alt+M` 预览注入 / 发送前自动附带 / 静默提取 / 一键读取完整历史对话）及网页划词右键保存。

---

## 1. 快速启动（Windows PowerShell）

1. **创建虚拟环境并安装依赖**（若已存在 `.venv` 可跳过）：
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -e ".[dev]"
   ```

2. **构建 Web / PWA 管理台**（若已存在 `web/dist` 可跳过）：
   ```powershell
   cd web
   npm install
   npm run build
   cd ..
   ```

3. **配置环境变量（可选）**：
   ```powershell
   Copy-Item .env.example .env
   ```
   可在 `.env` 中设置 `MNEMOCORE_ADMIN_TOKEN` 指定管理员密码（未设置时首次启动会在终端生成并打印随机 `mc_...` Token）。

4. **启动 MnemoCore 服务**：
   ```powershell
   .\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8765
   ```
   * **Web 管理台**：`http://127.0.0.1:8765/`
   * **Swagger API 文档**：`http://127.0.0.1:8765/docs`
   * **健康检查**：`http://127.0.0.1:8765/health`

---

## 2. 手机同 Wi-Fi 局域网 PWA 访问

启动时将 `--host` 设为 `0.0.0.0`：
```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 0.0.0.0 --port 8765
```
手机连接同一 Wi-Fi，用浏览器访问 `http://<电脑局域网IP>:8765/`，输入 Token 登录后，可在浏览器菜单点击 **“添加到主屏幕”** 作为 PWA 应用使用。

---

## 3. 配置本地 Ollama 与云端长上下文大模型（可选）

在 `.env` 中按需开启智能提炼：

```ini
# 本地 Ollama 治理（用时自动启动，空闲 3 分钟自动退出）
MNEMOCORE_LLM_PROVIDER=ollama
MNEMOCORE_LLM_MODEL=qwen2.5:3b
MNEMOCORE_LLM_KEEP_ALIVE=2m
MNEMOCORE_OLLAMA_AUTO_MANAGE=true
MNEMOCORE_OLLAMA_IDLE_STOP_SECONDS=180

# 云端长上下文大模型（OpenAI 兼容格式，如 DeepSeek）
MNEMOCORE_CLOUD_LLM_BASE_URL=https://api.deepseek.com/v1
MNEMOCORE_CLOUD_LLM_API_KEY=sk-你的Key
MNEMOCORE_CLOUD_LLM_MODEL=deepseek-chat
MNEMOCORE_CLOUD_THRESHOLD_CHARS=20000
MNEMOCORE_ALLOW_CLOUD_FOR_PERSONAL=false
```

> 若希望提取网页端 `personal` 对话时也交由云端大模型分析，可将 `MNEMOCORE_ALLOW_CLOUD_FOR_PERSONAL` 设为 `true`（提炼结果仍会先进入收件箱等待人工确认）。

---

## 4. 接入 MCP 客户端（Antigravity / Cursor / Claude Desktop）

在客户端的 MCP 配置文件（如 `mcp_config.json` / `claude_desktop_config.json`）中添加：

```json
{
  "mcpServers": {
    "mnemocore": {
      "command": "d:\\personProject\\MnemoCore\\.venv\\Scripts\\python.exe",
      "args": ["-m", "backend.mcp_server.server"],
      "cwd": "d:\\personProject\\MnemoCore",
      "env": {
        "MNEMOCORE_CLIENT_TOKEN": "<你的客户端Token，留空则默认仅限dev空间>"
      }
    }
  }
}
```

* 可在 Web 管理台的 **「客户端」** 页面签发专属 Token 并一键复制上述 JSON 配置。
* 暴露工具：`search_memory`、`save_memory`、`list_recent_memories`、`get_profile`。

---

## 5. 安装 Chrome / Edge 浏览器插件

1. 打开 `chrome://extensions` 或 `edge://extensions`。
2. 开启右上角 **开发者模式**。
3. 点击 **加载解压缩的扩展程序**，选择目录 `d:\personProject\MnemoCore\extension`。
4. 点击工具栏 MnemoCore 图标打开侧边栏，在 **设置** 中填写服务地址与 Token 后即可在 ChatGPT / Claude / Gemini 网页版使用：
   * **`🧠 注入`（快捷键 `Alt+M`）**：将高相关 `[个人记忆参考]` 插入当前输入框预览；
   * **`自动: 开/关`**：发送前自动检索附带记忆，发送后静默提取；
   * **`📜 提取对话`**：一键读取当前会话全部历史并送入后端提炼；
   * **网页划词右键**：选中任意网页文本，右键直接保存到 `dev` 或 `personal` 收件箱。

---

## 6. 运行测试

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```
