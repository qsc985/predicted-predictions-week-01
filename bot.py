"""Quiet Favorite Harvest: buy near-certainties, harvest the drift.

Why this shape: the race is scored by MPPM at gamma=10, which pays
for a steady small gain and taxes variance roughly five times its
square. A coin-flip contract is therefore a bad trade even at fair
odds, while a diversified basket of near-certain outcomes is a good
one: each favourite bought below 1 drifts to 1 as its deadline
passes, the gain per contract is small, and no single surprise can
dent the week because every clip is only ~1.5% of equity.

The basket is curated, not scraped: predicted.gg lists a short,
stable set of prediction contracts and serves no quotes, so the bot
names the outcomes a careful reader would call near-certain (a head
of government leaving office in the last four days of the year, a
regime falling by New Year's Eve, a bill becoming law while Congress
is away, Bitcoin halving twice over in four days) and verifies each
symbol is still listed and tradable before buying. Phase A holds
twelve such contracts resolving around 2026-12-31; once they settle,
phase B rolls a smaller amount into January-and-later favourites
for the remaining days. Total exposure stays under a quarter of the
paper account, every order is tagged mf1.<commit8>.<n>, and state
beside the bot makes restarts resume instead of double-buying.
Credentials come from ~/.predicted/agents.json (key
"predictions-week") at runtime and never live in this repository.
"""

import gzip
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from urllib.parse import quote

API = "https://api.predicted.gg"
HERE = os.path.dirname(os.path.abspath(__file__))
STATE_PATH = os.path.join(HERE, "bot-state.json")
LOG_PATH = os.path.join(HERE, "bot.log")
DEADLINE = datetime(2027, 1, 2, 23, 47, tzinfo=timezone.utc).timestamp()
PHASE_B_FROM = datetime(2027, 1, 1, 12, 0, tzinfo=timezone.utc).timestamp()
CLIP_FRAC_A = 0.015
CLIP_FRAC_B = 0.010
MAX_EXPOSURE_FRAC = 0.25
CLIP_GAP_SEC = 6 * 60
POLL_SEC = 5 * 60
UA = "Mozilla/5.0 QuietFavoriteHarvest/1.0"

# Phase A: near-certain NOs resolving at the turn of the year.
BASKET_A = [
    "TRUMP_OUT_AS_PRESIDENT_BEFORE_2027_NO.POLYMARKET",
    "PUTIN_OUT_BEFORE_2027_346_NO.POLYMARKET",
    "XI_JINPING_OUT_BEFORE_2027_NO.POLYMARKET",
    "WILL_JESUS_CHRIST_RETURN_BEFORE_2027_NO.POLYMARKET",
    "WILL_BITCOIN_DIP_TO_35000_BY_DECEMBER_31_E4B4F639_NO.POLYMARKET",
    "JENSEN_HUANG_ANNOUNCED_RESIGNATION_OR_REM_0557755C_NO.POLYMARKET",
    "WILL_THE_IRANIAN_REGIME_FALL_BY_THE_END_OF_2026_NO.POLYMARKET",
    "WILL_THE_US_INVADE_IRAN_BEFORE_2027_NO.POLYMARKET",
    "WILL_THE_US_INVADE_CUBA_IN_2026_NO.POLYMARKET",
    "CLARITY_ACT_SIGNED_INTO_LAW_IN_2026_NO.POLYMARKET",
    "WILL_AI_CHIP_EXPORT_LICENSING_BECOME_LAW_THIS_YEAR_NO.POLYMARKET",
    "PETE_HEGSETH_OUT_AS_SECRETARY_OF_DEFENSE_729EE4F1_NO.POLYMARKET",
]
# Phase B: later favourites for the days after phase A settles.
BASKET_B = [
    "WILL_THERE_BE_NO_CHANGE_IN_FED_INTEREST_AD820E18_YES.POLYMARKET",
    "WILL_SATOSHI_MOVE_ANY_BITCOIN_BY_JUNE_30_2027_NO.POLYMARKET",
    "CUBAN_REGIME_FALLS_BY_JUNE_30_2027_NO.POLYMARKET",
    "WILL_ASTON_VILLA_WIN_THE_2026_27_ENGLISH_D9130F6C_NO.POLYMARKET",
    "WILL_MANCHESTER_UNITED_WIN_THE_2026_27_EN_37E346E2_NO.POLYMARKET",
    "WILL_ANDREW_YANG_WIN_THE_2028_DEMOCRATIC_9107570A_NO.POLYMARKET",
    "WILL_PERSON_A_WIN_THE_2028_DEMOCRATIC_PRE_A17BABB3_NO.POLYMARKET",
    "ISRAEL_X_IRAN_CEASEFIRE_CONTINUES_THROUG_BF9688CC_YES.POLYMARKET",
]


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


