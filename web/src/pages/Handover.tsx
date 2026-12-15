import { useEffect, useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api";
import type { HandoverDetail, HandoverIssue, HandoverSession } from "../types";

const PAGE_SIZE = 20;
const action = {
  capture: "待拍照",
  retake: "待重拍或核查",
  review: "待复核",
};
const fmt = (value: string) => new Date(value).toLocaleString();

export function HandoverBoard() {
  const [page, setPage] = useState(0);
  const [data, setData] = useState<{ sessions: HandoverSession[]; has_next: boolean } | null>(null);
  const [revision, setRevision] = useState(0);
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    api.handoverBoard(page * PAGE_SIZE).then((next) => {
      if (active) { setData(next); setError(""); }
    }).catch((err: Error) => {
      if (active) { setData(null); setError(err.message); }
    });
    return () => { active = false; };
  }, [page, revision]);

  function changePage(next: number) {
    setData(null);
    setPage(next);
  }

  return <section className="stack">
    <div className="row between wrap">
      <h1>交接看板</h1>
      <button className="btn btn-ghost" onClick={() => setRevision((n) => n + 1)}>刷新</button>
    </div>
    <p className="muted">先处理最早未结束的巡检。交接签收只表示已收到待办，不表示通过。</p>
    {error && <p role="alert">无法加载看板：{error}</p>}
    {!data && !error && <p role="status">正在加载……</p>}
    {data && data.sessions.length === 0 && <p>本页没有未结束的检查。</p>}
    {data && data.sessions.map((s) => <article key={s.session_id} className="card pad stack" aria-label={s.store_name}>
      <div className="row between wrap">
        <div>
          <h2>{s.store_name}</h2>
          <p className="small muted">{s.checklist_name} · {fmt(s.created_at)}</p>
        </div>
        <Link className="btn btn-primary" to={`/handover/${s.session_id}`}>打开交接</Link>
      </div>
      {s.configuration_missing ? <p>检查表缺失或为空，请联系管理员恢复配置。</p>
        : <p>{s.issues.length ? `仍有 ${s.issues.length} 项待办` : "目前无逐项待办，尚未封存"}</p>}
      {s.latest_recipient && <p className="small muted">接手人：{s.latest_recipient} · {s.waiting_ack ? "待签收" : "已签收"}</p>}
      {s.issues.length > 0 && <ul>{s.issues.map((issue) => <li key={issue.checkpoint_id}>
        {issue.name} · {action[issue.next_action]}
      </li>)}</ul>}
    </article>)}
    <div className="row wrap">
      <button className="btn btn-ghost" disabled={page === 0} onClick={() => changePage(page - 1)}>上一页</button>
      <span className="small muted">第 {page + 1} 页</span>
      <button className="btn btn-ghost" disabled={!data?.has_next} onClick={() => changePage(page + 1)}>下一页</button>
    </div>
  </section>;
}

function IssueLine({ issue, sessionId, live }: { issue: HandoverIssue; sessionId: string; live: boolean }) {
  return <li>
    <b>{issue.name}</b> · {action[issue.next_action]} · {issue.reason}
    {issue.captured_at && <span className="small muted"> · {fmt(issue.captured_at)}</span>}
    <div className="row wrap">
      {live && <Link to={`/session/${sessionId}?checkpoint=${encodeURIComponent(issue.checkpoint_id)}`}>去该检查点</Link>}
      {issue.evidence_id && <a href={`/api/evidence/${issue.evidence_id}/image`} target="_blank" rel="noreferrer">查看在库照片</a>}
    </div>
  </li>;
}

export function HandoverPage() {
  const { id = "" } = useParams();
  return <HandoverSessionPage key={id} id={id} />;
}

