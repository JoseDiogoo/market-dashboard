// Página em direto: histórico por REST, atualizações ao segundo por WebSocket, simulação em sim.js.
// Sempre textContent, nunca innerHTML com dados.
"use strict";
const INSTRUMENTS = {
  BTC: {label: "BTC", rest: "XXBTZEUR", ws: "BTC/EUR", unit: "€"},
  ETH: {label: "ETH", rest: "XETHZEUR", ws: "ETH/EUR", unit: "€"},
  OURO: {label: "Ouro", rest: "PAXGEUR", ws: "PAXG/EUR", unit: "€"},
  SPY: {label: "S&P 500", rest: "SPYx/USD", ws: "SPYx/USD", unit: "$", extra: "&asset_class=tokenized_asset"},
  QQQ: {label: "Nasdaq", rest: "QQQx/USD", ws: "QQQx/USD", unit: "$", extra: "&asset_class=tokenized_asset"},
  GLD: {label: "ETF ouro", rest: "GLDx/USD", ws: "GLDx/USD", unit: "$", extra: "&asset_class=tokenized_asset"},
};
const FEES = {
  taker: {label: "Taker 0,80%", mode: "taker", fee: 0.008, slippage: 0.001},
  maker40: {label: "Maker 0,40%", mode: "maker", makerFee: 0.004, fee: 0.008, slippage: 0.001},
  maker25: {label: "Maker 0,25%*", mode: "maker", makerFee: 0.0025, fee: 0.008, slippage: 0.001},
};
const FILTERS = {none: "Nenhum", atr: "ATR", ema: "EMA 200", any: "ATR ou EMA", both: "ATR e EMA"};
const percent = list => Object.fromEntries(list.map(v => [v, v ? `${String(v).replace(".", ",")}%` : "Não"]));
const COMBOS = Object.keys(STRATEGIES).flatMap(strategy => ["none", "atr", "ema"].flatMap(filter => EXIT_SETS().map(exit =>
  ({strategy, filter, tp: exit[0] / 100, sl: exit[1] / 100, trail: exit[2] / 100, signalExit: exit[3]}))));
function EXIT_SETS() { return [[0, 0, 0, true], [2, 1, 0, true], [3, 2, 0, false], [0, 0, 1, false]]; }   // TP %, SL %, trailing %, sai pelo sinal
const NAMES = {ema: "EMA 9/21", rsi: "RSI", bb: "Bollinger"};
const CHOICES = [
  ["auto", "Modo", {1: "Automático", 0: "Manual"}],
  ["policy", "Exigência do robô", {strict: "Prudente", balanced: "Equilibrada", active: "Sempre ativo"}],
  ["interval", "Velas", {1: "1 min", 5: "5 min", 15: "15 min", 60: "1 h"}],
  ["strategy", "Estratégia", {ema: "EMA 9/21", rsi: "RSI", bb: "Bollinger"}],
  ["fees", "Comissão", Object.fromEntries(Object.entries(FEES).map(([k, v]) => [k, v.label]))],
  ["filter", "Filtro", FILTERS],
  ["tp", "Take-profit", percent([0, 1, 2, 3])],
  ["sl", "Stop-loss", percent([0, 0.5, 1, 2])],
  ["trail", "Trailing", percent([0, 0.5, 1, 2])],
  ["signal", "Vender pelo sinal", {1: "Sim", 0: "Não"}],
];
const LAYERS = {emas: "EMAs 9/21", bands: "Bollinger", long: "EMA 200", rsi: "RSI"};
const MANUAL = ["strategy", "filter", "tp", "sl", "trail", "signal"];
const RULES = {strict: "só entra com uma configuração que deu lucro depois de custos (mín. 2 trades)",
  balanced: "entra com a melhor configuração que ganhou antes de custos, mesmo que os custos a deixem negativa",
  active: "entra com a configuração menos má, desde que tenha feito entradas"};
const state = {auto: "1", policy: "balanced", interval: "1", strategy: "ema", fees: "taker", filter: "none", tp: "0", sl: "0", trail: "0", signal: "1",
  emas: true, bands: false, long: false, rsi: false};
const $ = id => document.getElementById(id);
const panels = [];

