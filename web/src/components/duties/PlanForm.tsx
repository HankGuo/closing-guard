import { useEffect, useState, type FormEvent } from "react";
import { request } from "../../api";
import { localStamp, post, type Plan, type Preview } from "../../duties";

const weekdays = ["一", "二", "三", "四", "五", "六", "日"];
const defaultZone = "Asia/Shanghai";
function todayInChengdu() {
  return new Intl.DateTimeFormat("sv-SE", { timeZone: defaultZone }).format(new Date());
}

export default function PlanForm({ onPublish }: { onPublish: (plan: Plan, count: number) => void }) {
  const [templates, setTemplates] = useState<{ id: string; name: string }[]>([]);
  const [error, setError] = useState("");
  const [preview, setPreview] = useState<Preview | null>(null);
  const [busy, setBusy] = useState(false);
  const [plan, setPlan] = useState<Plan>(() => ({
    store: "",
    checklist: "",
    responsible: "",
    zone: defaultZone,
    first: todayInChengdu(),
    days: 7,
    weekdays: [0, 1, 2, 3, 4, 5, 6],
    start: "21:30",
    end: "23:30",
  }));
  useEffect(() => {
    let alive = true;
    request<{ id: string; name: string }[]>("/api/checklists")
      .then((list) => {
        if (alive) {
          setTemplates(list);
          setPlan((p) => ({ ...p, checklist: list[0]?.id ?? "" }));
          if (!list.length) setError("没有可用检查表。");
        }
      })
      .catch(() => {
        if (alive) setError("检查表加载失败，请重新打开排班。");
      });
    return () => {
      alive = false;
    };
  }, []);
  function patch(data: Partial<Plan>) {
    setPlan({ ...plan, ...data });
    setPreview(null);
    setError("");
  }
  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      if (!preview) setPreview(await post<Preview>("preview", plan));
      else {
        const reply = await post<{ ids: string[] }>("publish", { plan, fingerprint: preview.fingerprint });
        onPublish(plan, reply.ids.length);
      }
    } catch (e) {
      setPreview(null);
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <form className="card pad stack" onSubmit={submit}>
      <h2>生成班次</h2>
      <p className="muted">按门店时区排班，每次最多 31 天。截止早于开始表示跨夜。已过期的计划不可追填。</p>
      <fieldset disabled={busy}>
        <div className="d-fields">
          <label>
            门店名称
            <input
              required
              className="input"
              value={plan.store}
              maxLength={80}
              placeholder="锦江店"
              onChange={(e) => patch({ store: e.target.value })}
            />
          </label>
          <label>
            责任班组
            <input
              required
              className="input"
              value={plan.responsible}
              maxLength={40}
              placeholder="晚班 A 组"
              onChange={(e) => patch({ responsible: e.target.value })}
            />
          </label>
          <label>
            检查表
            <select
              required
              className="select"
              value={plan.checklist}
              onChange={(e) => patch({ checklist: e.target.value })}
            >
              {templates.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.name}
                </option>
              ))}
            </select>
          </label>
          <label>
            门店时区
            <input
              className="input"
              required
              maxLength={64}
              value={plan.zone}
              list="zones"
              onChange={(e) => patch({ zone: e.target.value })}
            />
            <datalist id="zones">
              {[defaultZone, "Asia/Tokyo", "Europe/London", "America/New_York", "UTC"].map((z) => (
                <option key={z} value={z} />
              ))}
            </datalist>
          </label>
          <label>
            首个营业日
            <input
              required
              type="date"
              className="input"
              value={plan.first}
              onChange={(e) => patch({ first: e.target.value })}
            />
          </label>
          <label>
            天数
            <input
              required
              type="number"
              min={1}
              max={31}
              className="input"
              value={plan.days || ""}
              onChange={(e) => patch({ days: Number(e.target.value) })}
            />
          </label>
          <label>
            开始时间
            <input
              required
              type="time"
              className="input"
              value={plan.start}
              onChange={(e) => patch({ start: e.target.value })}
            />
          </label>
          <label>
            截止时间
            <input
              required
              type="time"
              className="input"
              value={plan.end}
              onChange={(e) => patch({ end: e.target.value })}
            />
          </label>
        </div>
        <p>每周执行日</p>
        <div className="d-week">
          {weekdays.map((d, i) => (
            <button
              type="button"
              className="btn"
              key={i}
              aria-label={"星期" + d}
              aria-pressed={plan.weekdays.includes(i)}
              onClick={() =>
                patch({
                  weekdays: plan.weekdays.includes(i)
                    ? plan.weekdays.filter((v) => v !== i)
                    : [...plan.weekdays, i],
                })
              }
            >
              {d}
            </button>
          ))}
        </div>
      </fieldset>
      {preview && (
        <div className="d-preview">
          <h3>
            核对 {preview.windows.length} 班 · {plan.zone}
          </h3>
          {preview.windows.map((w) => (
            <p key={w.day}>
              {localStamp(w.starts, plan.zone)} → {localStamp(w.due, plan.zone)}
            </p>
          ))}
        </div>
      )}
      {error && <p role="alert">{error}</p>}
      <button className="btn btn-primary" disabled={busy || !plan.checklist || !plan.weekdays.length}>
        {preview ? "确认发布班次" : "预览排班"}
      </button>
    </form>
  );
}
