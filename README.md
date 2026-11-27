# AI 热点监控工具

关键词 → 多源搜索(GitHub/HN) → 抓取清洗 → 去重 → AI 审核(五维打分+三分类) → SQLite/JSONL → Web 展示 / 定时更新 / 邮件通知。

## 快速开始

```bash
# 1. 环境（Python 3.12）
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt   # 或 uv pip install --python .venv/Scripts/python.exe -r requirements.txt

# 2. 配置
#    密钥：config/.env（参考 config/.env.example），或复用 演练/.env 的 AI_API_KEY
#    非敏感配置：config/config.toml（源开关、周期、权重、阈值、SMTP）

# 3. 自检
.venv\Scripts\python.exe -m app.cli doctor

# 4. 跑一轮（搜索→去重→审核→入库→dry-run 通知摘要）
.venv\Scripts\python.exe -m app.cli run --once

# 5. 起 Web（前端已构建在 web/dist；改动前端需 cd web && npm install && npm run build）
.venv\Scripts\python.exe -m uvicorn app.web:app --host 127.0.0.1 --port 8010
#    打开 http://127.0.0.1:8010
```

## 常用命令

| 命令 | 作用 |
|---|---|
| `python -m app.cli doctor` | 配置摘要（密钥打码）+ 测试日志 |
| `python -m app.cli search --keyword 大模型` | 只跑多源搜索 |
| `python -m app.cli audit-batch --engine ai --input data/raw-items.jsonl` | 批量审核（--dry-run 预览 prompt；--no-few-shot 切换样例） |
| `python -m app.cli run --once` | 完整一轮管道 |
| `python -m app.cli run` | 常驻定时扫描（默认 48h，scan.enabled 可关） |
| `python -m app.cli why <item_id 或 url>` | 解释某条记录的判定依据 |
| `python -m app.cli compare A B` | 对比两份审核结果（换 prompt/样例/引擎） |

## 测试

```bash
.venv\Scripts\python.exe -m pytest -q
```

## 结构

    app/            后端（config/logger/models/cli/web/sources/pipeline/storage/scheduler/notifier）
    web/            React+Vite+Tailwind 前端源码（构建产物 web/dist 由 FastAPI 托管）
    config/         config.toml（非敏感）+ .env.example
    data/           运行时生成：app.db、items.jsonl、events-*.jsonl
    docs/           01-方案.md、02-验收报告.md
    演练/           前期沙盘（审核代码来源，保持原样）

## 安全

- 密钥（AI_API_KEY / SMTP_PASSWORD）只从环境变量或 .env 读取，绝不写入代码/日志/对话
- doctor 输出密钥一律打码
