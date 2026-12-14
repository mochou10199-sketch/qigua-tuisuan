import React, { useEffect, useMemo, useState } from "react";
import { createRoot } from "react-dom/client";
import "./styles.css";

const localApiHost = ["127.0.0.1", "localhost", "[::1]"].includes(window.location.hostname)
  ? window.location.hostname
  : "127.0.0.1";
const API_BASE = import.meta.env.VITE_API_BASE || `http://${localApiHost}:8765/api`;

async function request(path, options = {}) {
  const { headers: optionHeaders, ...fetchOptions } = options;
  const headers = { ...(optionHeaders || {}) };
  if (fetchOptions.body !== undefined && !headers["Content-Type"] && !headers["content-type"]) {
    headers["Content-Type"] = "application/json";
  }
  const response = await fetch(`${API_BASE}${path}`, {
    ...fetchOptions,
    headers,
  });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(body?.error?.message || "本地服务返回错误");
  }
  return body.data;
}

const navItems = [
  { id: "home", label: "总览", icon: "⌂" },
  { id: "bazi", label: "八字排盘", icon: "命" },
  { id: "qigua", label: "梅花起卦", icon: "卦" },
  { id: "qimen", label: "奇门遁甲", icon: "奇" },
  { id: "liuren", label: "小六壬", icon: "六" },
  { id: "liuyao", label: "六爻算卦", icon: "爻" },
  { id: "annotations", label: "人工标注", icon: "审", hidden: true },
  { id: "history", label: "历史记录", icon: "录" },
  { id: "settings", label: "规则设置", icon: "册", hidden: true },
];
const visibleNavItems = navItems.filter((item) => !item.hidden);
const questionCategories = ["综合", "命运", "感情", "事业", "财运", "学业", "出行", "交易", "健康参考", "失物", "选择判断"];

function App() {
  const [view, setView] = useState("home");
  const [baziResult, setBaziResult] = useState(null);
  const [qiguaResult, setQiguaResult] = useState(null);
  const [divinationResults, setDivinationResults] = useState({});
  const [selectedRule, setSelectedRule] = useState(null);
  const [notice, setNotice] = useState(null);
  const [backendOnline, setBackendOnline] = useState(false);

  useEffect(() => {
    let disposed = false;
    let retryTimer;
    const check = () => {
      request("/health")
        .then(() => {
          if (disposed) return;
          setBackendOnline(true);
          if (retryTimer) window.clearTimeout(retryTimer);
        })
        .catch(() => {
          if (disposed) return;
          setBackendOnline(false);
          retryTimer = window.setTimeout(check, 1500);
        });
    };
    check();
    return () => {
      disposed = true;
      if (retryTimer) window.clearTimeout(retryTimer);
    };
  }, []);

  function showError(error) {
    setNotice({ type: "error", text: error.message || String(error) });
  }

  function showSuccess(text) {
    setNotice({ type: "success", text });
    window.setTimeout(() => setNotice(null), 3600);
  }

  return (
    <div className="app-shell">
      <BaguaBackdrop />
      <aside className="sidebar">
        <div className="brand-lockup">
          <div className="brand-mark">玄</div>
          <div>
            <div className="brand-name">玄衡</div>
            <div className="brand-subtitle">本地术数工作台</div>
          </div>
        </div>
        <div className="sidebar-rule" />
        <div className="nav-label">工作区</div>
        <nav className="main-nav">
          {visibleNavItems.map((item) => (
            <button key={item.id} className={`nav-item ${view === item.id ? "active" : ""}`} onClick={() => setView(item.id)}>
              <span className="nav-icon">{item.icon}</span>
              <span>{item.label}</span>
            </button>
          ))}
        </nav>
        <div className="sidebar-spacer" />
        <div className="privacy-card">
          <div className="privacy-dot" />
          <div>
            <strong>本地模式</strong>
            <span>{backendOnline ? "计算引擎已连接" : "等待本地引擎"}</span>
          </div>
        </div>
        <div className="sidebar-footnote">Stone 本地增强 · 无外部 API</div>
      </aside>
      <main className="main-content">
        <header className="topbar">
          <div>
            <div className="eyebrow">DETERMINISTIC KNOWLEDGE ENGINE</div>
            <div className="topbar-title">{navItems.find((item) => item.id === view)?.label || "总览"}</div>
          </div>
          <div className="topbar-actions">
            <span className="engine-badge"><i /> {backendOnline ? "离线引擎在线" : "本地服务未连接"}</span>
            <button className="quiet-button" onClick={() => setView("settings")}>规则版本 · 0.2.0</button>
          </div>
        </header>
        {notice && <div className={`notice ${notice.type}`}>{notice.text}<button onClick={() => setNotice(null)}>×</button></div>}
        <div className="page-body">
          {view === "home" && <Home onNavigate={setView} />}
          {view === "bazi" && <BaziPage result={baziResult} onResult={setBaziResult} onRule={setSelectedRule} onError={showError} onSuccess={showSuccess} />}
          {view === "qigua" && <QiguaPage result={qiguaResult} onResult={setQiguaResult} onRule={setSelectedRule} onError={showError} onSuccess={showSuccess} />}
          {view === "qimen" && <DivinationPage type="qimen" result={divinationResults.qimen} onResult={(data) => setDivinationResults((current) => ({ ...current, qimen: data }))} onRule={setSelectedRule} onError={showError} onSuccess={showSuccess} />}
          {view === "liuren" && <DivinationPage type="liuren" result={divinationResults.liuren} onResult={(data) => setDivinationResults((current) => ({ ...current, liuren: data }))} onRule={setSelectedRule} onError={showError} onSuccess={showSuccess} />}
          {view === "liuyao" && <DivinationPage type="liuyao" result={divinationResults.liuyao} onResult={(data) => setDivinationResults((current) => ({ ...current, liuyao: data }))} onRule={setSelectedRule} onError={showError} onSuccess={showSuccess} />}
          {view === "annotations" && <AnnotationPage onSuccess={showSuccess} onError={showError} />}
          {view === "history" && <HistoryPage onOpen={(item) => {
            if (item.domain === "bazi") { setBaziResult(item.payload); setView("bazi"); return; }
            if (item.domain === "meihua") { setQiguaResult(item.payload); setView("qigua"); return; }
            if (["qimen", "liuren", "liuyao"].includes(item.domain)) {
              setDivinationResults((current) => ({ ...current, [item.domain]: item.payload }));
              setView(item.domain);
            }
          }} onError={showError} />}
          {view === "settings" && <SettingsPage onSuccess={showSuccess} onError={showError} />}
        </div>
      </main>
      {selectedRule && <RuleModal rule={selectedRule} onClose={() => setSelectedRule(null)} />}
    </div>
  );
}

