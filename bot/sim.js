// Indicadores e simulação de scalping (só compra, uma posição de cada vez). Sem ordens reais.
// Sem lookahead: a decisão usa o fecho da vela i; a ordem só pode ser executada a partir da vela i+1.
"use strict";

function ema(values, n) {
  const out = Array(values.length).fill(null);
  if (values.length < n) return out;
  let avg = values.slice(0, n).reduce((a, b) => a + b, 0) / n;
  out[n - 1] = avg;
  for (let i = n; i < values.length; i++) out[i] = avg += (values[i] - avg) * 2 / (n + 1);
  return out;
}

function rsi(values, n = 14) {          // média de Wilder
  const out = Array(values.length).fill(null);
  let gain = 0, loss = 0;
  for (let i = 1; i < values.length; i++) {
    const change = values[i] - values[i - 1], k = Math.min(i, n);
    gain += (Math.max(change, 0) - gain) / k;
    loss += (Math.max(-change, 0) - loss) / k;
    if (i >= n) out[i] = gain + loss === 0 ? 50 : 100 * gain / (gain + loss);
  }
  return out;
}

function atr(candles, n = 14) {         // amplitude média verdadeira (Wilder)
  const out = Array(candles.length).fill(null);
  let avg = 0;
  for (let i = 1; i < candles.length; i++) {
    const c = candles[i], prev = candles[i - 1].c;
    const range = Math.max(c.h - c.l, Math.abs(c.h - prev), Math.abs(c.l - prev));
    avg += (range - avg) / Math.min(i, n);
    if (i >= n) out[i] = avg;
  }
  return out;
}

function bollinger(values, n = 20, width = 2) {
  return values.map((_, i) => {
    if (i < n - 1) return null;
    const part = values.slice(i - n + 1, i + 1), mid = part.reduce((a, b) => a + b, 0) / n;
    const dev = Math.sqrt(part.reduce((a, b) => a + (b - mid) ** 2, 0) / n);
    return {mid, low: mid - width * dev, high: mid + width * dev};
  });
}

function indicators(candles) {
  const closes = candles.map(c => c.c);
  return {fast: ema(closes, 9), slow: ema(closes, 21), long: ema(closes, 200), rsi: rsi(closes), bands: bollinger(closes), atr: atr(candles)};
}

const STRATEGIES = {
  ema: {name: "Cruzamento EMA 9/21", rule: "Compra quando a EMA 9 passa acima da EMA 21; vende quando passa abaixo.",
    enter: (x, i) => x.slow[i - 1] !== null && x.fast[i - 1] <= x.slow[i - 1] && x.fast[i] > x.slow[i],
    exit: (x, i) => x.fast[i] < x.slow[i]},
  rsi: {name: "RSI 14 (comprar quedas)", rule: "Compra quando o RSI desce abaixo de 30; vende quando recupera acima de 55.",
    enter: (x, i) => x.rsi[i - 1] !== null && x.rsi[i - 1] >= 30 && x.rsi[i] < 30,
    exit: (x, i) => x.rsi[i] > 55},
  bb: {name: "Bollinger 20/2 (regresso à média)", rule: "Compra quando o fecho fica abaixo da banda inferior; vende quando volta à média.",
    enter: (x, i, c) => x.bands[i] !== null && c[i].c < x.bands[i].low,
    exit: (x, i, c) => c[i].c >= x.bands[i].mid},
};

// subida do preço de mercado necessária para uma compra seguida de venda não perder dinheiro
const breakEven = (fee, slippage, exitFee = fee, exitSlip = slippage) =>
  (1 + slippage) * (1 + fee) / ((1 - exitSlip) * (1 - exitFee)) - 1;

// Custos por tipo de ordem. Maker: ordens limite, sem slippage. O stop é sempre uma ordem a mercado (taker).
function sides({mode = "taker", fee = 0.008, makerFee = 0.0025, slippage = 0.001} = {}) {
  const taker = {fee, slip: slippage}, limit = mode === "maker" ? {fee: makerFee, slip: 0} : taker;
  return {entry: limit, exit: limit, stop: taker};
}

