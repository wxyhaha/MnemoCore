import { useId, useState, type FormEvent } from "react";
import { api, setStoredToken, clearStoredToken, type ClientInfo } from "../api/client";

interface TokenLoginProps {
  onAuthenticated: (client: ClientInfo) => void;
  initialError?: string;
}

export function TokenLogin({ onAuthenticated, initialError = "" }: TokenLoginProps) {
  const [token, setToken] = useState("");
  const [showToken, setShowToken] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(initialError);
  const tokenId = useId();
  const helpId = useId();

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    const cleaned = token.trim();
    if (!cleaned) {
      setError("请输入客户端或管理员 Token（以 mc_ 开头）。");
      return;
    }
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
    <div className="login-wrapper">
      <div className="card login-card stack">
        <div className="brand">
          <img src="/icons/icon-192.png" alt="MnemoCore" />
          <div>
            <h1 className="brand-title">MnemoCore</h1>
            <p className="brand-sub">本地离线永久记忆中枢</p>
          </div>
        </div>

        <form onSubmit={handleSubmit} className="stack">
          <div className="field">
            <label htmlFor={tokenId}>访问 Token（Bearer Token）</label>
            <div className="row" style={{ flexWrap: "nowrap" }}>
              <input
                id={tokenId}
                name="token"
                type={showToken ? "text" : "password"}
                value={token}
                onChange={(e) => {
                  setToken(e.target.value);
                  if (error) setError("");
                }}
                placeholder="mc_..."
                autoComplete="current-password"
                autoCorrect="off"
                autoCapitalize="none"
                spellCheck={false}
                aria-describedby={helpId}
                aria-invalid={error ? "true" : undefined}
                required
              />
              <button
                type="button"
                className="btn"
                aria-pressed={showToken}
                onClick={() => setShowToken((v) => !v)}
              >
                {showToken ? "隐藏" : "显示"}
              </button>
            </div>
            <span id={helpId} className="meta-line">
              可在启动服务的终端日志中找到初始 admin Token，或在 .env 中设置 MNEMOCORE_ADMIN_TOKEN。
            </span>
          </div>

          {error ? (
            <div className="badge badge-warn" role="alert" style={{ padding: "0.5rem 0.75rem", borderRadius: "0.5rem" }}>
              {error}
            </div>
          ) : null}

          <button type="submit" className="btn btn-primary" disabled={loading}>
            {loading ? "验证中..." : "进入 MnemoCore"}
          </button>
        </form>
      </div>
    </div>
  );
}