function HandoverSessionPage({ id }: { id: string }) {
  const [data, setData] = useState<HandoverDetail | null>(null);
  const [sender, setSender] = useState("");
  const [recipient, setRecipient] = useState("");
  const [note, setNote] = useState("");
  const [ackName, setAckName] = useState("");
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState(false);
  const latest = data?.history[0];
  const open = data?.current.session_status === "open";

  useEffect(() => {
    let active = true;
    api.handover(id).then((next) => { if (active) setData(next); })
      .catch((e: Error) => { if (active) setError(e.message); });
    return () => { active = false; };
  }, [id]);

  async function refresh() {
    setData(await api.handover(id));
  }

  async function save(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await api.handoverCreate(id, {
        sender, recipient, note, previous_handover_id: latest?.id ?? null,
      });
      setEditing(false);
      setNote("");
      setNotice("已在本机记录交接。请通知接手人查看并签收。");
      await refresh();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function acknowledge(e: FormEvent) {
    e.preventDefault();
    if (!latest) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await api.handoverAck(id, latest.id, ackName);
      setAckName("");
      setNotice("已签收交接，检查状态未变。");
      await refresh();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return <section className="stack">
    <div className="row between wrap">
      <h1>班次交接{data ? ` · ${data.current.store_name}` : ""}</h1>
      <Link className="btn btn-ghost" to="/handover">返回交接看板</Link>
    </div>
    {error && <p role="alert">{error}</p>}
    {notice && <p role="status">{notice}</p>}
    {!data && !error && <p role="status">正在加载……</p>}
    {data && <>
      <p className="muted">签收仅表示收到待办；不改变任何检查项的结论。姓名为人员自报，不是身份认证或电子签名。</p>
      <article className="card pad stack">
        <div className="row between wrap">
          <h2>当前需要跟进</h2>
          <div className="row wrap">
            <button className="btn btn-ghost" onClick={() => void refresh().catch((e: Error) => setError(e.message))}>刷新</button>
            <Link className="btn btn-primary" to={`/session/${id}`}>{open ? "继续检查" : "查看检查"}</Link>
          </div>
        </div>
        {data.current.configuration_missing && <p>检查表缺失或为空，不能确认待办齐备。请联系管理员。</p>}
        {!open && <p>检查已结束。交接历史保留备查。</p>}
        {open && !data.current.configuration_missing && !data.current.issues.length && <p>暂无逐项待办，但还未封存。</p>}
        {!!data.current.issues.length && <ul className="stack">
          {data.current.issues.map((issue) => <IssueLine key={issue.checkpoint_id} issue={issue} sessionId={id} live />)}
        </ul>}
      </article>
      {open && !editing && <button className="btn btn-primary" onClick={() => setEditing(true)}>{latest ? "发起新的交接" : "发起交接"}</button>}
      {open && editing && <form className="card pad stack" onSubmit={save}>
        <h2>记录交接</h2>
        <label className="label">交班人<input className="input" value={sender} onChange={(e) => setSender(e.target.value)} required maxLength={60} /></label>
        <label className="label">接手人<input className="input" value={recipient} onChange={(e) => setRecipient(e.target.value)} required maxLength={60} /></label>
        <label className="label">给接手人的备注<textarea className="input" value={note} onChange={(e) => setNote(e.target.value)} required maxLength={600} rows={3} /></label>
        <p className="small muted">随交接保留此时的待办和证据引用。记录留在本机，不会自动通知。请勿填写敏感个人信息。</p>
        {latest && <p className="small muted">新交接成为当前待办，旧记录保留，不再接受签收。</p>}
        <div className="row wrap">
          <button className="btn btn-primary" disabled={busy}>保存交接</button>
          <button type="button" className="btn btn-ghost" onClick={() => setEditing(false)}>取消</button>
        </div>
      </form>}
      {data.history.length > 0 && <div className="stack">
        <h2>交接历史</h2>
        {data.history.map((r, index) => <article key={r.id} className="card pad stack">
          <p><b>{r.sender} → {r.recipient}</b> · {fmt(r.created_at)}</p>
          <p style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{r.note}</p>
          <p className="small muted">{r.acknowledged_at && r.acknowledged_by
            ? `已签收：${r.acknowledged_by} · ${fmt(r.acknowledged_at)}`
            : index === 0 && open ? "待签收"
              : index === 0 ? "检查已结束，未签收" : "已被后续交接替代，未签收"}</p>
          <details>
            <summary>交接当时的待办（{r.issues.length} 项）</summary>
            <ul>{r.issues.map((issue) => <IssueLine key={issue.checkpoint_id} issue={issue} sessionId={id} live={false} />)}</ul>
          </details>
          {open && index === 0 && !r.acknowledged_at && <form className="stack" onSubmit={acknowledge}>
            <label className="label">签收姓名<input className="input" value={ackName} onChange={(e) => setAckName(e.target.value)} required maxLength={60} /></label>
            <button className="btn btn-primary" disabled={busy}>签收交接</button>
          </form>}
        </article>)}
      </div>}
    </>}
  </section>;
}
