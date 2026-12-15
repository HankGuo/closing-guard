import { useEffect, useState } from "react";
import { api, request } from "../../api";
import { localStamp, type Match, type Duty } from "../../duties";

export default function Compare({ row }: { row: Duty }) {
  const [data, setData] = useState<{ matches: Match[]; more: boolean } | null>(null);
  const [error, setError] = useState("");
  const [checking, setChecking] = useState(false);
  const [check, setCheck] = useState("");
  const [index, setIndex] = useState(0);
  useEffect(() => {
    let live = true;
    request<{ matches: Match[]; more: boolean }>("/api/duties/" + row.id + "/repeats")
      .then((result) => {
        if (live) setData(result);
      })
      .catch((e) => {
        if (live) setError(e.message);
      });
    return () => {
      live = false;
    };
  }, [row.id]);
  if (error) return <p role="alert">{error}</p>;
  if (!data) return <p role="status">正在查找相同留图…</p>;
  const item = data.matches[index];
  if (!item) return <p role="alert">未能重现此提示，请刷新检查。</p>;
  const current = [item.id, item.session_id, item.captured_at, "本次"];
  const previous = [item.prior_id, item.prior_session_id, item.prior_captured_at, "上次同图"];
  async function recheck() {
    setChecking(true);
    setCheck("");
    try {
      const results = await Promise.all([api.verify(item.session_id), api.verify(item.prior_session_id)]);
      setCheck(
        results
          .map(
            (v, i) =>
              (i ? "上次" : "本次") +
              "：" +
              (!v.valid
                ? "原件或记录不匹配"
                : v.matches_session
                  ? "原件与封存记录一致"
                  : "链字段与原件相符，未封存或摘要不一致"),
          )
          .join(" · "),
      );
    } catch {
      setCheck("未完成核对，请检查 Hub 与原件是否可用。");
    } finally {
      setChecking(false);
    }
  }
  return (
    <div className="d-compare">
      <div className="row wrap between">
        <h3>留图比对 · {item.checkpoint_id}</h3>
        {data.matches.length > 1 && (
          <select
            className="select"
            aria-label="切换留图"
            value={index}
            disabled={checking}
            onChange={(e) => {
              setIndex(Number(e.target.value));
              setCheck("");
            }}
          >
            {data.matches.map((m, i) => (
              <option value={i} key={m.id}>
                {i + 1} / {data.matches.length} · {m.checkpoint_id}
              </option>
            ))}
          </select>
        )}
      </div>
      <p>入库时标准化图片摘要相同，可能是样张、误传或重复使用。请查看现场原件，不能据此认定违规。</p>
      <small>
        SHA-256 · {item.image_sha256}
        {data.more && " · 仅显示最近 20 对"}
      </small>
      <div className="d-pair">
        {[current, previous].map(([id, sid, when, title]) => (
          <figure key={id}>
            <a href={"/api/evidence/" + id + "/image"} target="_blank" rel="noopener noreferrer">
              <img src={"/api/evidence/" + id + "/image"} alt={title + "留图，点击查看原件"} />
            </a>
            <figcaption>
              {title} · {localStamp(when, row.zone)} · {row.zone}
              <br />
              <small>{sid}</small>
            </figcaption>
          </figure>
        ))}
      </div>
      <button className="btn" disabled={checking} onClick={() => void recheck()}>
        {checking ? "正在逐张重算…" : "重算两单原件与证据链"}
      </button>
      {check && <p aria-live="polite">{check}</p>}
    </div>
  );
}
