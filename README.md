# 玄衡 · 本地术数工作台

基于 FDE 工程文档包搭建的本地化八字排盘、梅花易数、奇门遁甲、小六壬和六爻算卦工作台。

## 当前实现

- Electron + React + Vite 界面
- Python 本地计算服务（仅监听 `127.0.0.1`）
- SQLite 本地历史记录，payload 使用 AES-256-GCM 加密
- 有界并发 API：64 个工作线程、1000 个在途请求上限、短 TTL HMAC 缓存和按客户端限流
- HMAC-SHA-256 请求指纹与密文完整性校验；哈希用于摘要/校验，AES-256-GCM 用于可恢复历史数据
- 八字排盘：公历/农历输入、节气定月、四柱、十神、藏干、纳音、五行统计、地支关系、大运
- 梅花易数：时间起卦、数字起卦、手动指定上下卦，输出本卦/互卦/变卦/错卦/综卦、体用关系
- 奇门遁甲：按时间生成阴/阳遁、局数、九宫、九星、八门、八神和当前关注宫
- 小六壬：支持时间起课和三数字起课，输出大安、留连、速喜、赤口、小吉、空亡及逐步落点
- 六爻算卦：支持时间起卦和六爻手动输入，识别动爻并输出本卦、变卦、互卦和逐爻依据
- 规则库：JSON 配置、流派与版本隔离、命中规则和来源追溯
- 本地知识库：登记《周易》经传、《说卦传》、《梅花易数》、《皇极经世》、《渊海子平》、《三命通会》及道家思想类经典的版本入口和使用边界
- 报告：模板化、确定性、可解释；先给问题对应的白话结论，再列出卦象/命盘依据、下一步建议和适用边界

三类新增术数当前使用 `qimen-0.1.0`、`xiaoliuren-0.1.0` 和 `liuyao-0.1.0` 透明基线，结果保留公式、规则版本和适用边界，便于后续按确定流派补充校验。奇门遁甲完整排局、六爻纳甲/六亲/世应等流派差异较大的部分，需在确定授权底本并完成案例复核后再作为正式生产规则。

当前知识库只保存书目元数据和结构化规则摘要，不批量下载古籍全文；`/api/knowledge` 可查看来源登记。0.2 规则集仍需授权底本与人工案例复核。

规则训练/编译：

```bash
npm run train:rules
```

当前训练模式是确定性规则编译与回放，不是机器学习拟合；只有补充带人工核验结果的案例数据后，才适合统计评估规则准确率。

## 运行

```bash
npm install
npm run dev
```

然后打开 `http://127.0.0.1:5173`。

面向并发部署的环境变量模板见 [deploy/qigua.env.example](/Users/t16639109757163.com/Desktop/codex项目/起卦推算/deploy/qigua.env.example)，容量和压测说明见 [docs/SCALING.md](/Users/t16639109757163.com/Desktop/codex项目/起卦推算/docs/SCALING.md)。默认仍只监听本机；对外部署必须放在 TLS 反向代理后，并用目标机器实测 p95/p99。`backend/load_test.py` 可发送 1000 个并发请求并输出客户端延迟。

桌面模式：

```bash
npm run desktop
```

后端单元测试：

```bash
npm run test:backend
```

若使用 Python 直接运行，需要先安装本地依赖：

```bash
python3 -m pip install -r backend/requirements.txt
```

项目会优先从 `backend/vendor` 加载依赖，适合离线运行；不调用外部 API 或云端大模型。

## Stone 模型实验线

`stone/` 是可选的本地模型适配线：基于 Apple Silicon 的 MLX-LM，对官方 Qwen3-0.6B 的 MLX 4bit 版本做 LoRA/QLoRA 适配，产物命名为 `stone`。项目里没有找到约 60M 参数的官方 Qwen 0.06B 型号，因此配置保留 `requested_base_model` 记录，并选择更接近该意图的 Qwen3-0.6B；旧版 Qwen2.5-0.5B 适配器仍保留为回退。

数据采集有明确的版权闸门：公开领域文本才允许下载全文；论文默认只保存标题、摘要、来源和哈希；版本或转录权不明确的古籍只保存元数据，不直接进入训练集。运行前需要在 Apple Silicon、Python 3.10+ 环境安装 `mlx-lm[train]`，推荐使用项目隔离环境 `.stone-venv`：

```bash
python3 stone/collect_sources.py
python3 stone/build_dataset.py
python3 stone/train_mlx.py --iters 600 --resume-adapter-file stone/artifacts/stone-qwen3-0.6b-v2/0000400_adapters.safetensors
python3 stone/evaluate.py
python3 stone/release_gate.py
```

启动本地前端和 API 后，可用以下接口查询状态或调用当前适配器：

```bash
curl http://127.0.0.1:8765/api/stone/status
curl -X POST http://127.0.0.1:8765/api/stone/generate \
  -H 'Content-Type: application/json' \
  -d '{"prompt":"请给出带 rule_id 和 source_id 的可审计说明","max_tokens":160}'
```

生成响应还会带 `quality.needs_review` 和 `guardrail.blocked`；若模型输出的 rule_id、source_id 或 JSON 与本地规则/来源不一致，后端会降级为结构化 `needs_review`，同时保留一小段 draft_excerpt 供人工诊断。

训练集是规则约束的 SFT 数据，保留 `source_id`、规则 ID、来源许可和使用边界；规则引擎仍然独立运行，模型不能覆盖确定性排盘或规则证据。模型适配器写入 `stone/artifacts/`，下载的原始资料和生成数据写入 `stone/data/`，这些目录默认不提交到 Git。

当前发行版是 v9：在原有资料白名单基础上，五个板块的规则和来源都进入 Stone 训练与发布闸门；生成 1425 条可审计样本（982/224/219），其中 660 条是问题类型分类契约样本，覆盖八字、梅花易数、奇门遁甲、小六壬和六爻。v9 从 v8 的最佳 100 步适配器继续以 1e-6 学习率训练 800 步，300 步检查点在独立 valid/test 上取得最佳损失。报告中的“命运、事业、财运、感情、学业、出行、交易、健康参考、失物、选择判断”现在是独立解释视角：每个板块都会返回对应关注点、白话结论、问题视角依据和下一步行动，不再只改变标题。发布闸门同时检查 24 条跨板块生成、来源一致性、当前上下文守卫、5×11 确定性分类和 5×11 Stone 语义分类契约。实测 Stone 原始生成通过 18/55 条语义分类样本，因此运行时保留确定性报告的 `question_category`/`analysis_lens`，只在 summary、explanation、user_facing_note 等用户可见字段缺失时做规则不变的分类契约修复；修复后 55/55 通过，原始与修复后的指标均记录在 `category_generation_metrics.json`。五类确定性 API 都会先返回结构化结果，`report.stone` 默认异步排队白话增强；模型输出不通过规则/来源校验时会降级为待复核，不会改写确定性计算。后端模型上下文只允许有 canonical source_id 的知识规则，并要求输出的 rule_id 属于本次检索上下文；空上下文、来源不一致、JSON 无效或规则越权都会降级为 `needs_review`。

Stone 当前发行版的完整基座、训练参数、来源策略和评估记录见 [stone/model_card.json](/Users/t16639109757163.com/Desktop/codex项目/起卦推算/stone/model_card.json:1)。
