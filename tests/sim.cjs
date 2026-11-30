// node tests/sim.cjs
const assert = require("assert");
const {ema, rsi, bollinger, simulate, breakEven, STRATEGIES} = require("../bot/sim.js");
const near = (a, b, e = 1e-9) => assert.ok(Math.abs(a - b) < e, `${a} != ${b}`);

assert.deepStrictEqual(ema([1, 2, 3, 4, 5], 3), [null, null, 2, 3, 4]);
const up = Array.from({length: 30}, (_, i) => 100 + i);
near(rsi(up)[29], 100);
near(rsi(up.slice().reverse())[29], 0);
near(bollinger(Array(20).fill(7))[19].low, 7);

// série com oscilações: gera trades nas três estratégias
const candles = Array.from({length: 600}, (_, i) => {
  const price = t => 100 + 8 * Math.sin(t / 15) + 3 * Math.sin(t / 4);
  return {t: i * 60, o: price(i), h: price(i) + 1, l: price(i) - 1, c: price(i + 1), v: 1};
});
for (const key of Object.keys(STRATEGIES)) {
  const options = {capital: 200, stake: 10, fee: 0.008, slippage: 0.001};
  const r = simulate(candles, key, options);
  assert.ok(r.trades.length > 0, key + " sem trades");
  for (const t of r.trades) assert.ok(t.exit > t.entry && t.costs > 0);
  near(r.netClosed, r.grossTotal - r.costs);
  const free = simulate(candles, key, {...options, fee: 0, slippage: 0});
  near(free.costs, 0);
  near(free.netClosed, free.grossTotal);
  // sem lookahead: alterar o futuro não muda os trades já fechados
  const cut = 300, future = candles.map((c, i) => i > cut ? {...c, o: 50, h: 51, l: 49, c: 50} : c);
  const closed = x => x.trades.filter(t => t.exit <= cut);
  assert.deepStrictEqual(closed(simulate(future, key, options)), closed(r));
  // a vela ainda aberta não decide nada: o seu fecho é irrelevante
  const last = candles.map((c, i) => i === candles.length - 1 ? {...c, c: 1} : c);
  assert.deepStrictEqual(simulate(last, key, options).trades, r.trades);
}
// no ponto de equilíbrio, comprar e vender dá zero
const k = breakEven(0.008, 0.001), buy = 100 * 1.001, qty = 10 / buy;
near(qty * 100 * (1 + k) * 0.999 * 0.992 - 10 * 1.008, 0);
console.log("sim.js: ok");
