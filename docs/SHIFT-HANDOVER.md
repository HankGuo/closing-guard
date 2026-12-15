# 门店班次交接 · Hub / Web pilot

## 为什么做这一块

- [KitchenConfidential：值班主管漏掉不同工位的闭店事项，2024-05-20](https://www.reddit.com/r/KitchenConfidential/comments/1cwpd1y/)。发帖人描述靠记忆和口头信任，事后才知道别的工位没完成；讨论提出工位清单和主管复查两层。
- [KitchenConfidential：早班与晚班交接，2019-06-27](https://www.reddit.com/r/KitchenConfidential/comments/c5zu08/)。评论中有后厨并未看到管理者制定的检查表、第二天仍需补做的经历。
- [独立餐厅闭店检查原始研究](https://pmc.ncbi.nlm.nih.gov/articles/PMC1224403/)。店内研究把明确的闭店项与主管反馈合用，并用次日对照抽查核实完成情况。是单一现场、组合干预，不能推断任何一种软件的单独效果。
- [零售/餐厅交班参考模板（MaintainIQ）](https://maintainiq.com/downloads/shift-change-checklist-maintainiq.pdf#page=1)。这是厂商提供的参考，不是客户反馈或成交证据。

这些材料只说明要找得到漏项、知道谁接手、下次还能复查；不能证明有人会为本项目付费。
本试点不做排班、POS、监控、绩效排名，也不追加一张要求把全店重新打勾的表。

## 门店用法

1. 晚班在「交接看板」打开未结束任务。按开始时间从旧到新展示，不局限于首页最近 20 条。
   待拍照、待重拍或核查、待人工复核分别列出，有在库照片时可以查看。
2. 在「发起交接」填写交班人、接手人和下一步备注。保存当时待办、证据引用、人员与时间；
   交接不会复制或外发照片，也不会自动通知接手人。值班人员自行告知接手人。
3. 接手人在同一 Hub 点「签收交接」。当前待办会继续随新照片与复核更新；
   历史记录保留交接当时的待办。新的交接取代当前记录，旧记录只读。并发保存时，旧页面
   要刷新后才能发起新交接，不会直接覆盖另一人的记录。
4. 按待办逐项拍照、现场复核。**签收不改变照片结论，不使任一项通过，不生成台账。**
   正式报告仍由原封存规则决定。文件缺失联系管理员恢复存档；不能靠交班备注当作证据。
   此页面不做整链校验，归档报告应另看证据链校验结果。

## 试点边界

- Hub 本机 SQLite 保存交接；升级时创建新表与索引，不改旧记录，备份与恢复同
  [Hub 试点说明](HUB-PILOT.md)。Android 客户端不在这轮范围内。
- Hub API 没有内置账号认证；人名是自报标签，**签收不是身份验证、电子签名或安全证明**。
  仅在可信本机或经身份鉴别的门店网关内使用；不要暴露公网。备注、名字、照片引用须按门店
  授权的数据范围保存，不要填入手机号、支付信息或其他敏感内容。
- 第一家店只试 7 个完整班次：开班人员是否能找到最早的未闭环任务，是否知道下一步和接手人，
  交接填写至签收多久，是否有重复建单、遗漏或劳动负担增加。不声称预测安全事故或代替合规检查。

## 构建与复验

```bash
cd web && npm ci && npm run build && cd ..
.venv/bin/python -m pytest -q server/tests/test_handover_workflow.py
# 可选真实浏览器验证；当前 .venv 已安装 Playwright，路径指向可用的 Chromium。
CG_BROWSER_PATH=/path/to/chromium .venv/bin/python -m pytest -q server/tests/test_handover_workflow.py
```

HTTP 与浏览器测试使用真实 Uvicorn、SQLite、Chromium UI、图片上传、人工复核和 PDF；
仅视觉模型用本机固定响应。没有测试真实门店、真实权重、物理开关或安卓。