function BaguaBackdrop() {
  const trigrams = [
    { name: "乾", symbol: "☰", direction: "西北", element: "金", angle: 0 },
    { name: "坎", symbol: "☵", direction: "正北", element: "水", angle: 45 },
    { name: "艮", symbol: "☶", direction: "东北", element: "土", angle: 90 },
    { name: "震", symbol: "☳", direction: "正东", element: "木", angle: 135 },
    { name: "巽", symbol: "☴", direction: "东南", element: "木", angle: 180 },
    { name: "离", symbol: "☲", direction: "正南", element: "火", angle: 225 },
    { name: "坤", symbol: "☷", direction: "西南", element: "土", angle: 270 },
    { name: "兑", symbol: "☱", direction: "正西", element: "金", angle: 315 },
  ];
  const branches = "子丑寅卯辰巳午未申酉戌亥".split("");
  const mountains = ["壬", "子", "癸", "丑", "艮", "寅", "甲", "卯", "乙", "辰", "巽", "巳", "丙", "午", "丁", "未", "坤", "申", "庚", "酉", "辛", "戌", "乾", "亥"];
  const luoshu = ["四", "九", "二", "三", "五", "七", "八", "一", "六"];
  return <div className="bagua-backdrop" aria-hidden="true">
    <div className="bagua-aura" />
    <svg className="bagua-svg" viewBox="0 0 900 900" role="presentation">
        <g className="bagua-outer-spin">
        <circle className="bagua-ring ring-outer" cx="450" cy="450" r="412" />
        <circle className="bagua-ring ring-outer-inner" cx="450" cy="450" r="392" />
        <circle className="bagua-ring ring-mid" cx="450" cy="450" r="352" />
        <circle className="bagua-ring ring-mid-inner" cx="450" cy="450" r="327" />
        <circle className="bagua-dash-ring" cx="450" cy="450" r="374" />
        {mountains.map((mountain, index) => <g key={`${mountain}-${index}`} transform={`rotate(${index * 15} 450 450)`}>
          <line className="bagua-mountain-tick" x1="450" y1="391" x2="450" y2="407" />
          <text className="bagua-mountain" x="450" y="378" textAnchor="middle">{mountain}</text>
        </g>)}
        {branches.map((branch, index) => <g key={branch} transform={`rotate(${index * 30} 450 450)`}>
          <line className="bagua-branch-spoke" x1="450" y1="38" x2="450" y2="79" />
          <text className="bagua-branch" x="450" y="26" textAnchor="middle">{branch}</text>
        </g>)}
        <path className="bagua-seal-path" d="M450 66 A384 384 0 0 1 834 450 A384 384 0 0 1 450 834 A384 384 0 0 1 66 450 A384 384 0 0 1 450 66Z" />
        </g>
      <g className="bagua-palace-spin">
        <circle className="bagua-ring ring-palace" cx="450" cy="450" r="306" />
        {trigrams.map((trigram) => <g key={trigram.name} transform={`rotate(${trigram.angle} 450 450)`}>
          <path className="bagua-palace-ray" d="M450 143 L450 179 M438 147 L450 135 L462 147" />
          <circle className="bagua-palace-dot" cx="450" cy="206" r="28" />
          <text className="bagua-trigram" x="450" y="201" textAnchor="middle">{trigram.symbol}</text>
          <text className="bagua-palace-name" x="450" y="224" textAnchor="middle">{trigram.name} · {trigram.direction}</text>
          <text className="bagua-palace-element" x="450" y="239" textAnchor="middle">{trigram.element}</text>
        </g>)}
      </g>
      <g className="bagua-inner-spin">
        <circle className="bagua-ring ring-inner-outer" cx="450" cy="450" r="265" />
        <circle className="bagua-ring ring-inner" cx="450" cy="450" r="219" />
        <circle className="bagua-dash-ring fine" cx="450" cy="450" r="246" />
        {Array.from({ length: 16 }, (_, index) => <line className="bagua-inner-spoke" key={index} x1="450" y1="232" x2="450" y2="249" transform={`rotate(${index * 22.5} 450 450)`}/>) }
        <path className="bagua-arc" d="M450 184 A266 266 0 0 1 716 450" />
        <path className="bagua-arc" d="M450 716 A266 266 0 0 1 184 450" />
        <path className="bagua-arc faint" d="M184 450 A266 266 0 0 1 450 184" />
        <path className="bagua-arc faint" d="M716 450 A266 266 0 0 1 450 716" />
      </g>
      <g className="bagua-luoshu">
        <rect className="luoshu-grid" x="363" y="363" width="174" height="174" />
        <path className="luoshu-cross" d="M421 363V537 M479 363V537 M363 421H537 M363 479H537" />
        {luoshu.map((number, index) => <text className="luoshu-number" key={number} x={392 + (index % 3) * 58} y={403 + Math.floor(index / 3) * 58} textAnchor="middle">{number}</text>)}
        <text className="luoshu-title" x="450" y="340" textAnchor="middle">洛书九宫 · 先天八卦</text>
      </g>
      <g className="bagua-taiji-spin">
        <circle className="taiji-halo" cx="450" cy="450" r="104" />
        <circle className="taiji-outline" cx="450" cy="450" r="82" />
        <path className="taiji-yang" d="M450 368 A82 82 0 0 1 450 532 A41 41 0 0 0 450 450 A41 41 0 0 1 450 368Z" />
        <path className="taiji-yin" d="M450 532 A82 82 0 0 1 450 368 A41 41 0 0 0 450 450 A41 41 0 0 1 450 532Z" />
        <circle className="taiji-dot yin-dot" cx="450" cy="409" r="8" />
        <circle className="taiji-dot yang-dot" cx="450" cy="491" r="8" />
      </g>
      <g className="bagua-core-seal">
        <circle cx="450" cy="450" r="116" />
        <text x="450" y="457" textAnchor="middle">太极</text>
      </g>
    </svg>
    <div className="bagua-caption top">◎ 先天八卦阵 · 阴阳太极图 ◎</div>
    <div className="bagua-caption bottom">天 · 人 · 地　/　五行生克 · 万象可观</div>
  </div>;
}

function Home({ onNavigate }) {
  return (
    <div className="home-page">
      <section className="hero-panel">
        <div className="hero-copy">
          <div className="section-kicker">LOCAL · EXPLAINABLE · VERSIONED</div>
          <h1>把每一次推演，<br /><em>留在自己的桌面上。</em></h1>
          <p>玄衡以确定性历法、规则库和可追溯报告为核心，不调用云端大模型。先把计算做准，再让每一条判断都有来处。</p>
          <div className="hero-actions">
            <button className="primary-button" onClick={() => onNavigate("bazi")}>开始排八字 <span>→</span></button>
            <button className="secondary-button" onClick={() => onNavigate("qigua")}>随时起一卦</button>
          </div>
        </div>
        <div className="hero-orbit" aria-hidden="true">
          <div className="orbit-ring ring-one" />
          <div className="orbit-ring ring-two" />
          <div className="orbit-center">☯</div>
          <div className="orbit-label top">定 · 盘</div>
          <div className="orbit-label right">明 · 据</div>
          <div className="orbit-label bottom">守 · 私</div>
          <div className="orbit-label left">辨 · 流</div>
        </div>
      </section>
      <div className="metric-grid">
        <MetricCard number="01" title="四柱排盘" text="节气定月、十神、藏干与大运" action="进入排盘" onClick={() => onNavigate("bazi")} />
        <MetricCard number="02" title="梅花起卦" text="时间、数字、手动三种起卦方式" action="开始起卦" onClick={() => onNavigate("qigua")} />
        <MetricCard number="03" title="奇门遁甲" text="九宫、八门、九星与值符局式" action="进入奇门" onClick={() => onNavigate("qimen")} />
        <MetricCard number="04" title="小六壬" text="大安、留连、速喜等六位取课" action="开始取课" onClick={() => onNavigate("liuren")} />
        <MetricCard number="05" title="六爻算卦" text="六爻、动爻、本卦与变卦链路" action="开始摇卦" onClick={() => onNavigate("liuyao")} />
        <MetricCard number="06" title="证据追溯" text="每条判断都显示规则和版本" action="查看规则" onClick={() => onNavigate("settings")} />
      </div>
      <div className="home-note"><span>☷</span> 当前内置规则为演示版本，正式使用前请由知识工程师审核并绑定合法资料出处。</div>
    </div>
  );
}

