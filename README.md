# MnemoCore

Local-first permanent personal memory hub for AI assistants and agents — featuring SQLite (`WAL` + `FTS5` + `sqlite-vec`) hybrid search, dual-space (`dev` / `personal`) ACL isolation, tiered inbox confirmation, local Ollama async extraction & conflict governance, Markdown export, a responsive Web/PWA Dashboard, an MCP Server, and a Chrome/Edge MV3 Browser Extension.

## 1. Quick Start (Windows PowerShell)

1. **Python backend setup (already ready if `.venv` exists):**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -e ".[dev]"
   ```

2. **Build the Web / PWA Dashboard (already built into `web/dist` if run):**
   ```powershell
   cd web
   npm install
   npm run build
   cd ..
   ```

3. **Start MnemoCore (Backend API + Web Dashboard at `http://127.0.0.1:8765/`):**
   ```powershell
   .\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8765
   ```
   On first startup, check the terminal output for the initial `admin` bearer token (`mc_...`), or set `MNEMOCORE_ADMIN_TOKEN` in `.env`.
   - Web Dashboard / PWA: `http://127.0.0.1:8765/`
   - Swagger API Docs: `http://127.0.0.1:8765/docs`
   - Health check: `http://127.0.0.1:8765/health`

## 2. Mobile LAN Wi-Fi PWA Access

To access MnemoCore from your phone on the same Wi-Fi network:
```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 0.0.0.0 --port 8765
```
Open `http://<YOUR_PC_LAN_IP>:8765` in your mobile browser, sign in with your token, and use **"Add to Home Screen"** (添加到主屏幕) to install it as a PWA.

## 3. Local Ollama Smart Extraction & Conflict Governance (Optional)

In `.env` (copied from `.env.example`), enable local LLM distillation & deduplication (`ADD` / `UPDATE` / `SUPERSEDE` / `NOOP`):
```ini
MNEMOCORE_LLM_PROVIDER=ollama
MNEMOCORE_LLM_MODEL=qwen2.5:3b
MNEMOCORE_LLM_KEEP_ALIVE=2m
```
Then ensure Ollama has the model pulled locally (`ollama pull qwen2.5:3b`). `keep_alive=2m` keeps your RTX 3050 VRAM free when idle.

## 4. Dual-Space Isolation (`dev` vs `personal`) & Client Tokens

- **`dev` space**: Technical/coding preferences, project decisions, debugging workflows. Default `dev` writes auto-approve (`status='active'`).
- **`personal` space**: Private life facts, habits, personal decisions. Writes enter `status='pending_review'` (Inbox) and remain invisible to AI search until approved by admin in the Web UI or `/api/v1/inbox`.

You can create `dev-only` or `trusted` client tokens directly from the **"客户端"** tab in the Web Dashboard (`http://127.0.0.1:8765/`), which also generates a ready-to-copy MCP JSON snippet.

## 5. Connecting MCP Clients (Antigravity / Cursor / Claude Desktop)

Add this entry to your MCP configuration (`mcp_config.json` / `claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "mnemocore": {
      "command": "d:\\personProject\\MnemoCore\\.venv\\Scripts\\python.exe",
      "args": ["-m", "backend.mcp_server.server"],
      "cwd": "d:\\personProject\\MnemoCore",
      "env": {
        "MNEMOCORE_CLIENT_TOKEN": "<YOUR_CLIENT_TOKEN_OR_OMIT_FOR_DEV_ONLY_DEFAULT>"
      }
    }
  }
}
```

- If `MNEMOCORE_CLIENT_TOKEN` is omitted, MCP safely defaults to `mcp-dev-default` (`dev` read/write only, `personal` blocked).
- Exposed MCP tools: `search_memory`, `save_memory`, `list_recent_memories`, `get_profile`.

## 6. Chrome / Edge Browser Extension (Web Chat Bridge)

1. Open `chrome://extensions` or `edge://extensions`.
2. Enable **Developer mode** (开发者模式).
3. Click **Load unpacked** (加载解压缩的扩展) and select `d:\personProject\MnemoCore\extension`.
4. Click the **MnemoCore** toolbar icon to open the Side Panel, enter your token in **设置**, and start searching/injecting memories into ChatGPT, Claude, or Gemini web chats — or highlight any text on a webpage and right-click **"保存到 MnemoCore"**.

## 7. Running Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```
