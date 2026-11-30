# AI 热点监控工具

一个可自部署的 AI 领域热点监控系统：**输入关键词 → 多源搜索 → 抓取清洗去重 → AI 五维打分审核 → SQLite/JSONL 存储 → Web 展示 / 定时更新 / 邮件通知**。

解决「AI 热点信息太杂、时效性差、来源单一」的问题：聚合 23 个免费信源（新闻 RSS / 视频搜索 / 技术社区 / 模型发布信号 / 监管站点），用 AI 按**关键词专属审核标准**过滤垃圾、识别真正有价值的热点，并按评分降序展示。

---

## 核心特性

- **23 个免费信源**（无需任何付费 API key）：
  - 搜索：GitHub Search、Hacker News、B站视频、掘金
  - RSS 新闻：量子位、IT之家、爱范儿、TechCrunch AI、The Verge AI、Future of Life Institute、Alignment Forum
  - 模型发布信号：hf-mirror 模型趋势、OpenRouter 新模型
  - HTML 监管/安全站点：网信办、安全内参、METR、Apollo Research、Redwood Research、CAIS、UK AISI、EU AI Act、NIST AI、Stanford HAI
- **AI 五维审核**（0-10 分）：相关性 / 信息密度 / 受众价值 / 时效 / 信源，加权后三分类 push / review / drop；失败自动降级规则版
- **关键词专属审核层**：添加关键词时 AI 动态生成该关键词的审核标准（关注点 + 打分规则 + 治理分级），不同关键词不同审核口径
- **AI 安全 / 治理分级筛选**：监控「AI安全 / AI治理」类关键词时，启用专门筛选——AI 安全内容命中即进；治理内容必须命中重大信号（法规生效 / 监管动作 / 重大事件）才展示，自律共识类过滤
- **英文内容自动翻译**：英文条目标题摘要审核前批量翻译为中文，提升受众价值判断与阅读体验
- **Web 交互界面**：React + Tailwind，按评分降序、筛选、详情证据链、关键词管理、手动扫描、扫描开关
- **定时更新**：APScheduler，默认 1 周一轮（可配）；支持手动触发
- **增量复用**：已审核过的 (url, keyword) 复用四维评分、只重算时效（不花 token），通知只发本轮新审核热点；两轮实测第二轮提速 43%
- **GitHub 双通道判断**：近 7 天新项目（stars 通道，新项目优先）+ 最近活跃（updated 通道），summary 拼热度，AI 按 created_at 区分新项目与老仓库更新
- **邮件通知**：重要热点（push 且 novelty/timeliness 达标）digest 邮件，默认 dry-run
- **全链路可解释**：每条记录完整保存五维分、理由、来源、耗时、token 用量、进入原因；JSONL 事件日志可还原每一步成败

---

## 数据管道

```
关键词 ──► 多源搜索（search 源按关键词 / stream 源拉全量+词表过滤）
        │      · 普通模式：关键词 + A/B 词表命中即进
        │      · 治理模式（AI安全/AI治理 关键词）：E1 安全命中即进，E2 治理需重大信号
        ▼
   抓取清洗（trafilatura 正文提取；超时/重试/死链丢弃/失败降级摘要）
        ▼
   去重（URL 精确 + 标题相似度，按关键词分组）
        ▼
   英文翻译（lang=en 条目批量翻译，失败回退原文）
        ▼
   AI 审核（五维打分 + 关键词专属审核层注入 + 失败退避重试/降级规则版）
        ▼
   加权三分类：≥7.0 push ｜ 4.0–7.0 review ｜ <4.0 drop
        ▼
   SQLite(WAL) + items.jsonl 双写 ──► Web 展示（评分降序）
                                  └──► 定时更新（默认 48h，可开关）
                                  └──► 邮件通知（重要热点 digest）
```

---

## 快速开始

```bash
# 1. 环境（Python 3.12）
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt

# 2. 密钥配置（config/.env，参考 config/.env.example）
#    AI_API_KEY=你的key
#    AI_BASE_URL=https://api.deepseek.com/v1
#    AI_MODEL=deepseek-chat

# 3. 自检：打印配置摘要（密钥打码）+ 测试日志
.venv\Scripts\python.exe -m app.cli doctor

# 4. 跑一轮完整管道（搜索→去重→抓取→翻译→AI 审核→入库→通知摘要）
.venv\Scripts\python.exe -m app.cli run --once

# 5. 启动 Web（前端已构建在 web/dist）
.venv\Scripts\python.exe -m uvicorn app.web:app --host 127.0.0.1 --port 8010
#    打开 http://127.0.0.1:8010
```

---

## CLI 命令

| 命令 | 作用 |
|---|---|
| `python -m app.cli doctor` | 配置摘要（密钥打码）+ 测试日志 |
| `python -m app.cli search --keyword 大模型` | 只跑多源搜索 |
| `python -m app.cli audit-batch --engine ai --input data/raw-items.jsonl` | 批量审核（--dry-run 预览 prompt；--no-few-shot 切换样例） |
| `python -m app.cli run --once` | 完整一轮管道（手动触发） |
| `python -m app.cli run` | 常驻定时扫描（默认 48h，可 Ctrl+C 退出） |
| `python -m app.cli why <item_id 或 url>` | 解释某条记录的判定依据（完整证据链） |
| `python -m app.cli compare A B` | 对比两份审核结果（换 prompt/样例/引擎） |
| `python -m app.cli cleanup --keep N` | 清理旧轮次数据，只保留最近 N 轮 |
| `python -m app.cli export-eval` | 导出人工标注样本 CSV（质量评估用） |
| `python -m app.cli eval-report` | 读取标注 CSV 计算一致率与混淆矩阵 |

