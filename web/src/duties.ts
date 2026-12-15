import { request } from "./api";

export const labels = {
  planned: "未到开始时间",
  due: "待开始",
  started: "巡检中",
  missing: "到期未关联",
  overdue: "超时未封存",
  on_time: "按时封存",
  late: "逾期封存",
  unknown: "记录需核对",
  cancelled: "已取消",
};

export type Duty = {
  id: string;
  store: string;
  checklist: string;
  responsible: string;
  zone: string;
  day: string;
  starts: string;
  due: string;
  claimed_at: string | null;
  claimed_by: string | null;
  session_id: string | null;
  created_at: string | null;
  completed_at: string | null;
  state: keyof typeof labels;
  waiting: number | null;
  sampled: number;
  repeated: number;
  unlinked: number;
  changed_template: boolean;
  captures: number;
  at_due: boolean;
  review_note: string | null;
  reviewed_by: string | null;
  cancel_reason: string | null;
  cancelled_by: string | null;
};
export type Board = {
  as_of: string;
  start: string;
  days: number;
  rows: Duty[];
  summary: Record<
    | "due"
    | "planned"
    | "missing"
    | "on_time"
    | "late"
    | "waiting"
    | "overdue"
    | "unknown"
    | "flagged"
    | "not_linked_at_deadline",
    number
  >;
};
export type Match = {
  checkpoint_id: string;
  image_sha256: string;
  id: string;
  session_id: string;
  captured_at: string;
  prior_id: string;
  prior_session_id: string;
  prior_captured_at: string;
};
export type Plan = {
  store: string;
  checklist: string;
  responsible: string;
  zone: string;
  first: string;
  days: number;
  weekdays: number[];
  start: string;
  end: string;
};
export type Preview = { fingerprint: string; windows: { day: string; starts: string; due: string }[] };
export type Options = {
  checks: { id: string; created_at: string; status: string; event: string | null }[];
  more: boolean;
  late_until: string;
};

export function post<T>(route: string, data: unknown) {
  return request<T>("/api/duties/" + route, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
}

const clocks = new Map<string, Intl.DateTimeFormat>();
export function localStamp(s: string, zone: string) {
  let clock = clocks.get(zone);
  if (!clock) {
    try {
      clock = new Intl.DateTimeFormat("zh-CN", {
        timeZone: zone,
        year: "numeric",
        month: "2-digit",
        day: "2-digit",
        hour: "2-digit",
        minute: "2-digit",
        hour12: false,
      });
    } catch {
      // Browsers can ship older time zone databases than the Hub.
      return new Date(s).toISOString().slice(0, 16).replace("T", " ") + " UTC";
    }
    clocks.set(zone, clock);
  }
  return clock.format(new Date(s));
}

export function attention(row: Duty) {
  return (
    row.state !== "cancelled" &&
    (!!row.waiting ||
      !!row.sampled ||
      !!row.repeated ||
      row.changed_template ||
      !!row.unlinked ||
      (row.at_due && (!row.claimed_at || row.claimed_at >= row.due)) ||
      ["missing", "overdue", "unknown", "late"].includes(row.state))
  );
}

function cell(value: string | number) {
  const clean = String(value)
    .replace(/[\n\r\t]/g, " ")
    .trim();
  const safe = /^[=+@\-＝＋＠－]/u.test(clean) ? "'" + clean : clean;
  return '"' + safe.replaceAll('"', '""') + '"';
}
export function exportBoard(board: Board) {
  const csv = [
    [
      "营业日",
      "门店",
      "排班号",
      "时区",
      "开始UTC",
      "截止UTC",
      "状态",
      "关联时间UTC",
      "封存时间UTC",
      "到期分母",
      "到期前未关联",
      "待签收",
      "含样张",
      "同图记录",
      "模板变化",
      "有复盘",
      "截至UTC",
    ],
    ...board.rows.map((r) => [
      r.day,
      r.store,
      r.id,
      r.zone,
      r.starts,
      r.due,
      labels[r.state],
      r.claimed_at ?? "",
      r.completed_at ?? "",
      Number(r.at_due && r.state !== "cancelled"),
      Number(r.at_due && r.state !== "cancelled" && (!r.claimed_at || r.claimed_at >= r.due)),
      r.waiting ?? 0,
      r.sampled,
      r.repeated,
      Number(r.changed_template),
      Number(!!r.review_note),
      board.as_of,
    ]),
  ]
    .map((values) => values.map(cell).join(","))
    .join("\r\n");
  download("closing-plan-" + board.start + ".csv", "text/csv", csv + "\r\n");
}

function download(name: string, type: string, text: string) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob(["\ufeff", text], { type: type + ";charset=utf-8" }));
  link.download = name;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(link.href), 5000);
}

export function storeBrief(board: Board) {
  const stores = new Map<string, Duty[]>();
  for (const r of board.rows) {
    const group = stores.get(r.store);
    if (group) group.push(r);
    else stores.set(r.store, [r]);
  }
  return Array.from(stores, ([store, rows]) => {
    const active = rows.filter((row) => row.state !== "cancelled");
    const due = active.filter((row) => row.at_due);
    return {
      store,
      due: due.length,
      onTime: due.filter((row) => row.state === "on_time").length,
      cancelled: rows.length - active.length,
      missed: due.filter((row) => !row.claimed_at || row.claimed_at >= row.due).length,
      toReview: due.filter((row) => attention(row) && !row.review_note).length,
      pending: due.filter((row) => !["on_time", "late"].includes(row.state)).length,
      waiting: active.filter((row) => !!row.waiting).length,
      flags: active.filter((row) => !!row.sampled || !!row.repeated || row.changed_template).length,
    };
  }).sort(
    (a, b) => b.toReview - a.toReview || b.pending - a.pending || a.store.localeCompare(b.store, "zh-CN"),
  );
}

export function exportBrief(board: Board) {
  const lines = [
    "闭店班次复盘 · 从 " + board.start + " 起 " + board.days + " 个营业日",
    "统计截至 " + board.as_of + "，只含已发布的计划，未排班的门店不在统计内。",
    "前四项只看已到期班次；未封存包括状态异常；待复盘指到期、需核对且暂缺复盘的班次。",
    "各项可重叠。封存只反映时点，不证明现场安全。请回 Hub 查原件并安排现场核对。",
    "",
  ];
  for (const item of storeBrief(board)) {
    lines.push(
      item.store.replace(/[\r\n\t]/g, " "),
      "按时封存/到期 " +
        item.onTime +
        "/" +
        item.due +
        "  截止前未关联 " +
        item.missed +
        "  尚未封存 " +
        item.pending +
        "  待复盘 " +
        item.toReview,
      "全期：待签收 " + item.waiting + "  留图或模板提示 " + item.flags + "  取消 " + item.cancelled,
      "",
    );
  }
  download("closing-brief-" + board.start + ".txt", "text/plain", lines.join("\r\n"));
}