// A última vela ainda se está a formar: não decide nada; os seus extremos só podem acionar ordens já colocadas.
function simulate(candles, key, options = {}) {
  const {capital = 200, stake = 10, mode = "taker", filter = "none", atrMult = 5, tp = 0, sl = 0, trail = 0, signalExit = true, pick} = options;
  const x = options.indicators || indicators(candles), cost = sides(options), maker = mode === "maker";
  // configuração de cada compra: fixa, ou escolhida vela a vela por pick(i) (null = não negociar)
  const base = {strategy: key, filter, tp, sl, trail, signalExit}, config = i => pick ? pick(i) : base;
  const needed = breakEven(cost.entry.fee, cost.entry.slip, cost.exit.fee, cost.exit.slip);
  const passes = (i, {filter = "none"}) => {
    if (filter === "none") return true;
    const volatile = x.atr[i] !== null && x.atr[i] / candles[i].c * atrMult >= needed;
    const trending = x.long[i] !== null && candles[i].c > x.long[i];
    return {atr: volatile, ema: trending, any: volatile || trending, both: volatile && trending}[filter];
  };
  let cash = capital, position = null, grossClosed = 0, order = null, peak = capital, drawdown = 0, blocked = 0, missed = 0;
  const trades = [], equity = [], gross = [];

  const close = (i, mid, side, reason) => {
    const price = mid * (1 - side.slip), proceeds = position.qty * price, sellFee = proceeds * side.fee;
    const raw = position.stake * (mid / position.open - 1), net = proceeds - sellFee - position.stake - position.fee;
    cash += proceeds - sellFee;
    grossClosed += raw;
    trades.push({entry: position.entry, exit: i, buy: position.price, sell: price, stake: position.stake, breakEven: position.breakEven,
      gross: raw, costs: raw - net, net, reason});
    position = null;
  };
  const fixedStop = () => position.cfg.sl ? position.open * (1 - position.cfg.sl) : 0;
  const trailingStop = () => position.cfg.trail ? position.high * (1 - position.cfg.trail) : 0;

  candles.forEach((c, i) => {
    const forming = i === candles.length - 1, pending = order;
    order = null;
    if (pending === null) { /* sem ordem */ }
    else if (pending.side === "buy") {
      // limite ao fecho anterior: só conta como executada se o preço o atravessar
      if (maker && !(c.l < pending.limit)) { if (!forming) missed++; }
      else {
        const open = maker ? Math.min(pending.limit, c.o) : c.o, amount = Math.min(stake, cash / (1 + cost.entry.fee));
        if (amount >= 1) {
          const price = open * (1 + cost.entry.slip);
          position = {entry: i, open, price, stake: amount, fee: amount * cost.entry.fee, qty: amount / price, high: open,
            breakEven: open * (1 + needed), target: pending.cfg.tp ? open * (1 + pending.cfg.tp) : null, cfg: pending.cfg};
          cash -= amount + position.fee;
        }
      }
    }
    if (position) {
      const fresh = position.entry === i, selling = pending !== null && pending.side === "sell";
      if (selling && !maker) close(i, c.o, cost.exit, "sinal");
      else {
        const level = Math.max(fixedStop(), trailingStop());
        // se a mesma vela tocar no stop e no alvo, assume-se o pior: o stop
        if (level && c.l <= level) {
          const reason = trailingStop() > fixedStop() ? "trailing" : "stop-loss";
          close(i, fresh && maker ? level : Math.min(c.o, level), cost.stop, reason);
        } else if (position.target && !(maker && fresh) && (maker ? c.h > position.target : c.h >= position.target)) {
          close(i, Math.max(c.o, position.target), cost.exit, "take-profit");
        } else if (selling && c.h > pending.limit) {
          close(i, Math.max(c.o, pending.limit), cost.exit, "sinal");
        }
      }
      if (position) position.high = Math.max(position.high, c.h);
    }
    const value = cash + (position ? position.qty * c.c : 0);
    equity.push(value);
    gross.push(capital + grossClosed + (position ? position.stake * (c.c / position.open - 1) : 0));
    peak = Math.max(peak, value);
    drawdown = Math.min(drawdown, value / peak - 1);
    if (i === 0 || forming) return;
    if (position) {
      if (position.cfg.signalExit !== false && STRATEGIES[position.cfg.strategy].exit(x, i, candles)) order = {side: "sell", limit: c.c};
    } else {
      const cfg = config(i);
      if (cfg && STRATEGIES[cfg.strategy].enter(x, i, candles)) { if (passes(i, cfg)) order = {side: "buy", limit: c.c, cfg}; else blocked++; }
    }
  });
  if (position) position.stop = Math.max(fixedStop(), trailingStop()) || null;
  const sum = f => trades.reduce((a, t) => a + f(t), 0), last = equity.length ? equity[equity.length - 1] : capital, done = candles.length - 2;
  return {trades, open: position, equity, gross, indicators: x, blocked, missed, needed,
    atrPct: done >= 0 && x.atr[done] !== null ? x.atr[done] / candles[done].c : null,
    allowed: done >= 0 && config(done) ? passes(done, config(done)) : false,
    wins: trades.filter(t => t.net > 0).length, grossWins: trades.filter(t => t.gross > 0).length,
    grossTotal: sum(t => t.gross), costs: sum(t => t.costs), netClosed: sum(t => t.net),
    net: last - capital, drawdown};
}

