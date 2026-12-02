"""Alpaca PAPER trading for the Early Momentum account. Nothing else.

- Only https://paper-api.alpaca.markets is ever contacted (checked on every call).
- The key ID comes from APCA_API_KEY_ID; the secret is never in code or the
  environment: the network proxy injects it for this host (we send a placeholder).
- Long only, whole shares, market buys, trailing-stop sells, day orders.
"""

import json
import math
import os
import urllib.error
import urllib.parse
import urllib.request

PAPER = "https://paper-api.alpaca.markets"
TRAIL_PERCENT = 5.0


class BrokerError(Exception):
    pass


def _request(method, path, body=None):
    url = PAPER + path
    host = urllib.parse.urlsplit(url).hostname
    if host != "paper-api.alpaca.markets":
        raise BrokerError("refused: only the paper trading host is allowed (%s)" % host)
    key_id = (os.environ.get("APCA_API_KEY_ID") or "").strip()
    if not key_id:
        raise BrokerError("APCA_API_KEY_ID is not set for this environment")
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "APCA-API-KEY-ID": key_id, "APCA-API-SECRET-KEY": "proxy-injected",
        "Content-Type": "application/json", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            text = r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        text = e.read().decode("utf-8", "replace")
        raise BrokerError("HTTP %d on %s %s: %s" % (e.code, method, path, text[:300]))
    return json.loads(text) if text.strip() else None


def account():
    return _request("GET", "/v2/account")


def positions():
    return _request("GET", "/v2/positions") or []


def open_orders(symbol=None):
    q = "?status=open" + ("&symbols=" + urllib.parse.quote(symbol) if symbol else "")
    return _request("GET", "/v2/orders" + q) or []


def order(order_id):
    return _request("GET", "/v2/orders/" + urllib.parse.quote(order_id))


def size(price, budget_left, max_position=750.0):
    """Whole shares that fit both the per-stock cap and what is left of today's budget."""
    usable = min(max_position, budget_left)
    return int(math.floor(usable / price)) if price > 0 and usable >= price else 0


def buy_market(symbol, qty):
    return _request("POST", "/v2/orders", {"symbol": symbol, "qty": str(int(qty)), "side": "buy",
                                           "type": "market", "time_in_force": "day"})


def trailing_stop(symbol, qty, trail_percent=TRAIL_PERCENT):
    return _request("POST", "/v2/orders", {"symbol": symbol, "qty": str(int(qty)), "side": "sell",
                                           "type": "trailing_stop", "trail_percent": str(trail_percent),
                                           "time_in_force": "day"})


def flatten(symbols):
    """Cancel open orders and sell at market every listed symbol still held. Returns what was sold."""
    held = {p["symbol"]: p for p in positions()}
    sold = []
    for sym in symbols:
        if sym not in held:
            continue
        for o in open_orders(sym):
            _request("DELETE", "/v2/orders/" + urllib.parse.quote(o["id"]))
        res = _request("DELETE", "/v2/positions/" + urllib.parse.quote(sym))
        sold.append({"symbol": sym, "qty": held[sym]["qty"], "order": (res or {}).get("id")})
    return sold


def fills(date):
    return _request("GET", "/v2/account/activities/FILL?date=" + urllib.parse.quote(date)) or []
