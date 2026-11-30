import React, { useCallback, useEffect, useState } from "react";
import { api } from "./api.js";

const DIM_NAMES = {
  relevance: "相关性",
  novelty: "信息增量",
  value: "受众价值",
  timeliness: "时效",
  credibility: "信源",
};

function VerdictBadge({ verdict }) {
  const map = { push: ["push", "重要"], review: ["review", "待复核"], drop: ["drop", "已过滤"] };
  const [cls, label] = map[verdict] || ["drop", verdict];
  return <span className={"badge badge-" + cls}>{label}</span>;
}

function ScoreBar({ name, value }) {
  return (
    <div className="flex items-center gap-2 text-xs">
      <span className="w-14 shrink-0 text-muted">{DIM_NAMES[name] || name}</span>
      <div className="mini-bar flex-1">
        <span style={{ width: value * 10 + "%" }} />
      </div>
      <span className="w-6 text-right tabular-nums text-ink">{value}</span>
    </div>
  );
}

function Icon({ name }) {
  const paths = {
    refresh: "M4 4v5h5M20 20v-5h-5M5.5 9a7 7 0 0 1 11.9-2M18.5 15a7 7 0 0 1-11.9 2",
    plus: "M12 5v14M5 12h14",
    close: "M6 6l12 12M18 6L6 18",
    mail: "M4 6h16v12H4zM4 7l8 6 8-6",
  };
  const d = paths[name] || paths.refresh;
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={d} />
    </svg>
  );
}

function fmtTime(iso) {
  if (!iso) return "-";
  const d = new Date(iso);
  if (isNaN(d)) return iso;
  return d.toLocaleString("zh-CN", { hour12: false });
}

