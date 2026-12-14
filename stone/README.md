# Stone 神经算法网络

Stone 是本项目的可审计语言模型适配线。它把五个板块（八字、梅花易数、奇门遁甲、小六壬、六爻）的来源绑定规则作为显式证据上下文，用 Qwen3-0.6B 的 MLX 4bit 基座做参数高效 LoRA 适配；规则引擎和模型适配器保持分离，模型不能替换确定性计算结果。

## 当前选择

配置中的 `requested_base_model` 记录了用户提出的 Qwen 0.06B。没有找到约 60M 参数的官方 Qwen 型号；当前采用更贴近该意图的 `mlx-community/Qwen3-0.6B-4bit`，对应官方 Qwen3-0.6B 的 Apache-2.0 MLX 4bit 转换版。量化基座由 MLX-LM 走 QLoRA，适合本机内存；旧版 `mlx-community/Qwen2.5-0.5B-Instruct-4bit` 适配器保留在同级目录作为回退。

## 数据边界

`sources.json` 是网络资料白名单，包含公开领域经典、论文摘要、评测论文和版本入口。`collect_sources.py` 会：

- 只对 `public-domain-us`、`cc-by-4.0` 等显式许可来源下载允许的内容；
- 对 arXiv、ACL Anthology 和期刊页面默认只保存元数据/摘要；
- 对中国哲学书电子化计划、维基文库等版本权利或底本状态不明确的页面只记录元数据；
- 给每条成功采集内容保存 URL、检索时间和 SHA-256；
- 失败或被 rights gate 拦截的来源不会进入 SFT 数据。

采集器默认验证 HTTPS 证书；若本机开发代理使用自签名检查证书，只在确认网络环境后显式设置 `STONE_ALLOW_INSECURE_TLS=1` 重试，内容仍会保存 SHA-256 供复核。

## 训练数据

`build_dataset.py` 从当前两组规则 JSON 和成功采集的来源记录生成 `messages` 格式 JSONL：

- 规则样本要求输出 `rule_id`、`source_id`、结论和不确定性；
- 来源样本要求保留许可、范围和不可推断边界；
- `train.jsonl`、`valid.jsonl`、`test.jsonl` 和 `manifest.json` 使用确定性哈希分割；
- `manifest.json` 保存每一条样本的规则/来源对应关系，便于回溯和人工复核。

## 训练和评估

```bash
python3 stone/collect_sources.py
python3 stone/build_dataset.py
python3 stone/verify_dataset.py
python3 stone/train_mlx.py --iters 600 --resume-adapter-file stone/artifacts/stone-qwen3-0.6b-v2/0000400_adapters.safetensors
python3 stone/evaluate.py
python3 stone/release_gate.py
```

第一次运行可用 `--iters 20 --dry-run` 检查命令。继续训练时，把已生成的 adapter 文件通过 `--resume-adapter-file` 传给 `train_mlx.py`；不要覆盖基础模型目录。

当前发行版是 v9。训练数据扩充到 1425 条（train/valid/test 为 982/224/219），其中 660 条是分类契约样本；模型学习绑定 canonical source_id 的 17 条知识规则，并加入五个板块的入门解释、结构化结果说明、11 种问题类型分流、缺少输入澄清、高风险请求拒答和提示注入样本。v9 从 v8 的最佳 100 步适配器以 1e-6 学习率继续训练 800 步并保留 100 至 800 步检查点；按独立 valid/test 损失、24 条跨板块用户生成闸门、来源一致性、上下文守卫、5×11 确定性分类闸门和 5×11 语义分类契约闸门选择当前适配器，完整数值记录在 `stone/artifacts/stone-qwen3-0.6b-v9/`。原始 Stone 语义分类通过 18/55 条，运行时分类契约基于同一确定性报告补齐缺失的类别与分析视角，修复后 55/55 通过；两套指标都会保留。五个领域都必须在数据切分和生成评估中有覆盖，报告接口还将 Stone 作为异步白话增强层。完整发行说明见 `stone/model_card.json`。

## 重要限制

这个适配器学习的是“基于规则和证据的表达与引用格式”，不是把传统术数结论变成科学事实。上线前必须用独立人工案例做事实性、引用完整性、规则一致性和拒答边界评测。