function MetricCard({ number, title, text, action, onClick }) {
  return <button className="metric-card" onClick={onClick}><span className="metric-number">{number}</span><strong>{title}</strong><span className="metric-text">{text}</span><span className="metric-action">{action} <b>↗</b></span></button>;
}

function BaziPage({ result, onResult, onRule, onError, onSuccess }) {
  const [input, setInput] = useState({ calendar_type: "solar", birth_datetime: "", lunar_month: "", leap_month: false, longitude: "", timezone_offset: "8", gender: "male", true_solar_time: false, zi_hour_rule: "zi_start_next_day", question_category: "综合" });
  const [loading, setLoading] = useState(false);
  const update = (key, value) => setInput((current) => ({ ...current, [key]: value }));

  async function submit(event) {
    event.preventDefault();
    if (!input.birth_datetime) return onError(new Error("请先选择出生日期和时间"));
    if (input.true_solar_time && !input.longitude) return onError(new Error("使用真太阳时必须填写经度"));
    setLoading(true);
    try {
      const data = await request("/bazi", { method: "POST", body: JSON.stringify({ ...input, longitude: input.longitude ? Number(input.longitude) : null, timezone_offset: Number(input.timezone_offset), lunar_month: input.lunar_month ? Number(input.lunar_month) : undefined }) });
      onResult(data);
      onSuccess("排盘完成，结果已保存到本地历史记录");
    } catch (error) { onError(error); } finally { setLoading(false); }
  }

  return <div className="workspace-page">
    <div className="page-intro"><div><div className="section-kicker">FEAT-001 · ZIPING</div><h2>八字排盘</h2><p>输入出生信息，生成可复核的四柱结构与阶段信息。</p></div><div className="version-chip">子平法<br /><span>bazi-ziping-0.2.0</span></div></div>
    <div className="split-layout">
      <form className="form-card" onSubmit={submit}>
        <div className="card-heading"><span className="card-index">01</span><div><h3>出生信息</h3><p>历法转换与节气定月由本地引擎完成</p></div></div>
        <div className="field-row"><Field label="历法"><div className="segmented"><button type="button" className={input.calendar_type === "solar" ? "selected" : ""} onClick={() => update("calendar_type", "solar")}>公历</button><button type="button" className={input.calendar_type === "lunar" ? "selected" : ""} onClick={() => update("calendar_type", "lunar")}>农历</button></div></Field><Field label="性别"><select value={input.gender} onChange={(e) => update("gender", e.target.value)}><option value="male">男</option><option value="female">女</option></select></Field></div>
        <div className="field-row"><Field label={input.calendar_type === "solar" ? "出生日期与时间" : "农历日期与时间"} hint="时区按北京时间输入"><input type="datetime-local" value={input.birth_datetime} onChange={(e) => update("birth_datetime", e.target.value)} required /></Field>{input.calendar_type === "lunar" && <Field label="农历月份"><div className="inline-field"><input type="number" min="1" max="12" placeholder="月份" value={input.lunar_month} onChange={(e) => update("lunar_month", e.target.value)} /><label className="check-label"><input type="checkbox" checked={input.leap_month} onChange={(e) => update("leap_month", e.target.checked)} /> 闰月</label></div></Field>}</div>
        <div className="field-row"><Field label="出生地点（可选）" hint="用于记录和真太阳时修正"><input placeholder="例如：北京市" value={input.location || ""} onChange={(e) => update("location", e.target.value)} /></Field><Field label="经度"><input type="number" step="0.0001" min="-180" max="180" placeholder="116.4074" value={input.longitude} onChange={(e) => update("longitude", e.target.value)} /></Field></div>
        <div className="card-divider" />
        <div className="card-heading compact"><span className="card-index">02</span><div><h3>排盘设置</h3><p>设置会作为本次结果的一部分被保存</p></div></div>
        <div className="setting-line"><div><strong>真太阳时</strong><span>按经度与均时差修正地方时</span></div><Toggle checked={input.true_solar_time} onChange={(value) => update("true_solar_time", value)} /></div>
        <div className="setting-line"><div><strong>子时换日</strong><span>{input.zi_hour_rule === "zi_start_next_day" ? "子初换日（23:00 起次日）" : "子正换日（00:00 起次日）"}</span></div><select className="small-select" value={input.zi_hour_rule} onChange={(e) => update("zi_hour_rule", e.target.value)}><option value="zi_start_next_day">子初换日</option><option value="zi_start_same_day">子正换日</option></select></div>
        <Field label="问题类型" hint="问题类型会改变白话解读的关注重点，不会改动四柱计算结果"><select value={input.question_category} onChange={(e) => update("question_category", e.target.value)}>{questionCategories.map((item) => <option key={item}>{item}</option>)}</select></Field>
        <div className="form-footer"><span className="required-note">* 必填项</span><button className="primary-button" disabled={loading}>{loading ? "计算中…" : "开始排盘  →"}</button></div>
      </form>
      <div className="result-column">{result ? <BaziResult data={result} onRule={onRule} /> : <EmptyResult type="bazi" />}</div>
    </div>
  </div>;
}

function BaziResult({ data, onRule }) {
  const chart = data.chart;
  return <div className="result-stack"><div className="result-header"><div><div className="section-kicker">CALCULATION RESULT</div><h3>四柱命盘</h3><p>{chart.calendar.solar} · {chart.calendar.lunar}</p></div><span className="status-pill">已完成</span></div><PlainLanguageCard plain={data.report?.plain_language} /><div className="pillars-grid">{chart.pillars.map((pillar) => <div className="pillar-card" key={pillar.role}><span>{pillar.role}</span><strong>{pillar.gan}{pillar.zhi}</strong><em>{pillar.gan_element} · {pillar.zhi_element}</em><small>{pillar.gan_ten_god}</small><div className="mini-tags">{pillar.hidden_stems.map((stem) => <i key={stem}>{stem}</i>)}</div></div>)}</div><div className="data-card"><div className="data-card-title"><span>五行显性统计</span><small>天干 + 地支本气</small></div><div className="element-bars">{Object.entries(chart.element_counts).map(([element, count]) => <div className="element-bar" key={element}><span>{element}</span><div><i style={{ width: `${Math.min(100, count / 4 * 100)}%` }} /></div><b>{count}</b></div>)}</div><div className="day-master"><span>日主</span><strong>{chart.day_master.stem}</strong><em>{chart.day_master.element}</em></div><div className="strength-strip"><span>旺衰启发式</span><strong>{chart.day_master_strength.label}</strong><small>评分 {chart.day_master_strength.score} · 用神方向候选：{chart.day_master_strength.heuristic_useful_elements.join("、")}</small></div></div><div className="data-card"><div className="data-card-title"><span>地支关系</span><small>{chart.relations.length ? `${chart.relations.length} 条结构关系` : "未发现基础关系"}</small></div>{chart.relations.length ? <div className="relation-list">{chart.relations.map((relation) => <span key={`${relation.type}-${relation.branches.join("")}`}><b>{relation.type}</b>{relation.text}</span>)}</div> : <div className="muted-empty">当前盘面未命中内置的基础地支关系。</div>}</div><div className="data-card"><div className="data-card-title"><span>大运</span><small>起运：{chart.luck_start || "—"}</small></div><div className="luck-table"><div className="luck-row luck-head"><span>阶段</span><span>干支</span><span>年龄</span><span>年份</span></div>{chart.luck_cycles.filter((cycle) => !cycle.is_pre_start).map((cycle) => <div className="luck-row" key={cycle.index}><span>第 {cycle.index} 运</span><strong>{cycle.gan_zhi}</strong><span>{cycle.start_age}–{cycle.end_age}</span><span>{cycle.start_year}–{cycle.end_year}</span></div>)}</div></div><ReportCard report={data.report} onRule={onRule} showPlain={false} /></div>;
}

