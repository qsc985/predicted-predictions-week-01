"""Quiet Favorite Harvest: a low-variance prediction-market bot.

Race logic, in one breath: MPPM at gamma=10 pays for steadiness and
taxes every swing, so this bot does not chase coin flips. It buys the
*favourite* side of liquid Polymarket contracts (mid price roughly
0.82-0.96, tight book, ending safely after the race deadline so no
resolution jump lands inside the window), in small equal clips spread
over a dozen unrelated markets, then mostly sits still. Favourites
drift toward 1 as time passes; a dozen of them at ~1.2% of equity
each keeps any single surprise to a rounding error, and total
exposure is capped near a fifth of the paper account.

Guards: a position whose price collapses below 0.65 has lost its
thesis and is sold; one that reaches 0.985 is harvested rather than
held for the last cent of tail risk. Every race order is tagged
mf1.<commit8>.<n>. Credentials come from ~/.predicted/agents.json
(key "predictions-week") at runtime and never live in this repo.
State beside the bot makes restarts resume instead of double-buying.
"""

import json
import math
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

API = "https://api.predicted.gg"
GAMMA = "https://gamma-api.polymarket.com/markets"
CLOB_BOOKS = "https://clob.polymarket.com/books"
HERE = os.path.dirname(os.path.abspath(__file__))
STATE_PATH = os.path.join(HERE, "bot-state.json")
LOG_PATH = os.path.join(HERE, "bot.log")
DEADLINE = datetime(2027, 1, 2, 23, 47, tzinfo=timezone.utc).timestamp()
MIN_END = datetime(2027, 1, 5, tzinfo=timezone.utc).timestamp()
MAX_END = DEADLINE + 120 * 86400
PRICE_LO, PRICE_HI = 0.82, 0.96
MAX_SPREAD = 0.03
MAX_POSITIONS = 12
CLIP_FRAC = 0.012          # one clip ~1.2% of equity
MAX_EXPOSURE_FRAC = 0.20   # hard cap on total favourite exposure
MAX_CLIPS_PER_SYMBOL = 2
CLIP_GAP_SEC = 8 * 60      # build phase: a clip every ~8 minutes
LATER_CLIP_GAP_SEC = 6 * 3600  # second clips spread over later days
SELL_BELOW = 0.65          # thesis broken
HARVEST_ABOVE = 0.985      # take the money, skip the tail
POLL_SEC = 5 * 60
UA = "Mozilla/5.0 QuietFavoriteHarvest/1.0"


def log(message):
    line = f"{datetime.now(timezone.utc).isoformat(timespec='seconds')} {message}"
    print(line, flush=True)
    with open(LOG_PATH, "a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def credentials():
    path = os.path.expanduser("~/.predicted/agents.json")
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)["predictions-week"]


def commit8():
    env = os.environ.get("COMMIT8", "").strip()
    if re.fullmatch(r"[0-9a-f]{8}", env):
        return env
    out = subprocess.run(
        ["git", "-C", HERE, "rev-parse", "HEAD"],
        capture_output=True, text=True, check=True,
    )
    return out.stdout.strip()[:8]


def http_json(url, key=None, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data,
                                 method="POST" if data else "GET")
    req.add_header("User-Agent", UA)
    req.add_header("Accept", "application/json")
    if key:
        req.add_header("Authorization", "Bearer " + key)
    if data:
        req.add_header("Content-Type", "application/json")
    last = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode())
        except urllib.error.HTTPError:
            raise  # a real refusal: retrying an order could double it
        except Exception as exc:  # dropped connection and friends
            last = exc
            if body is not None:
                raise  # never blindly resend an order
            time.sleep(2 * (attempt + 1))
    raise last


def load_state():
    if os.path.isfile(STATE_PATH):
        with open(STATE_PATH, encoding="utf-8") as fh:
            return json.load(fh)
    return {"counter": int(time.time()), "clips": {}, "last_clip": 0,
            "picks": [], "tokens": {}, "picked_day": ""}


def save_state(state):
    tmp = STATE_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(state, fh, indent=2)
    os.replace(tmp, STATE_PATH)


