# 演练：规则版 AI 热点审核

这不是正式项目，是用来练「看 AI 干活」的沙盘。

## 三个文件

| 文件 | 作用 |
|---|---|
| `data.jsonl` | 5 条模拟的 AI 热点：2 条干货、1 条边界、2 条垃圾 |
| `audit.py` | 规则版审核：五维打分（rubric）→ 加权 → 三分类 → 写日志 |
| `trace.jsonl` | 运行后生成的结构化日志，一行一个事件 |

## 怎么跑

```bash
python 演练/audit.py
```

不需要联网、不需要 API Key，结果可复现。

## 这个 demo 想说明什么

1. **rubric 是骨架**：五个维度各自打分，最后加权求和，每一分都能追溯
2. **三分类比二分类稳**：`push / review / drop`，不确定的进 review 队列，而不是硬塞进「有价值 / 没价值」
3. **日志是证据链**：每条审核记录都带 `scores`、`details`、`reason`，能回答「为什么判它低价值」
4. **规则可以被 AI 替换**：以后把 `score_*` 五个函数换成一次 AI 调用，其余结构（数据格式、日志、三分类、理由）完全不用改

## 观察任务

跑完之后，切到 DSH 的「轨迹」视图，看这几步：

1. `write` 写了哪几个文件（参数里能看到完整内容）
2. `ops_bash` 跑的命令是什么、返回了什么
3. 每一步的耗时、状态

然后对照 `trace.jsonl`，回答三个问题：

- 轨迹记录的是「AI 的动作」，日志记录的是「程序的动作」——你能分清哪些行是哪一个吗？
- 如果这是一条真实的审核记录，只看日志能不能还原「为什么判低价值」？
- 规则版的误判在哪？比如哪条明明有价值却被打低了分？（提示：h-003 的「受众价值 2 分」合理吗？）

## AI 版：`audit_ai.py`

同一批数据、同一套 rubric，把规则换成真正的 AI：

```bash
python 演练/audit_ai.py --dry-run     # 先看它会发什么 prompt（不需要 key）
python 演练/audit_ai.py               # zero-shot 基线
python 演练/audit_ai.py --few-shot    # 加 few-shot 样例后再跑
```

配置：在 `演练/.env` 里写

```
AI_API_KEY=你的key
AI_BASE_URL=https://api.deepseek.com/v1
AI_MODEL=deepseek-chat
```

（任何 OpenAI 兼容接口都行；本地 Ollama 把 Base URL 换成 `http://localhost:11434/v1`，model 换成你拉下来的模型。）

跑完会生成 `trace_ai.jsonl`，末尾自动打印「与规则版对比」：哪些条目结论变了、理由是什么。

**注意**：`few_shot.jsonl` 里的三条样例是**另外挑的**，不在 `data.jsonl` 里——否则就是数据泄漏，准确率再高也不算数。

## 下一步

1. 先跑 zero-shot，记下结论
2. 再跑 `--few-shot`，对比同一批数据变了哪几条
3. 变化最大的那几条，就是你该写进「评测集」的边界样本
