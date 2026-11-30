// Indicadores e simulação de scalping (só compra, uma posição de cada vez). Sem ordens reais.
// Sem lookahead: a decisão usa o fecho da vela i e a execução é à abertura da vela i+1.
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
  return {fast: ema(closes, 9), slow: ema(closes, 21), rsi: rsi(closes), bands: bollinger(closes)};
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

// A última vela ainda se está a formar: só a sua abertura é usada.
function simulate(candles, key, {capital = 200, stake = 10, fee = 0.008, slippage = 0.001} = {}) {
  const x = indicators(candles), rule = STRATEGIES[key];
  let cash = capital, position = null, grossClosed = 0, order = null, peak = capital, drawdown = 0;
  const trades = [], equity = [], gross = [];
  candles.forEach((c, i) => {
    if (order === "buy") {
      const amount = Math.min(stake, cash / (1 + fee));
      if (amount >= 1) {
        position = {entry: i, open: c.o, price: c.o * (1 + slippage), stake: amount, fee: amount * fee};
        position.qty = amount / position.price;
        cash -= amount + position.fee;
      }
    } else if (order === "sell") {
      const price = c.o * (1 - slippage), proceeds = position.qty * price, sellFee = proceeds * fee;
      const raw = position.stake * (c.o / position.open - 1), net = proceeds - sellFee - position.stake - position.fee;
      cash += proceeds - sellFee;
      grossClosed += raw;
      trades.push({entry: position.entry, exit: i, buy: position.price, sell: price, stake: position.stake, gross: raw, costs: raw - net, net});
      position = null;
    }
    order = null;
    const value = cash + (position ? position.qty * c.c : 0);
    equity.push(value);
    gross.push(capital + grossClosed + (position ? position.stake * (c.c / position.open - 1) : 0));
    peak = Math.max(peak, value);
    drawdown = Math.min(drawdown, value / peak - 1);
    if (i === 0 || i === candles.length - 1) return;
    if (position) { if (rule.exit(x, i, candles)) order = "sell"; }
    else if (rule.enter(x, i, candles)) order = "buy";
  });
  const sum = f => trades.reduce((a, t) => a + f(t), 0), last = equity[equity.length - 1] ?? capital;
  return {trades, open: position, equity, gross, indicators: x,
    wins: trades.filter(t => t.net > 0).length, grossWins: trades.filter(t => t.gross > 0).length,
    grossTotal: sum(t => t.gross), costs: sum(t => t.costs), netClosed: sum(t => t.net),
    net: last - capital, drawdown};
}

// subida mínima do preço para uma compra seguida de venda não perder dinheiro
const breakEven = (fee, slippage) => (1 + slippage) * (1 + fee) / ((1 - slippage) * (1 - fee)) - 1;

if (typeof module !== "undefined") module.exports = {ema, rsi, bollinger, indicators, simulate, breakEven, STRATEGIES};