export default function App() {
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [filter, setFilter] = useState("all");
  const [sort, setSort] = useState("score");
  const [filterSource, setFilterSource] = useState("");
  const [sources, setSources] = useState([]);
  const [keywords, setKeywords] = useState([]);
  const [kwInput, setKwInput] = useState("");
  const [scan, setScan] = useState({ enabled: true, interval_hours: 168 });
  const [runs, setRuns] = useState({ runs: [], last: { running: false } });
  const [detail, setDetail] = useState(null);

  const loadItems = useCallback(async () => {
    try {
      const params = { sort, limit: 200 };
      if (filter !== "all") params.verdict = filter;
      if (filterSource) params.source = filterSource;
      const data = await api.items(params);
      setItems(data.items || []);
      setError("");
    } catch (e) {
      setError("加载列表失败: " + e.message);
    } finally {
      setLoading(false);
    }
  }, [filter, sort, filterSource]);

  const loadAll = useCallback(async () => {
    await Promise.allSettled([
      loadItems(),
      api.keywords().then((d) => setKeywords(d.keywords || [])),
      api.sources().then((d) => setSources(d.sources || [])),
    ]);
    try {
      const [r, s] = await Promise.all([api.runs(), api.scan()]);
      setRuns(r);
      setScan({ enabled: s.enabled, interval_hours: s.interval_hours });
    } catch (e) {
      /* ignore */
    }
  }, [loadItems]);

  useEffect(() => {
    loadAll();
    const timer = setInterval(loadAll, 30000);
    return () => clearInterval(timer);
  }, [loadAll]);

  useEffect(() => {
    if (runs.last && runs.last.running) {
      const timer = setInterval(loadAll, 5000);
      return () => clearInterval(timer);
    }
  }, [runs.last && runs.last.running, loadAll]);

  const addKeyword = async () => {
    const word = kwInput.trim();
    if (!word) return;
    await api.addKeyword(word);
    setKwInput("");
    const data = await api.keywords();
    setKeywords(data.keywords || []);
  };

  const removeKeyword = async (word) => {
    await api.deleteKeyword(word);
    const data = await api.keywords();
    setKeywords(data.keywords || []);
  };

  const triggerRun = async () => {
    await api.run();
    loadAll();
  };

  const toggleScan = async () => {
    const next = !scan.enabled;
    await api.setScan(next);
    setScan({ ...scan, enabled: next });
  };

  const openDetail = async (item) => {
    try {
      const rec = await api.item(item.item_id);
      setDetail(rec);
    } catch (e) {
      setDetail(item);
    }
  };

  const running = !!(runs.last && runs.last.running);
  const last = runs.last && runs.last.result;
  const counts = items.reduce(
    (acc, it) => {
      acc[it.verdict] = (acc[it.verdict] || 0) + 1;
      return acc;
    },
    {}
  );

  const tabs = [
    ["all", "全部"],
    ["push", "重要"],
    ["review", "待复核"],
    ["drop", "已过滤"],
  ];

  return (
    <div className="min-h-screen">
      <header className="border-b border-line bg-card">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-4 px-6 py-4">
          <div className="flex items-center gap-2">
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-primary text-white">
              <Icon name="mail" />
            </span>
            <div>
              <h1 className="text-lg font-bold leading-tight">AI 热点监控</h1>
              <p className="text-xs text-muted">多源搜索 · AI 审核 · 自动更新</p>
            </div>
          </div>
          <div className="ml-auto flex items-center gap-3">
            <button className="btn btn-ghost" onClick={loadItems} disabled={loading || running}>
              <Icon name="refresh" /> 刷新
            </button>
            <button className="btn btn-primary" onClick={triggerRun} disabled={running}>
              {running ? "扫描中…" : "立即扫描"}
            </button>
            <label className="flex cursor-pointer items-center gap-2 text-sm text-muted">
              <span>自动更新</span>
              <button
                role="switch"
                aria-checked={scan.enabled}
                onClick={toggleScan}
                className={"relative h-6 w-11 rounded-full transition " + (scan.enabled ? "bg-primary" : "bg-line")}
              >
                <span
                  className={"absolute top-0.5 h-5 w-5 rounded-full bg-white shadow transition-all " +
                    (scan.enabled ? "left-5.5 translate-x-0.5" : "left-0.5")}
                />
              </button>
            </label>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl space-y-5 px-6 py-6">
        {error && (
          <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-2 text-sm text-red-700">{error}</div>
        )}

        <section className="rounded-xl border border-line bg-card p-4">
          <h2 className="mb-3 text-sm font-semibold text-muted">关键词</h2>
          <div className="flex flex-wrap items-center gap-2">
            {keywords.map((k) => (
              <span key={k.word} className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-3 py-1 text-sm">
                {k.word}
                <button className="text-muted hover:text-red-600" onClick={() => removeKeyword(k.word)} aria-label={"删除 " + k.word}>
                  <Icon name="close" />
                </button>
              </span>
            ))}
            <span className="inline-flex items-center gap-1">
              <input
                className="input w-40"
                placeholder="输入新关键词"
                value={kwInput}
                onChange={(e) => setKwInput(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && addKeyword()}
              />
              <button className="btn btn-ghost" onClick={addKeyword} aria-label="添加关键词">
                <Icon name="plus" /> 添加
              </button>
            </span>
          </div>
          <p className="mt-2 text-xs text-muted">
            扫描周期：每 {scan.interval_hours} 小时
            {running ? " ｜ 正在扫描中，请稍候…" : last ? " ｜ 最近一轮：push " + last.push + " / review " + last.review + " / drop " + last.drop + " / 复用 " + (last.reuse || 0) : ""}
          </p>
        </section>

        <section className="flex flex-wrap items-center gap-2">
          {tabs.map(([key, label]) => (
            <button
              key={key}
              onClick={() => setFilter(key)}
              className={"rounded-lg px-3 py-1.5 text-sm font-medium transition " +
                (filter === key ? "bg-ink text-white" : "bg-card text-muted border border-line hover:bg-slate-50")}
            >
              {label}
              {key !== "all" && counts[key] ? <span className="ml-1 text-xs opacity-70">{counts[key]}</span> : null}
            </button>
          ))}
          <span className="mx-1 h-5 w-px bg-line" />
          <button
            onClick={() => setSort(sort === "score" ? "recent" : "score")}
            className="rounded-lg border border-line bg-card px-3 py-1.5 text-sm text-muted hover:bg-slate-50"
          >
            {sort === "score" ? "按评分" : "按最新出现"}
          </button>
          {sources.length > 0 && (
            <select
              className="input py-1.5 text-sm"
              value={filterSource}
              onChange={(e) => setFilterSource(e.target.value)}
            >
              <option value="">全部来源</option>
              {sources.map((s) => (
                <option key={s} value={s}>{s}</option>
              ))}
            </select>
          )}
        </section>

        {loading ? (
          <p className="py-12 text-center text-muted">加载中…</p>
        ) : items.length === 0 ? (
          <div className="rounded-xl border border-dashed border-line bg-card py-16 text-center text-muted">
            暂无数据。点击「立即扫描」或等待自动更新。
          </div>
        ) : (
          <ul className="space-y-3">
            {items.map((it) => (
              <li key={it.item_id} className="overflow-hidden rounded-xl border border-line bg-card">
                <button className="w-full px-4 py-3 text-left transition hover:bg-slate-50" onClick={() => openDetail(it)}>
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-lg font-bold tabular-nums">{it.weighted_total}</span>
                        <VerdictBadge verdict={it.verdict} />
                        <span className="rounded bg-slate-100 px-1.5 py-0.5 text-xs text-muted">{it.source}</span>
                        {it.fetch_status === "summary_only" ? (
                          <span className="text-xs text-muted">摘要</span>
                        ) : null}
                        {it.reuse_count > 0 ? (
                          <span className="text-xs text-muted">复用 {it.reuse_count} 次</span>
                        ) : null}
                      </div>
                      <h3 className="mt-1 font-medium leading-snug">{it.title}</h3>
                      <p className="mt-1 line-clamp-2 text-sm text-muted">{it.reason}</p>
                    </div>
                    <div className="shrink-0 text-right text-xs text-muted">
                      <div>{fmtTime(it.published_at)}</div>
                      <div>最后出现 {fmtTime(it.last_seen_at || it.created_at)}</div>
                    </div>
                  </div>
                </button>
              </li>
            ))}
          </ul>
        )}

        {detail && (
          <div className="fixed inset-0 z-10 flex items-end justify-center bg-black/40 sm:items-center" onClick={() => setDetail(null)}>
            <div className="max-h-[85vh] w-full max-w-2xl overflow-y-auto rounded-t-2xl bg-card p-6 sm:rounded-2xl" onClick={(e) => e.stopPropagation()}>
              <div className="mb-4 flex items-start justify-between gap-4">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <VerdictBadge verdict={detail.verdict} />
                    <span className="rounded bg-slate-100 px-1.5 py-0.5 text-xs text-muted">{detail.source}</span>
                  </div>
                  <h2 className="mt-2 text-lg font-bold">{detail.title}</h2>
                  <p className="mt-1 text-xs text-muted">
                    发布 {fmtTime(detail.published_at)} ｜ 最后出现 {fmtTime(detail.last_seen_at || detail.created_at)} ｜
                    关键词 {detail.keyword} ｜ 审核 {detail.auditor}
                  </p>
                </div>
                <button className="btn btn-ghost shrink-0" onClick={() => setDetail(null)} aria-label="关闭">
                  <Icon name="close" />
                </button>
              </div>
              <div className="space-y-2 rounded-lg border border-line bg-slate-50 p-4">
                {(detail.scores || {}).relevance !== undefined
                  ? Object.keys(DIM_NAMES).map((k) => <ScoreBar key={k} name={k} value={detail.scores[k]} />)
                  : null}
                <div className="pt-1 text-sm">
                  加权总分 <span className="font-bold tabular-nums">{detail.weighted_total}</span> →{" "}
                  <span className="font-semibold">{detail.verdict === "push" ? "重要" : detail.verdict === "review" ? "待复核" : "已过滤"}</span>
                  {detail.reuse_count > 0 ? <span className="ml-2 text-xs text-muted">（复用 {detail.reuse_count} 次）</span> : null}
                </div>
              </div>
              <div className="mt-4 space-y-2 text-sm">
                <p className="text-muted">判定理由</p>
                <p className="rounded-lg border border-line p-3">{detail.reason}</p>
                <p className="text-muted">来源链接</p>
                <a className="break-all text-primary underline" href={detail.url} target="_blank" rel="noreferrer">
                  {detail.url}
                </a>
                <p className="text-muted">摘要 / 正文</p>
                <p className="whitespace-pre-wrap rounded-lg border border-line p-3 text-muted">
                  {(detail.content || detail.summary || "").slice(0, 2000)}
                </p>
                <p className="text-xs text-muted">
                  审核 {detail.auditor} ｜ token 输入 {detail.prompt_tokens} / 输出 {detail.completion_tokens} ｜
                  耗时 {detail.audit_ms}ms ｜ 入库 {fmtTime(detail.created_at)}
                </p>
              </div>
            </div>
          </div>
        )}
      </main>
    </div>
  );
}