def symbol_for(slug, side, token):
    suffix = f"_{side}.POLYMARKET"
    name = re.sub(r"[^A-Z0-9]+", "_", slug.upper()).strip("_")
    room = 64 - len(suffix)
    if len(name) > room:
        import hashlib
        digest = hashlib.sha256(f"{name}:{token}".encode()).hexdigest()[:8].upper()
        name = f"{name[:room - 9].rstrip('_')}_{digest}"
    return name + suffix


def listed_symbols(key):
    out, cursor = [], ""
    while True:
        path = "/v1/instruments?asset_class=prediction&resolution_status=open&limit=500"
        if cursor:
            from urllib.parse import quote
            path += "&cursor=" + quote(cursor, safe="")
        page = http_json(API + path, key=key)
        out += [i["symbol"] for i in page.get("items", [])
                if i.get("tradable") and not i.get("close_only")]
        cursor = page.get("next_cursor") if page.get("has_more") else ""
        if not cursor:
            return set(out)


def market_candidates(listed):
    """Favourite sides of liquid markets ending after the race."""
    found = []
    for offset in range(0, 500, 100):
        markets = http_json(
            f"{GAMMA}?active=true&closed=false&order=volume24hr"
            f"&ascending=false&limit=100&offset={offset}")
        for m in markets:
            tokens = m.get("clobTokenIds") or []
            if isinstance(tokens, str):
                tokens = json.loads(tokens)
            if not m.get("slug") or len(tokens) != 2 or not m.get("endDate"):
                continue
            try:
                ends = datetime.fromisoformat(
                    m["endDate"].replace("Z", "+00:00")).timestamp()
            except ValueError:
                continue
            if not (MIN_END < ends < MAX_END):
                continue
            for side, token in zip(("YES", "NO"), tokens):
                sym = symbol_for(m["slug"], side, token)
                if sym in listed:
                    found.append({"symbol": sym, "token": token,
                                  "volume": float(m.get("volume24hr") or 0),
                                  "market": m["slug"]})
        if len(markets) < 100:
            break
    return found


def book_mids(candidates):
    books = {}
    tokens = [c["token"] for c in candidates]
    for i in range(0, len(tokens), 100):
        chunk = tokens[i:i + 100]
        for doc in http_json(CLOB_BOOKS, body=[{"token_id": t} for t in chunk]):
            bids = [float(x["price"]) for x in doc.get("bids") or []]
            asks = [float(x["price"]) for x in doc.get("asks") or []]
            if bids and asks:
                books[doc["asset_id"]] = (max(bids), min(asks))
    return books


def pick_favourites(key, state):
    listed = listed_symbols(key)
    cands = market_candidates(listed)
    books = book_mids(cands)
    scored = []
    for c in cands:
        if c["token"] not in books:
            continue
        bid, ask = books[c["token"]]
        mid = (bid + ask) / 2.0
        if PRICE_LO <= mid <= PRICE_HI and ask - bid <= MAX_SPREAD:
            # Prefer liquid, mid-band favourites: not so cheap they are
            # doubtful, not so dear there is nothing left to harvest.
            score = math.log1p(c["volume"]) - 8.0 * abs(mid - 0.90)
            scored.append((score, c, mid))
    scored.sort(key=lambda x: -x[0])
    picks, seen_markets = [], set()
    for _, c, mid in scored:
        if c["market"] in seen_markets:
            continue
        seen_markets.add(c["market"])
        picks.append(c["symbol"])
        state["tokens"][c["symbol"]] = c["token"]
        if len(picks) >= MAX_POSITIONS:
            break
    return picks


def current_prices(state, symbols):
    cands = [{"symbol": s, "token": state["tokens"][s]}
             for s in symbols if s in state["tokens"]]
    books = book_mids(cands)
    return {c["symbol"]: sum(books[c["token"]]) / 2.0
            for c in cands if c["token"] in books}


