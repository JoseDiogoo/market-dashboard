// Veredicto da varredura histórica (research/edge/scan.py), lido de edge.json.
"use strict";
const Edge = (() => {
  const ASSETS = ["BTC", "ETH", "SOL", "XRP"], FRAMES = ["5m", "15m", "1h", "4h"];
  const FRAME_OF = {5: "5m", 15: "15m", 60: "1h"};                // intervalos dos gráficos que foram analisados
  const pct = (v, d = 2) => (v > 0 ? "+" : "") + (100 * v).toLocaleString("pt-PT", {minimumFractionDigits: d, maximumFractionDigits: d}) + "%";
  let data = null, failed = false, selected = "BTC 1h";

  const scenario = fees => data.costs[fees === "taker" ? "taker" : "maker40"];
  const setupName = ([kind, a, b]) => kind === "climax" ? `Exaustão: RSI < ${b}, volume > ${a}× e queda ≥ 2 ATR`
    : kind === "breakout" ? `Rompimento Donchian ${a} após compressão${b ? `, volume > ${b}×` : ""}`
    : `Pullback à EMA ${a} em tendência (confirmação: ${b === "verde" ? "vela verde" : "acima do máximo anterior"})`;
  const positive = list => Object.entries(list).filter(([, r]) => r.passed);

  // frase para um gráfico: há vantagem neste ativo e intervalo?
  function verdict(asset, interval, fees) {
    if (!data) return failed ? "Sem a varredura de edge (edge.json não carregou)." : "A ler a varredura de edge…";
    const frame = FRAME_OF[interval], key = `${asset} ${frame}`, found = positive(scenario(fees).best);
    const elsewhere = found.length ? `vantagem identificada em ${found.map(([k]) => k).join(", ")}` : "nenhuma vantagem identificada em nenhum ativo nem intervalo";
    if (!frame || !scenario(fees).best[key]) return `${asset} neste intervalo não foi analisado. Na varredura: ${elsewhere}.`;
    return scenario(fees).best[key].passed ? `Setup que passou a validação em ${key}.` : `Sem edge neste timeframe (${key}); ${elsewhere}.`;
  }

  function node(tag, text, cls) {
    const n = document.createElement(tag);
    if (text !== undefined) n.textContent = text;
    if (cls) n.className = cls;
    return n;
  }
  function table(rows) {
    const t = node("table");
    rows.forEach((row, i) => {
      const tr = node("tr");
      for (const cell of row) tr.append(cell instanceof Node ? cell : node(i ? "td" : "th", Array.isArray(cell) ? cell[0] : cell, Array.isArray(cell) ? cell[1] : ""));
      t.append(tr);
    });
    const wrap = node("div", undefined, "scroll");
    wrap.append(t);
    return wrap;
  }

  function render(box, fees, stake) {
    if (!data) { box.replaceChildren(node("div", verdict("BTC", "60", fees), "muted")); return; }
    const s = scenario(fees), found = positive(s.best), cost = fees === "taker" ? "taker 0,80% + slippage" : "maker 0,40% (entrada e alvo; stop a taker)";
    const title = node("div", undefined, "day");
    title.append(node("b", "Varredura de edge 2021–2026"), node("span", found.length ? `${found.length} setups passaram` : "Sem edge: nenhum setup dá lucro líquido", "total " + (found.length ? "good" : "bad")));
    const summary = node("div", `${data.tested} configurações em BTC, ETH, SOL e XRP (5m, 15m, 1h, 4h). Custos: ${cost}. Positivas em 2021–24: ${s.positive_is}. Dessas, confirmadas em 2025–26: ${s.passed}.`
      + (fees === "maker25" ? " A maker 0,25% não foi analisada; mostra-se 0,40%." : "") + " Sem custos, algumas ficam positivas, mas nenhuma com significância estatística nos dois períodos.", "muted");
    const grid = table([["Resultado médio por trade em 2025–26", ...FRAMES], ...ASSETS.map(asset => [asset, ...FRAMES.map(frame => {
      const key = `${asset} ${frame}`, r = s.best[key], td = node("td");
      if (!r) { td.textContent = "—"; return td; }
      const b = node("button", pct(r.oos.mean), r.oos.mean > 0 ? "good" : "bad");
      b.type = "button";
      b.setAttribute("aria-pressed", key === selected);
      b.addEventListener("click", () => { selected = key; render(box, fees, stake); });
      td.append(b);
      return td;
    })])]);
    const r = s.best[selected] || Object.values(s.best)[0];
    const c = fees === "taker" ? {in: [0.008, 0.001], win: [0.008, 0.001], lose: [0.008, 0.001]} : {in: [0.004, 0], win: [0.004, 0], lose: [0.008, 0.001]};
    const net = (move, out) => (1 + move) * (1 - out[1]) * (1 - out[0]) / ((1 + c.in[1]) * (1 + c.in[0])) - 1;
    const win = net(r.take, c.win), lose = net(-r.stop, c.lose), euros = v => `${v > 0 ? "+" : ""}${(v * stake).toLocaleString("pt-PT", {maximumFractionDigits: 2, minimumFractionDigits: 2})} €`;
    const detail = node("div");
    detail.append(node("h2", `${selected}: a melhor de 2021–24 foi "${setupName(r.setup)}"`),
      node("div", `Alvo ${pct(r.take, 1)} · stop ${pct(-r.stop, 1)} · risco/retorno ${(r.take / r.stop).toLocaleString("pt-PT", {maximumFractionDigits: 2})}:1 antes de custos, ${(win / -lose).toLocaleString("pt-PT", {maximumFractionDigits: 2})}:1 depois. Num trade de ${stake} €: ganha ${euros(win)} ou perde ${euros(lose)}.`),
      table([["Período", "Trades", "Taxa de acerto", "Acerto mínimo para empatar", "Média por trade", `Projetado por trade de ${stake} €`],
        ...[["2021–24 (escolha)", r.is], ["2025–26 (validação)", r.oos]].map(([label, p]) => [label, String(p.n), [pct(p.win, 1).replace("+", ""), p.win > r.be ? "good" : "bad"], pct(r.be, 1).replace("+", ""), [pct(p.mean), p.mean > 0 ? "good" : "bad"], [euros(p.mean), p.mean > 0 ? "good" : "bad"]])]));
    box.replaceChildren(title, summary, grid, detail,
      node("div", "Por isso a dashboard não emite sinais validados. Os modos Automático e Manual abaixo são experimentais.", "bad"));
  }

  async function load(done) {
    try { data = await (await fetch("edge.json", {cache: "no-store"})).json(); } catch { failed = true; }
    done();
  }
  return {load, render, verdict};
})();
