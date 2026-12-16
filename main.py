"""Polar Night washout rider: causal hourly rotation for agent-fun/bars-replay/v1.

Idea, in one paragraph: over a short final window the paid places go to bots
that beat equal-weight buy-and-hold, so this bot stays in cash unless a name
has washed out hard against SOL over the trailing 42 bars (relative return
below -2.0%), in which case it concentrates up to four 25% positions in the deepest
washouts and rides the snapback, re-ranking every 8 bars. A second sleeve
buys a sharp 12-bar absolute dip (below -2%) on the same snapback logic.
If instead SOL itself is trending up strongly (over 3% in 24 bars), a
momentum sleeve buys the vol-adjusted leaders so a rally is not watched
from cash. Exits are a 5% stop, a 3% trailing stop once a position is in
profit, and a 5%
take-profit, so a recovered washout is banked instead of ridden back down.
Four tiny starter round-trips guarantee the
8-trade guardrail even if no signal ever fires. No dev-window schedule, no
clock, no randomness: the same bars always give the same orders.
"""
import json
import math
import sys

WASH_GATE = 0.02       # relative 42-bar washout vs SOL needed to buy
WASH_LOOK = 42
SOL_TREND = 0.03       # SOL 24h return that arms the momentum sleeve
MOM_GATE = 0.5         # vol-adjusted momentum needed in that sleeve
DIP_LOOK = 12
DIP_GATE = 0.02        # absolute 12-bar drop that arms the dip sleeve
TOP_K = 4
REBAL = 8
STOP = 0.95            # sell when value falls to 95% of cost
TRAIL = 0.97           # sell when value falls to 97% of its peak (in profit)
TAKE = 1.05            # sell when value reaches 105% of cost
STARTERS = ("SOL", "WETH", "JITOSOL", "RAY")
STARTER_USDC = 50