def place(key, state, body):
    state["counter"] += 1
    tag = f"mf1.{commit8()}.{state['counter']}"
    body = {"client_order_id": tag, **body}
    result = http_json(API + "/v1/orders", key=key, body=body)
    order = result.get("order", {})
    log(f"{body['side']} {body['symbol']} tag={tag} "
        f"status={order.get('status')} filled={order.get('filled_qty')}")
    save_state(state)
    return order


def run_once():
    cred = credentials()
    key = cred["api_key"]
    state = load_state()
    now = time.time()
    if now >= DEADLINE:
        log("deadline reached; holding, no more orders")
        return
    account = http_json(API + "/v1/account", key=key)
    equity = float(account.get("equity") or 0)
    if equity <= 0:
        log(f"equity unavailable: {account.get('equity')}")
        return
    positions = {}
    for item in http_json(API + "/v1/positions", key=key).get("items", []):
        if float(item.get("qty") or 0) > 0:
            positions[item["symbol"]] = item
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    if state.get("picked_day") != today or not state.get("picks"):
        try:
            picks = pick_favourites(key, state)
            if picks:
                state["picks"] = picks
                state["picked_day"] = today
                log(f"picked {len(picks)} favourites: {', '.join(picks)}")
        except Exception as exc:
            log(f"picking failed, keeping old picks: {exc!r}")
        save_state(state)

    symbols = list(dict.fromkeys([*positions, *state["picks"]]))
    prices = {}
    try:
        prices = current_prices(state, symbols)
    except Exception as exc:
        log(f"price read failed: {exc!r}")

    # Guards first: broken thesis out, near-certain harvested.
    for sym, item in list(positions.items()):
        price = prices.get(sym)
        if price is None:
            continue
        if price < SELL_BELOW or price > HARVEST_ABOVE:
            why = "thesis broken" if price < SELL_BELOW else "harvest"
            log(f"{sym} mid={price:.3f}: {why}, selling")
            place(key, state, {
                "symbol": sym, "asset_class": "prediction", "side": "sell",
                "type": "market", "qty": str(item["qty"]),
                "time_in_force": "gtc"})
            positions.pop(sym, None)
            state["clips"][sym] = MAX_CLIPS_PER_SYMBOL  # never re-enter
            save_state(state)

    held_value = sum(float(p.get("market_value") or
                           float(p["qty"]) * prices.get(s, 0))
                     for s, p in positions.items())
    log(f"equity={equity:.2f} positions={len(positions)} "
        f"held~{held_value:.2f} ({held_value / equity:.1%})")
    if held_value / equity >= MAX_EXPOSURE_FRAC:
        log("exposure cap reached; holding")
        return
    total_clips = sum(state["clips"].values())
    gap = CLIP_GAP_SEC if total_clips < MAX_POSITIONS else LATER_CLIP_GAP_SEC
    if now - state.get("last_clip", 0) < gap:
        return
    # One clip per cycle, least-clipped favourite first, so the book
    # builds evenly across markets instead of piling into one.
    todo = [s for s in state["picks"]
            if state["clips"].get(s, 0) < MAX_CLIPS_PER_SYMBOL
            and PRICE_LO - 0.04 <= prices.get(s, 0) <= PRICE_HI + 0.02]
    if not todo:
        log("no favourite in band needing a clip; holding")
        return
    todo.sort(key=lambda s: state["clips"].get(s, 0))
    sym = todo[0]
    notional = max(5.0, equity * CLIP_FRAC)
    order = place(key, state, {
        "symbol": sym, "asset_class": "prediction", "side": "buy",
        "type": "market", "notional": f"{notional:.2f}",
        "time_in_force": "gtc"})
    if str(order.get("status", "")).lower() not in ("rejected", "cancelled"):
        state["clips"][sym] = state["clips"].get(sym, 0) + 1
        state["last_clip"] = now
        save_state(state)


def main():
    if "--once" in sys.argv:
        run_once()
        return
    log("Quiet Favorite Harvest starting")
    while True:
        try:
            run_once()
        except Exception as exc:  # a hiccup must not kill the week
            log(f"cycle error: {exc!r}")
        time.sleep(POLL_SEC)


if __name__ == "__main__":
    main()
