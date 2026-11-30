// node tests/sim.cjs
const assert = require("assert");
const {ema, rsi, atr, bollinger, simulate, adapt, pnlSince, breakEven, STRATEGIES} = require("../bot/sim.js");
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
near(atr(Array(20).fill({h: 11, l: 9, c: 10}))[19], 2);

// sem lookahead também com maker, filtros e saídas
const variants = [{mode: "maker"}, {tp: 0.02, sl: 0.01}, {trail: 0.01, signalExit: false}, {filter: "any"},
  {mode: "maker", filter: "both", tp: 0.02, sl: 0.01, trail: 0.02, atrMult: 20}];
for (const key of Object.keys(STRATEGIES)) for (const options of variants) {
  const r = simulate(candles, key, options), cut = 400;
  const future = candles.map((c, i) => i > cut ? {...c, o: 50, h: 51, l: 49, c: 50} : c);
  const closed = x => x.trades.filter(t => t.exit <= cut);
  assert.deepStrictEqual(closed(simulate(future, key, options)), closed(r));
  near(r.netClosed, r.grossTotal - r.costs);
}
const blocked = simulate(candles, "ema", {filter: "atr", atrMult: 0.1});
assert.strictEqual(blocked.trades.length, 0);
assert.ok(blocked.blocked > 0 && simulate(candles, "ema").blocked === 0);

// cenários à mão: compra decidida no fecho da vela 1, executada na vela 2
STRATEGIES.test = {enter: (x, i) => i === 1, exit: () => false};
const flat = (o, h, l, c) => ({t: 0, o, h, l, c, v: 1});
const run = (rows, options) => simulate([flat(100, 100, 100, 100), flat(100, 100, 100, 100), ...rows, flat(100, 100, 100, 100)], "test", options);
const target = run([flat(100, 101, 99.5, 101), flat(101, 104, 100.5, 103)], {tp: 0.03, sl: 0.01}).trades[0];
assert.strictEqual(target.reason, "take-profit"); near(target.sell, 103 * 0.999);
const both = run([flat(100, 104, 98, 100)], {tp: 0.03, sl: 0.01}).trades[0];
assert.strictEqual(both.reason, "stop-loss"); near(both.sell, 99 * 0.999);
const gap = run([flat(100, 101, 99.5, 100), flat(95, 96, 94, 95)], {sl: 0.01}).trades[0];
near(gap.sell, 95 * 0.999);                                          // abre abaixo do stop: sai à abertura
const trailing = run([flat(100, 110, 99.5, 109), flat(109, 109, 107, 108)], {trail: 0.02}).trades[0];
assert.strictEqual(trailing.reason, "trailing"); near(trailing.sell, 110 * 0.98 * 0.999);
// o máximo da própria vela não sobe o trailing dessa vela
assert.strictEqual(run([flat(100, 110, 99, 109)], {trail: 0.02}).trades[0].exit, 3);   // só a vela seguinte (a 2 é a da compra)
const unfilled = run([flat(101, 102, 100, 101)], {mode: "maker"});
assert.strictEqual(unfilled.open, null); assert.strictEqual(unfilled.missed, 1);    // tocar no limite não chega
const filled = run([flat(100, 101, 99.9, 101)], {mode: "maker"});
near(filled.open.price, 100); near(filled.open.breakEven, 100 * 1.0025 / 0.9975);
const stopped = run([flat(100, 100.5, 98, 98.5)], {mode: "maker", sl: 0.01}).trades[0];
near(stopped.sell, 99 * 0.999);                                      // maker: o stop paga slippage e taker
near(stopped.costs, 10 * 0.0025 + 10 * 0.99 * 0.001 + 10 * 0.99 * 0.999 * 0.008);
// modo automático: escolhe só com o passado, e fica parado se nada ganhar
delete STRATEGIES.test;
const wave = Array.from({length: 720}, (_, i) => {
  const price = t => 100 + 8 * Math.sin(t / 15) + 3 * Math.sin(t / 4);
  return {t: i * 60, o: price(i), h: price(i) + 0.2, l: price(i) - 0.2, c: price(i + 1), v: 1};
});
const combos = Object.keys(STRATEGIES).map(strategy => ({strategy, filter: "none", tp: 0, sl: 0, trail: 0, signalExit: true}));
const auto = adapt(wave, {}, combos);
assert.ok(auto.current && auto.trades.length > 0);
assert.ok(auto.trades.every(t => t.entry > auto.start), "negociou antes de ter treino");
const cut = 560, altered = wave.map((c, i) => i > cut ? {...c, o: 50, h: 51, l: 49, c: 50} : c), other = adapt(altered, {}, combos);
const before = r => ({trades: r.trades.filter(t => t.exit <= cut), choices: r.choices.filter(c => c.from <= cut)});
assert.deepStrictEqual(before(other), before(auto));
const calm = adapt(wave.map(c => ({...c, o: 100, h: 100, l: 100, c: 100})), {}, combos);
assert.strictEqual(calm.current, null); assert.strictEqual(calm.trades.length, 0);
// exigência: com custos enormes a prudente fica parada, a ativa entra na mesma (e a cache é partilhada)
const costly = {fee: 0.2}, cache = new Map();
const strict = adapt(wave, costly, combos, {cache, policy: "strict"});
const balanced = adapt(wave, costly, combos, {cache, policy: "balanced"});
const active = adapt(wave, costly, combos, {cache, policy: "active"});
assert.strictEqual(strict.trades.length, 0);
assert.ok(balanced.trades.length > 0 && active.trades.length > 0);
assert.ok(strict.choices[0].tried.grossUp > 0 && strict.choices[0].tried.netUp === 0);
assert.ok(active.current.net < 0);

// resultado numa janela: só conta o que aconteceu depois de `since`
const candlesW = [0, 60, 120, 180].map(t => ({t}));
const fake = {equity: [200, 199, 199.5, 201], start: 0, trades: [{exit: 1, net: -1, costs: 0.2}, {exit: 3, net: 1.5, costs: 0.2}]};
const day = pnlSince(fake, candlesW, 70);
near(day.net, 2); assert.strictEqual(day.trades, 1); assert.strictEqual(day.wins, 1); assert.ok(day.complete);
assert.ok(!pnlSince(fake, candlesW, -10).complete);                  // faltam dados
assert.ok(!pnlSince({...fake, start: 2}, candlesW, 70).complete);    // o automático ainda não decidia
console.log("sim.js: ok");