function QiguaPage({ result, onResult, onRule, onError, onSuccess }) {
  const [method, setMethod] = useState("time");
  const [input, setInput] = useState({ datetime: new Date().toISOString().slice(0, 16), first_number: "", second_number: "", upper: "1", lower: "1", moving_line: "1", question_category: "综合" });
  const [loading, setLoading] = useState(false);
  const update = (key, value) => setInput((current) => ({ ...current, [key]: value }));
  async function submit(event) {
    event.preventDefault();
    if (method === "numbers" && (input.first_number === "" || input.second_number === "")) return onError(new Error("请输入两个数字"));
    setLoading(true);
    try { const data = await request("/qigua", { method: "POST", body: JSON.stringify({ ...input, method, upper: Number(input.upper), lower: Number(input.lower), moving_line: Number(input.moving_line), first_number: Number(input.first_number), second_number: Number(input.second_number) }) }); onResult(data); onSuccess("起卦完成，结果已保存到本地历史记录"); } catch (error) { onError(error); } finally { setLoading(false); }
  }
  return <div className="workspace-page"><div className="page-intro"><div><div className="section-kicker">FEAT-002 · MEIHUA</div><h2>梅花起卦</h2><p>以时间、数字或手动方式起卦，保留完整的卦象推演链。</p></div><div className="version-chip">梅花易数<br /><span>meihua-0.2.0</span></div></div><div className="split-layout"><form className="form-card" onSubmit={submit}><div className="card-heading"><span className="card-index">01</span><div><h3>选择起卦方式</h3><p>同样输入将得到完全相同的结果</p></div></div><div className="method-tabs">{[["time", "时间起卦", "农历年月日时"], ["numbers", "数字起卦", "两数定卦"], ["manual", "手动指定", "上下卦 + 动爻"]].map(([value, label, hint]) => <button type="button" key={value} className={method === value ? "selected" : ""} onClick={() => setMethod(value)}><strong>{label}</strong><span>{hint}</span></button>)}</div><div className="qigua-fields">{method === "time" && <Field label="起卦时间" hint="时间会转换为农历干支序数"><input type="datetime-local" value={input.datetime} onChange={(e) => update("datetime", e.target.value)} required /></Field>}{method === "numbers" && <div className="field-row"><Field label="第一个数字"><input type="number" min="0" value={input.first_number} onChange={(e) => update("first_number", e.target.value)} placeholder="例如 28" /></Field><Field label="第二个数字"><input type="number" min="0" value={input.second_number} onChange={(e) => update("second_number", e.target.value)} placeholder="例如 16" /></Field></div>}{method === "manual" && <><div className="field-row"><Field label="上卦"><select value={input.upper} onChange={(e) => update("upper", e.target.value)}>{trigramOptions()}</select></Field><Field label="下卦"><select value={input.lower} onChange={(e) => update("lower", e.target.value)}>{trigramOptions()}</select></Field></div><Field label="动爻"><select value={input.moving_line} onChange={(e) => update("moving_line", e.target.value)}>{[1,2,3,4,5,6].map((n) => <option key={n} value={n}>第 {n} 爻</option>)}</select></Field></>}</div><div className="card-divider" /><Field label="问题类型" hint="问题类型会改变白话解读的关注重点"><select value={input.question_category} onChange={(e) => update("question_category", e.target.value)}>{questionCategories.map((item) => <option key={item}>{item}</option>)}</select></Field><div className="form-footer"><span className="required-note">规则：时间起卦使用农历年月日时</span><button className="primary-button" disabled={loading}>{loading ? "起卦中…" : "开始起卦  →"}</button></div></form><div className="result-column">{result ? <QiguaResult data={result} onRule={onRule} /> : <EmptyResult type="qigua" />}</div></div></div>;
}

function trigramOptions() { return Object.entries({ 1: "乾 ☰", 2: "兑 ☱", 3: "离 ☲", 4: "震 ☳", 5: "巽 ☴", 6: "坎 ☵", 7: "艮 ☶", 8: "坤 ☷" }).map(([value, label]) => <option key={value} value={value}>{label}</option>); }

function QiguaResult({ data, onRule }) {
  const result = data.result;
  return <div className="result-stack"><div className="result-header"><div><div className="section-kicker">CALCULATION RESULT</div><h3>卦象推演</h3><p>{result.metadata.method === "time" ? result.metadata.lunar_date : "数字 / 手动起卦"} · 动爻第 {result.moving_line} 爻</p></div><span className="status-pill">已完成</span></div><PlainLanguageCard plain={data.report?.plain_language} /><div className="hexagram-grid">{Object.entries(result.variants).map(([label, hex]) => <div className={`hexagram-card ${label === "本卦" ? "featured" : ""}`} key={label}><span>{label}</span><strong>{hex.name}</strong><em>{hex.symbol}</em><LineDiagram lines={hex.lines} movingLine={label === "本卦" ? result.moving_line : null} /></div>)}</div><div className="body-use-card"><div className="body-use-side"><span>体卦</span><strong>{result.body_use.body.symbol} {result.body_use.body.name}</strong><em>{result.body_use.body.element}</em></div><div className="body-use-relation"><span>体用关系</span><strong>{result.body_use.relation}</strong><small>{result.body_use.moving_zone}</small></div><div className="body-use-side"><span>用卦</span><strong>{result.body_use.use.symbol} {result.body_use.use.name}</strong><em>{result.body_use.use.element}</em></div></div><ReportCard report={data.report} onRule={onRule} showPlain={false} /></div>;
}

const DIVINATION_CONFIG = {
  qimen: { label: "奇门遁甲", kicker: "FEAT-003 · QIMEN", version: "qimen-0.1.0", intro: "按时间生成九宫、八门、九星、八神和局式依据。", formTitle: "选择起局时间", formHint: "同一时间和规则版本会得到相同的局式。", endpoint: "/qimen", button: "开始起局", emptyType: "奇门起局" },
  liuren: { label: "小六壬", kicker: "FEAT-004 · XIAO LIUREN", version: "xiaoliuren-0.1.0", intro: "以时间或三个数字取课，展示六位落点与白话判断。", formTitle: "选择取课方式", formHint: "月份、日期、时辰依次落位，保留完整取课链。", endpoint: "/liuren", button: "开始取课", emptyType: "小六壬取课" },
  liuyao: { label: "六爻算卦", kicker: "FEAT-005 · LIU YAO", version: "liuyao-0.1.0", intro: "按时间生成或手动输入六个爻值，保留本卦、变卦和动爻链路。", formTitle: "选择六爻方式", formHint: "6/9 为动爻，7/8 为静爻；同一输入可复现结果。", endpoint: "/liuyao", button: "开始摇卦", emptyType: "六爻起卦" },
};