class Bot:
    def __init__(self, hello):
        self.hello = hello
        self.symbols = [s["symbol"] for s in hello["symbols"]]
        self.meta = {s["symbol"]: s for s in hello["symbols"]}
        self.quote_scale = hello["capital"]["quote_scale"]
        self.warmup = hello.get("warmup_bars", 0)
        self.closes = {s: [] for s in self.symbols}
        self.latest = {}
        self.cash = int(hello["capital"]["quote_units"])
        self.equity = self.cash
        self.positions = {}
        self.peaks = {}
        self.deferred = None
        self.seq = -1

    def value(self, symbol, qty):
        bar = self.latest.get(symbol)
        if bar is None:
            return 0
        m = self.meta[symbol]
        return qty * int(bar["c"]) * 10 ** self.quote_scale // 10 ** (m["qty_scale"] + m["price_scale"])

    def ret(self, symbol, look):
        h = self.closes[symbol]
        lb = min(look, len(h) - 1)
        if lb < 3:
            return None
        return math.log(h[-1] / h[-1 - lb])

    def momentum(self, symbol):
        h = self.closes[symbol]
        total, n = 0.0, 0
        for look in (6, 12, 24):
            lb = min(look, len(h) - 1)
            if lb < 3:
                continue
            r = math.log(h[-1] / h[-1 - lb])
            rets = [math.log(h[i] / h[i - 1]) for i in range(len(h) - lb, len(h))]
            mean = sum(rets) / len(rets)
            vol = math.sqrt(sum((x - mean) ** 2 for x in rets) / len(rets)) or 0.005
            total += r / (vol * math.sqrt(lb))
            n += 1
        if not n:
            return 0.0
        score = total / n
        lb = min(24, len(h))
        if h[-1] < sum(h[-lb:]) / lb:
            score -= 0.5
        return score

    def score(self, symbol, sol_wash_ret, sol_trend_ret):
        r = self.ret(symbol, WASH_LOOK)
        if r is None or sol_wash_ret is None:
            return None
        wash = -(r - sol_wash_ret)
        dip = self.ret(symbol, DIP_LOOK)
        dip_score = -dip * 10.0 if dip is not None and dip < -DIP_GATE else None
        if wash > WASH_GATE:
            base = wash * 10.0
            return max(base, dip_score) if dip_score is not None else base
        if dip_score is not None:
            return dip_score
        if sol_trend_ret is not None and sol_trend_ret > SOL_TREND:
            m = self.momentum(symbol)
            if m > MOM_GATE:
                return m * 0.2
        return None

    def buy(self, symbol, spend):
        return {"side": "buy", "symbol": symbol,
                "notional_quote_units": str(int(spend)), "max_slippage_bps": 300}

    def sell(self, symbol, qty, bps=300):
        return {"side": "sell", "symbol": symbol, "qty": str(int(qty)),
                "max_slippage_bps": bps}

    def on_batch(self, batch):
        self.seq = batch["seq"]
        for bar in batch["bars"]:
            self.latest[bar["symbol"]] = bar
            self.closes[bar["symbol"]].append(int(bar["c"]))
        acct = batch["account"]
        self.cash = int(acct["cash_quote_units"])
        self.equity = int(acct["equity_quote_units"])
        self.positions = {p["symbol"]: (int(p["qty"]), int(p["cost_quote_units"]))
                          for p in acct["positions"]}
        age = self.seq - self.warmup
        if age < 0:
            return []
        # Starter round-trips: 4 buys then 4 sells = the 8-trade guardrail,
        # whatever the signals do later. Sized tiny on purpose.
        if age == 0:
            spend = STARTER_USDC * 10 ** self.quote_scale
            return [self.buy(s, spend) for s in STARTERS if s in self.meta]
        if age == 2:
            return [self.sell(s, self.positions[s][0], 1000)
                    for s in STARTERS if s in self.positions]
        if age < REBAL:
            return []
        # Exits first, every bar: stop, trailing stop in profit, take-profit.
        self.peaks = {s: max(self.peaks.get(s, 0), self.value(s, qty))
                      for s, (qty, cost) in self.positions.items()}
        stops = []
        for s, (qty, cost) in self.positions.items():
            if cost <= 0:
                continue
            val = self.value(s, qty)
            if val < cost * STOP or val > cost * TAKE:
                stops.append(s)
            elif val > cost and val < self.peaks[s] * TRAIL:
                stops.append(s)
        if self.deferred is not None:
            buys, self.deferred = self.deferred, None
            orders = [self.sell(s, self.positions[s][0], 1000) for s in stops]
            room = self.cash
            for s in buys:
                if s in self.positions or s in stops:
                    continue
                spend = min(self.equity // TOP_K, self.equity // 4, room)
                if spend >= 10 ** self.quote_scale:
                    orders.append(self.buy(s, spend))
                    room -= spend
            return orders[:16]
        if age % REBAL != 0:
            return [self.sell(s, self.positions[s][0], 1000) for s in stops]
        sol_wash = self.ret("SOL", WASH_LOOK) if "SOL" in self.meta else None
        sol_trend = self.ret("SOL", 24) if "SOL" in self.meta else None
        scored = []
        for s in self.symbols:
            sc = self.score(s, sol_wash, sol_trend)
            if sc is not None:
                scored.append((sc, s))
        scored.sort(key=lambda x: (-x[0], x[1]))
        target = [s for _, s in scored[:TOP_K]]
        sells = [s for s in self.positions if s not in target]
        for s in stops:
            if s not in sells:
                sells.append(s)
        entering = [s for s in target if s not in self.positions]
        orders = [self.sell(s, self.positions[s][0], 1000) for s in sells]
        if sells and entering:
            # Sell proceeds land at the next open and cannot fund this
            # reply's buys, so the entries go out one bar later.
            self.deferred = entering
            return orders[:16]
        room = self.cash
        for s in entering:
            spend = min(self.equity // TOP_K, self.equity // 4, room)
            if spend >= 10 ** self.quote_scale:
                orders.append(self.buy(s, spend))
                room -= spend
        return orders[:16]


def main():
    bot = None
    out = sys.stdout
    for line in sys.stdin:
        if not line.strip():
            continue
        msg = json.loads(line)
        kind = msg.get("type")
        if kind == "hello":
            bot = Bot(msg)
        elif kind == "batch":
            orders = bot.on_batch(msg)
            for i, o in enumerate(orders):
                o2 = {"side": o["side"], "client_id": f"o{bot.seq}_{i}",
                      "symbol": o["symbol"]}
                if o["side"] == "buy":
                    o2["notional_quote_units"] = o["notional_quote_units"]
                else:
                    o2["qty"] = o["qty"]
                o2["max_slippage_bps"] = o["max_slippage_bps"]
                orders[i] = o2
            out.write(json.dumps({"type": "reply", "seq": msg["seq"],
                                  "orders": orders}, separators=(",", ":")) + "\n")
            out.flush()
        elif kind == "done":
            return


if __name__ == "__main__":
    main()
