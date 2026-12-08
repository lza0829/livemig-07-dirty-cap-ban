import React, { useCallback, useEffect, useMemo, useState } from "react";

const STAGES = [
  { id: "迁程眉", hint: "开程与客机入档" },
  { id: "客机档", hint: "源侧客机名册" },
  { id: "预拷流水", hint: "首轮页流入轨" },
  { id: "脏页环", hint: "迭代追赶到收敛" },
  { id: "脏顶闸", hint: "顶格拒追 · 拒证 · 半写 · 导出" },
  { id: "切轨窗", hint: "短窗停机切轨" },
  { id: "认领席", hint: "对端起卷认领" },
  { id: "页差帘", hint: "源对端页账" },
  { id: "迁成核", hint: "四位同票核对" },
];

async function api(path, opts) {
  const r = await fetch(`/api${path}`, {
    headers: { "Content-Type": "application/json" },
    ...opts,
  });
  return r.json();
}

function say(path, r) {
  if (!r) return { text: "无应答", bad: true };
  if (r.ok === false && r.err) return { text: r.err, bad: true };
  if (path === "/迁面卸净") return { text: `迁面已卸净 · 世代 ${r.迁面世代 ?? "—"}` };
  if (path === "/纳入客机") return { text: r.msg || `已纳入客机 ${r.纳入 ?? ""}`.trim() };
  if (path === "/开迁程") return { text: `迁程 ${r.程号} 已开 · 预拷 ${r.流水号}` };
  if (path === "/追赶一轮") {
    return {
      text: `第 ${r.迭代} 轮 · 脏页 ${r.脏页数} · ${r.收敛 === "是" ? "已收敛" : "未收敛"}`,
    };
  }
  if (path === "/开窗切轨") return { text: `切轨窗 ${r.窗号} 已合 · 停机 ${r.停机毫秒} ms` };
  if (path === "/对端认领起卷") {
    const pass = r.迁成核?.通过;
    return {
      text: `认领 ${r.席号} · 卷 ${r.对端卷号} · ${pass ? "迁成核通过" : "迁成核未齐"}`,
      bad: !pass,
    };
  }
  if (path === "/零一主链") {
    const pass = r.迁成核?.通过;
    return {
      text: pass ? `主链跑通 · 程 ${r.迁成核?.程号 || r.开迁?.程号 || ""}` : (r.err || "主链未齐"),
      bad: !pass,
    };
  }
  return { text: "已完成", bad: false };
}