function DivinationPage({ type, result, onResult, onRule, onError, onSuccess }) {
  const config = DIVINATION_CONFIG[type];
  const [method, setMethod] = useState("time");
  const [input, setInput] = useState(() => ({ datetime: new Date().toISOString().slice(0, 16), first_number: "", second_number: "", third_number: "", question_category: "综合", lines: ["7", "8", "7", "8", "7", "8"] }));
  const [loading, setLoading] = useState(false);
  const update = (key, value) => setInput((current) => ({ ...current, [key]: value }));
  const updateLine = (index, value) => setInput((current) => ({ ...current, lines: current.lines.map((line, lineIndex) => lineIndex === index ? value : line) }));

  async function submit(event) {
    event.preventDefault();
    if (!input.datetime && method === "time") return onError(new Error("请先选择起卦时间"));
    if (type === "liuren" && method === "numbers" && [input.first_number, input.second_number, input.third_number].some((value) => value === "")) return onError(new Error("小六壬数字起课需要输入三个数字"));
    setLoading(true);
    try {
      const payload = { ...input, method, lines: input.lines.map(Number), first_number: Number(input.first_number), second_number: Number(input.second_number), third_number: Number(input.third_number) };
      const data = await request(config.endpoint, { method: "POST", body: JSON.stringify(payload) });
      onResult(data);
      onSuccess(`${config.label}完成，结果已保存到本地历史记录`);
    } catch (error) { onError(error); } finally { setLoading(false); }
  }

  const methodTabs = type === "liuren" ? [["time", "时间取课", "农历年月日时"], ["numbers", "数字取课", "三数定课"]] : type === "liuyao" ? [["time", "时间摇卦", "本地时间生成六爻"], ["manual", "手动六爻", "输入六个爻值"]] : [];
  return <div className="workspace-page"><div className="page-intro"><div><div className="section-kicker">{config.kicker}</div><h2>{config.label}</h2><p>{config.intro}</p></div><div className="version-chip">{config.label}<br /><span>{config.version}</span></div></div><div className="split-layout"><form className="form-card" onSubmit={submit}><div className="card-heading"><span className="card-index">01</span><div><h3>{config.formTitle}</h3><p>{config.formHint}</p></div></div>{methodTabs.length > 0 && <div className="method-tabs compact-method-tabs">{methodTabs.map(([value, label, hint]) => <button type="button" key={value} className={method === value ? "selected" : ""} onClick={() => setMethod(value)}><strong>{label}</strong><span>{hint}</span></button>)}</div>}{type === "qimen" && <Field label="起局时间" hint="时间会转换为农历干支和局数"><input type="datetime-local" value={input.datetime} onChange={(e) => update("datetime", e.target.value)} required /></Field>}{type === "liuren" && method === "time" && <Field label="取课时间" hint="时间会转换为农历月、日、时"><input type="datetime-local" value={input.datetime} onChange={(e) => update("datetime", e.target.value)} required /></Field>}{type === "liuren" && method === "numbers" && <div className="field-row three"><Field label="月份数字"><input type="number" min="0" value={input.first_number} onChange={(e) => update("first_number", e.target.value)} placeholder="例如 3" /></Field><Field label="日期数字"><input type="number" min="0" value={input.second_number} onChange={(e) => update("second_number", e.target.value)} placeholder="例如 15" /></Field><Field label="时辰数字"><input type="number" min="0" value={input.third_number} onChange={(e) => update("third_number", e.target.value)} placeholder="例如 7" /></Field></div>}{type === "liuyao" && method === "time" && <Field label="摇卦时间" hint="本地时间数字会生成六个6/7/8/9爻值"><input type="datetime-local" value={input.datetime} onChange={(e) => update("datetime", e.target.value)} required /></Field>}{type === "liuyao" && method === "manual" && <div className="liuyao-line-inputs">{input.lines.map((line, index) => <Field key={index} label={["初爻", "二爻", "三爻", "四爻", "五爻", "上爻"][index]}><select value={line} onChange={(e) => updateLine(index, e.target.value)}><option value="6">6 · 老阴（动）</option><option value="7">7 · 少阳</option><option value="8">8 · 少阴</option><option value="9">9 · 老阳（动）</option></select></Field>)}</div>}<div className="card-divider" /><Field label="问题类型"><select value={input.question_category} onChange={(e) => update("question_category", e.target.value)}>{questionCategories.map((item) => <option key={item}>{item}</option>)}</select></Field><div className="form-footer"><span className="required-note">规则：{config.version} · 本地确定性基线</span><button className="primary-button" disabled={loading}>{loading ? "计算中…" : `${config.button}  →`}</button></div></form><div className="result-column">{result ? <DivinationResult type={type} data={result} onRule={onRule} /> : <EmptyResult type={type} />}</div></div></div>;
}

function DivinationResult({ type, data, onRule }) {
  const result = data.result;
  const config = DIVINATION_CONFIG[type];
  const headerDetail = type === "qimen" ? `${result.dun_type}第 ${result.ju_number} 局 · 重点宫 ${result.focus_palace.name}` : type === "liuren" ? `${result.metadata.lunar_date || "数字取课"} · ${result.focus.name}` : `${result.metadata.lunar_date || "手动六爻"} · 动爻 ${result.moving_lines.length ? result.moving_lines.map((line) => `第${line}爻`).join("、") : "无"}`;
  return <div className="result-stack"><div className="result-header"><div><div className="section-kicker">CALCULATION RESULT</div><h3>{config.label}结果</h3><p>{headerDetail}</p></div><span className="status-pill">已完成</span></div><PlainLanguageCard plain={data.report?.plain_language} />{type === "qimen" && <QimenVisual result={result} />}{type === "liuren" && <LiurenVisual result={result} />}{type === "liuyao" && <LiuyaoVisual result={result} />}<ReportCard report={data.report} onRule={onRule} showPlain={false} /></div>;
}

function QimenVisual({ result }) {
  return <><div className="divination-summary-grid"><div><span>遁局</span><strong>{result.dun_type}第{result.ju_number}局</strong></div><div><span>日干 / 时干</span><strong>{result.day_stem} / {result.hour_stem}</strong></div><div><span>重点宫</span><strong>{result.focus_palace.name} · {result.focus_palace.door}</strong></div></div><div className="qimen-palace-grid">{result.palaces.map((palace) => <div className={`qimen-palace-card ${palace.is_focus ? "focus" : ""}`} key={palace.number}><div><span>{palace.number}宫 · {palace.direction}</span>{palace.is_focus && <b>重点</b>}</div><strong>{palace.name}</strong><p>{palace.star} · {palace.door}</p><small>{palace.deity} · {palace.element}</small></div>)}</div></>;
}

function LiurenVisual({ result }) {
  return <><div className="liuren-focus-card"><span>当前落位</span><strong>{result.focus.name}</strong><p>{result.focus.meaning}</p><small>{result.focus.element} · {result.focus.direction} · {result.focus.timing}</small></div><div className="liuren-steps">{result.steps.map((step) => <div key={step.label}><span>{step.label}</span><strong>{step.name}</strong><small>第 {step.position} 位</small></div>)}</div><div className="liuren-position-grid">{result.positions.map((position) => <div className={`liuren-position-card ${position.name === result.focus.name ? "focus" : ""}`} key={position.name}><span>{position.number}</span><strong>{position.name}</strong><p>{position.meaning}</p><small>{position.element} · {position.direction}</small></div>)}</div></>;
}

