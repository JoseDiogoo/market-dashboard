// Página em direto: busca velas à Kraken, corre sim.js e desenha. Sempre textContent, nunca innerHTML com dados.
"use strict";
const INSTRUMENTS = {
  XXBTZEUR: {name: "Bitcoin (BTC/EUR)", unit: "€"},
  XETHZEUR: {name: "Ethereum (ETH/EUR)", unit: "€"},
  PAXGEUR: {name: "Ouro: token PAXG/EUR", unit: "€"},
  "SPYx/USD": {name: "ETF S&P 500: token SPYx", unit: "$", extra: "&asset_class=tokenized_asset"},
  "QQQx/USD": {name: "ETF Nasdaq 100: token QQQx", unit: "$", extra: "&asset_class=tokenized_asset"},
  "GLDx/USD": {name: "ETF de ouro: token GLDx", unit: "$", extra: "&asset_class=tokenized_asset"},
};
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
const num = (v, d = 2) => v.toLocaleString("pt-PT", {minimumFractionDigits: d, maximumFractionDigits: d});
const money = v => (v > 0.00005 ? "+" : "") + num(v) + " €";
const sign = v => v > 0.00005 ? "good" : v < -0.00005 ? "bad" : "";
const clock = t => new Date(t * 1000).toLocaleString("pt-PT", {day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit"});
const settings = () => {
  const value = (id, fallback) => { const v = parseFloat($(id).value); return Number.isFinite(v) && v >= 0 ? v : fallback; };
  return {capital: value("capital", 200), stake: value("stake", 10), fee: value("fee", 0.8) / 100, slippage: value("slippage", 0.1) / 100};
};

function table(node, head, rows) {
  node.replaceChildren();
  for (const [i, row] of [head, ...rows].entries()) {
    const tr = el("tr", undefined, row.selected ? "selected" : "");
    for (const cell of row) tr.append(el(i ? "td" : "th", Array.isArray(cell) ? cell[0] : cell, Array.isArray(cell) ? cell[1] : ""));
    node.append(tr);
  }
}

function createPanel(pair) {
  const panel = {pair, candles: null, hover: null};
  const box = el("section"), head = el("div", undefined, "head"), select = el("select");
  select.setAttribute("aria-label", "Instrumento");
  for (const [key, item] of Object.entries(INSTRUMENTS)) { const option = el("option", item.name); option.value = key; select.append(option); }
  select.value = pair;
  select.addEventListener("change", () => { panel.pair = select.value; panel.candles = null; panel.hover = null; load(panel); });
  panel.price = el("div", "…", "price");
  head.append(select, panel.price);
  const legend = el("div", undefined, "muted");
  for (const [cls, text] of [["key", "EMA 9"], ["key two", "EMA 21"], ["key three", "Bandas de Bollinger"]]) legend.append(el("span", "", cls), text);
  legend.append("  · ▲ compra simulada ▼ venda simulada");
  const chart = (cls, label) => { const s = svgNode("svg", {class: cls, role: "img", "aria-label": label}); return s; };
  panel.main = chart("priceChart", "Velas, indicadores e ordens simuladas");
  panel.readout = el("div", "", "muted");
  panel.rsi = chart("rsiChart", "RSI 14");
  panel.curve = chart("equityChart", "Curva de capital simulada");
  const curveLegend = el("div", undefined, "muted");
  curveLegend.append(el("span", "", "key"), "Com custos", el("span", "", "key two"), "Sem comissões nem slippage");
  panel.tiles = el("div", undefined, "tiles");
  panel.compare = el("table"); panel.trades = el("table"); panel.note = el("div", "", "muted");
  const scroll = node => { const d = el("div", undefined, "scroll"); d.append(node); return d; };
  box.append(head, panel.note, legend, panel.main, panel.readout, el("h2", "RSI 14"), panel.rsi, el("h2", "Curva de capital"), curveLegend, panel.curve,
    panel.tiles, el("h2", "As três estratégias neste período"), scroll(panel.compare), el("h2", "Últimos trades simulados"), scroll(panel.trades));
  const point = event => {
    const x = event.clientX - panel.main.getBoundingClientRect().left;
    panel.hover = Math.floor(x / (panel.main.clientWidth - 66) * panel.shown);
    draw(panel);
  };
  panel.main.addEventListener("pointermove", point);
  panel.main.addEventListener("pointerdown", point);
  panel.main.addEventListener("pointerleave", event => { if (event.pointerType === "mouse") { panel.hover = null; draw(panel); } });
  $("panels").append(box);
  panels.push(panel);
}

// eixos, grelha e linhas partilhados pelos três gráficos
function frame(svg, low, high, marks, format) {
  const width = svg.clientWidth || 600, height = svg.clientHeight || 120, plot = width - 66;
  const Y = v => 6 + (high - v) / ((high - low) || 1) * (height - 22);
  svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
  const out = [];
  for (const v of marks) out.push(svgNode("line", {x1: 0, x2: plot, y1: Y(v), y2: Y(v), class: "grid"}), svgNode("text", {x: plot + 5, y: Y(v) + 4}, format(v)));
  return {width, height, plot, Y, out};
}
function path(values, X, Y, cls) {
  let d = "", pen = false;
  values.forEach((v, i) => { if (v === null) { pen = false; return; } d += `${pen ? "L" : "M"}${X(i).toFixed(1)},${Y(v).toFixed(1)}`; pen = true; });
  return svgNode("path", {d, class: "line " + cls});
}
const steps = (low, high, n) => Array.from({length: n + 1}, (_, i) => low + (high - low) * i / n);

function draw(panel) {
  if (!panel.candles) return;
  const key = $("strategy").value, options = settings(), result = panel.results[key], x = result.indicators;
  const all = panel.candles, shown = Math.min(Number($("visible").value), all.length), from = all.length - shown;
  const k = all.slice(from), unit = INSTRUMENTS[panel.pair].unit;
  panel.shown = shown;
  const at = panel.hover === null ? null : Math.max(0, Math.min(shown - 1, panel.hover));

  // preço
  const bands = x.bands.slice(from);
  let low = Math.min(...k.map(c => c.l), ...bands.filter(Boolean).map(b => b.low));
  let high = Math.max(...k.map(c => c.h), ...bands.filter(Boolean).map(b => b.high));
  const pad = (high - low) * 0.08 || high * 0.001; low -= pad; high += pad;
  const digits = high >= 10000 ? 0 : 2;
  const main = frame(panel.main, low, high, steps(low, high, 5), v => num(v, digits));
  const step = main.plot / shown, X = i => (i + 0.5) * step, body = Math.max(1, step * 0.65);
  k.forEach((c, i) => {
    const cls = c.c >= c.o ? "up" : "down", top = main.Y(Math.max(c.o, c.c)), bottom = main.Y(Math.min(c.o, c.c));
    main.out.push(svgNode("line", {x1: X(i), x2: X(i), y1: main.Y(c.h), y2: top, class: cls}), svgNode("line", {x1: X(i), x2: X(i), y1: bottom, y2: main.Y(c.l), class: cls}),
      svgNode("rect", {x: X(i) - body / 2, y: top, width: body, height: Math.max(1, bottom - top), class: cls}));
  });
  main.out.push(path(bands.map(b => b && b.high), X, main.Y, "band"), path(bands.map(b => b && b.low), X, main.Y, "band"),
    path(x.fast.slice(from), X, main.Y, ""), path(x.slow.slice(from), X, main.Y, "two"));
  const marker = (i, buy, label) => {
    const px = X(i), py = buy ? main.Y(k[i].l) + 5 : main.Y(k[i].h) - 5, d = buy ? 1 : -1;
    const node = svgNode("path", {d: `M${px},${py} l6,${d * 10} h-12 z`, class: "mark " + (buy ? "buy" : "sell")});
    node.append(svgNode("title", {}, label));
    return node;
  };
  const orders = [];
  for (const t of result.trades) {
    orders.push([t.entry, true, `Compra a ${num(t.buy)} ${unit}`], [t.exit, false, `Venda a ${num(t.sell)} ${unit}, resultado ${money(t.net)}`]);
    if (t.entry >= from) main.out.push(svgNode("line", {x1: X(t.entry - from), x2: X(t.exit - from), y1: main.Y(t.buy), y2: main.Y(t.sell), class: "link"}));
  }
  if (result.open) orders.push([result.open.entry, true, `Compra a ${num(result.open.price)} ${unit} (posição aberta)`]);
  for (const [i, buy, label] of orders) if (i >= from) main.out.push(marker(i - from, buy, label));
  for (const [i, anchor, px] of [[0, "start", 0], [Math.floor(shown / 2), "middle", X(Math.floor(shown / 2))], [shown - 1, "end", main.plot]])
    main.out.push(svgNode("text", {x: px, y: main.height - 3, "text-anchor": anchor}, clock(k[i].t)));
  if (at !== null) main.out.push(svgNode("line", {x1: X(at), x2: X(at), y1: 0, y2: main.height - 16, class: "cross"}));
  panel.main.replaceChildren(...main.out);
  const i = at ?? shown - 1, c = k[i], full = from + i, show = (v, d = digits) => v === null ? "—" : num(v, d);
  panel.readout.textContent = `${clock(c.t)} · A ${num(c.o)} · Máx ${num(c.h)} · Mín ${num(c.l)} · ${at === null ? "Agora" : "F"} ${num(c.c)} ${unit} · EMA9 ${show(x.fast[full], 2)} · EMA21 ${show(x.slow[full], 2)} · RSI ${show(x.rsi[full], 1)}`
    + orders.filter(o => o[0] === full).map(o => " · " + o[2]).join("");
  panel.price.textContent = `${num(all[all.length - 1].c)} ${unit}`;

  // RSI
  const r = frame(panel.rsi, 0, 100, [30, 55, 70], v => String(v));
  r.out.push(path(x.rsi.slice(from), X, r.Y, ""));
  if (at !== null) r.out.push(svgNode("line", {x1: X(at), x2: X(at), y1: 0, y2: r.height, class: "cross"}));
  panel.rsi.replaceChildren(...r.out);

  // capital (todas as velas)
  let min = Math.min(...result.equity, ...result.gross), max = Math.max(...result.equity, ...result.gross);
  const room = Math.max((max - min) * 0.1, 0.05); min -= room; max += room;
  const eq = frame(panel.curve, min, max, steps(min, max, 3), v => num(v));
  const wide = j => j * eq.plot / Math.max(all.length - 1, 1);
  eq.out.push(path(result.gross, wide, eq.Y, "two"), path(result.equity, wide, eq.Y, ""),
    svgNode("text", {x: 0, y: eq.height - 3}, clock(all[0].t)), svgNode("text", {x: eq.plot, y: eq.height - 3, "text-anchor": "end"}, "agora"));
  panel.curve.replaceChildren(...eq.out);

  // números
  const n = result.trades.length, rate = w => n ? num(100 * w / n, 0) + "%" : "—";
  panel.tiles.replaceChildren(...[
    ["Resultado líquido", money(result.net), `${num(100 * result.net / (options.capital || 1))}% do capital`, sign(result.net)],
    ["Trades fechados", String(n), result.open ? "1 posição aberta" : "sem posição aberta", ""],
    ["Taxa de acerto", rate(result.wins), `sem custos seria ${rate(result.grossWins)}`, ""],
    ["Resultado sem custos", money(result.grossTotal), "trades fechados", sign(result.grossTotal)],
    ["Comissões + slippage", num(result.costs) + " €", `cada trade precisa de subir ${num(100 * breakEven(options.fee, options.slippage))}%`, ""],
    ["Pior queda", num(100 * result.drawdown) + "%", "da curva com custos", ""],
  ].map(([label, big, small, cls]) => { const d = el("div"); d.append(el("span", label, "muted"), el("b", big, cls), el("span", small, "muted")); return d; }));
  table(panel.compare, ["Estratégia", "Trades", "Acerto", "Sem custos", "Custos", "Líquido"], Object.entries(STRATEGIES).map(([id, s]) => {
    const q = panel.results[id], m = q.trades.length;
    const row = [s.name, String(m), m ? num(100 * q.wins / m, 0) + "%" : "—", [money(q.grossTotal), sign(q.grossTotal)], num(q.costs) + " €", [money(q.net), sign(q.net)]];
    row.selected = id === key;
    return row;
  }));
  table(panel.trades, ["Entrada", "Saída", "Compra", "Venda", "Sem custos", "Líquido"], result.trades.slice(-8).reverse().map(t =>
    [clock(all[t.entry].t), clock(all[t.exit].t), num(t.buy), num(t.sell), [money(t.gross), sign(t.gross)], [money(t.net), sign(t.net)]]));

  const quiet = all.filter(c => c.v === 0).length / all.length;
  panel.note.textContent = `Período: ${clock(all[0].t)} a ${clock(all[all.length - 1].t)}.`
    + (quiet > 0.2 ? ` Atenção: ${num(100 * quiet, 0)}% das velas não tiveram negócios (mercado pouco líquido); a simulação é otimista.` : "")
    + (unit === "$" ? " Cotado em dólares: o resultado em euros ignora o câmbio." : "");
}

function compute(panel) {
  if (!panel.candles) return;
  panel.results = Object.fromEntries(Object.keys(STRATEGIES).map(id => [id, simulate(panel.candles, id, settings())]));
  draw(panel);
}

async function load(panel) {
  const pair = panel.pair, interval = $("interval").value, item = INSTRUMENTS[pair];
  try {
    const url = `https://api.kraken.com/0/public/OHLC?pair=${pair}&interval=${interval}${item.extra || ""}`;
    const reply = await (await fetch(url, {cache: "no-store"})).json();
    if (reply.error.length) throw new Error(reply.error.join(", "));
    if (pair !== panel.pair || interval !== $("interval").value) return;      // mudou entretanto
    const rows = Object.entries(reply.result).find(([name]) => name !== "last")[1];
    panel.candles = rows.map(r => ({t: Number(r[0]), o: Number(r[1]), h: Number(r[2]), l: Number(r[3]), c: Number(r[4]), v: Number(r[6])}));
    compute(panel);
    $("error").textContent = "";
  } catch (err) { $("error").textContent = `Sem dados de ${item.name} (${err.message}). Nova tentativa dentro de segundos.`; }
}

for (const [id, s] of Object.entries(STRATEGIES)) { const option = el("option", s.name); option.value = id; $("strategy").append(option); }
const describe = () => { $("rule").textContent = STRATEGIES[$("strategy").value].rule; };
describe();
$("strategy").addEventListener("change", () => { describe(); panels.forEach(draw); });
$("visible").addEventListener("change", () => panels.forEach(p => { p.hover = null; draw(p); }));
for (const id of ["capital", "stake", "fee", "slippage"]) $(id).addEventListener("input", () => panels.forEach(compute));
$("interval").addEventListener("change", () => panels.forEach(p => { p.candles = null; p.hover = null; load(p); }));
addEventListener("resize", () => panels.forEach(draw));
createPanel("XXBTZEUR");
createPanel("XETHZEUR");
panels.forEach(load);
setInterval(() => { if (!document.hidden) panels.forEach(load); }, 10000);
document.addEventListener("visibilitychange", () => { if (!document.hidden) panels.forEach(load); });
