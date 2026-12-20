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

### 4.1 Antigravity 客户端推荐配置（SessionStart 自动注入 + 全局规则）

Antigravity 默认对 MCP 工具采用延迟加载（Lazy MCP），且 Plan Mode 快路径可能跳过非强制的记忆查询。推荐搭配 **`SessionStart` Hook + 精简 `GEMINI.md`**，在每个新会话启动时自动只读注入 `dev` 空间全部有效规则（`profile`、`procedural`、`pinned` 及当前工作区匹配的项目规则），无需依赖模型临时想起去查。

1. **配置 `~/.gemini/config/hooks.json`**（Windows 为 `C:\Users\<用户名>\.gemini\config\hooks.json`）：
   ```json
   {
     "mnemocore-session-bootstrap": {
       "SessionStart": [
         {
           "type": "command",
           "command": "python <MnemoCore仓库路径>/scripts/antigravity_session_start.py",
           "timeout": 5
         }
       ]
     }
   }
   ```
   * 脚本默认按仓库相对路径读取 `data/mnemocore.db`（只读 `mode=ro`）；如数据库放在其他位置，可在环境变量中设置 `MNEMOCORE_DB_PATH` 覆盖。
   * 如将脚本单独复制到 `~/.gemini/config/hooks/`，请务必同时设置 `MNEMOCORE_DB_PATH`。
   * 数据库缺失或查询异常时脚本会向 `stderr` 打印原因并输出 `{}`、退出码 `0`，不会阻塞新会话启动。

2. **配置 `~/.gemini/config/GEMINI.md`**：
   ```markdown
   # MnemoCore 永久记忆协作规范（客户端触发薄壳）

   你已接入本地永久记忆中枢 **MnemoCore**（`ServerName="mnemocore"`，延迟加载 MCP 工具：`search_memory`、`save_memory`、`list_recent_memories`、`get_profile`）。

   ## 1. 基线自动注入与兜底

   - 全局 `dev` 空间有效规则（`profile`、`procedural`、`pinned`）以及当前工作区项目规则，已通过 `~/.gemini/config/hooks.json` 的 `SessionStart` Hook 自动注入到首轮上下文。
   - 若当前会话**未看到** `[MnemoCore 自动注入 · dev 空间有效规则...]`，在开始实质操作前先静默调用 `list_recent_memories(space="dev", limit=50)` 或 `get_profile(space="dev")`。

   ## 2. 免读 Schema 直接调用签名（Lazy MCP）

   无需先 `read_file` 读取 `.json` schema，可直接通过 `call_mcp_tool` 调用：

   - 查画像：`call_mcp_tool(ServerName="mnemocore", ToolName="get_profile", Arguments={"space": "dev"})`
   - 查全部近期记忆：`call_mcp_tool(ServerName="mnemocore", ToolName="list_recent_memories", Arguments={"space": "dev", "limit": 50})`
   - 按需语义检索：`call_mcp_tool(ServerName="mnemocore", ToolName="search_memory", Arguments={"query": "...", "space": "dev", "project": "..."})`（`project` 可选）
   - 按需写入：`call_mcp_tool(ServerName="mnemocore", ToolName="save_memory", Arguments={...})`

   ## 3. 显式动作门禁（按需检索）

   在以下场景中，若当前会话尚未确认对应项目特例或历史踩坑，**先**静默调用 `search_memory(query=..., space="dev", project=...)`：

   - 执行 `git commit`、初始化仓库或调整 Git 工作流前；
   - 做出架构/技术栈选型、重构或复杂排障前；
   - 涉及环境配置、部署方式、历史决策或过往踩坑经验时。

   ## 4. 按需沉淀与空间边界

   - 普通开发对话默认**不写**；仅当出现仓库/文档里查不到的长期偏好、决策/阻塞变更或跨项目通用踩坑时，才考虑调用 `save_memory`。写入准入标准、禁写清单与 `importance` 分级统一由 MnemoCore 服务端 `instructions` 和 `save_memory` 工具说明控制。
   - **空间权限边界**：当前编程 Agent 仅授权读写 `dev`（工作开发）空间，严禁尝试越权访问 `personal` 空间。
   ```

3. **本地自检（Windows PowerShell）**：
   ```powershell
   '{"workspacePaths":["d:\\personProject\\MnemoCore"],"cwd":"d:\\personProject\\MnemoCore"}' | python scripts/antigravity_session_start.py
   ```
   返回包含 `injectSteps[0].systemMessage.systemMessage` 且退出码为 `0` 即表示配置正常；该 Hook 在**新会话启动时**自动生效。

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