---

## 配置说明（config/config.toml）

| 段 | 说明 |
|---|---|
| `[sources]` | 各源开关（google_news/arxiv 因网络不可达默认关闭，恢复后可开）；`github_min_stars=5` 过滤 0 star 项目 |
| `[feeds]` | RSS 新闻源列表（每源可单独启用，limit_per_feed/max_per_feed 控制量） |
| `[htmlsites]` | HTML 监管/安全站点列表（网信办、安全内参、METR 等） |
| `[models]` | 模型发布信号源（hf-mirror / openrouter） |
| `[audit_layer]` | 关键词专属审核层（AI 生成，懒加载缓存） |
| `[translate]` | 英文批量翻译开关 |
| `[ai]` | 审核引擎（ai/rule）、few-shot、失败降级、并发数、超时 |
| `[weights]` `[thresholds]` | 五维权重与三分类阈值、通知阈值 |
| `[scan]` | 定时周期（默认 168h = 1 周）、总开关 |
| `[reuse]` | 增量复用开关与最大复用天数（默认 7 天，超龄重新审核） |
| `[retention]` | 轮次保留数（默认 3，每轮结束自动清理旧轮） |
| `[notify]` | 邮件通知（默认 dry-run，SMTP 参数） |
| `[keywords]` | 初始监控关键词 |

**词表分层**（`config/filter_words.toml`）：
- `A` 实体层（OpenAI/Anthropic/DeepSeek/英伟达…）、`B` 概念层（大模型/LLM/Agent…）——普通模式命中即进
- `E1` AI 安全（对齐/越狱/红队…）——**治理模式**（关键词含 AI安全/AI治理）命中即进
- `E2` 治理 + `T123` 重大信号（生效/处罚/事故…）——治理模式下共现才进
- `T4` 自律共识（公约/倡议…）——治理模式下过滤
- `C` 动作层 / `D` 场景层——默认不参与触发

---

## 目录结构

```
app/                Python 后端
├── config.py       配置加载（TOML + .env，密钥隔离）
├── logger.py       JSONL 结构化事件日志（按天滚动）
├── models.py       数据模型（RawItem / AuditedItem）
├── cli.py          命令行入口
├── web.py          FastAPI（API + 静态托管 + 调度器 lifespan）
├── sources/        23 个信息源（search / stream 双类型）
│   ├── filter.py   词表分层过滤 + 进入原因判定（match_reason）
│   └── feed.py / bilibili.py / juejin.py / github.py / hackernews.py /
│       htmlsite.py / models.py / google_news.py
├── pipeline/
│   ├── runner.py   全管道编排（并发审核 + 重试降级）
│   ├── fetcher.py  正文抓取（死链检测/重试/降级摘要）
│   ├── dedup.py    URL + 标题相似度去重
│   ├── scorer.py   加权 + 三分类
│   └── audit/      AI 版（few-shot）+ 规则版（同构 Auditor 协议）
├── audit_layer.py  AI 生成关键词专属审核层
├── translate.py    英文批量翻译
├── storage.py      SQLite(WAL) + JSONL 双写（线程安全）
├── scheduler.py    APScheduler 定时（默认 48h + 总开关）
└── notifier.py     邮件 digest（阈值过滤，默认 dry-run）

web/                React 18 + Vite + Tailwind 前端（构建产物 web/dist 由 FastAPI 托管）
config/             config.toml（非敏感）+ filter_words.toml（词表）+ .env.example
tests/              pytest 测试（62 passed：单测/管道注入/端到端离线）
docs/               01-方案.md（设计文档）、02-验收报告.md（验收记录）
data/               运行时生成（app.db / items.jsonl / events-*.jsonl）
演练/               前期沙盘（审核代码来源，保持原样）
```

---

## 测试

```bash
.venv\Scripts\python.exe -m pytest -q
```

覆盖：配置/日志/模型、词表分层（普通/治理模式）、死链检测、RSS 解析、存储线程安全、管道注入（假源离线全流程）、端到端、翻译、审核层生成。

---

## 安全

- 密钥（AI_API_KEY / SMTP_PASSWORD）只从环境变量或 `.env` 读取，绝不写入代码/日志/对话/数据库
- `doctor` 输出密钥一律打码
- GitHub 凭据通过系统凭据管理器管理（`git config credential.helper manager`），不落项目文件
- `.gitignore` 覆盖 `.env`、`data/`、`web/dist`、凭据文件等敏感/生成物

---

## 已知限制

- Google News RSS / ArXiv 在当前网络不可达（超时），默认关闭；网络恢复后改 `config.toml` 即可启用
- APScheduler 4 在 PyPI 仍为 alpha，按方案回退 3.x 稳定版
- 真实 SMTP 发送需自行配置（`notify.enabled=true` + `dry_run=false` + 授权码）
- 单轮耗时取决于条目数与并发（默认 2 并发，可调 `ai.audit_workers`；增量复用后第二轮显著更快）
- B站 412 风控偶发（已加重试）；掘金结果时效偏旧（按相关性排序，由 AI 时效分把关）
