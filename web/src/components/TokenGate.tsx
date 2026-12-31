import { useEffect, useState, type FormEvent, type ReactNode } from "react";

type Status = { required: boolean; authenticated: boolean };

export default function TokenGate({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<Status | null>(null);
  const [token, setToken] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let alive = true;
    fetch("/api/auth/status")
      .then((res) => res.json())
      .then((body: Status) => {
        if (alive) setStatus(body);
      })
      .catch(() => {
        if (alive) setStatus({ required: true, authenticated: false });
      });
    return () => {
      alive = false;
    };
  }, []);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const res = await fetch("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ token: token.trim() }),
      });
      if (!res.ok) {
        setError("令牌不正确。请查看 Hub 启动日志或 runs/hub.token。");
        return;
      }
      setStatus({ required: true, authenticated: true });
      setToken("");
    } catch {
      setError("无法连接 Hub，请确认服务已启动。");
    } finally {
      setBusy(false);
    }
  }

  if (!status) {
    return <div className="card pad muted">正在检查 Hub 访问令牌…</div>;
  }
  if (status.authenticated) {
    return <>{children}</>;
  }

  return (
    <form className="card pad stack" onSubmit={submit} style={{ maxWidth: 520, margin: "40px auto" }}>
      <div className="eyebrow">HUB ACCESS</div>
      <h2>输入 Hub 访问令牌</h2>
      <p className="small muted">
        会话、复核、台账和开关接口需要 Bearer 令牌。本机演示可从启动日志或
        <span className="mono"> runs/hub.token </span>
        读取；局域网演示请使用管理员配置的 <span className="mono">CG_API_TOKEN</span>。
      </p>
      <div>
        <label className="label" htmlFor="hub-token">访问令牌</label>
        <input
          id="hub-token"
          className="input"
          type="password"
          autoComplete="current-password"
          value={token}
          onChange={(event) => setToken(event.target.value)}
        />
      </div>
      {error && <div className="small" style={{ color: "var(--red)" }} role="alert">{error}</div>}
      <button className="btn btn-primary" disabled={busy || !token.trim()}>
        {busy ? "正在验证…" : "进入 Hub"}
      </button>
    </form>
  );
}
