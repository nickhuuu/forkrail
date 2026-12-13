"use strict";
(() => {
  const $ = selector => document.querySelector(selector);
  const D = JSON.parse($("#catalog").textContent);
  const winner = D.lock.profile;
  const names = Object.keys(D.tune);
  const eligible = names.filter(n => D.tune[n].summary.gate.passed);
  const blocked = names.filter(n => !D.tune[n].summary.comparable_resources);
  const state = {
    page: "review", split: D.holdout ? "holdout" : "tune", profile: winner || D.fast,
    filter: "all", id: null, expanded: false, detail: null, table: "eligible",
  };
  const main = $("#main");
  const human = { allow: "通过", deny: "拒绝", review: "转人工" };
  const changeText = { regression: "回归", recovery: "修复", stable: "一致",
    unsupported: "缺录", unresolved: "未解决" };
  const changeStyle = { regression: "bad", recovery: "good", stable: "good",
    unsupported: "warn", unresolved: "warn" };
  const reasons = { critical: "关键样本出错", support: "缺少工具录制", regressions: "新增回归超限",
    quality: "保守正确率下降", tokens: "成本未达标", p95: "P95 增长超限" };
  const noteText = { wrong_region: "地区不适用", out_of_date: "日期不适用", apply_cap: "采用限额",
    conflict: "同级规则冲突", incomplete: "工具未完成", no_match: "无适用规则" };
  const paths = {
    block: "M12 3l8 3v5c0 5-4 8-8 10-4-2-8-5-8-10V6l8-3Zm-3 9h6",
    pass: "M12 3l8 3v5c0 5-4 8-8 10-4-2-8-5-8-10V6l8-3Zm-4 9 3 3 5-6",
    fork: "M6 21V5m0 12c0-7 12-3 12-12M4 6l2-2 2 2m8 0 2-2 2 2",
    right: "M5 12h14m-6-6 6 6-6 6", down: "m6 9 6 6 6-6", up: "m6 15 6-6 6 6",
    data: "m8 5-6 7 6 7m8-14 6 7-6 7m-2-16-4 18",
    read: "M6 3h8l5 5v13H6Zm8 0v6h5M9 13h7m-7 4h5",
    search: "M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0Zm-2 5 6 6",
    result: "M4 12h14m-6-6 6 6-6 6M20 4v16",
    warn: "M12 3 2 20h20ZM12 9v4m0 3v.5",
    note: "M4 6h16M4 12h10m-10 6h6",
    lock: "M6 11h12v10H6Zm2 0V7a4 4 0 0 1 8 0v4m-4 4v2",
  };
  const icon = kind => `<svg class="icon" aria-hidden="true" viewBox="0 0 24 24"><path d="${paths[kind]}"/></svg>`;
  const esc = value => String(value).replace(/[&<>"']/g, x =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[x]);
  const fmt = n => n.toLocaleString("en-US");
  const yen = n => `¥${fmt(n)}`;
  const pill = (text, style = "") => `<span class="pill ${style}">${esc(text)}</span>`;
  const json = obj => esc(JSON.stringify(obj, null, 2));
  const arrow = label => `${esc(label)}${icon("right")}`;
  const selected = flag => `aria-pressed="${flag}"`;
  const limits = D.limits;
  const short = n => n.replace("-latest", " · 新规优先").replace("-first", " · 首条有效");
  const status = (report = current()) => {
    const summary = report.summary;
    if (summary.changes.unsupported) return ["证据不足", "warn", "warn"];
    if (!summary.gate.passed) return [state.split === "holdout" ? "拦截发布" : "未过初筛", "bad", "block"];
    return [state.split === "holdout" ? "通过留出验证" : "通过初筛", "good", "pass"];
  };
  function current() {
    return state.split === "holdout" ? D.holdout : D.tune[state.profile];
  }
  function delta(before, after) {
    if (before === 0) return after === 0 ? "持平" : "基线为零";
    if (before === after) return "持平";
    return `${after < before ? "−" : "+"}${Math.abs(100 * (after - before) / before).toFixed(1)}%`;
  }
  const group = (buttons, key, value, label, mini = false) =>
    `<div class="segment ${mini ? "mini" : ""}" role="group" aria-label="${esc(label)}">${
      buttons.map(([id, title]) => `<button data-${key}="${esc(id)}" ${selected(id === value)}>${esc(title)}</button>`).join("")
    }</div>`;
  function heading(title, subtitle, action = "") {
    const stamp = D.synthetic ? '<span class="mobile-stamp">合成演示 · </span>' : "";
    return `<div class="heading"><div><h1>${title}</h1><p>${stamp}${subtitle}</p></div>${action}</div>`;
  }
  function metric(label, value, unit, before, tag, style) {
    return `<div class="metric"><div class="label">${label}</div>
      <div class="cluster"><div class="big">${value}<small>${unit}</small></div>${tag ? pill(tag, style) : ""}</div>
      <p>${before}</p></div>`;
  }
  function summary() {
    const r = current(), s = r.summary, a = s.baseline, b = s.candidate;
    const [title, style, mark] = status(), held = state.split === "holdout";
    const valid = s.comparable_resources;
    const qualityDelta = b.pass - a.pass;
    const changed = !valid ? "不完整" : qualityDelta === 0 ? "持平" :
      `${qualityDelta > 0 ? "+" : "−"}${Math.abs(qualityDelta)} 例`;
    const release = s.critical_failures ? `${s.critical_failures} 个关键样本判错` :
      s.gate.passed ? (held ? "该组样本满足门槛" : "仅代表调参集通过") :
      s.gate.reasons.slice(0, 2).map(k => reasons[k]).join("、");
    const action = held ? '<button class="link" data-split="tune">回看调参集 ' + icon("right") + '</button>' :
      '<button class="link" data-page="search">查看寻优过程 ' + icon("right") + '</button>';
    const range = s.delta_pass_count_bounds.map(v => (100 * v / s.n).toFixed(1)).join(" ~ ");
    return `<section class="card summary" aria-label="发布门禁">
      <div class="decision ${style}"><div class="badge">${icon(mark)}</div>
        <div><h2>${title}</h2><p>${release} · 已覆盖 ${s.n - s.changes.unsupported}/${s.n}</p>${action}</div></div>
      ${metric("判定与引用都正确", b.pass, `/ ${s.n}`, valid ? `基线 ${a.pass} / ${s.n}` : `差值界 ${range} pp`,
        changed, !valid ? "warn" : qualityDelta < 0 ? "bad" : "good")}
      ${metric("上下文 Token 权重", valid ? fmt(b.tokens) : "—", "",
        valid ? `基线 ${fmt(a.tokens)}` : "缺录时不比较成本", valid ? delta(a.tokens, b.tokens) : "",
        b.tokens <= a.tokens ? "good" : "bad")}
      ${metric("工具耗时 P95", valid ? fmt(b.p95_ms) : "—", valid ? "ms" : "",
        valid ? `基线 ${fmt(a.p95_ms)} ms` : "缺录时不比较耗时",
        valid ? delta(a.p95_ms, b.p95_ms) : "", b.p95_ms <= a.p95_ms ? "good" : "bad")}
    </section>`;
  }
  function tuning() {
    const p = D.profiles[state.profile], active = D.tune[state.profile];
    const options = [["reads", "最多阅读", [1, 2, 3, 4], x => `${x} 条`],
      ["retries", "瞬时错误重试", [0, 1, 2], x => `${x} 次`],
      ["floor", "最低检索分", [0, 50, 75], x => `${x} / 100`],
      ["selector", "条款选择", ["latest", "first"], x => x === "latest" ? "地区优先，再取最新" : "首条有效即停"]];
    const presets = [[D.fast, "激进提速"], [D.metadata.baseline, "对照基线"], [D.gap, "增加重试"]];
    if (winner) presets.unshift([winner, "调参最优"]);
    const unique = presets.filter(([key], i) => presets.findIndex(x => x[0] === key) === i);
    const fix = active.repair;
    const changed = fix ? options.filter(([key]) => p[key] !== D.profiles[fix][key]).map(([, title]) => title) : [];
    return `<section class="card tuning"><div class="line"><h2>候选策略</h2>
      ${group(unique, "profile", state.profile, "候选策略预设", true)}</div>
      <div class="options">${options.map(([key, title, values, format]) => `<label>${title}
        <select data-knob="${key}">${values.map(v => `<option value="${v}" ${v === p[key] ? "selected" : ""}>${format(v)}</option>`).join("")}</select>
      </label>`).join("")}</div></section>
      ${changed.length ? `<div class="line info-block"><span>最少调整 ${changed.length} 项可过初筛：${changed.join("、")}。仅在当前网格内比较。</span>
        <button class="link" data-profile="${fix}">${arrow("试用该组合")}</button></div>` : ""}`;
  }
  function rowsFor(filter) {
    return current().rows.filter(r => filter === "all" ||
      (filter === "critical" && D.cases[r.id].critical) ||
      (filter === "risk" && ["regression", "unsupported", "unresolved"].includes(r.change)));
  }
  function sidebar() {
    const rows = rowsFor(state.filter);
    if (!rows.some(r => r.id === state.id)) {
      state.id = rows.find(r => ["regression", "unsupported"].includes(r.change))?.id || rows[0]?.id || null;
    }
    return `<aside class="card sidebar"><div class="panel-top">
      <h2>回放样本<span class="number">${current().rows.length}</span></h2>${pill(state.split === "tune" ? "调参集" : "留出集", "tint")}</div>
      <div class="filters">${[["all", "全部"], ["risk", "异常"], ["critical", "关键"]].map(([id, label]) =>
        `<button data-filter="${id}" ${selected(id === state.filter)}>${label} ${rowsFor(id).length}</button>`).join("")}</div>
      <div class="cases">${rows.map(r => {
        const c = D.cases[r.id], [name, ...desc] = c.title.split(" · ");
        return `<button class="case" data-case="${esc(r.id)}" ${selected(state.id === r.id)}>
          <span class="case-top"><span class="mono">${esc(r.id)}</span><span class="title">${esc(name)}</span>
            ${pill(changeText[r.change], changeStyle[r.change])}</span>
          <span class="desc">${esc(desc.join(" · ") || c.request.topic)}</span></button>`;
      }).join("") || '<p class="empty-list">没有符合条件的样本。</p>'}</div></aside>`;
  }
  function eventCard(event, lane, index) {
    if (!event) return '<div class="step empty">—</div>';
    const key = lane + index, opened = state.detail === key;
    let name = event.name, info = "", image = "note";
    if (event.kind === "read" || event.kind === "missing") {
      image = event.name === "search_rules" ? "search" : "read";
      name += event.args.id ? " · " + event.args.id : "";
      if (event.kind === "missing") {
        info = `第 ${event.occurrence} 次调用未录制`;
        image = "warn";
      } else if (event.error) {
        info = `第 ${event.occurrence} 次 · ${event.error}`;
        image = "warn";
      } else if (event.name === "search_rules") {
        info = `${event.args.topic} · ${event.value.length} 条候选`;
      } else {
        const d = event.value;
        info = `${d.region === "*" ? "通用" : d.region} · 限额 ${yen(d.cap)}`;
      }
    } else if (event.kind === "return") {
      image = "result"; name = "return"; info = formatOutput(event.value);
    } else if (event.kind === "note") {
      info = noteText[event.name] || event.name;
      if (event.name === "apply_cap") info += ` ${yen(event.detail.cap)} · ${event.detail.id}`;
      else if (event.detail !== null) info += ` · ${event.detail}`;
    } else { image = "warn"; info = "达到动作上限"; }
    return `<button class="step" data-detail="${key}" aria-expanded="${opened}"
      aria-label="${lane === "b" ? "基线" : "候选"}第 ${index + 1} 步，${esc(name)}，查看详情">
      ${icon(image)}<span><span class="tool mono">${esc(name)}</span><small>${esc(info)}</small></span>
      ${event.ms != null ? `<span class="hint mono">${event.ms} ms</span>` : ""}</button>`;
  }
  function formatOutput(output) {
    return output ? [human[output.verdict], ...output.citations].join(" · ") : "无法判定";
  }
  function explanation(row, c, base, trial) {
    const index = row.fork;
    const title = index === null ? "两条轨迹相同" : `首次分叉 · 第 ${index + 1} 步`;
    let message = "判定与证据均符合标注。点击任意步骤，可展开工具参数和返回值。";
    if (row.change === "unsupported") {
      const missing = [...trial.events, ...base.events].find(e => e.kind === "missing");
      message = `未录制 ${missing?.name} 的第 ${missing?.occurrence} 次同参数请求。回放立即停止，不推测结果，也不把没跑完的成本算成节省。`;
    } else if (row.change === "regression") {
      const needed = c.expected.citations.filter(id => !trial.events.some(
        e => e.kind === "read" && e.args.id === id && !e.error));
      const source = needed.length && base.events.find(e => e.name === "read_rule"
        && e.args.id === needed[0] && e.value);
      const omission = needed.length ? `未读到 ${needed.join("、")}${source ? "（限额 " + yen(source.value.cap) + "）" : ""}。` : "";
      message = `${omission}候选给出「${formatOutput(trial.output)}」，应为「${formatOutput(c.expected)}」。`;
    } else if (row.change === "recovery") {
      message = "候选修正了基线的错误。请对照标注核查引用是否符合真实业务约束。";
    } else if (row.change === "unresolved") {
      message = "基线和候选均未通过标注。没有新增回归不代表原有问题已经解决。";
    } else if (index !== null) {
      message = "轨迹发生变化，但最终判定和引用都符合标注。首次分叉是排查入口，并非因果证明。";
    }
    return `<div class="insight ${changeStyle[row.change]}">${icon("fork")}<div>
      <strong>${title}</strong><p>${esc(message)}</p></div></div>`;
  }
  function inspect(label, data) {
    return `<div class="event-info"><div class="line">${esc(label)}
      <button data-detail="close" aria-label="收起详情">收起 ↑</button></div><pre>${json(data)}</pre></div>`;
  }
  function outcome(trace) {
    return `<div class="cluster">${pill(trace.output ? human[trace.output.verdict] : "无法判定",
      trace.status === "pass" ? "good" : trace.status === "unknown" ? "warn" : "bad")}
      <span class="mono">${esc(trace.output?.citations.join(" · ") || "无引用")}</span></div>`;
  }
  function detail() {
    const row = current().rows.find(r => r.id === state.id);
    if (!row) return `<section class="card guide"><h2>当前筛选没有样本</h2>
      <button class="link" data-filter="all">查看全部样本</button></section>`;
    const c = D.cases[row.id], base = D.traces[c.base], trial = D.traces[row.trial];
    const before = base.events, after = trial.events;
    const prefix = row.fork === null ? 0 : row.fork;
    const start = !state.expanded && prefix > 1 ? prefix : 0;
    let timeline = prefix > 1 ? `<button class="collapse" data-collapse="switch" aria-expanded="${state.expanded}">${
      icon(state.expanded ? "up" : "down")}${state.expanded ? "收起" : "展开"}前 ${prefix} 个相同步骤</button>` : "";
    for (let i = start; i < Math.max(before.length, after.length); i++) {
      timeline += `<div class="event ${i === row.fork ? "fork " + changeStyle[row.change] : ""}">
        ${eventCard(before[i], "b", i)}<div class="junction"><span>${i + 1}</span></div>
        ${eventCard(after[i], "c", i)}</div>`;
      if (state.detail === "b" + i || state.detail === "c" + i) {
        const isBase = state.detail[0] === "b";
        timeline += inspect(`${isBase ? "基线" : "候选"} / 步骤 ${i + 1}`, isBase ? before[i] : after[i]);
      }
    }
    return `<article class="card detail"><div class="panel-top">
      <div><div class="cluster"><span class="mono">${esc(c.id)}</span><h2>${esc(c.title)}</h2>
        ${c.critical ? pill("关键样本", "bad") : ""}</div>
        <div class="case-meta">${esc(c.request.region)} · ${esc(c.request.as_of)} · ${esc(c.request.topic)}申请
        <b>${yen(c.request.amount)}</b></div></div>
      <button class="button" data-detail="label" aria-expanded="${state.detail === "label"}">${icon("data")}输入与标注</button>
      </div>${state.detail === "label" ? inspect("参考数据不传给策略", { request: c.request, expected: c.expected }) : ""}
      ${explanation(row, c, base, trial)}
      <div class="compare-head"><div class="cluster"><span class="key"></span><strong>基线</strong>
        <span class="mono">${D.metadata.baseline}</span></div><div></div>
        <div class="cluster candidate"><span class="key candidate"></span><strong>候选</strong>
        <span class="mono">${current().profile}</span></div></div>
      <div class="trace">${timeline}</div>
      <div class="outcomes">${outcome(base)}<div></div>${outcome(trial)}</div>
      <div class="reference">参考标注：<strong>${esc(formatOutput(c.expected))}</strong>　·　按步骤序号对照，点击任一步查看原始事件。</div>
    </article>`;
  }
  function review() {
    const held = state.split === "holdout";
    const tabs = D.holdout ? group([["tune", `调参集 · ${D.tune[winner].rows.length}`],
      ["holdout", `留出集 · ${D.holdout.rows.length}`]], "split", state.split, "评测分组") : "";
    main.innerHTML = heading("差旅审核 Agent", held ?
      "留出集只验证调参集选出的单个策略，不参与排名。" :
      "切换策略，观察同一组工具录制如何改变判定、引用与成本。", tabs) +
      (held ? "" : tuning()) + summary() + `<div class="workspace">${sidebar()}${detail()}</div>`;
    const rows = $(".cases"), active = $('.case[aria-pressed="true"]');
    if (rows && active) {
      const rect = active.getBoundingClientRect(), bound = rows.getBoundingClientRect();
      if (rect.left < bound.left || rect.right > bound.right) rows.scrollLeft += rect.left - bound.left - 8;
      if (rect.top < bound.top || rect.bottom > bound.bottom) rows.scrollTop += rect.top - bound.top - 8;
    }
  }
  function chart() {
    const all = names.filter(n => D.tune[n].summary.comparable_resources);
    if (!all.length) return '<p class="empty-list">没有可完整回放的策略。</p>';
    const groups = new Map();
    for (const name of all) {
      const { tokens, pass } = D.tune[name].summary.candidate;
      const key = tokens + "/" + pass;
      if (!groups.has(key)) groups.set(key, { tokens, pass, samples: [] });
      groups.get(key).samples.push(name);
    }
    const values = [...groups.values()];
    const maxX = Math.max(1, ...values.map(x => x.tokens));
    const minX = Math.floor(Math.min(...values.map(x => x.tokens)) * .9);
    const n = D.tune[all[0]].summary.n;
    const minY = Math.max(0, Math.min(...values.map(x => x.pass)) - 1);
    const xPos = n => 53 + 493 * (n - minX) / (maxX - minX);
    const yPos = count => 35 + 204 * (n - count) / (n - minY);
    let content = "";
    for (let i = 0; i <= 4; i++) {
      const x = minX + (maxX - minX) * i / 4;
      content += `<path d="M${xPos(x)} 26V239" stroke="#ebeef6"/>
        <text x="${xPos(x)}" y="260" text-anchor="middle">${fmt(Math.round(x))}</text>`;
    }
    const ticks = new Set(Array.from({ length: 6 }, (_, i) => Math.round(minY + (n - minY) * i / 5)));
    for (const y of ticks) {
      content += `<path d="M53 ${yPos(y)}H547" stroke="#ebeef6"/>
        <text x="40" y="${yPos(y) + 4}" text-anchor="end">${y}</text>`;
    }
    for (const { tokens, pass, samples } of values) {
      const name = samples.find(n => n === winner) || samples.find(n => eligible.includes(n)) || samples[0];
      const x = xPos(tokens), y = yPos(pass);
      const color = name === winner ? "#5142d3" : eligible.includes(name) ? "#0b896a" : "#a9b1c8";
      const active = samples.some(s => D.frontier.includes(s));
      content += `<g data-profile="${name}" style="cursor:pointer">
        <title>${name} · ${fmt(tokens)} Token · 正确 ${pass}/${n} · 此坐标 ${samples.length} 组</title>
        ${active ? `<circle cx="${x}" cy="${y}" r="10" fill="none" stroke="${color}" stroke-width="1.4"/>` : ""}
        <circle cx="${x}" cy="${y}" r="${name === winner ? 7 : 5.5}" fill="${color}"/>
        ${name === winner ? `<text x="${x}" y="${y - 16}" text-anchor="middle" fill="${color}" font-weight="bold">初筛最优</text>` : ""}
      </g>`;
    }
    return `<svg viewBox="0 0 600 291" role="img" aria-label="完整回放策略的成本和正确数，右下方有明细表">
      <g font-size="12" fill="#5f6881"><text x="3" y="12">正确数</text>${content}
      <text x="300" y="287" text-anchor="middle">上下文 Token 权重 · 越低越好</text></g></svg>`;
  }
  function search() {
    const commands = { eligible, all: names, frontier: D.frontier, blocked };
    const choices = [["eligible", `合格 ${eligible.length}`], ["frontier", `前沿 ${D.frontier.length}`],
      ["blocked", `缺录 ${blocked.length}`], ["all", `全部 ${names.length}`]];
    const rows = [...commands[state.table]].sort((x, y) => {
      const a = D.tune[x].summary, b = D.tune[y].summary;
      return Number(b.comparable_resources) - Number(a.comparable_resources)
        || a.candidate.tokens - b.candidate.tokens || a.candidate.p95_ms - b.candidate.p95_ms
        || a.candidate.fail - b.candidate.fail || x.localeCompare(y);
    });
    const best = D.lock.tune_summary;
    const recommendation = best ? `<div class="hero mono">${winner}</div>
      <p>在满足全部门槛的策略中，先最小化 Token，再比较 P95、错误数，最后按配置名排序。</p>
      <ul class="rulelist"><li>正确数<b>${best.candidate.pass} / ${best.n}</b></li>
        <li>Token 变化<b>${delta(best.baseline.tokens, best.candidate.tokens)}</b></li>
        <li>留出集结论<b>${D.holdout ? (D.holdout.summary.gate.passed ? "通过" : "未通过") : "未验证"}</b></li></ul>
      ${D.holdout ? `<button class="button primary" data-split="holdout">${arrow("核对留出集")}</button>` :
        `<button class="button primary" data-profile="${winner}">${arrow("查看调参结果")}</button>`}` :
      '<p>没有策略满足门槛。请补足缺失录制或复核限制，系统不会自行放宽标准。</p>';
    main.innerHTML = heading("策略寻优", `4 种阅读上限 × 3 种重试次数 × 3 档最低分 × 2 种选择方式。只在调参集排名。`,
      `<button class="button" data-download="lock" ${!winner ? "disabled" : ""}>${icon("lock")}导出策略锁</button>`) +
      `<div class="search-layout"><section class="card chart">
        <div class="section-title"><h2>成本与正确性</h2>
        <div class="legend"><span><i class="key candidate"></i>入选</span><span><i class="key pass"></i>合格</span>
        <span><i class="key fail"></i>未过</span></div></div>${chart()}
        <p class="subtitle">圆环标记 Token、错误数、P95 三维非支配点。重合坐标只画一次，缺录策略不进图。</p></section>
        <section class="card recommend"><div class="line"><h2>调参集最优</h2>${pill(`${eligible.length} / ${names.length} 合格`, "tint")}</div>
        ${recommendation}</section></div>
      <section class="card"><div class="panel-top"><h2>策略明细</h2>${group(choices, "table", state.table, "策略筛选", true)}</div>
      <div class="table-wrap"><table><thead><tr><th>策略 · 点击回放</th><th>已覆盖</th><th>正确数</th><th>回归</th>
        <th>Token</th><th>P95</th><th>初筛</th></tr></thead>
      <tbody>${rows.map(name => {
        const s = D.tune[name].summary, c = s.candidate;
        return `<tr><td><button class="mono" data-profile="${name}">${short(name)}</button></td>
          <td>${s.n - s.changes.unsupported} / ${s.n}</td><td>${c.pass} / ${s.n}</td><td>${s.changes.regression}</td>
          <td>${s.comparable_resources ? fmt(c.tokens) : "—"}</td>
          <td>${s.comparable_resources ? c.p95_ms + " ms" : "—"}</td>
          <td>${s.gate.passed ? pill("合格", "good") : pill(s.gate.reasons.map(k => reasons[k]).join(" · "), s.comparable_resources ? "bad" : "warn")}</td></tr>`;
      }).join("")}</tbody></table>${rows.length ? "" : '<p class="empty-list">本组没有策略。</p>'}</div></section>`;
  }
  function guide() {
    const flags = [[limits.min_token_saving_pct, 0, "--min-saving"],
      [limits.max_p95_increase_pct, 10, "--max-p95-growth"], [limits.max_regressions, 0, "--max-regressions"]]
      .map(([v, defaultValue, name]) => v === defaultValue ? "" : ` ${name} ${v}`).join("");
    const data = D.synthetic ? "" : " --data YOUR_DATA.jsonl";
    const cmd = `python -m forkrail search${data}${flags} --out pick.json\npython -m forkrail verify pick.json${data}${flags} --out result.json --junit gate.xml\npython -m forkrail build${data}${flags} --out dist/index.html`;
    main.innerHTML = heading("接入指南", "从工具录制到发布判断。此报告完全离线，不会执行模型或外部工具。") +
      `<section class="card guide"><div class="line"><h2>01　复现实验</h2>${pill("Python 3.11+ · 标准库", "tint")}</div>
        <p>在项目根目录运行。search 只在调参集选一个策略，verify 先核对数据指纹和选择结果，再验证留出集。build 生成这个单文件报告，不代表门禁通过。</p>
        <pre>${esc(cmd)}</pre>
        <p>退出码 0 表示命令成功或通过；1 表示门禁拦截或无合格策略；2 表示输入或 I/O 错误。${D.synthetic ? "演示中的 verify 预期返回 1，属于正确拦截。" : ""}</p>
      </section>
      <section class="card guide"><h2>02　替换录制</h2>
        <p>每个 JSONL 样本包含请求、独立标注和只读工具记录。工具名与参数精确匹配；同一参数的重复调用按录制次序消费。遇到缺录，不调用真实工具，不估算结果，不比较残缺成本。</p>
        <p>差旅示例有两种工具：<code>search_rules(topic)</code> 和 <code>read_rule(id)</code>。接入其他业务时使用 Python SDK 的 <code>Recorder.add_read</code> 与 <code>compare</code>，实现自己的策略和评分器。</p>
        <p>只处理已获准使用、脱敏且无副作用的工具数据。报告和导出的 JSON 含请求、标注与工具结果；上线前请核查访问范围。</p>
      </section>
      <section class="card guide"><h2>03　判定标准与边界</h2>
        <p>判定和引用目标必须同时匹配。要求完整覆盖、关键样本全部正确、新增回归 ≤ ${limits.max_regressions}、最坏正确率差 ≥ 0、Token 至少节省 ${limits.min_token_saving_pct}%、工具 P95 增长 ≤ ${limits.max_p95_increase_pct}%。</p>
        <p>缺录时把未知结果分别当作全错或全对，得到配对正确率差的保守范围；这不是统计置信区间。P95 使用每条轨迹的串行工具耗时总和，不能替代端到端在线延迟。</p>
        <p>此处的策略是确定性编排器，首处分叉用于定位差异，不证明因果。不能据此推断更换模型、改写提示词或真实用户流量后的线上效果。</p>
      </section>
      <section class="card guide"><h2>04　复现指纹</h2>
        <pre>${json(D.metadata)}</pre></section>`;
  }
  function render() {
    for (const button of document.querySelectorAll("nav button")) {
      if (button.dataset.page === state.page) button.setAttribute("aria-current", "page");
      else button.removeAttribute("aria-current");
    }
    $("#mode").textContent = D.synthetic ? "离线 · 合成样本" : "离线 · 自定义数据";
    $("#footer").innerHTML = `<span>${D.synthetic ? "合成样本 · 成本与耗时均为模拟权重，不代表线上表现。" : "离线回放 · 成本与耗时取自输入录制，不代表线上表现。"} </span>
      <span class="mono">Forkrail v${esc(D.metadata.engine)}　/　tune ${D.metadata.tune_sha256.slice(0, 10)}</span>`;
    if (state.page === "review") review();
    else if (state.page === "search") search();
    else guide();
  }
  function launch(split, profile = state.profile) {
    const old = state.page;
    Object.assign(state, { page: "review", split, profile, id: null, expanded: false, detail: null, filter: "all" });
    render();
    if (old !== "review") window.scrollTo(0, 0);
    $("#live").textContent = `${current().profile} · ${status()[0]}`;
  }
  function download(name, payload) {
    const a = document.createElement("a");
    const url = URL.createObjectURL(new Blob([JSON.stringify(payload, null, 2) + "\n"], { type: "application/json" }));
    a.href = url; a.download = name; document.body.append(a); a.click(); a.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  $("#export").addEventListener("click", () => {
    const c = current();
    download(`forkrail-${state.split}-${c.profile}.json`, {
      metadata: D.metadata, profile: c.profile, split: state.split, summary: c.summary,
      cases: c.rows.map(row => {
        const { base, ...entry } = D.cases[row.id];
        return { ...entry, baseline: D.traces[base], candidate: D.traces[row.trial],
          change: row.change, first_divergence: row.fork };
      }),
    });
  });
  document.addEventListener("click", event => {
    const button = event.target.closest("button, g[data-profile]");
    if (!button || button.disabled) return;
    const d = button.dataset;
    if (d.page) { state.page = d.page; render(); window.scrollTo(0, 0); }
    if (d.split) launch(d.split, winner || state.profile);
    if (d.profile) launch("tune", d.profile);
    if (d.table) { state.table = d.table; search(); }
    if (d.filter || d.case) {
      if (d.filter) state.filter = d.filter;
      if (d.case) state.id = d.case;
      state.detail = null; state.expanded = false; review();
      if (d.case) $('.case[aria-pressed="true"]')?.focus({ preventScroll: true });
    }
    if (d.collapse || d.detail) {
      if (d.collapse) { state.expanded = !state.expanded; state.detail = null; }
      else state.detail = d.detail === "close" || state.detail === d.detail ? null : d.detail;
      $(".detail").outerHTML = detail();
      if (state.detail) $(".event-info")?.scrollIntoView({ block: "nearest" });
    }
    if (d.download === "lock") download("forkrail-pick.json", D.lock);
  });
  document.addEventListener("change", event => {
    const key = event.target.dataset.knob;
    if (!key) return;
    const target = { ...D.profiles[state.profile], [key]: event.target.value };
    const name = names.find(n => Object.keys(target).every(k => String(D.profiles[n][k]) === String(target[k])));
    if (name) { launch("tune", name); $(`select[data-knob="${key}"]`).focus({ preventScroll: true }); }
  });
  render();
})();
