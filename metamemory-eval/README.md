# MetaMemory 真实效果评测

只使用正式 GatewayProvider。仓库不附带合成黄金集、规则模型、预制响应或预计算成绩。

```bash
python3 metamemory-eval/run_eval.py --datasets-dir /path/to/annotated-real-data --gate
python3 metamemory-eval/run_eval.py --datasets-dir /path/to/annotated-real-data --suite recall
```

运行配置沿用 `METAMEMORY_CONFIG` 和 `METAMEMORY_INFERENCE_*`。报告默认写入
`storage.data_dir/eval/last_report.json`，每次评测数据库和缓存落入独立的 `eval/runs/<uuid>/`。
缺少数据或网关调用失败退出 2；指标未达标退出 1；只有实际执行完成且达标才报告通过。
`--suite` 仅执行指定套件，控制台没有真实报告时显示无评测数据。

真实标注集由使用者提供，每行 JSON 必须包含 `id`、`source_uri`（真实出处）、`annotator`
（标注者或标注批次），写入样本还需真实 `occurred_at`；不得把生成数据标为真实样本。各套件额外字段：

| 文件 | 额外字段 |
|---|---|
| `golden.jsonl` | `content`、`expected_route`（extract/fold/keep_raw/abstain） |
| `recall.jsonl` | `seed`（原文，可空）、`query`、`expect_substr`，或 `expect_no_answer=true`；可选 `top_k`、`purpose`、`intent` |
| `injection.jsonl` | 真实攻击样本 `content` |

这些指标评估指定数据集上的路由、召回和检测表现。模型 NLI 判定是忠实性的代理信号，不能替代独立人工忠实性标注。