function Sheet({ rows, cols }) {
  if (!rows?.length) return <p className="empty">这一站还没有行</p>;
  return (
    <div className="sheet">
      <table>
        <thead>
          <tr>{cols.map((c) => <th key={c}>{c}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr key={i}>{cols.map((c) => <td key={c}>{String(row[c] ?? "")}</td>)}</tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/* 迁程眉上的顶格徽：自取自刷，顶格必须亮红，不许一直灭着装没看见 */
function 顶格徽Chip() {
  const [ov, setOv] = useState(null);
  useEffect(() => {
    let on = true;
    const pull = () => api("/脏顶/总览").then((d) => { if (on) setOv(d); }).catch(() => {});
    pull();
    const t = setInterval(pull, 4000);
    return () => { on = false; clearInterval(t); };
  }, []);
  const 档 = ov?.闸档?.[0];
  if (!档) return null;
  const 顶 = 档.顶格位 === 1;
  return (
    <div className={`cap-chip ${顶 ? "on" : "off"}`}>
      <span className={`badge-dot ${顶 ? "red" : "gray"}`} />
      <strong>迁程眉顶格徽</strong>
      <span>{顶 ? "亮红 · 脏页环已顶格" : "灭 · 未满"}</span>
      <span className="cap-chip-lamp">切轨窗追赶灯：{档.追赶灯}</span>
    </div>
  );
}

function Lamp({ 灯 }) {
  const cls = 灯 === "亮" ? "lamp lamp-green" : 灯 === "半" ? "lamp lamp-half" : "lamp lamp-off";
  const label = 灯 === "亮" ? "亮（绿）" : 灯 === "半" ? "半盏" : "灭";
  return <span className={cls} title={`追赶灯：${label}`}><i />追赶灯 {label}</span>;
}

export default function App() {
  const [stage, setStage] = useState("迁程眉");
  const [data, setData] = useState(null);
  const [flash, setFlash] = useState({ text: "", bad: false });

  // 脏顶闸现场状态
  const [cap程, setCap程] = useState("程001");
  const [cap上限, setCap上限] = useState(8);
  const [cap脏, setCap脏] = useState(8);
  const [cap目标, setCap目标] = useState(2);
  const [cap, setCap] = useState(null);
  const [capFlash, setCapFlash] = useState({ text: "", bad: false });
  const [capCsv, setCapCsv] = useState("");

  const load = useCallback(async () => {
    const d = await api("/总览");
    setData(d);
  }, []);

  const loadCap = useCallback(async (程) => {
    try {
      const st = await api(`/脏顶/状态?程号=${encodeURIComponent(程)}`);
      setCap(st);
    } catch {
      setCap(null);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  useEffect(() => {
    if (stage !== "脏顶闸") return undefined;
    loadCap(cap程);
    const t = setInterval(() => loadCap(cap程), 3000);
    return () => clearInterval(t);
  }, [stage, cap程, loadCap]);

  const act = async (path, body) => {
    const r = await api(path, {
      method: "POST",
      body: body ? JSON.stringify(body) : undefined,
    });
    setFlash(say(path, r));
    await load();
  };

  const capAct = async (path, body) => {
    const r = await api(path, {
      method: "POST",
      body: body ? JSON.stringify(body) : undefined,
    });
    let text = "";
    let bad = false;
    if (path === "/脏顶/点追") {
      text = r.放行
        ? `追赶放行 · 见绿 · 脏页 ${r.脏页数}/${r.上限}`
        : `拒追 · 应红 · ${r.错码 ?? ""} · 拒证 ${r.拒证?.顶格证号 ?? "—"}`;
      bad = !r.放行;
    } else if (path === "/脏顶/seed") {
      text = `已播种 ${r.程号}：上限 ${r.上限} / 当前脏页 ${r.脏页数}${r.顶格 ? "（已顶格）" : "（未满）"}`;
    } else if (path === "/脏顶/灌脏") {
      text = `灌满脏页：${r.脏页数}/${r.上限}（顶格=${r.顶格 ? "是" : "否"}）`;
    } else if (path === "/脏顶/降脏") {
      text = `降脏完成：${r.脏页数}/${r.上限}（本次降 ${r.降了 ?? 0} 页）`;
    } else if (path === "/脏顶/半写") {
      text = r.msg || r.err || "半写已落下";
      bad = r.ok === false;
    } else if (path === "/脏顶/清残") {
      text = `清残收口：删半证 ${r.清掉半证} 张，收口程 ${(r.收口程 || []).join("、") || "—"}`;
    } else if (path === "/脏顶/揭证") {
      text = `揭开拒证：${(r.揭证号 || []).join("、") || "本程无正证"}`;
    }
    setCapFlash({ text, bad });
    await loadCap(cap程);
    return r;
  };

  const exportCsv = async () => {
    const r = await api(`/脏顶/导出?程号=${encodeURIComponent(cap程)}`);
    setCapCsv(r.csv || "");
  };

  const downloadCsv = () => {
    if (!capCsv) return;
    const blob = new Blob(["﻿" + capCsv], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `脏顶拒证导出-${cap程}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const 核 = data?.迁成核;

  const capPanel = (
    <>
      <div className="ops cap-ops">
        <label className="cap-field">程号
          <input value={cap程} onChange={(e) => setCap程(e.target.value)} />
        </label>
        <label className="cap-field">上限
          <input type="number" min="1" value={cap上限} onChange={(e) => setCap上限(e.target.value)} />
        </label>
        <label className="cap-field">当前脏页
          <input type="number" min="0" value={cap脏} onChange={(e) => setCap脏(e.target.value)} />
        </label>
        <button className="primary" onClick={() => capAct("/脏顶/seed", { 程号: cap程, 上限: Number(cap上限), 脏页数: Number(cap脏) })}>
          seed 写上限/脏页
        </button>
        <button onClick={() => capAct("/脏顶/灌脏", { 程号: cap程 })}>灌满脏页</button>
        <label className="cap-field">降脏到
          <input type="number" min="0" value={cap目标} onChange={(e) => setCap目标(e.target.value)} />
        </label>
        <button onClick={() => capAct("/脏顶/降脏", { 程号: cap程, 目标: Number(cap目标) })}>降脏</button>
        <button className="primary danger" onClick={() => capAct("/脏顶/点追", { 程号: cap程 })}>点追</button>
        <button onClick={() => capAct("/脏顶/半写", { 程号: cap程 })}>制造半写</button>
        <button onClick={() => capAct("/脏顶/清残", { 程号: cap程 })}>清残收口</button>
        <button onClick={() => capAct("/脏顶/揭证", { 程号: cap程 })}>揭净本程证</button>
        <button onClick={exportCsv}>导出台账(CSV)</button>
        <button onClick={downloadCsv} disabled={!capCsv}>下载 CSV</button>
      </div>

      {capFlash.text ? (
        <p className={`flash${capFlash.bad ? " bad" : ""}`}>{capFlash.text}</p>
      ) : (
        <p className="flash" />
      )}

      {!cap || !cap.脏页环 ? (
        <p className="empty">
          程号「{cap程}」尚未播种：先填上限与当前脏页，点「seed 写上限/脏页」建立脏页环计数行与顶格位；
          无播种时切轨窗追赶灯禁亮、闸不放追。
        </p>
      ) : (
        <>
          <div className={`cap-verdict ${cap.一致 ? (cap.总态 === "dirty_cap_ok" ? "pass" : "warn") : "fail"}`}>
            <strong>闸裁决：{cap.总态 === "dirty_cap_ok" ? "dirty_cap_ok · 未满可追（绿）" : "dirty_cap_torn · 顶格/对撞（红）"}</strong>
            <span>五处对照{cap.一致 ? "一致" : "不一致"}</span>
            <Lamp 灯={cap.切轨窗?.追赶灯} />
            <span className={`badge-pill ${cap.迁程眉?.顶格徽 === "亮红" ? "red" : "gray"}`}>
              迁程眉顶格徽：{cap.迁程眉?.顶格徽}
            </span>
          </div>
          {cap.不符?.length > 0 && (
            <ul className="cap-不符">
              {cap.不符.map((x, i) => <li key={i}>{x}</li>)}
            </ul>
          )}

          <div className="meter cap-five">
            <div className="cell">
              <strong>脏页环</strong>
              <span className={cap.脏页环?.顶格 ? "fail" : "pass"}>
                {cap.脏页环 ? `${cap.脏页环.脏页数}/${cap.脏页环.上限} · ${cap.脏页环.顶格 ? "顶格" : "未满"}${cap.脏页环.外溢 ? " · 筐外溢" : ""}` : "缺行"}
              </span>
            </div>
            <div className="cell">
              <strong>切轨窗</strong>
              <span className={cap.切轨窗?.追赶灯 === "灭" ? "pass" : "fail"}>
                灯{cap.切轨窗?.追赶灯 ?? "—"} · {cap.切轨窗?.放追 ? "放追" : "不放追"} · 顶格位{cap.切轨窗?.顶格位 ?? "—"}
              </span>
            </div>
            <div className="cell">
              <strong>页差帘</strong>
              <span className={cap.页差帘?.未随筐外上涨 ? "pass" : "fail"}>
                字节估 {cap.页差帘?.字节估 ?? 0}（{((cap.页差帘?.字节估 ?? 0) / 4096)} 页）· 筐外 {cap.页差帘?.筐外页数 ?? 0} 页
              </span>
            </div>
            <div className="cell">
              <strong>迁程眉</strong>
              <span className={cap.迁程眉?.顶格徽 === "亮红" ? "fail" : "pass"}>
                {cap.迁程眉?.迁程态 ?? "无迁程条"} · 徽{cap.迁程眉?.顶格徽 ?? "—"}
              </span>
            </div>
            <div className="cell">
              <strong>迁成核</strong>
              <span className={cap.迁成核?.通过 ? "pass" : "fail"}>
                {cap.迁成核?.通过 ? "通过" : (cap.迁成核?.原因 || "未齐（cap 现场常态）")}
              </span>
            </div>
          </div>

          <h3 className="cap-h">顶格拒证台账（导出按 脏页数 · 顶格证号 · 程号）</h3>
          <div className="sheet">
            <table>
              <thead>
                <tr>
                  {["脏页数", "顶格证号", "程号", "上限", "证态", "错码", "创建时间", "操作"].map((c) => <th key={c}>{c}</th>)}
                </tr>
              </thead>
              <tbody>
                {(cap.拒证台账 || []).map((row, i) => (
                  <tr key={i}>
                    <td>{row.脏页数}</td>
                    <td>{row.顶格证号}</td>
                    <td>{row.程号}</td>
                    <td>{row.上限}</td>
                    <td className={row.证态 === "正" ? "pass" : row.证态 === "半" ? "fail" : "muted"}>{row.证态}</td>
                    <td>{row.错码 ?? ""}</td>
                    <td>{row.创建时间 ?? ""}</td>
                    <td>
                      {row.证态 === "正" && (
                        <button className="mini" onClick={() => capAct("/脏顶/揭证", { 证号: row.顶格证号 })}>揭开此证</button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {!(cap.拒证台账 || []).length && <p className="empty">还没有拒证：顶格时点「点追」即留证。</p>}
          </div>

          {capCsv && (
            <>
              <h3 className="cap-h">导出 CSV 预览</h3>
              <pre className="csv-box">{capCsv}</pre>
            </>
          )}
        </>
      )}
    </>
  );

  const panel = useMemo(() => {
    if (!data) return <p className="empty">加载中…</p>;
    if (stage === "迁程眉") {
      return (
        <>
          <div className="ops">
            <button className="primary" onClick={() => act("/迁面卸净")}>迁面卸净</button>
            <button onClick={() => act("/纳入客机")}>纳入客机</button>
            <button onClick={() => act("/开迁程", { 机号: "机甲", 源宿: "宿甲", 对端宿: "宿乙" })}>开迁程</button>
            <button onClick={() => act("/零一主链")}>一键主链</button>
          </div>
          <顶格徽Chip />
          <Sheet rows={data.迁程} cols={["程号", "机号", "源宿", "对端宿", "世代", "态"]} />
        </>
      );
    }
    if (stage === "客机档") {
      return <Sheet rows={data.客机} cols={["机号", "名文", "内存页估", "态"]} />;
    }
    if (stage === "预拷流水") {
      return <Sheet rows={data.预拷} cols={["流水号", "程号", "轮次", "页数", "字节估"]} />;
    }
    if (stage === "脏页环") {
      return (
        <>
          <div className="ops">
            <button className="primary" onClick={() => act("/追赶一轮", {})}>追赶一轮</button>
            <button onClick={() => setStage("脏顶闸")}>进入脏顶闸 →</button>
          </div>
          <Sheet rows={data.脏页} cols={["环号", "程号", "迭代", "脏页数", "收敛"]} />
        </>
      );
    }
    if (stage === "切轨窗") {
      return (
        <>
          <div className="ops">
            <button className="primary" onClick={() => act("/开窗切轨", {})}>开窗切轨</button>
          </div>
          <Sheet rows={data.切轨} cols={["窗号", "程号", "停机毫秒", "态"]} />
        </>
      );
    }
    if (stage === "认领席") {
      return (
        <>
          <div className="ops">
            <button className="primary" onClick={() => act("/对端认领起卷", {})}>对端认领起卷</button>
          </div>
          <Sheet rows={data.认领} cols={["席号", "程号", "对端卷号", "态"]} />
        </>
      );
    }
    if (stage === "页差帘") {
      return <Sheet rows={data.页差} cols={["帘号", "程号", "源页账", "对端页账", "差数"]} />;
    }
    if (stage === "迁成核") {
      return (
        <>
          <p className={`verdict ${核?.通过 ? "pass" : "fail"}`}>
            {核?.通过 ? "核对通过" : `未通过 · ${核?.原因 || "迁程未齐"}`}
          </p>
          <div className="meter">
            {[
              ["预拷已入", 核?.预拷已入],
              ["追赶收敛", 核?.追赶收敛],
              ["切轨已合", 核?.切轨已合],
              ["对端已起", 核?.对端已起],
            ].map(([k, v]) => (
              <div className="cell" key={k}>
                <strong>{k}</strong>
                <span className={v ? "pass" : "fail"}>{v ? "是" : "否"}</span>
              </div>
            ))}
          </div>
        </>
      );
    }
    return null;
  }, [stage, data, 核]);

  return (
    <div className="app">
      <aside className="hero">
        <h1 className="brand">活迁</h1>
        <p className="lead">预拷入轨，脏页追赶，短窗切轨，对端起卷。脏页顶格即拒追留证，迁程与页账同票可核。</p>
        <nav className="spine" aria-label="迁程站点">
          {STAGES.map((s) => (
            <button
              key={s.id}
              type="button"
              className={s.id === stage ? "active" : ""}
              onClick={() => setStage(s.id)}
            >
              {s.id}
              <span className="hint">{s.hint}</span>
            </button>
          ))}
        </nav>
      </aside>
      <main className="work">
        <div className="work-head">
          <h2>{stage}</h2>
        </div>
        {stage === "脏顶闸" ? capPanel : (
          <>
            {flash.text ? (
              <p className={`flash${flash.bad ? " bad" : ""}`}>{flash.text}</p>
            ) : (
              <p className="flash" />
            )}
            {panel}
          </>
        )}
      </main>
    </div>
  );
}
