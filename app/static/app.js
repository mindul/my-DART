"use strict";
const $ = s => document.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const METRICS = ["매출","매출원가","매출총이익","판관비","영업이익","세전이익","순이익","영업이익률","재고","영업현금"];
const LINE = ["#111", "#1a8f7a", "#7a4fb8"], PRICE = "#a8651a", UP = "#d63a26", DOWN = "#1f5fbf";
const S = {edit: null, adding: false, hits: [], pick: 0, list: [], code: null, data: {}, y: null, q: null, metrics: ["영업이익"], price: true, brief: null, briefKey: "", t0: 0};

// ---------- 숫자 적는 법 ----------
function money(won) {
  if (won == null) return "–";
  const a = Math.abs(won) / 1e8, sign = won < 0 ? "-" : "";
  if (a >= 99999.5 || a >= 1e5) return sign + (a / 1e4).toFixed(1) + "조";
  if (Math.round(a) >= 1e4) return sign + (a / 1e4).toFixed(2) + "조";
  return (a >= .5 ? sign : "") + Math.round(a).toLocaleString("ko") + "억";
}
const plus = won => (won > 0 ? "+" : "") + money(won);
const pc = (x, d = 1) => x == null || !isFinite(x) ? "–" : (x * 100).toFixed(d) + "%";
const eok = won => Math.round(won / 1e8).toLocaleString("ko") + "억";
const josa = m => m.endsWith("조") ? "가" : "이";
// 작년과 비교: dir 1 = 좋아짐, -1 = 나빠짐
function change(cur, old) {
  if (cur == null || old == null) return {dir: 0, text: "비교 불가"};
  if (old > 0 && cur >= 0) {
    const r = cur / old;
    if (r >= 3) return {dir: 1, r: r - 1, text: r.toFixed(1) + "배", times: true};
    const p = ((r - 1) * 100).toFixed(1);
    return {dir: Math.sign(+p), r: r - 1, text: (p > 0 ? "+" : "") + p + "%"};
  }
  if (old > 0) return {dir: -1, text: "적자 전환", turn: "적자로 돌아섰"};
  if (!old && !cur) return {dir: 0, r: 0, text: "변화 없음"};
  if (cur > 0) return {dir: 1, text: "흑자 전환", turn: "흑자로 돌아섰"};
  return cur > old ? {dir: 1, text: "적자 줄어듦", turn: "적자가 줄었"} : {dir: -1, text: "적자 늘어남", turn: "적자가 늘었"};
}
const cls = d => d > 0 ? "up" : d < 0 ? "down" : "";
const arrow = d => d > 0 ? "▲ " : d < 0 ? "▼ " : "";
const val = (x, m) => !x ? null : m === "영업이익률" ? (x.v["매출"] && x.v["영업이익"] != null ? x.v["영업이익"] / x.v["매출"] : null) : x.v[m];
const show = (v, m) => m === "영업이익률" ? pc(v) : money(v);

const D = () => S.data[S.code];
const at = (y, q) => D()?.quarters.find(x => x.y === y && x.q === q);
// 최근 8개 분기에 값이 하나도 없으면 그 회사에는 없는 지표로 본다
const none = m => !D().quarters.slice(-8).some(x => val(x, m) != null);
const open8 = () => D()?.quarters.slice(-8).filter(x => x.rcept) ?? [];     // 상장한 지 얼마 안 된 회사는 보고서가 있는 분기만
const cur = () => at(S.y, S.q), old = () => at(S.y - 1, S.q);

// ---------- 불러오기 ----------
async function load(code) {
  const r = await fetch("/api/company?code=" + code);
  if (r.ok) S.data[code] = await r.json();
}
async function choose(code, home) {
  S.code = code; paintQuote(); loadQuote();
  if (!S.data[code]) await load(code);
  if (S.code !== code) return;
  if (!home) history.replaceState(null, "", "#" + code);     // 초기화면 주소는 깨끗하게 둔다
  clampQuarter(); render();
  $('.co[aria-current="true"]')?.scrollIntoView({block: "nearest", inline: "nearest"});
}
function clampQuarter() {
  const av = open8();
  if (av.length && !av.some(x => x.y === S.y && x.q === S.q)) { S.y = av.at(-1).y; S.q = av.at(-1).q; }
}
function setYear(y) {
  const av = open8().filter(x => x.y === y);
  if (!av.some(x => x.q === S.q)) S.q = av.at(-1).q;
  S.y = y; render();
}

// ---------- 그리기 ----------
function render() {
  side();
  $("#blank").hidden = S.list.length > 0;
  const d = D(), c = cur(), p = old();
  $("#page").style.visibility = c ? "" : "hidden";
  if (!c) { $("#status").textContent = !S.list.length ? "" : d?.error || "DART에서 실적을 받아오고 있어요"; return; }
  const no = c.rcept || "", t = new Date(d.checked * 1000);
  $("#status").innerHTML = `${+no.slice(4, 6)}월 ${+no.slice(6, 8)}일 공시 · ${esc(c.kind)} · ${String(t.getHours()).padStart(2, 0)}:${String(t.getMinutes()).padStart(2, 0)} 확인` + (d.error ? ` · <span class="up">${esc(d.error)}</span>` : "");
  const years = [...new Set(open8().map(x => x.y))];
  $("#year").innerHTML = years.map(y => `<option ${y === S.y ? "selected" : ""}>${y}</option>`).join("");
  $("#prevYear").textContent = S.y - 1;
  $("#quarters").innerHTML = [1, 2, 3, 4].map(q => `<button data-q="${q}" aria-pressed="${q === S.q}" ${open8().some(x => x.y === S.y && x.q === q) ? "" : "disabled"}>Q${q}</button>`).join("");
  S.metrics = S.metrics.filter(m => !none(m));      // 이 회사에 없는 지표를 고른 채로 오면 잠겨서 끌 수도 없다
  if (!S.metrics.length) S.metrics = ["영업이익"];
  dividend();       // 이 칸의 높이에 따라 그래프 자리가 달라지므로 먼저 그린다
  kpis(c, p); trend(); table(c, p); fall(c, p); brief();
}

// ---------- 맨 위 오른쪽: 현재가와 네이버증권 ----------
const Q = {};
function paintQuote() {
  const code = S.code, x = Q[code];
  if (code && cur()) dividend();      // 지금 주가 기준 배당수익률도 주가를 따라 바뀐다
  if (!code) { $("#quote").innerHTML = ""; return; }
  const t = x && (x.diff > 0 ? "+" : "") + x.diff.toLocaleString("ko") + `(${Math.abs(x.rate).toFixed(2)}%)`;
  $("#quote").innerHTML = (x ? `<span class="muted">${x.open ? "현재가" : "종가 " + md(x.day)}</span><b>${x.price.toLocaleString("ko")}원</b><span class="chg ${cls(x.diff)}">${t}</span>` : "")
    + `<a class="btn" target="_blank" rel="noopener" href="https://m.stock.naver.com/domestic/stock/${encodeURIComponent(code)}/">네이버증권</a>`;
}
let quoteT;
async function loadQuote() {
  clearTimeout(quoteT);
  const code = S.code; if (!code) return;
  if (!document.hidden) try { const r = await fetch("/api/quote?code=" + code); if (r.ok) Q[code] = await r.json(); else delete Q[code]; } catch { delete Q[code]; }     // 못 받으면 옛 가격 대신 비워 둔다
  if (code !== S.code) return;
  paintQuote();
  clearTimeout(quoteT); quoteT = setTimeout(loadQuote, Q[code]?.open ? 30000 : 300000);     // 장중 30초, 장이 끝나면 5분
}
document.addEventListener("visibilitychange", () => { if (!document.hidden) loadQuote(); });

