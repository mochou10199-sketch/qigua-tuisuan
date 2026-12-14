# 并发、延迟与数据保护配置

## 运行配置

后端读取 `QIGUA_*` 环境变量。项目提供了 [deploy/qigua.env.example](/Users/t16639109757163.com/Desktop/codex项目/起卦推算/deploy/qigua.env.example)；生产环境应复制一份到不纳入版本控制的路径，填写真实域名、数据目录和 HMAC secret，然后再启动服务。

默认仍只监听 `127.0.0.1`，适合桌面模式。对外提供服务时，应放在 TLS 反向代理后，并将 `QIGUA_API_HOST=0.0.0.0`、`QIGUA_CORS_ORIGIN` 设置为实际前端来源。`QIGUA_TRUST_PROXY_HEADERS=true` 只有在代理会覆盖 `X-Forwarded-For` 时才可开启。

当前 API 没有内置账号、会话和租户隔离；把 host 改成 `0.0.0.0` 之前，反向代理必须补上身份认证、TLS、请求大小限制和按用户限流。仅调整线程数不能把本地桌面 API 直接变成可公开访问的多租户服务。

1000 个连接的目标配置由三层组成：

- `QIGUA_MAX_INFLIGHT=1000` 限制已接入但尚未完成的请求数，避免无限创建线程。
- `QIGUA_WORKER_THREADS=64` 使用有界线程池执行短请求；`QIGUA_REQUEST_QUEUE=2048` 给内核监听队列留出突发余量。
- `QIGUA_RATE_LIMIT_PER_MINUTE=6000` 允许 1000 人的短时突发，同时限制单客户端的持续滥用；公网部署还应在反向代理按用户身份限流。

这些参数是容量起点，不是“1000 人 SLA”的证明。真实上线前必须在目标机器、目标代理和目标数据库目录上运行压测，并观察 CPU、内存、SQLite 写锁、错误率和 p95/p99。

## 哪些接口可以毫秒级

`/api/health`、`/api/meta`、规则读取以及带相同输入的 `/api/bazi`、`/api/qigua` 会使用短 TTL 内存缓存。缓存键由设备密钥或 `QIGUA_HASH_SECRET` 计算的 HMAC-SHA-256 摘要组成，日志、指标和缓存中不会出现出生时间等原始输入。响应带有 `X-Response-Time-Ms`，`/api/metrics` 还会返回最近样本的 p50/p95/p99。

排盘和起卦仍会为历史页写入 SQLite；因此“首次计算 + 历史写入”的端到端延迟可能高于缓存命中延迟。`QIGUA_HISTORY_ENABLED=false` 可用于无历史保存的只读压测，不能用于需要历史归档的正式配置。

并发部署模板把 `QIGUA_HISTORY_MODE` 设为 `async`：接口先返回带 `persist_status=queued` 的记录摘要，再由单独的 SQLite writer 写入密文。这样不会让 1000 个 HTTP worker 同时争抢写锁；如果必须在响应返回前确认已经落盘，把它改回 `sync`，并接受更高的尾延迟。异步模式在进程异常退出时可能丢失尚未写入的队列项，因此需要强持久化时应使用 `sync`。

Stone v9 神经网络会加载 MLX 基座并运行生成进程，冷启动和生成天然是秒级。五个确定性板块都可以把已完成的结构化报告交给 Stone 做异步白话增强；确定性结果不会等待模型，也不会由模型改写。报告的 `question_category` 和 `analysis_lens` 会一起传给 Stone，保证事业、财运、感情等解释视角不被合并成一个综合段落。若模型返回的用户可见字段没有保留类别视角，运行时会引用同一确定性报告补齐 summary、explanation 和 user_facing_note，规则/来源字段保持不变。后端保留原有同步接口以兼容已有调用，同时支持：

```bash
curl -i -X POST http://127.0.0.1:8765/api/stone/generate \
  -H 'Content-Type: application/json' \
  -d '{"prompt":"请按月令优先解释日主旺衰","max_tokens":160,"async":true}'
# 202 Accepted，响应里有 job_id 和 status_url
curl http://127.0.0.1:8765/api/stone/jobs/<job_id>
```

异步接口的受理响应可以保持毫秒级，但不能把模型完成时间写成毫秒级；模型队列默认只有一个 MLX 槽位，最多保留 32 个待处理任务，避免 1000 个请求同时启动 1000 个模型进程。

报告接口的 `report.stone` 字段会返回 `queued`、`completed`、`unavailable`、`failed` 或 `disabled`。前端只在状态为 `queued/running` 时轮询任务；任务失败或模型输出未通过 rule/source guardrail 时，仍保留确定性报告并展示待复核状态。Stone v9 数据集当前为 1425 条（982 train / 224 valid / 219 test），其中 660 条分类契约样本；五个领域均有三类切分样本，发布闸门要求每个领域的生成场景全部通过，并要求 5 个板块在 11 种问题类型下都有不同的 `analysis_lens` 和白话结论。语义分类评估同时记录原始适配器通过数 18/55 和运行时契约修复后 55/55，不把后者宣称为纯模型能力。

## 数据保护

项目使用两种不同的机制：

1. 历史记录和人工标注的可恢复 payload 继续使用 AES-256-GCM；设备密钥位于 `backend/data/.device.key`，进程会尝试设置为仅所有者可读。
2. 请求缓存键、完整性字段和可关联指纹使用 HMAC-SHA-256。数据库新增 `payload_hash` 字段，对密文做完整性校验；篡改后读取会失败。HMAC 是不可逆摘要，不是加密，不能用它恢复用户数据。

生产环境应将数据目录权限限制给服务用户，固定 `QIGUA_HASH_SECRET`，并通过 TLS 保护网络传输。轮换 HMAC secret 前应规划旧记录兼容和回写流程；AES 设备密钥也必须备份，否则历史密文无法恢复。

## 压测

使用标准库脚本测量客户端真实延迟：

```bash
# 接入能力
python3 backend/load_test.py --endpoint /api/health --requests 1000 --concurrency 1000

# 缓存命中 + SQLite 历史写入路径
python3 backend/load_test.py --endpoint /api/qigua --requests 1000 --concurrency 1000

# 查看服务端最近样本
curl http://127.0.0.1:8765/api/metrics
```

结果至少要记录成功率、p50、p95、p99、最大延迟和吞吐。只有目标环境的压测结果达到产品 SLA 后，才能对外宣称相应的并发和延迟等级。

## 当前工作区基线（2026-10-21）

在本机 bundled Python、64 个 API worker、2048 监听队列、1000 个在途上限和异步历史 writer 下，分别运行 1000 个请求（客户端并发 64）：

- `/api/health`：成功率 100%，客户端 p50 23.5ms、p95 27.5ms。
- `/api/qigua`：成功率 100%，客户端 p50 29.6ms、p95 41.3ms；服务端 `/api/metrics` 会继续记录 p50/p95/p99。
- Stone `async` 受理：响应只提交本地任务并返回 `job_id`，模型完成仍是秒级，由任务状态接口查询；模型输出守卫失败时保留确定性结果并降级为待复核。

本机一次性打开 500–1000 个全新 TCP 连接时，macOS 客户端出现连接重置；服务端指标没有 429 或业务错误。该结果反映本机 socket/监听队列压力，不能替代生产反向代理和目标机器的 1000 连接压测。项目把 1000 作为有界接入上限配置，但没有把它宣称为已验证的 1000 人 SLA。
