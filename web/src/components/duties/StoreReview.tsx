import { useMemo } from "react";
import { storeBrief, exportBrief, type Board } from "../../duties";

export default function StoreReview({ board, select }: { board: Board; select: (store: string) => void }) {
  const groups = useMemo(() => storeBrief(board), [board]);
  if (!groups.length) return null;
  return (
    <details className="d-review">
      <summary>门店复盘摘要 · {groups.length} 店</summary>
      <p>
        按到期待复盘数优先显示。未封存包含异常记录。待复盘指已到期、需核对且暂缺复盘的班次。各列可能重叠。
      </p>
      <div className="d-wrap" tabIndex={0} aria-label="按门店查看排班汇总">
        <table>
          <thead>
            <tr>
              <th>门店</th>
              <th>按时 / 到期</th>
              <th>截止前未关联</th>
              <th>未封存</th>
              <th>待复盘</th>
              <th>全期待签收</th>
              <th>全期留图或模板提示</th>
              <th>全期取消</th>
            </tr>
          </thead>
          <tbody>
            {groups.map((item) => (
              <tr key={item.store}>
                <th scope="row">
                  <button
                    className="btn"
                    aria-label={"只看 " + item.store}
                    onClick={() => select(item.store)}
                  >
                    {item.store}
                  </button>
                </th>
                <td>
                  {item.onTime} / {item.due}
                </td>
                <td>{item.missed}</td>
                <td>{item.pending}</td>
                <td>{item.toReview}</td>
                <td>{item.waiting}</td>
                <td>{item.flags}</td>
                <td>{item.cancelled}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="row wrap">
        <button className="btn" onClick={() => exportBrief(board)}>
          下载简报 TXT
        </button>
        <button className="btn" onClick={() => select("")}>
          恢复同期全部门店
        </button>
        <small>简报只导出门店和数量，不含员工字段、照片及备注。</small>
      </div>
    </details>
  );
}
