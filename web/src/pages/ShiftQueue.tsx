import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import type { HandoverSession } from "../types";
import "./shift-queue.css";

const filters = [
  ["open", "全部巡检"],
  ["critical", "关键项未清"],
  ["available", "可交接"],
  ["pending", "等签收"],
  ["recheck", "需重拍"],
] as const;
type Filter = (typeof filters)[number][0];
const actions = { capture: "待拍照", retake: "重拍或核查", review: "待复核" };

function matches(s: HandoverSession, filter: Filter) {
  switch (filter) {
    case "open": return true;
    case "critical": return s.issues.some((issue) => issue.critical);
    case "available": return Boolean(s.revision && !s.configuration_missing && !s.latest_recipient && s.issues.length);
    case "pending": return s.waiting_ack;
    case "recheck": return s.issues.some((issue) => issue.next_action === "retake");
  }
}

export function ShiftQueue({ sessions, assigned }: {
  sessions: HandoverSession[]; assigned: (count: number) => void;
}) {
  const [filter, setFilter] = useState<Filter>("open");
  const [query, setQuery] = useState("");
  const [ids, setIds] = useState<string[]>([]);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const selected = sessions.filter((s) => ids.includes(s.session_id));
  const store = selected[0]?.store_name;
  const scope = sessions.filter((s) => [s.store_name, s.latest_recipient, s.checklist_name, s.session_id]
    .some((item) => item?.toLowerCase().includes(query.trim().toLowerCase())));
  const visible = scope.filter((s) => matches(s, filter));

  function choose(id: string) {
    setIds((old) => old.includes(id) ? old.filter((item) => item !== id) : [...old, id]);
    setError("");
  }

  async function send(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (saving || !selected.length) return;
    const form = new FormData(e.currentTarget);
    const field = (key: string) => String(form.get(key) ?? "").trim();
    if (!field("sender") || !field("recipient") || !field("note")) {
      setError("请填写交班人、接手人及备注。");
      return;
    }
    setSaving(true);
    setError("");
    try {
      const result = await api.handoverAssign({
        sender: field("sender"), recipient: field("recipient"), note: field("note"),
        items: selected.map(({ session_id, revision }) => ({ session_id, revision })),
      });
      assigned(result.assigned);
    } catch (err) {
      setError((err as Error).message + "。请刷新确认记录，再决定是否重试。");
    } finally {
      setSaving(false);
    }
  }

  return <div className="shift-stack">
    <div className="row between wrap">
      <div>
        <h2>本页任务</h2>
        <p className="muted small">最早的巡检在前，分类可重叠。换页、切换筛选或刷新会清空勾选。</p>
      </div>
      <input className="input shift-query" type="search" aria-label="筛选本页巡检" placeholder="本页搜索门店、接手人、编号"
        disabled={saving} value={query} onChange={(e) => { setQuery(e.target.value); setIds([]); }} />
    </div>
    <div className="shift-filters" aria-label="按本页工作状态筛选">
      {filters.map(([key, title]) => <button key={key} type="button" disabled={saving}
        aria-pressed={filter === key} onClick={() => { setFilter(key); setIds([]); }}>
        <span>{title}</span><b>{scope.filter((s) => matches(s, key)).length}</b>
      </button>)}
    </div>
    <div className="shift-columns">
      <div className="shift-stack">
        {!visible.length && <p role="status">当前筛选下没有巡检，试试清空搜索或选择「全部巡检」。</p>}
        {visible.map((s) => {
          const available = matches(s, "available");
          const chosen = ids.includes(s.session_id);
          const sameStore = store === undefined || store === s.store_name;
          return <article key={s.session_id} className={chosen ? "shift-item selected" : "shift-item"}>
            <div className="row between wrap">
              <label>
                {available && <input type="checkbox" aria-label={`选择巡检 ${s.session_id}`}
                  disabled={!sameStore || saving} checked={chosen} onChange={() => choose(s.session_id)} />}
                <strong>{s.store_name}</strong>
              </label>
              <Link to={`/handover/${s.session_id}`}>打开交接</Link>
            </div>
            <p className="muted small">{s.checklist_name} · {new Date(s.created_at).toLocaleString("zh-CN")} · {s.session_id}</p>
            {s.configuration_missing ? <p role="alert">检查表缺失或为空，请联系管理员恢复配置。</p>
              : s.issues.length === 0 ? <p>暂无逐项待办，尚未封存。</p>
              : <div className="shift-issues">{s.issues.map((issue) => <Link
                key={issue.checkpoint_id} className={issue.critical ? "critical" : ""} title={issue.reason}
                to={`/session/${s.session_id}?checkpoint=${encodeURIComponent(issue.checkpoint_id)}`}>
                {issue.critical && "关键 · "}{issue.name} / {actions[issue.next_action]}
              </Link>)}</div>}
            {s.latest_recipient && <p className="shift-owner">接手人：{s.latest_recipient} · {s.waiting_ack ? "待签收" : "已签收"}</p>}
            {available && !sameStore && <small className="muted">不同门店请另行交接</small>}
          </article>;
        })}
      </div>
      <aside className="shift-batch">
        <h2>集中交班</h2>
        <p className="muted">只选同一店名、尚未指派的巡检。需要改派时，逐单打开交接。</p>
        {!selected.length ? <div className="shift-empty">勾选巡检后填写一次交接说明</div>
          : <form className="stack" onSubmit={send}>
            <div className="shift-summary">{store} · 已选 {selected.length} 单<br />
              共 {selected.reduce((n, s) => n + s.issues.length, 0)} 项待办，含
              {selected.reduce((n, s) => n + s.issues.filter((issue) => issue.critical).length, 0)} 项关键项
            </div>
            <label>交班人<input name="sender" className="input" required maxLength={60}/></label>
            <label>接手人<input name="recipient" className="input" required maxLength={60}/></label>
            <label>共同备注<textarea name="note" className="input" required maxLength={600} rows={3}
              placeholder="给下一班的具体提醒，不填敏感信息"/></label>
            {error && <p role="alert">{error}</p>}
            <button className="btn btn-primary" disabled={saving}>{saving ? "提交中…" : `交接 ${selected.length} 单`}</button>
            <button type="button" className="btn btn-ghost" disabled={saving} onClick={() => setIds([])}>清空勾选</button>
          </form>}
        <p className="muted small">姓名为自报，不做身份认证。只记录待办，不自动通知。接手人仍须逐单签收、现场检查。</p>
      </aside>
    </div>
  </div>;
}