function LiuyaoVisual({ result }) {
  return <><div className="liuyao-hexagram-grid">{Object.entries(result.variants).map(([label, hex]) => <div className={`hexagram-card ${label === "本卦" ? "featured" : ""}`} key={label}><span>{label}</span><strong>{hex.name}</strong><em>{hex.symbol}</em><LineDiagram lines={hex.lines} movingLines={label === "本卦" ? result.moving_lines : []} /></div>)}</div><div className="liuyao-line-table"><div className="data-card-title"><span>六爻记录</span><small>从初爻到上爻 · 6/9 为动爻</small></div>{result.lines.map((line) => <div className="liuyao-line-row" key={line.number}><span>{line.name}</span><strong>{line.value}</strong><em>{line.polarity}{line.moving ? " · 动" : " · 静"}</em></div>)}</div></>;
}

function LineDiagram({ lines, movingLine, movingLines = [] }) { return <div className="line-diagram" aria-label="卦爻图">{[...lines].reverse().map((line, index) => { const number = 6 - index; const isMoving = movingLine === number || movingLines.includes(number); return <div className={`yao ${line ? "yang" : "yin"} ${isMoving ? "moving" : ""}`} key={`${number}-${index}`}><span /><i />{isMoving && <b>动</b>}</div>; })}</div>; }

function PlainLanguageCard({ plain }) {
  if (!plain) return null;
  return <div className="plain-language-card">
    <div className="plain-language-head"><div><span className="plain-language-kicker">先看结论</span><h4>白话说明</h4></div><strong>{plain.stance}</strong></div>
    <p className="plain-language-answer">{plain.answer}</p>
    <div className="plain-language-block"><span>为什么这样判断</span>{plain.basis?.map((item, index) => <p key={index}>◆ {item}</p>)}</div>
    <div className="plain-language-block"><span>下一步建议</span><p>{plain.suggestion}</p></div>
    <div className="plain-language-scope"><span>适用边界</span><p>{plain.scope}</p></div>
  </div>;
}

function StoneReport({ report }) {
  const stone = report?.stone;
  const [job, setJob] = useState(null);
  const [pollError, setPollError] = useState("");

  useEffect(() => {
    if (!stone?.job_id || !stone?.status_url) return undefined;
    let disposed = false;
    let timer;
    const poll = async () => {
      try {
        const path = stone.status_url.replace(/^\/api/, "");
        const data = await request(path);
        if (disposed) return;
        setJob(data);
        setPollError("");
        if (data.status === "queued" || data.status === "running") timer = window.setTimeout(poll, 1500);
      } catch (error) {
        if (disposed) return;
        setPollError(error.message || "Stone 状态暂时无法读取");
      }
    };
    poll();
    return () => {
      disposed = true;
      if (timer) window.clearTimeout(timer);
    };
  }, [stone?.job_id, stone?.status_url]);

  if (!stone) return null;
  const current = job || stone;
  const generated = current.result?.result || current.result;
  let parsed = null;
  if (generated?.text) {
    try { parsed = JSON.parse(generated.text); } catch { parsed = null; }
  }
  const statusLabels = { queued: "已排队", running: "本地生成中", completed: "已完成", failed: "生成失败", unavailable: "等待适配器", disabled: "已关闭", queue_full: "队列已满" };
  const status = current.status || stone.status || "unknown";
  const blocked = generated?.guardrail?.blocked || parsed?.decision === "needs_review";
  const explanation = parsed?.summary || parsed?.explanation || parsed?.reason || generated?.text || "";
  return <div className={`stone-report-card ${blocked ? "blocked" : ""}`}>
    <div className="stone-report-head"><div><span>STONE USER-FACING EXPLANATION</span><strong>本地 Stone 模型增强</strong></div><b>{statusLabels[status] || status}</b></div>
    {(status === "queued" || status === "running") && <p>确定性结果已经返回，Stone 正在本机队列中生成白话补充；规则计算不会被模型改写。</p>}
    {status === "completed" && explanation && <p>{blocked ? `Stone 已按安全闸门降级为待复核：${explanation}` : explanation}</p>}
    {status === "completed" && parsed?.user_facing_note && <small>{parsed.user_facing_note}</small>}
    {status === "completed" && (parsed?.rule_id || parsed?.source_id) && <small>证据链：{parsed.rule_id || "待复核"} · {parsed.source_id || "待复核"}</small>}
    {(status === "unavailable" || status === "failed" || status === "queue_full") && <p>{stone.reason || current.error || "当前先展示确定性报告。"}</p>}
    {pollError && <small>{pollError}</small>}
  </div>;
}

function ReportCard({ report, onRule, showPlain = true }) {
  const plain = showPlain ? report.plain_language : null;
  const sections = report.sections || [];
  return <div className="report-card">
    <div className="data-card-title"><div><span>{report.title}</span><small>{report.school} · {report.version}</small></div><span className="report-mark">可追溯</span></div>
    <PlainLanguageCard plain={plain} />
    {!plain && <p className="report-summary">{report.summary}</p>}
    <StoneReport report={report} />
    {report.technical_summary && <div className="report-technical-summary"><span>结构摘要</span><p>{report.technical_summary}</p></div>}
    {sections.filter((section) => !(plain && (section.title === "结构概览" || section.title === "体用概览"))).map((section) => <div className="report-section" key={section.title}><h4>{section.title}</h4>{section.items.map((item, index) => <div className="report-item" key={index}><span>◆</span><p>{item}</p></div>)}</div>)}
    <div className="evidence-list"><div className="evidence-heading">命中的规则 · {report.evidence.length} 条</div>{report.evidence.map((rule) => <button key={rule.rule_id} className="evidence-row" onClick={() => onRule(rule)}><span className="evidence-weight">+{rule.weight}</span><span><strong>{rule.rule_name}</strong><small>{rule.conclusion}</small></span><b>查看依据 ↗</b></button>)}</div>
  </div>;
}

function EmptyResult({ type }) { const labels = { bazi: ["命", "排盘"], qigua: ["卦", "起卦"], qimen: ["奇", "起局"], liuren: ["六", "取课"], liuyao: ["爻", "起卦"] }; const [seal, action] = labels[type] || labels.qigua; return <div className="empty-result"><div className="empty-seal">{seal}</div><h3>等待一次{action}</h3><p>完成左侧输入后，结果、规则命中和解释链会在这里展开。</p><div className="empty-lines"><span /><span /><span /></div></div>; }

function Field({ label, hint, children }) { return <label className="field"><span className="field-label">{label}</span>{children}{hint && <small>{hint}</small>}</label>; }
function Toggle({ checked, onChange }) { return <button type="button" className={`toggle ${checked ? "on" : ""}`} onClick={() => onChange(!checked)} aria-pressed={checked}><i /></button>; }

function RuleModal({ rule, onClose }) {
  const sourceStatus = {
    draft: "待审核",
    derived: "已抽取 · 待校验",
    "needs-edition-review": "版本待校勘",
  };
  const status = sourceStatus[rule.source?.status] || (rule.source?.status ? "已绑定" : "待绑定");
  return <div className="modal-backdrop" onClick={onClose}>
    <section className="rule-modal" onClick={(e) => e.stopPropagation()}>
      <button className="modal-close" onClick={onClose}>×</button>
      <div className="section-kicker">RULE TRACE</div>
      <h2>{rule.rule_name}</h2>
      <div className="rule-badges"><span>{rule.school}</span><span>{rule.version}</span><span className={rule.source?.status !== "derived" ? "draft" : ""}>{status}</span></div>
      <div className="rule-block"><span>判断结论</span><p>{rule.conclusion}</p></div>
      <div className="rule-block"><span>推理说明</span><p>{rule.explanation || "暂无补充说明"}</p></div>
      <div className="rule-block"><span>触发条件</span><pre>{JSON.stringify(rule.conditions, null, 2)}</pre></div>
      <div className="rule-source"><span>资料来源</span><strong>{rule.source?.title || "未填写"}</strong><small>{[rule.source?.author, rule.source?.chapter, rule.source?.page && `第 ${rule.source.page} 页`].filter(Boolean).join(" · ") || "尚未绑定具体书目出处"}</small>{rule.source?.url && <a href={rule.source.url} target="_blank" rel="noreferrer">打开原典入口 ↗</a>}</div>
    </section>
  </div>;
}

