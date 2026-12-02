"""Early Momentum paper trader command line (Early Momentum account only).

  python3 -m momentum_trader.run status                    # account, positions, today's budget left
  python3 -m momentum_trader.run buy SYM --price P         # size, market buy, then 5% trailing stop
  python3 -m momentum_trader.run flat                       # sell everything bought today by this trader
  python3 -m momentum_trader.run report --date YYYY-MM-DD   # today's trades from real fills: symbol, shares, P&L

State (which symbols this trader bought today, budget used) is kept in trader/momentum-trader/.
"""

import argparse
import datetime
import json
import os
import sys
import time
import zoneinfo

from . import broker as B

BASE = os.path.join("trader", "momentum-trader")
BUDGET = 1000.0
MAX_POSITION = 750.0
NY = zoneinfo.ZoneInfo("America/New_York")


def today():
    return datetime.datetime.now(NY).date().isoformat()


def state_path(day):
    return os.path.join(BASE, "state-%s.json" % day)


def load(day):
    try:
        with open(state_path(day), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {"date": day, "spent": 0.0, "buys": []}


def save(st):
    os.makedirs(BASE, exist_ok=True)
    with open(state_path(st["date"]), "w", encoding="utf-8") as fh:
        json.dump(st, fh, indent=1)


def cmd_status(a):
    st = load(today())
    acct = B.account()
    pos = B.positions()
    print(json.dumps({"account": {k: acct.get(k) for k in ("account_number", "status", "cash", "equity", "buying_power",
                                                           "pattern_day_trader", "daytrade_count", "trading_blocked")},
                      "positions": [{k: p.get(k) for k in ("symbol", "qty", "avg_entry_price", "current_price", "unrealized_pl")} for p in pos],
                      "bought_today": [b["symbol"] for b in st["buys"]],
                      "budget_left": round(BUDGET - st["spent"], 2)}, indent=1))
    return 0


def cmd_buy(a):
    st = load(today())
    sym = a.symbol.upper()
    if any(b["symbol"] == sym for b in st["buys"]):
        print("SKIP %s: already bought today (one entry per stock per day)." % sym)
        return 1
    # A cash account cannot reuse sale proceeds until they settle (next business day),
    # so the account's own buying power also caps the size.
    acct = B.account()
    buying_power = float(acct.get("buying_power") or 0)
    left = min(BUDGET - st["spent"], buying_power)
    qty = B.size(a.price, left, MAX_POSITION)
    if qty < 1:
        print("SKIP %s: $%.2f usable (today's budget left $%.2f, settled buying power $%.2f) does not buy one share at %.2f." % (
            sym, left, BUDGET - st["spent"], buying_power, a.price))
        return 1
    try:
        o = B.buy_market(sym, qty)
    except B.BrokerError as e:
        print("BUY REJECTED %s: %s" % (sym, e))
        return 2
    filled = None
    for _ in range(30):
        o = B.order(o["id"])
        if o["status"] == "filled":
            filled = float(o["filled_avg_price"])
            break
        if o["status"] in ("canceled", "rejected", "expired"):
            break
        time.sleep(1)
    if filled is None:
        print("BUY NOT FILLED %s: order %s status %s." % (sym, o["id"], o["status"]))
        return 2
    trail = None
    try:
        trail = B.trailing_stop(sym, qty)
    except B.BrokerError as e:
        print("WARNING: trailing stop for %s was rejected: %s. Selling now so the position is never unprotected." % (sym, e))
        B.flatten([sym])
    st["spent"] = round(st["spent"] + qty * filled, 2)
    st["buys"].append({"symbol": sym, "qty": qty, "fill": filled, "order_id": o["id"],
                       "trail_order_id": (trail or {}).get("id"), "trail_percent": B.TRAIL_PERCENT,
                       "time": datetime.datetime.now(NY).strftime("%H:%M"), "score": a.score})
    save(st)
    print("BOUGHT %d %s at %.4f (order %s). Trailing stop %.0f%% %s. Budget left $%.2f." % (
        qty, sym, filled, o["id"], B.TRAIL_PERCENT, "placed" if trail else "NOT placed (position sold)", BUDGET - st["spent"]))
    return 0


def cmd_flat(a):
    st = load(today())
    sold = B.flatten([b["symbol"] for b in st["buys"]])
    print(json.dumps({"sold_at_market": sold, "already_closed": [b["symbol"] for b in st["buys"] if b["symbol"] not in {s["symbol"] for s in sold}]}, indent=1))
    return 0


def cmd_report(a):
    day = a.date or today()
    st = load(day)
    mine = {b["symbol"] for b in st["buys"]}
    by = {}
    for f in B.fills(day):
        if f.get("symbol") not in mine:
            continue
        r = by.setdefault(f["symbol"], {"symbol": f["symbol"], "bought": 0, "buy_cost": 0.0, "sold": 0, "sell_value": 0.0})
        q, px = float(f["qty"]), float(f["price"])
        if f["side"] == "buy":
            r["bought"] += q; r["buy_cost"] += q * px
        else:
            r["sold"] += q; r["sell_value"] += q * px
    rows = []
    for r in by.values():
        closed = min(r["bought"], r["sold"])
        avg_b = r["buy_cost"] / r["bought"] if r["bought"] else 0
        avg_s = r["sell_value"] / r["sold"] if r["sold"] else 0
        pnl = round((avg_s - avg_b) * closed, 2) if closed else None
        rows.append({"symbol": r["symbol"], "shares_bought": int(r["bought"]), "buy_price": round(avg_b, 4),
                     "sell_price": round(avg_s, 4) if r["sold"] else None, "pnl_usd": pnl,
                     "pnl_pct": round((avg_s / avg_b - 1) * 100, 2) if closed and avg_b else None,
                     "still_open": r["bought"] > r["sold"]})
    total = round(sum(r["pnl_usd"] or 0 for r in rows), 2)
    print(json.dumps({"date": day, "trades": rows, "total_pnl_usd": total,
                      "wins": sum(1 for r in rows if (r["pnl_usd"] or 0) > 0),
                      "losses": sum(1 for r in rows if (r["pnl_usd"] or 0) < 0)}, indent=1))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Early Momentum paper trader (Early Momentum paper account only)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    b = sub.add_parser("buy"); b.add_argument("symbol"); b.add_argument("--price", type=float, required=True); b.add_argument("--score", type=int)
    sub.add_parser("flat")
    r = sub.add_parser("report"); r.add_argument("--date")
    a = ap.parse_args(argv)
    try:
        return {"status": cmd_status, "buy": cmd_buy, "flat": cmd_flat, "report": cmd_report}[a.cmd](a)
    except B.BrokerError as e:
        print("ERROR: %s" % e)
        return 2


if __name__ == "__main__":
    sys.exit(main())