// Exigência do modo automático: que resultado no treino é preciso para uma configuração poder negociar.
const POLICIES = {
  strict: s => s.trades >= 2 && s.net > 0,       // lucro depois de custos
  balanced: s => s.trades >= 1 && s.gross > 0,   // o sinal ganhou antes de custos
  active: s => s.trades >= 1,                    // basta ter feito entradas
};

// Modo automático, sem lookahead: em cada fronteira de bloco avalia as configurações nas `train` velas
// anteriores e usa, no bloco seguinte, a de melhor resultado líquido entre as que a exigência aceita.
function adapt(candles, options, combos, {train = 360, block = 60, policy = "strict", cache = new Map()} = {}) {
  const seconds = candles.length > 1 ? candles[1].t - candles[0].t : 60, choices = [];
  const score = start => {
    const past = candles.slice(start - train, start), shared = indicators(past);
    return combos.map(cfg => {
      const r = simulate(past, cfg.strategy, {...options, ...cfg, indicators: shared, pick: undefined});
      return {cfg, net: r.net, gross: r.grossTotal, trades: r.trades.length};
    });
  };
  // a cache guarda as notas, que servem para qualquer exigência
  const choose = id => {
    const scores = cache.get(id);
    const best = scores.filter(POLICIES[policy]).reduce((a, b) => !a || b.net > a.net ? b : a, null);
    const count = test => scores.filter(test).length;
    return {best, tried: {total: scores.length, traded: count(s => s.trades > 0), grossUp: count(s => s.gross > 0), netUp: count(s => s.net > 0)}};
  };
  // fronteiras presas ao relógio, para as escolhas passadas não mudarem quando a janela avança
  const boundary = c => Math.floor(c.t / (seconds * block));
  let current = null;
  const plan = candles.map((c, i) => {
    // a decisão no fecho da vela i pode usar tudo até i; o treino usa só velas anteriores a i
    if (i >= train && (i === train || boundary(c) !== boundary(candles[i - 1]))) {
      const id = boundary(c);
      if (!cache.has(id)) cache.set(id, score(i));
      const choice = choose(id);
      current = choice.best;
      choices.push({from: i, ...choice});
    }
    return current ? current.cfg : null;
  });
  const result = simulate(candles, combos[0].strategy, {...options, pick: i => plan[i]});
  return {...result, choices, current, start: Math.min(train, candles.length)};
}

// Resultado desde o instante `since`: variação da carteira (inclui a posição aberta, marcada ao último preço)
// e os trades fechados nesse período. `complete` é falso se os dados não chegam até `since`.
function pnlSince(result, candles, since) {
  let base = 0;
  while (base < candles.length - 1 && candles[base + 1].t <= since) base++;
  const trades = result.trades.filter(t => candles[t.exit].t > since);
  return {net: result.equity[result.equity.length - 1] - result.equity[base], trades: trades.length,
    wins: trades.filter(t => t.net > 0).length, costs: trades.reduce((sum, t) => sum + t.costs, 0),
    complete: candles[base].t <= since && base >= (result.start || 0)};
}

if (typeof module !== "undefined") module.exports = {ema, rsi, atr, bollinger, indicators, simulate, adapt, POLICIES, pnlSince, breakEven, sides, STRATEGIES};
