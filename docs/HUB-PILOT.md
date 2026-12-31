# 门店 Hub：检查待办与断点恢复

**适用范围**：运行本仓库 FastAPI 和 Web 的单店 Hub。不是 Android 独立版的恢复机制。
事件到达只会创建检查待办；没有自动 RTSP 抓拍，不自动签字、不承诺消息到达时效。

## 接入与检查

1. 按 [README](../README.md) 启动服务。默认绑定 `127.0.0.1`。会话、确认、台账、
   开关、排班和交接接口需要 Bearer 令牌。未设置 `CG_API_TOKEN` 时，Hub 会生成令牌并写入
   `runs/hub.token`，启动日志也会打印。`GET /api/health` 保持公开，便于探活。
   局域网演示必须显式设置 `HOST=0.0.0.0`，并继续把端口限制在受控网络内；不要暴露到公网。
2. 管理员选定检查表、配置本地模型。开关侧发送门店和事件信息时带上令牌，例如：

   ```bash
   TOKEN="${CG_API_TOKEN:-$(tr -d '\n' < runs/hub.token)}"
   curl -fsS -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
     -d '{"store_id":"demo","store_name":"演示店","event":"lights_off","checklist_id":"restaurant_closing"}' \
     http://127.0.0.1:8010/api/hooks/trigger
   curl -fsS -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8010/api/hooks/runs
   ```

   浏览器打开 Hub 后先输入同一令牌。页面会换成 HttpOnly cookie，之后照片和 PDF 链接可继续打开。

3. 新任务返回 `session_status: open` 和 `capture_count: 0`。保存 `session_id`。
   任务列表显示最近 20 次触发和会话现状；拍摄次数包含重拍，不能当作完成项数。
   可用 `GET /api/sessions/{session_id}` 查看各项，或从 Web 首页「最近的检查」点「继续检查」。
   首页每 15 秒刷新最近 20 个会话。旧的未结束任务可从[交接看板](SHIFT-HANDOVER.md)打开，不必记会话 ID。
4. 员工拍照并复核。缺图、画质不合格、判定失败或人工驳回时必须补拍；
   关键项即使 AI 初审通过也要人工确认。非画质原因的 `unsure` 可以人工复核。
   未完成的会话请求正式 HTML/PDF 返回 409。封存后不接受追加证据或修改人工确认。
   若生成 PDF 时进程中断，重启后重新请求报告即可。校验接口不能证明人、时间或现场真实性；
   人工动作和备注不在照片哈希链内。

## 重试、通知与配置边界

- `CG_HOOK_IDEMPOTENCY_SEC` 是按 **门店 ID + 事件名** 计算的接收时间窗口，默认 300 秒。
  同一窗口重发不会重建或重复提醒，返回原会话和原提醒状态，包括原会话已经完成的情况。
  窗口外是新任务，**续检请使用原会话 ID**。保证本机时钟正确，避免时钟跳变影响去重。
- 未设置 `CG_ALERT_WEBHOOK_URL` 时只留本地记录，`channel: local_log, delivered: false`。
  仅在经授权后由管理员在服务端配置目标。开关请求里的旧字段 `notify_webhook_url`
  只能与配置完全一致，否则返回 400；迁移时应从请求中删除该字段，勿把令牌写进仓库。
  消息可能包含门店、事件来源和会话 ID，不含照片。发送失败不撤销待办，HTTP 2xx
  仅表示对端接受请求，不表示用户已读。如进程在发送前后中断，记录可能保持
  `pending`，请人工核对，系统不会自行重复投递。
- SQLite 在首次启动时增加 `hook_runs` 表与索引，不删除旧会话。旧版本的内存防抖和通知历史
  不会补录，升级前已开始的检查仍从原会话打开。停机备份完整 `runs/` 和自定义
  `CG_DB_PATH`，保留原始路径和检查表；回滚时先停机、保留新数据副本，不覆盖店员新记录。
  不在同一数据库上同时运行新旧服务。

## 复验

```bash
.venv/bin/python -m pytest -q server/tests/test_hooks.py server/tests/test_hook_restart.py
```

POSIX 下的重启用例启动真实 Uvicorn、上传测试图、检查空白图被拦截、重启恢复及去重、
人工复核、生成 PDF 并复算证据链。只有视觉服务以本地固定响应代替。
这不等同于真实门店或真实模型验收；另按 [测试说明](TESTING.md) 在本机运行
`make e2e`，并用授权的门店样例单独验证模型和消息通道。不要为测试制造真实危险。