function HistoryPage({ onOpen, onError }) { const [items, setItems] = useState([]); const historyLabels = { bazi: ["命", "八字排盘"], meihua: ["卦", "梅花易数"], qimen: ["奇", "奇门遁甲"], liuren: ["六", "小六壬"], liuyao: ["爻", "六爻算卦"] }; useEffect(() => { request("/history").then((data) => setItems(data.items)).catch(onError); }, []); async function open(id) { try { const data = await request(`/history/${id}`); onOpen(data); } catch (error) { onError(error); } } return <div className="workspace-page"><div className="page-intro"><div><div className="section-kicker">LOCAL ARCHIVE</div><h2>历史记录</h2><p>记录仅保存在本地 SQLite，内容使用 AES-256-GCM 加密。</p></div></div><div className="history-card">{items.length === 0 ? <div className="history-empty"><div className="empty-seal">录</div><h3>还没有历史记录</h3><p>完成一次排盘或起卦后，结果会自动出现在这里。</p></div> : items.map((item) => { const [icon, label] = historyLabels[item.domain] || ["卦", item.title]; return <button className="history-row" key={item.id} onClick={() => open(item.id)}><span className={`history-icon ${item.domain}`}>{icon}</span><span><strong>{item.title}</strong><small>{label}</small></span><time>{new Date(item.created_at).toLocaleString("zh-CN")}</time><b>打开 ↗</b></button>; })}</div></div>; }

function SettingsPage({ onSuccess, onError }) {
  const [meta, setMeta] = useState(null);
  const [knowledge, setKnowledge] = useState(null);
  const [stone, setStone] = useState(null);
  const [domain, setDomain] = useState("bazi");
  const [versions, setVersions] = useState({ bazi: "", meihua: "", qimen: "", liuren: "", liuyao: "" });
  const versionSchools = { bazi: "子平法", meihua: "梅花易数", qimen: "奇门遁甲", liuren: "小六壬", liuyao: "六爻" };
  const settingKeys = { bazi: "active_bazi_version", meihua: "active_meihua_version", qimen: "active_qimen_version", liuren: "active_liuren_version", liuyao: "active_liuyao_version" };

  useEffect(() => {
    Promise.all([request("/meta"), request("/knowledge")]).then(([metaData, knowledgeData]) => {
      setMeta(metaData);
      setKnowledge(knowledgeData);
      setVersions(Object.fromEntries(Object.entries(versionSchools).map(([key, school]) => {
        const defaultOption = metaData.rule_sets.find((item) => item.school === school);
        return [key, metaData.settings[settingKeys[key]] || defaultOption?.version || ""];
      })));
    }).catch(onError);
    request("/stone/status").then(setStone).catch(() => setStone({ unavailable: true }));
  }, []);

  const options = useMemo(() => meta?.rule_sets || [], [meta]);
  const school = versionSchools[domain];
  const selected = options.find((item) => item.school === school && item.version === versions[domain]);

  async function save() {
    try {
      await request("/settings", { method: "POST", body: JSON.stringify(Object.fromEntries(Object.entries(settingKeys).map(([key, settingKey]) => [settingKey, versions[key]]))) });
      onSuccess("规则设置已保存到本地");
    } catch (error) { onError(error); }
  }

  return <div className="workspace-page">
    <div className="page-intro"><div><div className="section-kicker">RULE REGISTRY · ALL DIVINATION MODULES</div><h2>规则设置</h2><p>分别配置五个计算板块的活动规则集，历史报告不会被重新解释。</p></div></div>
    <div className="settings-layout">
      <div className="form-card settings-card">
        <div className="card-heading"><span className="card-index">01</span><div><h3>当前规则集</h3><p>规则数据来自本地 JSON，可由知识工程师维护</p></div></div>
        <div className="segmented domain-switch"><button type="button" className={domain === "bazi" ? "selected" : ""} onClick={() => setDomain("bazi")}>八字 · 子平法</button><button type="button" className={domain === "meihua" ? "selected" : ""} onClick={() => setDomain("meihua")}>梅花 · 易数</button><button type="button" className={domain === "qimen" ? "selected" : ""} onClick={() => setDomain("qimen")}>奇门 · 遁甲</button><button type="button" className={domain === "liuren" ? "selected" : ""} onClick={() => setDomain("liuren")}>小六壬</button><button type="button" className={domain === "liuyao" ? "selected" : ""} onClick={() => setDomain("liuyao")}>六爻</button></div>
        <Field label="规则版本"><select value={versions[domain]} onChange={(e) => setVersions((current) => ({ ...current, [domain]: e.target.value }))}>{options.filter((item) => item.school === school).map((item) => <option key={item.version}>{item.version}</option>)}</select></Field>
        <div className="setting-preview"><span>版本说明</span><p>{selected?.description || "—"}</p></div>
        <div className="form-footer"><span className="required-note">规则版本变更不会修改历史报告</span><button className="primary-button" onClick={save}>保存设置  →</button></div>
      </div>
      <div className="settings-aside">
        <div className="security-panel"><div className="security-icon">⌁</div><h3>本地安全边界</h3><p>出生信息、起卦记录、确定性结果和 Stone 报告保存在本机应用数据目录，不发送至外部服务。</p><div className="security-list"><span>✓ 本地 SQLite</span><span>✓ AES-256-GCM payload</span><span>✓ HMAC-SHA-256 完整性摘要</span><span>✓ Stone 本地适配器</span><span>✓ 无外部 API</span></div></div>
        <div className="knowledge-panel"><span>本地知识库</span><strong>{knowledge ? `${knowledge.source_count} 个来源 · ${knowledge.training?.validated_rule_count || 0} 条已回放` : "读取中…"}</strong><p>原典只保存书目、版本入口和结构化摘要；思想类道家经典与术数规则分层管理。</p>{knowledge?.sources?.slice(0, 4).map((source) => <a key={source.source_id} href={source.url} target="_blank" rel="noreferrer">{source.title}<small>{source.status}</small></a>)}</div>
        <div className="knowledge-panel stone-panel"><span>Stone 神经算法网络</span><strong>{stone?.unavailable ? "本地接口未提供" : stone ? (stone.adapter_ready ? "适配器已就绪" : "数据已准备 · 等待训练") : "读取中…"}</strong><p>{stone?.base_model || "Qwen3-0.6B 量化基座"}</p>{stone?.dataset_ready && <small>规则融合数据集已就绪 · {stone.adapter_ready ? "可调用生成" : "尚未生成权重"}</small>}{stone?.training_run && <small>训练 {stone.training_run.iters} 步 · 当前检查点 {stone.training_run.selected_checkpoint || "按最终权重"}</small>}</div>
        <div className="draft-panel"><span>知识库状态</span><strong>规则已升级 · 待校勘</strong><p>0.2 规则集加入月令与藏干透明加权、地支扩展关系、八卦取象字段。正式生产前仍需用授权底本和人工案例复核。</p></div>
      </div>
    </div>
  </div>;
}

