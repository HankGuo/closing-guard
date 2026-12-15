import { useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { request } from "../../api";
import { labels, localStamp, post, type Duty, type Options } from "../../duties";
import Compare from "./Compare";

function Action({ row, kind, now, done }: { row: Duty; kind: string; now: string; done: () => void }) {
  const navigate = useNavigate();
  const [operator, setOperator] = useState("");
  const [reason, setReason] = useState("");
  const [options, setOptions] = useState<Options | null>(null);
  const [selected, setSelected] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const claim = kind === "claim";
  useEffect(() => {
    let alive = true;
    if (claim)
      request<Options>("/api/duties/" + row.id + "/options")
        .then((o) => {
          if (alive) setOptions(o);
        })
        .catch((e) => {
          if (alive) setError(e.message);
        });
    return () => {
      alive = false;
    };
  }, [claim, row.id]);
  const existing = !!options?.checks.length;
  const expired = claim && !existing && !!options && now >= options.late_until;
  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      if (claim) {
        const reply = await post<{ session: string }>(row.id + "/claim", {
          operator,
          existing: selected || null,
        });
        navigate("/session/" + reply.session);
      } else {
        await post(row.id + "/" + kind, { author: operator, reason });
        done();
      }
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <form className="stack d-action" onSubmit={submit}>
      {options && existing && (
        <>
          <p>已发现同店同班次检查。先确认任务号，不自动匹配或重复开单。</p>
          <label>
            关联已有任务
            <select
              className="select"
              required
              value={selected}
              onChange={(e) => setSelected(e.target.value)}
            >
              <option value="">请选择并核对</option>
              {options.checks.map((c) => (
                <option key={c.id} value={c.id}>
                  {localStamp(c.created_at, row.zone)} · {c.event ? "事件" : "手动"} · {c.id} ·{" "}
                  {c.status === "completed" ? "已封存" : "未封存"}
                </option>
              ))}
            </select>
          </label>
          {options.more && <small>仅列出最近 50 个候选。其余请在 Hub 核对。</small>}
        </>
      )}
      {expired && <p role="alert">已过补查窗口，不能回填。请保留缺口并记录复盘。</p>}
      {options && !existing && !expired && row.at_due && (
        <p>补查截止 {localStamp(options.late_until, row.zone)}，不会变为按时封存。</p>
      )}
      {!expired && (
        <>
          <label>
            {claim ? "当前操作人" : "记录人"}
            <input
              required
              className="input"
              maxLength={40}
              value={operator}
              onChange={(e) => setOperator(e.target.value)}
            />
          </label>
          {!claim && (
            <label>
              {kind === "review" ? "原因与下次防漏措施" : "取消原因"}
              <textarea
                required
                className="input"
                maxLength={300}
                value={reason}
                onChange={(e) => setReason(e.target.value)}
              />
            </label>
          )}
          {kind === "review" && <small>只可写入一次，不能抵消逾期、签收或封存检查。</small>}
          <button className="btn btn-primary" disabled={busy || (claim && !options)}>
            {claim
              ? existing
                ? "确认关联"
                : "创建并进入检查"
              : kind === "review"
                ? "记入复盘"
                : "确认取消班次"}
          </button>
        </>
      )}
      {error && <p role="alert">{error}</p>}
    </form>
  );
}

export default function DutyRow({ row, now, reload }: { row: Duty; now: string; reload: () => void }) {
  const [action, setAction] = useState("");
  const sealed = row.state === "on_time" || row.state === "late";
  const active = row.state !== "cancelled";
  const toggle = (key: string) => setAction(action === key ? "" : key);
  return (
    <article className="d-row">
      <div className="row wrap between">
        <div>
          <div className="row wrap">
            <span className={"d-status " + row.state}>{labels[row.state]}</span>
            <h3>
              {row.store} · {row.responsible}
            </h3>
          </div>
          <p>
            {localStamp(row.starts, row.zone)} → {localStamp(row.due, row.zone)} · {row.zone}
          </p>
          <small>
            {row.checklist} · {row.session_id || row.id}
            {row.claimed_by && " · 接手 " + row.claimed_by}
            {row.session_id && " · 留图 " + row.captures + " 次"}
          </small>
        </div>
        <div className="row wrap d-links">
          {active && !row.session_id && row.state !== "planned" && !row.changed_template && (
            <button
              className="btn btn-primary"
              aria-expanded={action === "claim"}
              onClick={() => toggle("claim")}
            >
              {row.unlinked ? "核对关联" : row.at_due ? "检查补做窗口" : "按班开单"}
            </button>
          )}
          {row.session_id && (
            <>
              <Link className="btn" to={(sealed ? "/report/" : "/session/") + row.session_id}>
                {sealed ? "查看台账" : "继续检查"}
              </Link>
              <Link className="btn" to={"/handover/" + row.session_id}>
                {row.waiting ? "交接待签收" : "班次交接"}
              </Link>
              {sealed && (
                <Link className="btn" to={"/verify/" + row.session_id}>
                  复核原件
                </Link>
              )}
            </>
          )}
          {!!row.repeated && (
            <button className="btn" aria-expanded={action === "compare"} onClick={() => toggle("compare")}>
              两单留图比对
            </button>
          )}
          {row.state === "planned" && (
            <button className="btn" onClick={() => toggle("cancel")}>
              取消未来班次
            </button>
          )}
          {active && row.at_due && !row.review_note && (
            <button className="btn" onClick={() => toggle("review")}>
              补充复盘
            </button>
          )}
        </div>
      </div>
      {active && (
        <div className="d-signals">
          {!!row.unlinked && <span>有未关联任务，先核对</span>}
          {!!row.repeated && <span>同店同项出现相同留图，待核原件</span>}
          {!!row.sampled && <span>含演示样张，不作现场证明</span>}
          {row.changed_template && <span>检查表缺失或变更，请核对标准</span>}
          {row.at_due && (!row.claimed_at || row.claimed_at >= row.due) && <span>截止前未关联</span>}
        </div>
      )}
      {row.review_note && (
        <p>
          复盘 / {row.reviewed_by}：{row.review_note}
        </p>
      )}
      {row.cancel_reason && (
        <p>
          取消 / {row.cancelled_by}：{row.cancel_reason}
        </p>
      )}
      {action === "compare" && !!row.repeated && <Compare key={row.captures} row={row} />}
      {action && action !== "compare" && (
        <Action
          key={action}
          kind={action}
          row={row}
          now={now}
          done={() => {
            setAction("");
            reload();
          }}
        />
      )}
    </article>
  );
}