// ---------- 왼쪽 띠: 관심 기업 추가, 수정, 삭제 ----------
const ICON = {edit: `<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M2.5 13.5l.7-3L11 2.7l2.3 2.3-7.8 7.8z"/></svg>`, del: `<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M3 3l10 10M13 3L3 13"/></svg>`};
function side(force) {
  $("#count").textContent = S.list.length;
  if (S.edit && !force && $(".edit")) return;      // 이름을 적는 중에는 다시 그리지 않는다
  $("#companies").classList.toggle("many", S.list.length > 9);
  $("#companies").innerHTML = S.list.map((c, i) => c.code === S.edit
    ? `<form class="edit" data-edit="${esc(c.code)}"><input name="name" maxlength="20" value="${esc(c.name)}" aria-label="화면에 보일 이름" autocomplete="off">
      <div><button type="button" data-move="-1" aria-label="위로" ${i ? "" : "disabled"}>↑</button><button type="button" data-move="1" aria-label="아래로" ${i < S.list.length - 1 ? "" : "disabled"}>↓</button>
      <button type="button" class="no" data-cancel>취소</button><button class="ok">저장</button></div></form>`
    : `<div class="row" draggable="true" data-row="${esc(c.code)}"><button class="co" data-code="${esc(c.code)}" aria-current="${c.code === S.code}" title="${esc(c.name)}"><b>${esc(c.name)}</b><span>${esc(c.code)}</span></button>
      <span class="tools"><button data-rename="${esc(c.code)}" aria-label="${esc(c.name)} 이름·순서 바꾸기" title="이름·순서 바꾸기">${ICON.edit}</button><button data-remove="${esc(c.code)}" aria-label="${esc(c.name)} 삭제" title="삭제">${ICON.del}</button></span></div>`).join("");
  if (!$("#adder").firstChild) adder();
}
function adder() {
  $("#adder").innerHTML = S.adding ? `<div class="box"><input id="find" placeholder="회사 이름 또는 종목코드" role="combobox" aria-expanded="true" aria-controls="hits" aria-label="추가할 회사 찾기" autocomplete="off" spellcheck="false"><div id="hits" role="listbox"></div></div>`
    : `<button class="plus" id="plus">+ 기업 추가</button>`;
  if (S.adding) { S.hits = []; $("#hits").innerHTML = "<p>예: 카카오, 현대차, 000660</p>"; $("#find").focus(); }
}
function closeAdder(focus) { S.adding = false; adder(); if (focus) $("#plus").focus(); }
let findT, findN = 0;
function find(text) {
  clearTimeout(findT);
  const n = ++findN;
  findT = setTimeout(async () => {
    if (!text.trim()) { S.hits = []; $("#hits").innerHTML = "<p>예: 카카오, 현대차, 000660</p>"; return; }
    let r; try { r = await (await fetch("/api/search?q=" + encodeURIComponent(text))).json(); } catch { r = {error: "앱과 연결이 끊겼어요."}; }
    if (n !== findN || !S.adding) return;
    S.hits = r.error ? [] : r; S.pick = Math.max(0, S.hits.findIndex(x => !x.have));
    r.error || !r.length ? $("#hits").innerHTML = `<p>${esc(r.error || "맞는 상장회사가 없어요.")}</p>` : hits();
  }, 150);
}
const hits = () => { $("#hits").innerHTML = S.hits.map((x, i) => `<button role="option" tabindex="-1" data-add="${esc(x.code)}" aria-selected="${i === S.pick}" class="${i === S.pick ? "on" : ""}" ${x.have ? "disabled" : ""}><span>${esc(x.name)}</span><small>${x.have ? "추가됨" : esc(x.code)}</small></button>`).join(""); };
let noteT;
function notice(html, ms) { clearTimeout(noteT); $("#notice").innerHTML = html; if (ms) noteT = setTimeout(() => { $("#notice").innerHTML = ""; }, ms); }
async function send(body) {
  let r; try { r = await (await fetch("/api/companies", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)})).json(); } catch { r = {error: "앱과 연결이 끊겼어요."}; }
  if (r.error) { notice(`<div class="bad">${esc(r.error)}</div>`, 9000); return null; }
  S.list = r.list; return r;
}
async function addCompany(code) {
  const name = S.hits.find(x => x.code === code)?.name;
  closeAdder(); notice(`<div>${esc(name)} 실적을 받아오고 있어요…</div>`);
  $("#plus").disabled = true;
  const r = await send({action: "add", code});
  $("#plus").disabled = false;
  if (!r) return;
  notice(r.note ? `<div>${esc(r.note)}</div>` : "", r.note ? 12000 : 0);
  delete S.data[code]; await choose(code);
}
async function removeCompany(code) {
  const i = S.list.findIndex(x => x.code === code), gone = S.list[i];
  if (!gone || !await send({action: "remove", code})) return;
  notice(`<div><span>${esc(gone.name)} 삭제함</span><button data-undo>되돌리기</button></div>`, 8000);
  S.undo = {action: "add", code, name: gone.name, index: i, view: S.code === code};
  await afterList(i);
}
// 목록이 바뀐 뒤: 보던 회사가 없어졌으면 그 자리의 이웃 회사를 연다
async function afterList(i = 0) {
  if (S.list.some(c => c.code === S.code)) return side(true);
  S.code = null;
  if (S.list.length) await choose(S.list[Math.min(i, S.list.length - 1)].code);
  else { history.replaceState(null, "", "#"); paintQuote(); render(); $("#year").innerHTML = $("#quarters").innerHTML = $("#prevYear").textContent = ""; }
}
async function move(code, to) {
  if (await send({action: "move", code, index: to})) { side(true); return true; }
}
let dragging = null;
const clearDrop = () => document.querySelectorAll(".row.before,.row.after").forEach(e => e.classList.remove("before", "after"));
$("#companies").addEventListener("dragstart", e => { const r = e.target.closest?.(".row"); if (!r) return; dragging = r.dataset.row; e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", dragging); r.classList.add("drag"); });
$("#companies").addEventListener("dragover", e => {
  const r = e.target.closest(".row"); if (!dragging || !r) return;
  e.preventDefault(); clearDrop(); const b = r.getBoundingClientRect(); r.classList.add(e.clientY < b.top + b.height / 2 ? "before" : "after");
});
$("#companies").addEventListener("drop", e => {
  const r = e.target.closest(".row"); if (!dragging || !r) return; e.preventDefault();
  const from = S.list.findIndex(c => c.code === dragging); let to = S.list.findIndex(c => c.code === r.dataset.row) + (r.classList.contains("after") ? 1 : 0);
  if (to > from) to--;
  if (to !== from) move(dragging, to);
});
$("#companies").addEventListener("dragend", () => { dragging = null; clearDrop(); document.querySelector(".row.drag")?.classList.remove("drag"); });
$("#companies").addEventListener("submit", async e => {
  e.preventDefault(); const f = e.target;
  if (await send({action: "rename", code: f.dataset.edit, name: f.elements.name.value})) { S.edit = null; notice(""); side(true); if (cur()) kpis(cur(), old()); }
});
$("#adder").addEventListener("input", e => find(e.target.value));
$("#adder").addEventListener("keydown", e => {
  if (e.key === "Escape") return closeAdder(true);
  if (e.isComposing) return;
  const step = e.key === "ArrowDown" ? 1 : e.key === "ArrowUp" ? -1 : 0;
  if (step) { e.preventDefault(); let i = S.pick; do i += step; while (S.hits[i]?.have); if (S.hits[i]) { S.pick = i; hits(); } }
  else if (e.key === "Enter" && S.hits[S.pick] && !S.hits[S.pick].have) { e.preventDefault(); addCompany(S.hits[S.pick].code); }
});
document.addEventListener("pointerdown", e => { if (S.adding && !e.target.closest("#adder")) closeAdder(); });

function kpis(c, p) {
  const name = S.list.find(x => x.code === S.code)?.name ?? "";
  const one = (m, s) => {
    const g = change(c.v[m], p?.v[m]);
    return `<button class="kpi" data-kpi="${m}" aria-pressed="${S.metrics[0] === m}"><span><span class="l">${m}</span><span class="n">${money(c.v[m])}</span><span class="s">${s}</span></span>
      <span class="d">작년 같은 분기보다<b class="${cls(g.dir)}">${arrow(g.dir)}${g.text}</b></span></button>`;
  };
  $("#kpis").innerHTML = `<div class="kpi co-card"><div><h2>${esc(name)}</h2><span class="muted">${S.code}</span></div>
    <a class="btn" target="_blank" rel="noopener" href="https://dart.fss.or.kr/dsaf001/main.do?rcpNo=${encodeURIComponent(c.rcept)}">DART 원문</a></div>`
    + one("매출", "작년 " + money(p?.v["매출"])) + one("영업이익", "영업이익률 " + pc(val(c, "영업이익률"))) + one("순이익", "순이익률 " + pc(c.v["매출"] && c.v["순이익"] != null ? c.v["순이익"] / c.v["매출"] : null));
}

// 보기 좋은 눈금 간격
function nice(x, set = [1, 2, 2.5, 5, 10]) { const k = 10 ** Math.floor(Math.log10(x)); return set.find(s => s * k >= x * .999) * k; }
function ticks(lo, hi) {
  lo = Math.min(0, isFinite(lo) ? lo : 0); hi = Math.max(0, isFinite(hi) ? hi : 0); if (hi === lo) hi = 1e8;
  let step = nice((hi - lo) / 5), n = 0;
  while (Math.ceil(hi / step - 1e-9) - Math.floor(lo / step + 1e-9) > 5 && n++ < 5) step = nice(step * 1.01);
  return {step, a: Math.floor(lo / step + .06), b: Math.ceil(hi / step - 1e-9)};
}
const day = s => Date.parse(s + "T00:00:00Z") / 864e5;
const md = s => `${+s.slice(5, 7)}/${+s.slice(8, 10)}`;
// 고른 분기의 주가: 최근 분기면 가장 최근 값, 지난 분기면 그 분기 마지막 주
function priceNow() {
  const P = D().prices; if (!P.length) return null;
  return cur() === D().quarters.at(-1) ? P.at(-1) : P.filter(p => p[0] <= cur().end).at(-1);
}

function trend() {
  const d = D(), Q = d.quarters, c = cur(), p = old(), pn = priceNow();
  $("#legend").innerHTML = S.metrics.map((m, i) => `<span><i style="background:${LINE[i]}"></i>${m} <b>${show(val(c, m), m)}</b></span>`).join("")
    + (S.price && pn ? `<span><i style="background:${PRICE}"></i>주가 <b>${pn[1].toLocaleString("ko")}원</b> ${md(pn[0])}</span>` : "");
  $("#metrics").innerHTML = METRICS.map(m => { const i = S.metrics.indexOf(m);
    return `<button data-m="${m}" aria-pressed="${i >= 0}" ${none(m) ? `disabled title="이 회사는 따로 공시하지 않아요"` : ""}><i style="${i >= 0 ? "background:" + LINE[i] : ""}"></i>${m}</button>`; }).join("")
    + `<button data-m="주가" aria-pressed="${S.price}"><i style="${S.price ? "background:" + PRICE : ""}"></i>주가</button>`;

  const box = $("#chart"), W = box.clientWidth, H = box.clientHeight;
  if (W < 50 || H < 50) return;
  const small = W < 500, L = 54, R = W - 40, T = 26, B = H - 45;
  const cash = S.metrics.filter(m => m !== "영업이익률" && !none(m)), rate = S.metrics.includes("영업이익률");
  const all = (cash.length ? cash : ["영업이익률"]).flatMap(m => Q.map(x => val(x, m))).filter(v => v != null);
  const k = ticks(Math.min(...all), Math.max(...all)), Y = v => B - (v / k.step - k.a) / (k.b - k.a) * (B - T);
  const X0 = day(Q[0].end), P = S.price ? d.prices.filter(r => day(r[0]) >= X0) : [];
  const X1 = Math.max(day(Q.at(-1).end) + 45, d.prices.length ? day(d.prices.at(-1)[0]) : 0) + 12;
  const x0 = L + 8, X = t => x0 + (t - X0) / (X1 - X0) * (R - x0);
  const jo = Math.max(...all.map(Math.abs)) >= 1e12;
  const yl = v => !cash.length ? +(v * 100).toFixed(1) + "%" : v === 0 ? "0" : jo ? +(v / 1e12).toFixed(2) + "조" : (v / 1e8).toLocaleString("ko") + "억";
  let g = "";
  const up = Math.max(k.b, 1);
  let ps = P.length ? nice(Math.max(...P.map(r => r[1])) / up, [1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10]) : 0;
  const PY = v => Y(v / ps * k.step);
  // 영업이익률을 금액과 겹치면 눈금이 달라 따로 맞춘다. 주가를 끄면 오른쪽 눈금을 쓴다
  let rs = 0, RY = Y;
  if (rate && cash.length) {
    const rv = Q.map(x => val(x, "영업이익률")).filter(v => v != null);
    rs = Math.max(nice(Math.max(...rv, .001) / up), k.a < 0 ? nice(Math.max(-Math.min(...rv), 0.0001) / -k.a) : 0);
    if (!k.a && Math.min(...rv) < -rs * .15) { k.a = -1; rs = Math.max(rs, nice(-Math.min(...rv))); }
    RY = v => Y(v / rs * k.step);
  }
  for (let i = k.a; i <= k.b; i++) {
    const y = Y(i * k.step);
    g += `<line x1="${L}" x2="${R}" y1="${y}" y2="${y}" stroke="${i ? "#ebebe9" : "#a9a9a6"}"/><text x="${L - 6}" y="${y + 4.5}" text-anchor="end">${yl(i * k.step)}</text>`;
    if (ps && i >= 0) { const v = i * ps; g += `<text x="${W - 2}" y="${y + 4.5}" text-anchor="end" style="fill:${PRICE}">${v >= 1e4 ? +(v / 1e4).toFixed(2) + "만" : v.toLocaleString("ko")}</text>`; }
    else if (rs && !ps && i * rs > -1) g += `<text x="${W - 2}" y="${y + 4.5}" text-anchor="end">${+(i * rs * 100).toFixed(1)}%</text>`;
  }
  const pts = m => Q.map(x => { const v = val(x, m); return v == null ? null : [X(day(x.end)), (m === "영업이익률" ? RY : Y)(v), x]; });
  const path = a => a.reduce((s, q, i) => s + (q ? `${a[i - 1] ? "L" : "M"}${q[0].toFixed(1)} ${q[1].toFixed(1)}` : ""), "");
  const first = pts(S.metrics[0]);
  if (first.every(Boolean)) {
    const area = `${path(first)}L${first.at(-1)[0]} ${Y(0)}L${first[0][0]} ${Y(0)}Z`;
    g += `<clipPath id="pos"><rect x="0" y="0" width="${W}" height="${Y(0)}"/></clipPath><clipPath id="neg"><rect x="0" y="${Y(0)}" width="${W}" height="${H}"/></clipPath>
      <path d="${area}" fill="#111" opacity=".075" clip-path="url(#pos)"/><path d="${area}" fill="${DOWN}" opacity=".14" clip-path="url(#neg)"/>`;
  }
  if (c.announce) {
    const x = X(day(c.announce)), left = x > 130;
    g += `<line x1="${x}" x2="${x}" y1="${T}" y2="${B}" stroke="#777" stroke-dasharray="2.5 3"/><text class="halo" x="${x + (left ? -6 : 6)}" y="${B - 7}" text-anchor="${left ? "end" : "start"}">실적 발표 ${md(c.announce)}</text>`;
  }
  if (P.length) {
    g += `<path d="${path(P.map(r => [X(day(r[0])), PY(r[1])]))}" fill="none" stroke="${PRICE}" stroke-width="1.7" stroke-linejoin="round"/>`;
    if (pn && day(pn[0]) >= X0) g += `<circle cx="${X(day(pn[0]))}" cy="${PY(pn[1])}" r="3.5" fill="${PRICE}"/>`;
  }
  let labels = ""; const placed = [], inkY = [];
  for (const l of [...S.metrics.map(pts), P.map(r => [X(day(r[0])), PY(r[1])])]) l.forEach((q, i) => { const o = l[i - 1]; if (q && o) for (let t = 0, n = Math.ceil(Math.abs(q[0] - o[0]) / 3); t < n; t++) inkY.push([o[0] + (q[0] - o[0]) * t / n, o[1] + (q[1] - o[1]) * t / n]); });
  [...S.metrics.keys()].reverse().forEach(i => {
    const m = S.metrics[i], a = pts(m), col = LINE[i];
    g += `<path d="${path(a)}" fill="none" stroke="${col}" stroke-width="2" stroke-linejoin="round"/>`;
    a.forEach(q => { if (q && q[2] !== c && q[2] !== p) g += `<circle cx="${q[0]}" cy="${q[1]}" r="3.2" fill="${col}"/>`; });
    for (const [z, isCur] of [[p, 0], [c, 1]]) {
      const n = Q.indexOf(z), q = a[n]; if (!q) continue;
      g += isCur ? `<circle cx="${q[0]}" cy="${q[1]}" r="5" fill="${col}"/>` : `<circle cx="${q[0]}" cy="${q[1]}" r="5" fill="#fff" stroke="${col}" stroke-width="1.8"/>`;
      if (i) continue;    // 겹쳐 그릴 때 숫자는 첫 지표에만 적는다
      const x = Math.min(Math.max(q[0], L + 38), R - 30), s = show(val(z, m), m), hw = isCur ? 30 : 38;
      // 선이나 다른 글자와 가장 덜 겹치는 자리를 고른다
      const cost = y => (y < T - 10 || y > B - 6 ? 999 : 0) + (c.announce && y > B - 26 && Math.abs(X(day(c.announce)) - 45 - x) < 45 + hw ? 99 : 0)
        + placed.filter(r => Math.abs(r[0] - x) < 70 && Math.abs(r[1] - y) < 17).length * 99
        + inkY.filter(r => Math.abs(r[0] - x) < hw && r[1] > y - 14 && r[1] < y + 4).length;
      const y = [q[1] - 12, q[1] + 21, q[1] - 27, q[1] + 36, q[1] - 42, q[1] + 50].map((y, i) => [cost(y) + i * 1.5, y]).sort((a, b) => a[0] - b[0])[0][1];
      placed.push([x, y]);
      labels += isCur ? `<text class="halo" x="${x}" y="${y}" text-anchor="middle" style="font-size:14px;font-weight:700;fill:#111">${s}</text>`
        : `<text class="halo" x="${x}" y="${y}" text-anchor="middle" style="font-weight:600">작년 ${s}</text>`;
    }
  });
  g += labels;
  Q.forEach((x, i) => {
    const px = X(day(x.end));
    g += `<text x="${px}" y="${B + 22}" text-anchor="middle" ${small ? 'style="font-size:11px"' : ""}>Q${x.q}</text>`;
    if (x.q === 1) g += `<text x="${px}" y="${B + 40}" text-anchor="middle" style="font-weight:700;fill:#111">${x.y}</text>`;
  });
  g += `<line id="cross" y1="${T}" y2="${B}" stroke="#111" stroke-width="1" opacity="0"/>`;
  box.innerHTML = `<svg width="${W}" height="${H}" role="img" aria-label="${esc(S.metrics.join(", "))} 12개 분기 추이">${g}</svg>`;
  box.onpointermove = e => {
    const mx = e.clientX - box.getBoundingClientRect().left;
    if (mx < L || mx > R) return hideTip(), $("#cross").setAttribute("opacity", 0);
    const x = Q.reduce((b, z) => Math.abs(X(day(z.end)) - mx) < Math.abs(X(day(b.end)) - mx) ? z : b);
    const px = X(day(x.end)), l = $("#cross"); l.setAttribute("x1", px); l.setAttribute("x2", px); l.setAttribute("opacity", .35);
    const w = d.prices.filter(r => r[0] <= x.end).at(-1);
    tip(`<b>${x.y} Q${x.q}</b><br>` + S.metrics.map((m, i) => `<i style="background:${i ? LINE[i] : "#fff"}"></i>${m} ${show(val(x, m), m)}`).join("<br>")
      + (S.price && w ? `<br><i style="background:#d9903f"></i>주가 ${w[1].toLocaleString("ko")}원 (${md(w[0])})` : "")
      + (x.announce ? `<br>실적 발표 ${md(x.announce)}` : ""), e.clientX, e.clientY);
  };
  box.onpointerleave = () => { hideTip(); $("#cross")?.setAttribute("opacity", 0); };
}

// ---------- 손익계산서 ----------
const MEAN = {
  "매출": "물건과 서비스를 팔아 번 돈 전체예요.", "매출원가": "만들거나 사 오는 데 든 돈이에요. 재료비, 공장 인건비 등이 들어가요.",
  "매출총이익": "매출에서 매출원가를 뺀 값이에요.", "판관비": "판매비와 관리비. 광고비, 본사 인건비, 연구비처럼 팔고 운영하는 데 든 돈이에요.",
  "영업비용": "장사하는 데 든 비용 전체예요. 이 회사는 원가와 판관비를 나누지 않고 공시해요.", "영업이익": "본업으로 남긴 돈이에요. 매출에서 비용을 뺀 값이에요.",
  "영업외손익": "본업 밖에서 벌거나 쓴 돈이에요. 이자, 환율, 투자 손익 등. 세전이익에서 영업이익을 뺀 값이에요.", "세전이익": "세금을 내기 전 이익이에요.",
  "법인세 등": "세전이익에서 순이익을 뺀 값이에요. 법인세와 중단한 사업의 손익이 들어가요.", "순이익": "세금까지 모두 빼고 마지막에 남은 돈이에요."};
const lines = x => {
  const v = x?.v ?? {}, sub = (a, b) => a == null || b == null ? null : a - b;
  return {...v, "영업외손익": sub(v["세전이익"], v["영업이익"]), "법인세 등": sub(v["세전이익"], v["순이익"])};
};
function table(c, p) {
  const a = lines(c), b = lines(p), split = c.split && p?.split;
  const rows = split ? ["매출", "매출원가", "매출총이익", "판관비", "영업이익", "영업외손익", "세전이익", "법인세 등", "순이익"]
    : ["매출", "영업비용", "영업이익", "영업외손익", "세전이익", "법인세 등", "순이익"];
  const bold = ["매출", "매출총이익", "영업이익", "세전이익", "순이익"];
  const w = [17.5, 13.7, 13.8, 14.3, 13.6, 13.4, 13.7];
  const body = rows.map(m => {
    const x = a[m], y = b[m], g = change(x, y), s = bold.includes(m);
    const rate = !s && (y == null || x == null || y <= 0 || x < 0) ? "—" : g.text;
    return `<tr class="${s ? "sum" : ""} ${m === "영업이익" ? "key" : ""}"><td data-tip="${esc(MEAN[m])}" tabindex="0">${m}</td><td>${money(x)}</td><td>${x == null ? "–" : pc(x / a["매출"])}</td><td>${money(y)}</td><td>${y == null ? "–" : pc(y / b["매출"])}</td><td>${x == null || y == null ? "–" : money(x - y)}</td><td class="${s ? cls(g.dir) : ""}">${rate}</td></tr>`;
  }).join("");
  const notes = [...new Set([c, p].flatMap(x => Object.entries(x?.notes ?? {}).filter(([m]) => m === "검산" || rows.includes(m) || m === "매출원가").map(([, t]) => t)))];
  $("#table").innerHTML = `<table><thead><tr>${[["항목"], ["당기", `${S.y} Q${S.q}`], ["비중"], ["전기", `${S.y - 1} Q${S.q}`], ["비중"], ["증감"], ["증감률"]].map(([h, s], i) => `<th style="width:${w[i]}%">${h}${s ? `<small>${s}</small>` : ""}</th>`).join("")}</tr></thead><tbody>${body}</tbody></table>`
    + notes.map(n => `<p class="note">${esc(n)}</p>`).join("");
}

// ---------- 폭포 차트 ----------
function bridge(c, p) {
  if (!c || !p) return null;
  const R1 = c.v["매출"], R0 = p.v["매출"], O1 = c.v["영업이익"], O0 = p.v["영업이익"];
  if (!R1 || !R0 || O1 == null || O0 == null || !c.ok || !p.ok) return null;
  const part = (name, m, word) => ({name, m, word, a: p.v[m], b: c.v[m], won: (p.v[m] / R0 - c.v[m] / R1) * R1});
  const parts = [{name: "판매 규모", won: (R1 - R0) * O0 / R0}, ...(c.split && p.split
    ? [part("원가율", "매출원가", "매출에서 원가가 차지하는 비중"), part("판관비율", "판관비", "판관비 비중")]
    : [part("영업비용률", "영업비용", "매출에서 영업비용이 차지하는 비중")])];
  return {R1, R0, O1, O0, parts, sum: parts.reduce((s, x) => s + x.won, 0)};
}
function fall(c, p) {
  $("#fallSub").textContent = `영업이익이 달라진 이유 · ${S.y - 1} Q${S.q} → ${S.y} Q${S.q}`;
  const f = bridge(c, p);
  $("#openCalc").hidden = !f;
  if (!f) { $("#fall").innerHTML = `<p class="empty">매출에서 비용을 뺀 값이 공시된 영업이익과 맞지 않거나 빈칸이 있어서 계산하지 않았어요.</p>`; return; }
  const col = v => `<b class="${cls(v)}">${money(Math.abs(v))}</b>`;
  const why = x => x.m ? `${x.word}이 ${x.won >= 0 ? "줄어" : "커져"}` : `${f.O0 < 0 ? "작년 적자율 그대로 " : ""}매출이 ${f.R1 >= f.R0 ? "늘어" : "줄어"}`;
  // 방향이 같은 것끼리 묶어 한 문장으로
  const groups = [];
  f.parts.forEach(x => { const s = x.won >= 0, l = groups.at(-1); l && l.s === s ? l.x.push(x) : groups.push({s, x: [x]}); });
  const say = groups.map((g, i) => g.x.map(x => `${why(x)} ${col(x.won)}`).join(", ") + josa(money(g.x.at(-1).won))
    + (g.s ? " 더해졌" : " 줄었") + (i < groups.length - 1 ? "고, " : "어요. ")).join("");
  const diff = f.O1 - f.O0;
  $("#fall").innerHTML = `<div class="mg"><span>영업이익률</span><b>${pc(f.O0 / f.R0)} → ${pc(f.O1 / f.R1)}</b><span class="key"><span><i style="background:#e6402b"></i>이익을 늘림</span><span><i style="background:${DOWN}"></i>이익을 줄임</span></span></div>
    <p class="say">${say}그래서 영업이익은 ${col(diff)} ${diff >= 0 ? "늘었어요" : "줄었어요"}.</p><div id="fallChart"></div>`;
  const box = $("#fallChart"), W = box.clientWidth, H = box.clientHeight, n = f.parts.length + 2;
  const T = 69, B = H - 46, bw = Math.min(40, W / n * .5), cx = i => W * (i + .5) / n;
  let run = f.O0; const bars = [[0, f.O0]];
  f.parts.forEach(x => { bars.push([run, run + x.won]); run += x.won; }); bars.push([0, f.O1]);
  const hi = Math.max(0, ...bars.flat()), lo = Math.min(0, ...bars.flat()), Y = v => T + (hi - v) / (hi - lo || 1) * (B - T);
  let g = `<line x1="0" x2="${W}" y1="${Y(0)}" y2="${Y(0)}" stroke="#a9a9a6"/>`;
  bars.forEach(([a, b], i) => {
    const end = i === 0 || i === n - 1, y = Y(Math.max(a, b)), h = Math.max(1.5, Math.abs(Y(a) - Y(b)));
    if (i < n - 1) g += `<line x1="${cx(i) + bw / 2}" x2="${cx(i + 1) - bw / 2}" y1="${Y(b)}" y2="${Y(b)}" stroke="#cfcfcc"/>`;
    g += `<rect x="${cx(i) - bw / 2}" y="${y}" width="${bw}" height="${h}" fill="${end ? "#141414" : b >= a ? "#e6402b" : DOWN}"/>
      <text class="halo" x="${cx(i)}" y="${y - 8}" text-anchor="middle" style="font-size:${W < 500 ? 12 : 14}px;font-weight:700;fill:#111">${end ? money(b) : plus(b - a)}</text>
      <text x="${cx(i)}" y="${H - 21}" text-anchor="middle">${end ? `${i ? S.y : S.y - 1} Q${S.q}` : f.parts[i - 1].name}</text>`;
  });
  const top = Math.min(...bars.slice(1, -1).map(([a, b]) => Y(Math.max(a, b)))) - 32, l = cx(1) - bw / 2, r = cx(n - 2) + bw / 2;
  g += `<path d="M${l} ${top + 6}V${top}H${r}V${top + 6}" fill="none" stroke="#777"/><text x="${(l + r) / 2}" y="${top - 10}" text-anchor="middle">${diff >= 0 ? "늘어난" : "줄어든"} 영업이익 <tspan style="font-weight:700;fill:${diff >= 0 ? UP : DOWN}">${plus(diff)}</tspan></text>`;
  box.innerHTML = `<svg width="${W}" height="${H}" role="img" aria-label="영업이익 변화 폭포 차트">${g}</svg>`;
}
function calc() {
  const f = bridge(cur(), old()); if (!f) return;
  const c = `${S.y} Q${S.q}`, p = `${S.y - 1} Q${S.q}`, w = v => `<b class="${cls(v)}">${v > 0 ? "+" : ""}${eok(v)}</b>`;
  const step = x => x.m ? `<div class="step"><h3><span>${x.name}</span>${w(x.won)}</h3><p>매출에서 ${x.m}가 차지하는 비율이 달라진 만큼 × 올해 매출</p>
      <div class="f">작년 ${x.name} = ${eok(x.a)} ÷ ${eok(f.R0)} = ${pc(x.a / f.R0, 2)}<br>올해 ${x.name} = ${eok(x.b)} ÷ ${eok(f.R1)} = ${pc(x.b / f.R1, 2)}<br>(${pc(x.a / f.R0, 2)} − ${pc(x.b / f.R1, 2)}) × ${eok(f.R1)} = ${w(x.won)}</div>
      <p>비율이 ${x.won >= 0 ? "내려가서 이익이 늘었어요" : "올라가서 이익이 줄었어요"}.</p></div>`.replace("영업비용가", "영업비용이")
    : `<div class="step"><h3><span>판매 규모</span>${w(x.won)}</h3><p>매출이 달라진 만큼 × 작년 영업이익률</p><div class="f">작년 영업이익률 = ${eok(f.O0)} ÷ ${eok(f.R0)} = ${pc(f.O0 / f.R0, 2)}<br>(${eok(f.R1)} − ${eok(f.R0)}) × ${pc(f.O0 / f.R0, 2)} = ${w(x.won)}</div></div>`;
  $("#drawer").innerHTML = `<header><h2>계산 과정</h2><button class="btn" id="closeCalc">닫기</button></header>
    <div class="step"><h3>DART 숫자</h3><dl><dt class="muted">항목</dt><dd class="muted">${p}</dd><dd class="muted">${c}</dd>
    <dt>매출</dt><dd>${eok(f.R0)}</dd><dd>${eok(f.R1)}</dd>${f.parts.filter(x => x.m).map(x => `<dt>${x.m}</dt><dd>${eok(x.a)}</dd><dd>${eok(x.b)}</dd>`).join("")}<dt>영업이익</dt><dd>${eok(f.O0)}</dd><dd>${eok(f.O1)}</dd></dl></div>
    ${f.parts.map(step).join("")}
    <div class="step"><h3><span>모두 더하면</span>${w(f.sum)}</h3><div class="f">${f.parts.map(x => `${x.name} ${w(x.won)}`).join("<br>")}<br>실제로 달라진 영업이익 = ${eok(f.O1)} − ${eok(f.O0)} = ${w(f.O1 - f.O0)}</div>
    <p>계산은 원 단위로 해서, 억으로 줄여 적으면 끝자리가 1 정도 다를 수 있어요.</p></div>`;
  S.opener = "#openCalc"; $("#drawer").setAttribute("aria-label", "계산 과정");
  $("#drawer").hidden = $("#shade").hidden = false; $("#closeCalc").focus();
}
const closeCalc = () => { if ($("#drawer").hidden) return; $("#drawer").hidden = $("#shade").hidden = true; $(S.opener ?? "#openCalc").focus(); };

// ---------- 휴대폰에서 보기 ----------
const ON_PC = ["127.0.0.1", "localhost"].includes(location.hostname);
$("#phone").hidden = !ON_PC;
if (!ON_PC) $("#off").textContent = "컴퓨터와 연결이 끊겼어요. 컴퓨터가 켜져 있는지, 같은 와이파이인지 확인하고 컴퓨터에서 ‘나만의 DART’(또는 launch.command)를 켜 주세요.";
async function phoneHelp() {
  let r; try { r = await (await fetch("/api/phone")).json(); } catch { r = {error: "앱과 연결이 끊겼어요."}; }
  const n = r.qr?.length, qr = r.qr && `<svg class="qr" viewBox="-4 -4 ${n + 8} ${n + 8}" shape-rendering="crispEdges" role="img" aria-label="휴대폰 연결용 QR"><path fill="#fff" d="M-4-4h${n + 8}v${n + 8}h-${n + 8}z"/><path fill="#000" d="${r.qr.map((row, y) => [...row].map((b, x) => b === "1" ? `M${x} ${y}h1v1h-1z` : "").join("")).join("")}"/></svg>`;
  $("#drawer").innerHTML = `<header><h2>휴대폰에서 보기</h2><button class="btn" id="closeCalc">닫기</button></header>` + (r.error ? `<div class="step"><p>${esc(r.error)}</p></div>` : `
    <div class="step"><h3>QR로 연결</h3><p>휴대폰을 이 컴퓨터와 같은 와이파이에 연결하고, 카메라로 비춰 나오는 링크를 누르세요.</p>${qr}</div>
    <div class="step"><h3>직접 치기</h3><p>휴대폰 인터넷 창에 아래 주소를 치고 숫자를 넣으세요.</p><div class="f"><b>${esc(r.url)}</b></div><div class="f code">${esc(r.code)}</div></div>
    <div class="step"><p>한 번 연결한 휴대폰은 기억해요. 공유기가 주소를 바꿔서 안 열리면 QR을 다시 비춰 주세요. 이 컴퓨터가 잠자거나 앱이 꺼지면 휴대폰에서도 볼 수 없어요. QR과 숫자는 다른 사람에게 보여주지 마세요.</p></div>`);
  S.opener = "#phone"; $("#drawer").setAttribute("aria-label", "휴대폰에서 보기");
  $("#drawer").hidden = $("#shade").hidden = false; $("#closeCalc").focus();
}

// ---------- 실적 브리핑 ----------
function headline(c, p) {
  const g = m => change(c.v[m], p?.v[m]), r = g("매출"), o = g("영업이익"), n = g("순이익");
  const flat = x => x.r != null && Math.abs(x.r) < .01;
  const num = x => `<b class="${cls(x.dir)}">${x.text.replace(/^[+-]/, "")}</b>`;
  const verb = (x, end) => x.turn ? `<b class="${cls(x.dir)}">${x.turn}</b>${end}` : flat(x) ? "거의 그대로" + (end === "고" ? "고" : end === "지만" ? "지만" : "예요")
    : x.times ? `${num(x)}로 늘었${end}` : `${num(x)} ${x.dir > 0 ? "늘" : "줄"}었${end}`;
  if ([r, o, n].some(x => x.text === "비교 불가")) {     // 빈칸이 있으면 비교할 수 있는 것만 말한다
    const ok = [["매출은", r], ["영업이익은", o], ["순이익은", n]].filter(x => x[1].text !== "비교 불가");
    return ok.length ? "작년 같은 분기보다 " + ok.map(([m, x]) => `${m} ${verb(x, "어요")}`).join(". ") + "." : "작년 같은 분기 숫자에 빈칸이 있어 비교하지 못했어요.";
  }
  const same = r.dir === o.dir, both = same && !flat(r) && !flat(o), big = both && o.r != null && Math.abs(o.r) > Math.abs(r.r);
  const s1 = `작년 같은 분기보다 매출은 ${verb(r, same || flat(r) ? "고" : "지만")}, 영업이익${big ? "은 그보다 더 크게 " : both && !o.turn ? "도 " : "은 "}${verb(o, "어요")}.`;
  const also = n.dir === o.dir && !flat(o) && !flat(n) && !n.turn;
  return `${s1} ${also ? "순이익도 " : n.dir * o.dir < 0 && !flat(o) && !flat(n) ? "하지만 순이익은 " : "순이익은 "}${verb(n, "어요")}.`;
}
function qoq(c) {
  const i = D().quarters.indexOf(c), b = D().quarters[i - 1]; if (!b) return "직전 분기 숫자가 없어요.";
  const one = m => { const g = change(c.v[m], b.v[m]);
    return `${m} ` + (g.r != null && Math.abs(g.r) < .01 ? "<b>거의 그대로</b>" : `<b class="${cls(g.dir)}">${arrow(g.dir)}${g.text}</b>`); };
  return `${b.q}분기보다 ${one("매출")} · ${one("영업이익")}`;
}
const src = x => /^https?:\/\//.test(x.url) ? `<a class="src" href="${esc(x.url)}" target="_blank" rel="noopener noreferrer">${esc(x.media)} ${md(x.date)}</a>` : "";
function brief() {
  const key = [S.code, S.y, S.q].join();
  if (S.briefKey !== key) { S.briefKey = key; S.brief = {state: "loading"}; askBrief(); }
  paintBrief();
}
async function askBrief(post) {
  const key = S.briefKey, [code, y, q] = key.split(",");
  try {
    const r = await (await fetch(`/api/brief?code=${code}&y=${y}&q=${q}`, {method: post ? "POST" : "GET"})).json();
    if (key !== S.briefKey) return;
    S.brief = r; S.t0 = Date.now() - (r.sec || 0) * 1000;
  } catch { if (key === S.briefKey) S.brief = {state: "error", msg: "앱과 연결이 끊겼어요."}; }
  paintBrief();
}
function paintBrief() {
  const c = cur(), b = S.brief; if (!c) return;
  const data = b.state === "done" ? b.data : null, again = t => `<button class="btn" data-find>${t}</button>`;
  const why = data ? data.reasons.length ? data.reasons.map(x => `<p class="why ${x.dir === "up" ? "" : "dn"}"><span class="sr">${x.dir === "up" ? "이익을 늘림" : "이익을 줄임"}</span>${esc(x.text)} ${src(x)}</p>`).join("")
      : `<p class="wait">원문과 맞는 이유를 뉴스에서 찾지 못했어요.</p>${again("다시 찾기")}`
    : b.state === "working" ? `<div class="wait">뉴스에서 이유를 찾고 원문과 맞춰 보는 중이에요. 1~3분쯤 걸려요 · <span id="sec"></span><span class="bar"></span></div>`
    : b.state === "error" ? `<p class="wait">${esc(b.msg)}</p>${again("다시 찾기")}`
    : b.state === "none" ? `<p class="wait">지난 분기는 단추를 누르면 뉴스를 찾아요.</p>${again("이유 찾기")}` : "";
  $("#brief").innerHTML = `<p class="lead">${headline(c, old())}</p><div class="brow"><span>이유</span><div>${why}</div></div>
    <div class="brow"><span>직전 분기</span><div>${qoq(c)}</div></div>` + (data?.next ? `<div class="brow"><span>다음에</span><div class="next">${esc(data.next.text)} ${src(data.next)}</div></div>` : "");
  // 머리 문장이 두 줄이 되거나 칸이 넘치면 글자와 간격을 조금 줄인다
  const box = $("#brief"); box.classList.remove("tight");
  if (innerWidth > 1240 && (box.scrollHeight > box.clientHeight || $(".lead").offsetHeight > 60)) box.classList.add("tight");
  tick();
}
const tick = () => { const e = $("#sec"); if (e) e.textContent = Math.max(0, Math.round((Date.now() - S.t0) / 1000)) + "초"; };
setInterval(tick, 1000);

// ---------- 배당 ----------
function dividend() {
  const d = D().dividends, key = (y, q) => d?.by[`${y}-${q}`], a = key(S.y, S.q), b = key(S.y - 1, S.q), pref = d?.pref;
  const span = S.q === 1 ? "1~3월" : `1~${S.q * 3}월`, latest = D().quarters.at(-1) === cur(), year = latest ? d?.year : null;
  const won = n => Math.round(n).toLocaleString("ko") + "원", pct = n => n == null ? "–" : n.toFixed(n < .1 ? 2 : 1) + "%";
  $("#diviSub").textContent = `${S.y}년 ${S.q === 4 ? "한 해" : span + " 누적"} (배당 기준일 기준) · 작년 같은 기간과 비교`;
  const say = t => { $("#dividend").innerHTML = `<p class="empty">${t}</p>`; };
  if (!d) return say("배당 자료를 아직 받지 못했어요.");
  if (!a && !year?.won) return say("이 보고서의 배당 자료가 DART에 없어요.");
  if (a && !a.per && !a.pref && !b?.per && !year?.won) return say(`${S.y}년 ${S.q === 4 ? "" : span}에는 배당이 없어요.`);

  const cell = (l, n, s, g) => `<div><span class="l">${l}</span><span class="n">${n}</span>${g ? `<span class="g ${cls(g.dir)}">${arrow(g.dir)}${g.text}</span>` : ""}<span class="s">${s}</span></div>`;
  // 누적 금액 한 칸: 모름은 '–', 0은 '없음'
  const sum = (l, k, f) => {
    const x = a?.[k], y = b?.[k];
    return cell(l, x == null ? "–" : x ? f(x) : "없음", !a ? "DART에 자료 없음" : y == null ? "작년 자료 없음" : y ? "작년 " + f(y) : "작년 없음",
      x && y ? (x === y ? {dir: 0, text: "작년과 같음"} : change(x, y)) : null);
  };
  const price = Q[S.code]?.price, who = pref ? "보통주 · " : "";
  const till = year && (year.y !== S.y || year.q !== S.q) ? `${year.q * 3}월까지 1년` : "최근 1년";
  $("#dividend").innerHTML = `<div class="cells"><div class="two">`
    + cell("배당수익률 · 공시 기준", pct(a?.rate), !a ? "DART에 자료 없음" : !a.per ? `${span} 배당 없음` : a.rate == null ? "보고서에 적지 않음" : pref ? `보통주 · 우선주는 ${pct(a.prefRate)}` : "배당 기준일 무렵 주가로 계산")
    + (latest ? cell("배당수익률 · 지금 주가 기준", year && price ? pct(year.won / price * 100) : "–",
        !year ? "1년치를 계산할 수 없음" : !price ? "주가를 받지 못함" : `${who}${till} ${won(year.won)}`) : "")
    + `</div>` + sum("주당 배당금" + (pref ? " · 보통주" : ""), "per", won) + (pref ? sum("주당 배당금 · 우선주", "pref", won) : "")
    + sum("배당금 총액", "total", money)
    + cell("배당성향", pct(a?.payout), !a ? "DART에 자료 없음" : (b?.payout != null ? `작년 ${pct(b.payout)} · ` : "") + "순이익 중 배당 몫") + `</div>`;
}

// ---------- 말풍선 ----------
function tip(h, x, y) { const t = $("#tip"); t.innerHTML = h; t.hidden = false;
  t.style.left = Math.max(4, Math.min(x + 14, innerWidth - t.offsetWidth - 8)) + "px"; t.style.top = Math.max(4, Math.min(y + 14, innerHeight - t.offsetHeight - 8)) + "px"; }
const hideTip = () => { $("#tip").hidden = true; };

// ---------- 누르기 ----------
document.addEventListener("click", e => {
  const b = e.target.closest("button"); if (!b) return;
  const {code, q, kpi, m} = b.dataset;
  const d = b.dataset;
  if (b.id === "plus") { S.adding = true; adder(); }
  else if (d.add) addCompany(d.add);
  else if (d.remove) removeCompany(d.remove);
  else if (d.rename) { S.edit = d.rename; side(true); const f = $(".edit input"); f.focus(); f.select(); }
  else if ("cancel" in d) { S.edit = null; side(true); }
  else if (d.move) { const c = b.form.dataset.edit, typed = b.form.elements.name.value; move(c, S.list.findIndex(x => x.code === c) + +d.move).then(ok => { if (ok) { $(".edit input").value = typed; $(`.edit [data-move="${d.move}"]`)?.focus(); } }); }
  else if ("undo" in d) { const {view, ...u} = S.undo; notice(""); send(u).then(r => r && (view || !S.code ? choose(u.code) : side(true))); }
  else if (code) choose(code);
  else if (q) { S.q = +q; render(); }
  else if (kpi) { S.metrics = [kpi]; kpis(cur(), old()); trend(); }
  else if (m === "주가") { S.price = !S.price; trend(); }
  else if (m) {
    const i = S.metrics.indexOf(m);
    if (i >= 0) { if (S.metrics.length > 1) S.metrics.splice(i, 1); }
    else if (S.metrics.length < 3) S.metrics.push(m);
    else return tip("지표는 세 개까지 겹쳐 볼 수 있어요. 하나를 먼저 꺼 주세요.", e.clientX, e.clientY), setTimeout(hideTip, 2200);
    kpis(cur(), old()); trend();
  }
  else if ("find" in b.dataset) { S.brief = {state: "working"}; S.t0 = Date.now(); paintBrief(); askBrief(true); }
  else if (b.id === "phone") phoneHelp();
  else if (b.id === "openCalc") calc();
  else if (b.id === "closeCalc") closeCalc();
});
$("#year").addEventListener("change", e => setYear(+e.target.value));
$("#shade").addEventListener("click", closeCalc);
document.addEventListener("keydown", e => {
  if (e.key === "Escape") { closeCalc(); if (S.edit) { S.edit = null; side(true); } }
  if (e.key === "Tab" && !$("#drawer").hidden) { e.preventDefault(); $("#closeCalc").focus(); }
});
$("#table").addEventListener("pointermove", e => { const t = e.target.closest("[data-tip]"); t ? tip(t.dataset.tip, e.clientX, e.clientY) : hideTip(); });
$("#table").addEventListener("pointerleave", hideTip);
$("#table").addEventListener("focusin", e => { const t = e.target.closest("[data-tip]"); if (t) { const r = t.getBoundingClientRect(); tip(t.dataset.tip, r.left + 90, r.top); } });
$("#table").addEventListener("focusout", hideTip);
// 창 크기뿐 아니라 브리핑 길이에 따라서도 칸 높이가 달라지므로, 칸이 바뀔 때마다 그래프를 맞춰 그린다
const resized = new ResizeObserver(() => { if (cur()) { trend(); fall(cur(), old()); } });
document.querySelectorAll(".trend, .fall").forEach(e => resized.observe(e));

// ---------- 앱과 연결: 이 연결이 끊기면 앱은 화면이 닫힌 줄 안다 ----------
function connect() {
  const es = new EventSource("/api/events");
  let bad;
  es.onopen = () => { clearTimeout(bad); bad = null; $("#off").hidden = true; };
  es.onerror = () => { bad ??= setTimeout(() => { $("#off").hidden = false; }, 4000); if (es.readyState === 2) setTimeout(connect, 3000); };
  es.onmessage = async e => {
    const m = JSON.parse(e.data);
    if (m.t === "companies") {      // 다른 탭에서 목록을 바꿨을 때
      const l = await (await fetch("/api/companies")).json();
      if (JSON.stringify(l) !== JSON.stringify(S.list)) { S.list = l; if (S.edit && !l.some(c => c.code === S.edit)) S.edit = null; await afterList(); if (cur()) kpis(cur(), old()); }
    } else if (m.t === "data") {
      const was = JSON.stringify(S.data[m.code]?.quarters), newest = S.data[m.code]?.quarters.at(-1), onLatest = newest && newest.y === S.y && newest.q === S.q;
      await load(m.code);
      if (m.code !== S.code) return;
      if (was !== JSON.stringify(D().quarters)) { S.briefKey = ""; if (onLatest) { S.y = D().quarters.at(-1).y; S.q = D().quarters.at(-1).q; } }
      clampQuarter(); render();
    } else if (m.t === "brief" && [m.code, m.y, m.q].join() === S.briefKey) askBrief();
  };
}
(async () => {
  await document.fonts.load('400 13px Pretendard').catch(() => {});
  connect();
  S.list = await (await fetch("/api/companies")).json();
  const h = location.hash.slice(1);
  if (!S.list.length) render(); else S.list.some(c => c.code === h) ? await choose(h) : await choose(S.list[0].code, true);
})();