def http_json(path, key, body=None):
    """GETs retry dropped connections; orders are never blindly resent."""
    last = None
    for attempt in range(4):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(API + path, data=data,
                                     method="POST" if data else "GET")
        req.add_header("User-Agent", UA)
        req.add_header("Accept", "application/json")
        req.add_header("Accept-Encoding", "gzip")
        req.add_header("Authorization", "Bearer " + key)
        if data:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                raw = resp.read()
                if resp.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.decompress(raw)
                return json.loads(raw.decode())
        except urllib.error.HTTPError:
            raise
        except Exception as exc:
            last = exc
            if body is not None:
                raise
            time.sleep(2 * (attempt + 1))
    raise last


def load_state():
    if os.path.isfile(STATE_PATH):
        with open(STATE_PATH, encoding="utf-8") as fh:
            return json.load(fh)
    return {"counter": int(time.time()), "bought": {}, "last_clip": 0}


def save_state(state):
    tmp = STATE_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(state, fh, indent=2)
    os.replace(tmp, STATE_PATH)


def tradable_symbols(key):
    out, cursor = set(), ""
    while True:
        path = "/v1/instruments?asset_class=prediction&resolution_status=open&limit=100"
        if cursor:
            path += "&cursor=" + quote(cursor, safe="")
        page = http_json(path, key)
        out |= {i["symbol"] for i in page.get("items", [])
                if i.get("tradable") and not i.get("close_only")}
        cursor = page.get("next_cursor") if page.get("has_more") else ""
        if not cursor:
            return out


def buy_clip(key, state, symbol, notional):
    state["counter"] += 1
    tag = f"mf1.{commit8()}.{state['counter']}"
    result = http_json("/v1/orders", key, body={
        "client_order_id": tag,
        "symbol": symbol,
        "asset_class": "prediction",
        "side": "buy",
        "type": "market",
        "notional": f"{notional:.2f}",
        "time_in_force": "gtc",
    })
    order = result.get("order", {})
    log(f"buy ${notional:.0f} {symbol} tag={tag} "
        f"status={order.get('status')} filled_qty={order.get('filled_qty')} "
        f"avg_price={order.get('avg_fill_price') or order.get('average_price')}")
    save_state(state)
    return order


def run_once():
    key = credentials()["api_key"]
    state = load_state()
    now = time.time()
    if now >= DEADLINE:
        log("deadline reached; holding, no more orders")
        return
    account = http_json("/v1/account", key)
    equity = float(account.get("equity") or 0)
    if equity <= 0:
        log(f"equity unavailable: {account.get('equity')}")
        return
    positions = [p for p in http_json("/v1/positions", key).get("items", [])
                 if float(p.get("qty") or 0) > 0]
    # Reconcile: an order whose response was lost to a dropped
    # connection still fills. Anything held is bought, full stop.
    for p in positions:
        if p["symbol"] in BASKET_A + BASKET_B \
                and p["symbol"] not in state["bought"]:
            state["bought"][p["symbol"]] = {"status": "filled (reconciled)",
                                            "filled_qty": p.get("qty")}
            state["last_clip"] = now
            log(f"reconciled held position {p['symbol']} qty={p.get('qty')}")
    save_state(state)
    held = sum(float(p.get("market_value") or 0) for p in positions)
    phase_b = now >= PHASE_B_FROM
    basket = BASKET_B if phase_b else BASKET_A
    clip_frac = CLIP_FRAC_B if phase_b else CLIP_FRAC_A
    log(f"equity={equity:.2f} cash={account.get('cash')} "
        f"positions={len(positions)} held={held:.2f} "
        f"({held / equity:.1%}) phase={'B' if phase_b else 'A'}")
    if held / equity >= MAX_EXPOSURE_FRAC:
        log("exposure cap reached; holding")
        return
    if now - state.get("last_clip", 0) < CLIP_GAP_SEC:
        return
    todo = [s for s in basket if s not in state["bought"]]
    if not todo:
        log("basket complete; holding favourites to settlement")
        return
    listed = tradable_symbols(key)
    todo = [s for s in todo if s in listed]
    if not todo:
        log("remaining basket symbols not tradable right now; waiting")
        return
    symbol = todo[0]
    order = buy_clip(key, state, symbol, equity * clip_frac)
    if str(order.get("status", "")).lower() not in ("rejected", "cancelled"):
        state["bought"][symbol] = {
            "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "status": order.get("status"),
            "filled_qty": order.get("filled_qty"),
        }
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
