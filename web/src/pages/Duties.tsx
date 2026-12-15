import { useEffect, useMemo, useState } from "react";
import { request } from "../api";
import { attention, exportBoard, type Board } from "../duties";
import DutyRow from "../components/duties/DutyRow";
import PlanForm from "../components/duties/PlanForm";
import StoreReview from "../components/duties/StoreReview";
import "./duties.css";

const tabs = ["需核对", "当前可做", "全部"];

export default function Duties() {
  const [planOpen, setPlanOpen] = useState(false);
  const [board, setBoard] = useState<Board | null>(null);
  const [filter, setFilter] = useState(2);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [tick, setTick] = useState(0);
  const [search, setSearch] = useState("");
  const [day, setDay] = useState("");
  const [days, setDays] = useState(14);
  const reload = () => setTick((n) => n + 1);
  useEffect(() => {
    let live = true;
    let timer: number;
    async function run() {
      try {
        const data = await request<Board>("/api/duties" + query);
        if (live) {
          setBoard(data);
          setError("");
        }
      } catch (e) {
        if (live) {
          setBoard(null);
          setError((e as Error).message);
        }
      } finally {
        if (live) timer = window.setTimeout(run, 20000);
      }
    }
    void run();
    return () => {
      live = false;
      window.clearTimeout(timer);
    };
  }, [query, tick]);
  function load(start: string, count: number, store: string) {
    const params = new URLSearchParams({ days: String(count) });
    if (start) params.set("start", start);
    if (store.trim()) params.set("store", store.trim());
    setQuery("?" + params.toString());
    setBoard(null);
    setFilter(2);
    setError("");
    reload();
  }
  const groups = useMemo(() => {
    if (!board) return [[], [], []];
    const rows = board.rows;
    return [
      rows.filter(attention),
      rows.filter((r) => ["due", "started", "overdue"].includes(r.state)),
      rows,
    ];
  }, [board]);
  const summary = board?.summary;
  return (
    <section className="duty-page stack">
      <div className="row between wrap">
        <div>
          <div className="eyebrow">SHIFT LEDGER · HUB</div>
          <h1>闭店排班</h1>
        </div>
        <button className="btn btn-primary" aria-expanded={planOpen} onClick={() => setPlanOpen(!planOpen)}>
          {planOpen ? "收起排班" : "新增排班"}
        </button>
      </div>
      <p>按门店营业日核对。即使没有开关事件或巡检记录，到期的班次也在分母里。</p>
      {planOpen && (
        <PlanForm
          onPublish={(plan, count) => {
            setNotice("已发布 " + count + " 班，切换到本次排班范围。");
            setDay(plan.first);
            setDays(plan.days);
            setSearch(plan.store);
            setPlanOpen(false);
            load(plan.first, plan.days, plan.store);
          }}
        />
      )}
      {notice && <p role="status">{notice}</p>}
      <form
        className="d-search"
        onSubmit={(e) => {
          e.preventDefault();
          setNotice("");
          load(day, days, search);
        }}
      >
        <label>
          起始营业日
          <input className="input" type="date" value={day} onChange={(e) => setDay(e.target.value)} />
        </label>
        <label>
          查看天数
          <input
            className="input"
            type="number"
            required
            min={1}
            max={31}
            value={days || ""}
            onChange={(e) => setDays(Number(e.target.value))}
          />
        </label>
        <label>
          门店全名
          <input
            className="input"
            placeholder="全部门店"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            maxLength={80}
          />
        </label>
        <button className="btn">查询</button>
      </form>
      {error && (
        <p role="alert">
          {error}{" "}
          <button className="btn" onClick={reload}>
            重试
          </button>
        </p>
      )}
      {!board && !error && <p role="status">同步排班…</p>}
      {board && summary && (
        <>
          <div className="d-stats">
            <div>
              <small>按时封存 / 已到期</small>
              <strong>
                {summary.on_time} / {summary.due}
              </strong>
              <small>共计划 {summary.planned} 班</small>
            </div>
            <div className={summary.missing ? "warning" : ""}>
              <small>到期未关联</small>
              <strong>{summary.missing}</strong>
              <small>截止前未关联 {summary.not_linked_at_deadline}</small>
            </div>
            <div className={summary.overdue ? "warning" : ""}>
              <small>超时未封存</small>
              <strong>{summary.overdue}</strong>
              <small>逾期封存 {summary.late}</small>
            </div>
            <div>
              <small>交接待签收</small>
              <strong>{summary.waiting}</strong>
              <small>留图或模板提示 {summary.flagged}</small>
            </div>
          </div>
          <StoreReview
            board={board}
            select={(store) => {
              setNotice("");
              setDay(board.start);
              setDays(board.days);
              setSearch(store);
              load(board.start, board.days, store);
            }}
          />
          <div className="row between wrap">
            <div className="row wrap d-tabs">
              {tabs.map((name, i) => (
                <button key={name} className="btn" aria-pressed={filter === i} onClick={() => setFilter(i)}>
                  {name} {groups[i].length}
                </button>
              ))}
            </div>
            <button
              className="btn btn-ghost"
              disabled={!board.rows.length}
              onClick={() => exportBoard(board)}
            >
              下载查询范围 CSV
            </button>
          </div>
          <small>
            从 {board.start} 起 {board.days} 天 · 更新于 {new Date(board.as_of).toLocaleString()} · 每 20
            秒刷新。CSV 含门店、不含姓名与复盘原文。封存只统计时间，不代表安全结论。
          </small>
          {summary.unknown > 0 && <p role="alert">另有 {summary.unknown} 班记录状态异常，请逐单核对。</p>}
          {!groups[filter].length && (
            <div className="card pad">
              {board.rows.length
                ? "当前筛选没有班次。"
                : "未找到排班；没有计划不等于检查完成。请先新增排班或切换日期。"}
            </div>
          )}
          {groups[filter].map((row) => (
            <DutyRow key={row.id + row.state} row={row} now={board.as_of} reload={reload} />
          ))}
        </>
      )}
    </section>
  );
}