const annotationStatusOptions = [
  ["accepted", "采纳"],
  ["rejected", "排除"],
  ["needs_review", "待复核"],
  ["reference_only", "仅参考"],
];
const annotationLayerOptions = [
  ["algorithm", "可执行算法"],
  ["interpretation", "解释语料"],
  ["philosophy", "思想边界"],
  ["reference", "资料参考"],
];
const annotationConfidenceOptions = [["high", "高"], ["medium", "中"], ["low", "低"]];
const emptyAnnotation = { status: "needs_review", label: "待复核", confidence: "medium", layer: "reference", evidence_quote: "", evidence_locator: "", notes: "", reviewer: "" };

function AnnotationPage({ onSuccess, onError }) {
  const [queue, setQueue] = useState(null);
  const [selectedKey, setSelectedKey] = useState(null);
  const [draft, setDraft] = useState(emptyAnnotation);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    request("/annotations").then((data) => {
      setQueue(data);
      const firstPending = data.items.find((item) => !item.annotation);
      setSelectedKey((firstPending || data.items[0])?.target_key || null);
    }).catch(onError);
  }, []);

  const currentIndex = queue?.items?.findIndex((item) => item.target_key === selectedKey) ?? -1;
  const current = currentIndex >= 0 ? queue.items[currentIndex] : null;
  const annotationUpdatedAt = current?.annotation?.updated_at || "";

  useEffect(() => {
    setDraft(current?.annotation?.payload ? { ...emptyAnnotation, ...current.annotation.payload } : emptyAnnotation);
  }, [selectedKey, annotationUpdatedAt]);

  function updateDraft(key, value) {
    setDraft((valueBefore) => ({ ...valueBefore, [key]: value }));
  }

  async function save(event) {
    event.preventDefault();
    if (!current) return;
    setSaving(true);
    try {
      const data = await request("/annotations", { method: "POST", body: JSON.stringify({ target_key: current.target_key, ...draft }) });
      setQueue((valueBefore) => {
        const nextItems = valueBefore.items.map((item) => item.target_key === current.target_key ? { ...item, annotation: data.annotation } : item);
        return { ...valueBefore, items: nextItems, annotated: nextItems.filter((item) => item.annotation).length, pending: nextItems.filter((item) => !item.annotation).length };
      });
      onSuccess("人工标注已保存到本地");
    } catch (error) { onError(error); } finally { setSaving(false); }
  }

  function selectRelative(offset) {
    if (!queue?.items?.length || currentIndex < 0) return;
    const nextIndex = Math.max(0, Math.min(queue.items.length - 1, currentIndex + offset));
    setSelectedKey(queue.items[nextIndex].target_key);
  }

  if (!queue || !current) return <div className="workspace-page"><div className="empty-result"><div className="empty-seal">审</div><h3>正在加载标注队列</h3><p>队列会从本地知识库逐条生成。</p></div></div>;

  const isRule = current.target_type === "rule";
  const completed = queue.annotated || 0;
  return <div className="workspace-page annotation-page">
    <div className="page-intro"><div><div className="section-kicker">KNOWLEDGE REVIEW · HUMAN LABELING</div><h2>人工标注</h2><p>按来源与规则逐项复核；没有证据或无法确认的内容，请标为“待复核”。</p></div><div className="annotation-progress"><strong>{completed} / {queue.total}</strong><span>已完成</span></div></div>
    <div className="annotation-layout">
      <aside className="annotation-queue">
        <div className="annotation-queue-head"><strong>标注队列</strong><span>{queue.pending} 待处理</span></div>
        <div className="annotation-list">{queue.items.map((item, index) => <button key={item.target_key} className={`annotation-item ${item.target_key === selectedKey ? "selected" : ""}`} onClick={() => setSelectedKey(item.target_key)}><i className={item.annotation ? "done" : "pending"}>{item.annotation ? "✓" : String(index + 1).padStart(2, "0")}</i><span><strong>{item.title}</strong><small>{item.target_type === "source" ? "来源" : "规则"} · {item.subtitle}</small></span></button>)}</div>
      </aside>
      <form className="form-card annotation-form" onSubmit={save}>
        <div className="card-heading"><span className="card-index">{String(currentIndex + 1).padStart(2, "0")}</span><div><h3>{current.title}</h3><p>{current.subtitle}</p></div><span className="annotation-target-type">{isRule ? "规则条目" : "来源条目"}</span></div>
        <div className="annotation-evidence-card"><div className="data-card-title"><span>知识库内容</span>{current.content.url && <a href={current.content.url} target="_blank" rel="noreferrer">打开资料入口 ↗</a>}</div><p>{current.summary}</p><div className="annotation-meta">{isRule ? <><span>流派：{current.content.school}</span><span>版本：{current.content.version}</span><span>出处：{current.content.source_title} · {current.content.source_chapter}</span></> : <><span>作者：{current.content.author}</span><span>底本：{current.content.edition}</span><span>用途：{current.content.role}</span></>}</div>{isRule && <div className="annotation-original"><span>规则说明</span><p>{current.content.explanation}</p></div>}</div>
        <div className="annotation-fields">
          <Field label="标注结论"><select value={draft.status} onChange={(event) => { const next = annotationStatusOptions.find(([value]) => value === event.target.value); setDraft((valueBefore) => ({ ...valueBefore, status: next?.[0] || "needs_review", label: next?.[1] || "待复核" })); }}>{annotationStatusOptions.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></Field>
          <Field label="知识层级"><select value={draft.layer} onChange={(event) => updateDraft("layer", event.target.value)}>{annotationLayerOptions.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></Field>
          <Field label="置信度"><select value={draft.confidence} onChange={(event) => updateDraft("confidence", event.target.value)}>{annotationConfidenceOptions.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></Field>
          <Field label="证据定位" hint="例如：卷一·继善篇·第 3 条"><input value={draft.evidence_locator} onChange={(event) => updateDraft("evidence_locator", event.target.value)} placeholder="填写卷、篇、章、页或段落" /></Field>
          <Field label="证据摘录" hint="只记录必要短摘录，不复制整本古籍"><textarea value={draft.evidence_quote} onChange={(event) => updateDraft("evidence_quote", event.target.value)} placeholder="粘贴经过校勘的短摘录，或填写“暂无直接摘录”" rows="4" /></Field>
          <Field label="人工备注"><textarea value={draft.notes} onChange={(event) => updateDraft("notes", event.target.value)} placeholder="记录版本差异、适用流派、为什么采纳或待复核" rows="4" /></Field>
          <Field label="审核人"><input value={draft.reviewer} onChange={(event) => updateDraft("reviewer", event.target.value)} placeholder="填写姓名或审核代号" /></Field>
        </div>
        <div className="annotation-footer"><span>第 {currentIndex + 1} / {queue.total} 项 · {current.annotation ? `上次保存 ${new Date(current.annotation.updated_at).toLocaleString("zh-CN")}` : "尚未标注"}</span><div><button type="button" className="secondary-button" onClick={() => selectRelative(-1)} disabled={currentIndex === 0}>上一项</button><button className="primary-button" disabled={saving}>{saving ? "保存中…" : "保存标注  →"}</button><button type="button" className="secondary-button" onClick={() => selectRelative(1)} disabled={currentIndex === queue.items.length - 1}>下一项</button></div></div>
      </form>
    </div>
  </div>;
}

const rootElement = document.getElementById("root");
const appRoot = window.__qiguaRoot || createRoot(rootElement);
window.__qiguaRoot = appRoot;
appRoot.render(<App />);