function el(tag, text, cls) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (cls) node.className = cls;
  return node;
}
function svgNode(tag, attrs = {}, text) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  if (text !== undefined) node.textContent = text;
  return node;
}
function button(text, pressed, onClick) {
  const b = el("button", text);
  b.type = "button";
  if (pressed !== null) b.setAttribute("aria-pressed", pressed);
  b.addEventListener("click", onClick);
  return b;
}
const num = (v, d = 2) => v.toLocaleString("pt-PT", {minimumFractionDigits: d, maximumFractionDigits: d});
const money = v => (v > 0.00005 ? "+" : "") + num(v) + " €";
const sign = v => v > 0.00005 ? "good" : v < -0.00005 ? "bad" : "";
const clock = t => new Date(t * 1000).toLocaleString("pt-PT", {day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit"});

// opções do simulador a partir das escolhas (com alterações opcionais, para comparar)
function options(change = {}) {
  const s = {...state, ...change}, positive = (id, fallback) => { const v = parseFloat($(id)?.value); return v > 0 ? v : fallback; };
  return {capital: positive("capital", 200), stake: positive("stake", 10), ...FEES[s.fees], filter: s.filter,
    tp: s.tp / 100, sl: s.sl / 100, trail: s.trail / 100, signalExit: String(s.signal) === "1"};
}

// ---------- barra de definições: tudo à vista ----------
function toolbar() {
  const bar = $("toolbar");
  bar.replaceChildren();
  const group = (title, buttons) => { const g = el("div", undefined, "group"), seg = el("div", undefined, "seg"); seg.append(...buttons); g.append(el("span", title), seg); bar.append(g); };
  for (const [key, title, values] of CHOICES.filter(([key]) => state.auto === "0" ? key !== "policy" : !MANUAL.includes(key)))
    group(title, Object.entries(values).sort(([a], [b]) => key === "auto" || key === "signal" ? b - a : key === "tp" || key === "sl" || key === "trail" ? a - b : 0)
      .map(([value, label]) => button(label, String(state[key]) === value, () => apply({[key]: value}))));
  group("Mostrar no gráfico", Object.entries(LAYERS).map(([key, label]) => button(label, state[key], () => { state[key] = !state[key]; toolbar(); panels.forEach(p => p.dirty = true); })));
  for (const [id, title, fallback] of [["stake", "€ por trade", 10], ["capital", "Capital €", 200]]) {
    let input = money.inputs?.[id];
    if (!input) {
      money.inputs = money.inputs || {};
      input = money.inputs[id] = el("input");
      Object.assign(input, {id, type: "number", min: 1, value: fallback});
      input.addEventListener("input", () => { panels.forEach(p => recompute(p)); resetDay(); drawEdge(); });
    }
    const g = el("label", undefined, "group");
    g.append(el("span", title), input);
    bar.append(g);
  }
  $("rule").textContent = state.auto === "1"
    ? `Automático: a cada 60 velas o sistema testa 36 combinações nas 360 velas anteriores e ${RULES[state.policy]}. Só entra quando essa configuração dá sinal. Os resultados mostrados são os das velas seguintes à escolha.`
    : STRATEGIES[state.strategy].rule;
}

function apply(change) {
  const newInterval = change.interval !== undefined && change.interval !== state.interval;
  for (const [key, value] of Object.entries(change)) state[key] = String(value);
  toolbar();
  if (newInterval) { panels.forEach(reload); connect(); } else panels.forEach(p => recompute(p));
  if (change.fees !== undefined) { resetDay(); drawEdge(); }     // as outras escolhas não afetam o robô automático
}

const drawEdge = () => Edge.render($("edge"), state.fees, options().stake);

// ---------- painéis ----------
function createPanel(id) {
  const p = {id, candles: null, count: 90, offset: 0, hover: null, drag: null, dirty: false, tick: 0};
  const box = el("section"), head = el("div", undefined, "head");
  p.chips = el("div", undefined, "seg"); p.price = el("div", "…", "price");
  head.append(p.chips, p.price);
  p.verdict = el("div", undefined, "verdict"); p.even = el("div", ""); p.note = el("div", "", "muted");
  const zoom = el("div", undefined, "zoom");
  const scale = factor => { p.count = Math.round(Math.max(20, Math.min(720, p.count * factor))); p.dirty = true; };
  zoom.append(button("＋ aproximar", null, () => scale(0.7)), button("－ afastar", null, () => scale(1.4)),
    button("Ir para agora", null, () => { p.offset = 0; p.count = 90; p.dirty = true; }));
  p.main = svgNode("svg", {class: "priceChart", role: "img", "aria-label": "Preço e ordens simuladas"});
  p.readout = el("div", "", "muted");
  p.rsi = svgNode("svg", {class: "rsiChart", role: "img", "aria-label": "RSI 14"});
  p.curve = svgNode("svg", {class: "equityChart", role: "img", "aria-label": "Curva de capital simulada"});
  p.others = el("div", "", "muted"); p.rank = el("table"); p.rankNote = el("div", "", "muted"); p.trades = el("table");
  const rankBody = el("tbody", undefined, "pick"), scroll = node => { const d = el("div", undefined, "scroll"); d.append(node); return d; };
  p.rank.append(rankBody); p.rankBody = rankBody;
  p.rankTitle = el("h2"); p.system = el("div", "", "system"); p.cache = new Map(); p.edge = el("div", "", "bad");
  box.append(head, p.edge, p.system, p.verdict, p.even, p.note, zoom, p.main, p.readout, p.rsi, p.rankTitle, scroll(p.rank), p.rankNote,
    el("h2", "Curva de capital (azul: com custos · laranja: sem custos)"), p.curve, p.others,
    el("h2", "Últimos trades simulados"), scroll(p.trades));

  // só com Ctrl, para a roda continuar a deslocar a página
  p.main.addEventListener("wheel", event => { if (!event.ctrlKey) return; event.preventDefault(); scale(event.deltaY > 0 ? 1.15 : 0.87); }, {passive: false});
  p.main.addEventListener("pointerdown", event => { p.drag = {x: event.clientX, offset: p.offset}; p.main.setPointerCapture(event.pointerId); });
  p.main.addEventListener("pointermove", event => {
    const rect = p.main.getBoundingClientRect(), step = (rect.width - 72) / p.count;
    if (p.drag) p.offset = Math.max(0, Math.round(p.drag.offset + (event.clientX - p.drag.x) / step));
    p.hover = Math.floor((event.clientX - rect.left) / step);
    p.dirty = true;
  });
  const release = () => { p.drag = null; };
  p.main.addEventListener("pointerup", release);
  p.main.addEventListener("pointercancel", release);
  p.main.addEventListener("pointerleave", () => { p.hover = null; p.dirty = true; });
  $("panels").append(box);
  panels.push(p);
}

function chips(p) {
  p.chips.replaceChildren(...Object.entries(INSTRUMENTS).map(([id, item]) => button(item.label, p.id === id, () => {
    p.id = id; p.offset = 0; reload(p); connect();
  })));
}

async function reload(p) {
  p.candles = null; p.result = null; p.cache.clear(); chips(p); p.price.textContent = "…";
  await history(p);
}

async function candlesOf(item, interval) {
  const url = `https://api.kraken.com/0/public/OHLC?pair=${item.rest}&interval=${interval}${item.extra || ""}`;
  const reply = await (await fetch(url, {cache: "no-store"})).json();
  if (reply.error.length) throw new Error(reply.error.join(", "));
  const rows = Object.entries(reply.result).find(([name]) => name !== "last")[1];
  return rows.map(r => ({t: Number(r[0]), o: Number(r[1]), h: Number(r[2]), l: Number(r[3]), c: Number(r[4]), v: Number(r[6])}));
}

async function history(p) {
  const id = p.id, interval = state.interval, item = INSTRUMENTS[id];
  try {
    const fresh = await candlesOf(item, interval);
    if (id !== p.id || interval !== state.interval) return;
    const live = p.candles?.[p.candles.length - 1];
    p.candles = fresh;
    if (live) merge(p, live);                 // não voltar atrás em relação ao que o WebSocket já trouxe
    recompute(p, true);
  } catch (err) { p.note.textContent = `Sem histórico de ${item.label} (${err.message}). Nova tentativa dentro de segundos.`; }
}

// junta uma vela vinda do WebSocket; devolve true se começou uma vela nova
function merge(p, candle) {
  const last = p.candles[p.candles.length - 1];
  if (candle.t > last.t) { p.candles.push(candle); if (p.candles.length > 720) p.candles.shift(); if (p.offset) p.offset++; return true; }
  if (candle.t === last.t && candle.v >= last.v) p.candles[p.candles.length - 1] = candle;
  return false;
}

function run(p) {
  return state.auto === "1" ? adapt(p.candles, options(), COMBOS, {cache: p.cache, policy: state.policy})
    : simulate(p.candles, state.strategy, options());
}

const describe = c => [NAMES[c.strategy], c.filter === "none" ? "" : "filtro " + FILTERS[c.filter],
  c.tp ? `TP ${num(100 * c.tp, 0)}%` : "", c.sl ? `SL ${num(100 * c.sl, 0)}%` : "", c.trail ? `trailing ${num(100 * c.trail, 0)}%` : "",
  c.signalExit ? "sai pelo sinal" : ""].filter(Boolean).join(" · ");

function table(body, head, rows) {
  body.replaceChildren(...[head, ...rows].map((row, i) => {
    const tr = el("tr", undefined, row.selected ? "selected" : "");
    for (const cell of row) tr.append(el(i ? "td" : "th", Array.isArray(cell) ? cell[0] : cell, Array.isArray(cell) ? cell[1] : ""));
    if (row.apply) { tr.tabIndex = 0; tr.addEventListener("click", row.apply); tr.addEventListener("keydown", e => { if (e.key === "Enter") row.apply(); }); }
    return tr;
  }));
}

function recompute(p, keepChoices) {
  if (!p.candles) return;
  if (!keepChoices) p.cache.clear();          // mudaram as definições: as escolhas têm de ser refeitas
  p.result = run(p);
  if (state.auto === "1") choices(p); else rank(p);
  p.others.textContent = state.auto === "1" ? "" : "Mesmas definições com outras comissões: " + Object.entries(FEES).map(([key, f]) =>
    `${f.label} ${money(simulate(p.candles, state.strategy, options({fees: key})).net)}`).join(" · ");
  p.dirty = true;
}

function choices(p) {
  const r = p.result, all = p.candles, now = r.current, tried = r.choices[r.choices.length - 1]?.tried;
  p.system.className = "system";
  p.system.replaceChildren(el("b", !now ? "Sistema agora: em espera" : p.result.open ? "Sistema agora: com posição aberta" : "Sistema agora: pronto, à espera de sinal"),
    el("div", now ? `${describe(now.cfg)} · no treino: ${money(now.net)} com custos, ${money(now.gross)} sem custos, ${now.trades} trades`
      : all.length <= r.start ? "Sem velas suficientes para escolher." : "Nenhuma configuração cumpre a exigência escolhida.", "muted"),
    el("div", tried ? `Porquê: ${tried.total} testadas · ${tried.traded} fizeram entradas · ${tried.grossUp} ganharam antes de custos · ${tried.netUp} ganharam depois de custos` : "", "muted"));
  if (now && now.net <= 0) p.system.append(el("div", `Atenção: esta configuração perdeu no treino. Entra só porque a exigência não é a prudente.`, "bad"));
  p.rankTitle.textContent = "O que o sistema escolheu em cada bloco";
  table(p.rankBody, ["Desde", "Escolha", "No treino", "Resultado real no bloco"], r.choices.map((choice, i) => {
    const to = r.choices[i + 1]?.from ?? all.length;
    const inside = r.trades.filter(t => t.entry > choice.from && t.entry <= to), net = inside.reduce((sum, t) => sum + t.net, 0);
    return [clock(all[choice.from].t), choice.best ? describe(choice.best.cfg) : "não negociar", choice.best ? money(choice.best.net) : "—",
      [inside.length ? `${money(net)} (${inside.length})` : "—", sign(net)]];
  }).slice(-5).reverse());
  p.rankNote.textContent = "";
}

// manual: compara combinações com as comissões escolhidas
function rank(p) {
  p.system.replaceChildren(); p.system.className = "";
  const combos = COMBOS.map(cfg => ({cfg, r: simulate(p.candles, cfg.strategy, {...options(), ...cfg})})).filter(c => c.r.trades.length);
  combos.sort((a, b) => b.r.net - a.r.net);
  p.rankTitle.textContent = "O que resultou melhor nestas velas (clica numa linha para aplicar)";
  table(p.rankBody, ["Combinação", "Trades", "Acerto", "Líquido"], combos.slice(0, 4).map(({cfg, r}) => {
    const row = [describe(cfg), String(r.trades.length), num(100 * r.wins / r.trades.length, 0) + "%", [money(r.net), sign(r.net)]];
    row.apply = () => apply({strategy: cfg.strategy, filter: cfg.filter, tp: 100 * cfg.tp, sl: 100 * cfg.sl, trail: 100 * cfg.trail, signal: cfg.signalExit ? 1 : 0});
    return row;
  }));
  p.rankNote.textContent = !combos.length ? "Nenhuma combinação fez trades neste período."
    : combos[0].r.net <= 0 ? `Nenhuma das ${combos.length} combinações com trades deu lucro: não negociar (0,00 €) foi melhor.`
    : `${combos.filter(c => c.r.net > 0).length} de ${combos.length} combinações deram lucro nestas velas (escolhidas a olhar para o passado).`;
}

// ---------- desenho ----------
function frame(svg, low, high, marks, format) {
  const width = svg.clientWidth || 600, height = svg.clientHeight || 120, plot = width - 72;
  const Y = v => 8 + (high - v) / ((high - low) || 1) * (height - 26);
  svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
  const out = [];
  for (const v of marks) out.push(svgNode("line", {x1: 0, x2: plot, y1: Y(v), y2: Y(v), class: "grid"}), svgNode("text", {x: plot + 6, y: Y(v) + 4}, format(v)));
  return {width, height, plot, Y, out};
}
function path(values, X, Y, cls) {
  let d = "", pen = false;
  values.forEach((v, i) => { if (v === null) { pen = false; return; } d += `${pen ? "L" : "M"}${X(i).toFixed(1)},${Y(v).toFixed(1)}`; pen = true; });
  return svgNode("path", {d, class: "line " + cls});
}
const steps = (low, high, n) => Array.from({length: n + 1}, (_, i) => low + (high - low) * i / n);

function draw(p) {
  const result = p.result, all = p.candles;
  if (!all || !result) return;
  const x = result.indicators, unit = INSTRUMENTS[p.id].unit;
  const shown = Math.min(p.count, all.length);
  p.offset = Math.min(p.offset, all.length - shown);
  const from = all.length - shown - p.offset, k = all.slice(from, from + shown), cut = values => values.slice(from, from + shown);
  const at = p.hover === null || p.hover < 0 || p.hover >= shown ? null : p.hover;
  const last = all[all.length - 1], now = last.c, open = result.open, even = open ? open.breakEven : now * (1 + result.needed);

  const bands = state.bands ? cut(x.bands) : [];
  let low = Math.min(...k.map(c => c.l), ...bands.filter(Boolean).map(b => b.low)), high = Math.max(...k.map(c => c.h), ...bands.filter(Boolean).map(b => b.high));
  // o break-even entra na escala se não esmagar as velas
  const span = high - low || high * 0.001;
  if (p.offset === 0) for (const v of [even, open?.target, open?.stop]) if (v && v < high + span && v > low - span) { high = Math.max(high, v); low = Math.min(low, v); }
  const pad = (high - low) * 0.08 || high * 0.001; low -= pad; high += pad;
  const digits = high >= 10000 ? 1 : 2;
  const main = frame(p.main, low, high, steps(low, high, 5), v => num(v, digits));
  const step = main.plot / shown, X = i => (i + 0.5) * step, body = Math.max(1, step * 0.7);
  k.forEach((c, i) => {
    const cls = c.c >= c.o ? "up" : "down", top = main.Y(Math.max(c.o, c.c)), bottom = main.Y(Math.min(c.o, c.c));
    main.out.push(svgNode("line", {x1: X(i), x2: X(i), y1: main.Y(c.h), y2: main.Y(c.l), class: cls}),
      svgNode("rect", {x: X(i) - body / 2, y: top, width: body, height: Math.max(1, bottom - top), class: cls}));
  });
  if (state.bands) main.out.push(path(bands.map(b => b && b.high), X, main.Y, "band"), path(bands.map(b => b && b.low), X, main.Y, "band"));
  if (state.emas) main.out.push(path(cut(x.fast), X, main.Y, ""), path(cut(x.slow), X, main.Y, "two"));
  if (state.long) main.out.push(path(cut(x.long), X, main.Y, "long"));

  const visible = i => i >= from && i < from + shown;
  const marker = (i, buy) => {
    const px = X(i - from), py = buy ? main.Y(all[i].l) + 6 : main.Y(all[i].h) - 6, d = buy ? 1 : -1;
    main.out.push(svgNode("path", {d: `M${px},${py} l7,${d * 12} h-14 z`, class: "mark " + (buy ? "buy" : "sell")}));
    return py;
  };
  const orders = [];
  for (const t of result.trades) {
    orders.push([t.entry, `compra a ${num(t.buy)}`], [t.exit, `venda a ${num(t.sell)} (${t.reason}) ${money(t.net)}`]);
    if (visible(t.entry) && visible(t.exit)) main.out.push(svgNode("line", {x1: X(t.entry - from), x2: X(t.exit - from), y1: main.Y(t.buy), y2: main.Y(t.sell), class: "link " + (t.net > 0 ? "good" : "bad")}));
    if (visible(t.entry)) marker(t.entry, true);
    if (visible(t.exit)) {
      const py = marker(t.exit, false);
      if (shown <= 180) main.out.push(svgNode("text", {x: X(t.exit - from), y: Math.max(10, py - 15), "text-anchor": "middle", class: "result " + (t.net > 0 ? "good" : "bad")}, money(t.net)));
    }
  }
  if (open) { orders.push([open.entry, `compra a ${num(open.price)} (aberta)`]); if (visible(open.entry)) marker(open.entry, true); }

  // linhas de preço com etiqueta no eixo
  const used = [];
  for (const [value, cls, label] of [[p.offset ? null : now, "now", ""], [even, "even", "Break-even"], [open?.target, "target", "Take-profit"], [open?.stop, "stop", "Stop"]]) {
    if (!value) continue;
    const inside = value >= low && value <= high;
    let y = inside ? main.Y(value) : value > high ? 10 : main.height - 28;
    if (inside) main.out.push(svgNode("line", {x1: 0, x2: main.plot, y1: y, y2: y, class: "level " + cls}));
    while (used.some(u => Math.abs(u - y) < 15)) y += 15;
    used.push(y);
    main.out.push(svgNode("rect", {x: main.plot + 1, y: y - 8, width: 70, height: 15, rx: 3, class: "tag " + cls}),
      svgNode("text", {x: main.plot + 5, y: y + 3, class: "tag"}, num(value, digits)));
    if (label) main.out.push(svgNode("text", {x: 4, y: y - 4}, label + (inside ? "" : value > high ? " ↑" : " ↓")));
  }
  for (const [i, anchor, px] of [[0, "start", 0], [Math.floor(shown / 2), "middle", X(Math.floor(shown / 2))], [shown - 1, "end", main.plot]])
    main.out.push(svgNode("text", {x: px, y: main.height - 4, "text-anchor": anchor}, clock(k[i].t)));
  if (result.start !== undefined && visible(result.start))
    main.out.push(svgNode("line", {x1: X(result.start - from), x2: X(result.start - from), y1: 0, y2: main.height - 18, class: "cross"}),
      svgNode("text", {x: X(result.start - from) + 4, y: 12}, "início das decisões automáticas"));
  if (at !== null) main.out.push(svgNode("line", {x1: X(at), x2: X(at), y1: 0, y2: main.height - 18, class: "cross"}));
  p.main.replaceChildren(...main.out);
  const c = k[at ?? shown - 1], full = from + (at ?? shown - 1);
  p.readout.textContent = `${clock(c.t)} · abertura ${num(c.o)} · máx ${num(c.h)} · mín ${num(c.l)} · fecho ${num(c.c)} ${unit} · RSI ${x.rsi[full] === null ? "—" : num(x.rsi[full], 0)}`
    + orders.filter(o => o[0] === full).map(o => " · " + o[1]).join("");

  p.rsi.style.display = state.rsi ? "" : "none";
  if (state.rsi) {
    const r = frame(p.rsi, 0, 100, [30, 55, 70], v => String(v));
    r.out.push(path(cut(x.rsi), X, r.Y, ""));
    p.rsi.replaceChildren(...r.out);
  }

  // cabeçalho
  p.price.textContent = `${num(now)} ${unit}`;
  const n = result.trades.length;
  p.verdict.replaceChildren(...[
    ["Resultado", money(result.net), sign(result.net)], ["Trades", String(n) + (open ? " + 1 aberto" : ""), ""],
    ["Acerto", n ? num(100 * result.wins / n, 0) + "%" : "—", ""], ["Custos", num(result.costs) + " €", ""],
    ["Sem custos", money(result.grossTotal), sign(result.grossTotal)], ["Pior queda", num(100 * result.drawdown) + "%", ""],
  ].map(([label, value, cls]) => { const d = el("div"); d.append(el("div", label, "muted"), el("b", value, cls)); return d; }));
  p.even.replaceChildren(el("span", open ? "Posição aberta · Break-even " : "Break-even de uma compra agora "), el("b", `${num(even)} ${unit}`),
    el("span", open ? (now >= even ? " · já cobre os custos" : ` · falta subir ${num(100 * (even / now - 1))}%`) : ` · tem de subir ${num(100 * result.needed)}%`, open ? (now >= even ? "good" : "bad") : ""));
  const quiet = all.filter(c => c.v === 0).length / all.length;
  p.edge.textContent = Edge.verdict(p.id, state.interval, state.fees);
  p.note.textContent = [result.blocked ? `${result.blocked} compras bloqueadas pelo filtro.` : "",
    FEES[state.fees].mode === "maker" && result.missed ? `${result.missed} ordens limite não executadas.` : "",
    quiet > 0.2 ? `Pouco líquido: ${num(100 * quiet, 0)}% das velas sem negócios; o preço pode ficar parado e a simulação é otimista.` : "",
    unit === "$" ? "Cotado em dólares; o resultado ignora o câmbio." : ""].filter(Boolean).join(" ");

  let min = Math.min(...result.equity, ...result.gross), max = Math.max(...result.equity, ...result.gross);
  const room = Math.max((max - min) * 0.1, 0.05); min -= room; max += room;
  const eq = frame(p.curve, min, max, steps(min, max, 2), v => num(v));
  const wide = j => j * eq.plot / Math.max(result.equity.length - 1, 1);
  eq.out.push(path(result.gross, wide, eq.Y, "two"), path(result.equity, wide, eq.Y, ""));
  p.curve.replaceChildren(...eq.out);

  const rows = result.trades.slice(-5).reverse().map(t => [clock(all[t.entry].t), clock(all[t.exit].t), num(t.buy), num(t.breakEven), num(t.sell), t.reason, [money(t.net), sign(t.net)]]);
  p.trades.replaceChildren(...[["Entrada", "Saída", "Compra", "Break-even", "Venda", "Motivo", "Líquido"], ...rows].map((row, i) => {
    const tr = el("tr");
    for (const cell of row) tr.append(el(i ? "td" : "th", Array.isArray(cell) ? cell[0] : cell, Array.isArray(cell) ? cell[1] : ""));
    return tr;
  }));
}

// ---------- resultado das últimas 24 h, modo automático, todos os instrumentos ----------
// Sempre em velas de 5 min: 720 velas = 360 para o primeiro treino + 30 h avaliadas.
const DAY_INTERVAL = 5;
const day = Object.fromEntries(Object.keys(INSTRUMENTS).map(id => [id, {cache: new Map()}]));
const prices = {};                    // último preço de cada símbolo, ao segundo
let dayRound = 0;

async function refreshDay() {
  const round = ++dayRound;
  for (const [id, item] of Object.entries(INSTRUMENTS)) {
    const entry = day[id];
    try {
      const candles = await candlesOf(item, DAY_INTERVAL);
      if (round !== dayRound) return;               // mudaram as definições entretanto
      const since = candles[candles.length - 1].t - 86400;
      const runs = Object.fromEntries(Object.keys(POLICIES).map(policy => {
        const result = adapt(candles, options(), COMBOS, {cache: entry.cache, policy});
        return [policy, {result, stats: pnlSince(result, candles, since)}];
      }));
      Object.assign(entry, {runs, last: candles[candles.length - 1].c, at: Date.now(), error: null});
      delete prices[item.ws];                       // o histórico é mais recente do que um preço antigo
    } catch (err) { entry.error = err.message; }
    drawDay();
    await new Promise(done => setTimeout(done, 1200));   // respeitar o limite de pedidos da Kraken
  }
}

function resetDay() {
  for (const entry of Object.values(day)) { entry.cache.clear(); entry.runs = null; }
  drawDay();
  refreshDay();
}

function drawDay() {
  let net = 0, trades = 0, wins = 0, costs = 0, ready = 0, partial = false, oldest = Date.now();
  // posição aberta ao preço de agora
  const valued = (entry, item, policy) => {
    const {result, stats} = entry.runs[policy], live = prices[item.ws];
    return stats.net + (result.open && live ? result.open.qty * (live - entry.last) : 0);
  };
  const compare = Object.entries({strict: "Prudente", balanced: "Equilibrada", active: "Sempre ativo"}).map(([policy, label]) => {
    const done = Object.entries(INSTRUMENTS).filter(([id]) => day[id].runs);
    const total = done.reduce((sum, [id, item]) => sum + valued(day[id], item, policy), 0);
    const count = done.reduce((sum, [id]) => sum + day[id].runs[policy].stats.trades, 0);
    const node = el("span", `${label}: `, policy === state.policy ? "" : "muted");
    node.append(el("b", done.length ? money(total) : "…", done.length ? sign(total) : ""), ` (${count} trades)`);
    return node;
  });
  $("dayCompare").replaceChildren(el("span", "Mesmas 24 h por exigência:", "muted"), ...compare);
  const rows = Object.entries(INSTRUMENTS).map(([id, item]) => {
    const entry = day[id];
    if (!entry.runs) return el("span", `${item.label}: ${entry.error ? "sem dados" : "a calcular…"}`, "muted");
    const {result, stats: s} = entry.runs[state.policy], open = result.open;
    const value = valued(entry, item, state.policy);
    net += value; trades += s.trades; wins += s.wins; costs += s.costs; ready++;
    partial = partial || !s.complete;
    oldest = Math.min(oldest, entry.at);
    const node = el("span", `${item.label}: `);
    node.append(el("b", money(value), sign(value)), ` (${s.trades}${open ? " + 1 aberto" : ""})${entry.error ? " · desatualizado" : ""}`);
    return node;
  });
  const total = Object.keys(INSTRUMENTS).length, all = ready === total;
  $("dayTotal").textContent = ready ? money(net) : "…";
  $("dayTotal").className = "total " + (ready ? sign(net) : "");
  $("daySummary").textContent = [all ? "" : `Parcial: ${ready} de ${total} instrumentos.`,
    `${trades} trades fechados`, trades ? `acerto ${num(100 * wins / trades, 0)}%` : "", `custos ${num(costs)} €`,
    ready && !trades && Math.abs(net) < 0.005 ? "o robô ficou em espera" : "",
    partial ? "há instrumentos sem as 24 h completas" : "",
    ready ? `histórico lido há ${Math.round((Date.now() - oldest) / 1000)} s` : ""].filter(Boolean).join(" · ");
  $("dayRows").replaceChildren(...rows);
}

// ---------- tempo real ----------
let socket = null, heard = 0, traded = 0;
function connect() {
  if (socket) { socket.onclose = socket.onmessage = null; socket.close(); }
  const ws = socket = new WebSocket("wss://ws.kraken.com/v2");
  heard = Date.now();
  ws.onopen = () => {
    const subscribe = params => ws.send(JSON.stringify({method: "subscribe", params}));
    subscribe({channel: "ohlc", symbol: [...new Set(panels.map(p => INSTRUMENTS[p.id].ws))], interval: Number(state.interval)});
    subscribe({channel: "ticker", symbol: Object.values(INSTRUMENTS).map(item => item.ws)});
  };
  ws.onmessage = event => {
    heard = Date.now();                       // inclui o sinal de vida que a Kraken envia a cada segundo
    const message = JSON.parse(event.data);
    if (message.channel === "ticker") for (const d of message.data) prices[d.symbol] = d.last;
    if (message.channel !== "ohlc") return;
    for (const d of message.data) for (const p of panels) {
      if (!p.candles || INSTRUMENTS[p.id].ws !== d.symbol || String(d.interval) !== state.interval) continue;
      const started = merge(p, {t: Math.floor(Date.parse(d.interval_begin) / 1000), o: d.open, h: d.high, l: d.low, c: d.close, v: d.volume});
      if (message.type === "update") traded = Date.now();
      if (started) recompute(p, true);        // fechou uma vela: nova decisão
      else p.tick++;
    }
  };
  ws.onclose = () => setTimeout(() => { if (socket === ws) connect(); }, 2000);
}

// desenha no máximo 5 vezes por segundo
setInterval(() => {
  for (const p of panels) {
    if (!p.candles) continue;
    if (p.tick) { p.tick = 0; p.result = run(p); p.dirty = true; }
    if (p.dirty) { p.dirty = false; draw(p); }
  }
}, 200);
setInterval(() => {
  const silent = (Date.now() - heard) / 1000, live = socket?.readyState === 1 && silent < 5;
  $("status").textContent = live ? `● AO VIVO${traded ? ` · último negócio recebido há ${Math.max(0, Math.round((Date.now() - traded) / 1000))} s` : ""}` : "○ A religar…";
  $("status").className = live ? "good" : "bad";
  if (silent > 12) connect();
  drawDay();
}, 1000);
setInterval(() => { if (!document.hidden) refreshDay(); }, 60000);
setInterval(() => panels.forEach(history), 30000);   // acerta velas sem negócios e falhas de ligação
addEventListener("resize", () => panels.forEach(p => p.dirty = true));
document.addEventListener("visibilitychange", () => { if (!document.hidden) { panels.forEach(history); connect(); } });

createPanel("BTC");
createPanel("ETH");
toolbar();
panels.forEach(reload);
connect();
refreshDay();
Edge.load(() => { drawEdge(); panels.forEach(p => p.dirty = true); });
