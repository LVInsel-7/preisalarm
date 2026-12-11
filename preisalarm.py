#!/usr/bin/env python3
"""Preiswächter: prüft MEXC-Kurse und sendet eine Push-Nachricht über ntfy.

Die Alarme stehen in alarme.txt (eine Regel pro Zeile), z. B.:

    BTCUSDT: +0.5% in 10min
    ETHUSDT: -2% in 30min
    SOLUSDT: ±5% in 60min
    ETHUSDT: unter 1450
    BTCUSDT: über 100000
    BTCUSDT: zwischen 90000 und 92000

Zeilen, die mit # beginnen, werden ignoriert.
"""
import base64
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

MEXC = "https://api.mexc.com/api/v3/klines"
STATE_FILE = os.environ.get("STATE_FILE", "state.json")
# Wie weit zurück geschaut wird, falls GitHub sich verspätet (Minuten).
# Ältere Ereignisse werden nicht mehr gemeldet, weil sie nicht mehr nützlich sind.
MAX_LOOKBACK = 30

NUM = r"([0-9]+(?:[.,][0-9]+)?)"
RE_MOVE = re.compile(r"^([+\-±]|\+/-)?\s*" + NUM + r"\s*%\s*in\s*([0-9]+)\s*(?:min|minuten|m)?$", re.I)
RE_BELOW = re.compile(r"^(?:unter|<)\s*" + NUM + r"$", re.I)
RE_ABOVE = re.compile(r"^(?:über|ueber|>)\s*" + NUM + r"$", re.I)
RE_BETWEEN = re.compile(r"^(?:zwischen\s*)?" + NUM + r"\s*(?:und|bis|-)\s*" + NUM + r"$", re.I)


def num(s):
    return float(s.replace(",", "."))


def parse_rules(text):
    rules, errors = [], []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if ":" not in line:
            errors.append(line)
            continue
        symbol, cond = line.split(":", 1)
        symbol = symbol.strip().upper().replace("/", "")
        cond = cond.replace("'", "").replace("’", "").strip().rstrip(".-").strip()
        cond = re.sub(r"^(?:bewegung|zone|preiszone|kurs|preis)\s*:?\s*", "", cond, flags=re.I)
        cond = re.sub(r"\s*(?:usdt?|\$|chf|eur)\b", "", cond, flags=re.I)
        rule = {"symbol": symbol, "text": line}
        if m := RE_MOVE.match(cond):
            sign = m.group(1) or "±"
            rule.update(kind="move", direction={"+": 1, "-": -1}.get(sign, 0),
                        pct=num(m.group(2)), minutes=int(m.group(3)))
        elif m := RE_BELOW.match(cond):
            rule.update(kind="zone", low=None, high=num(m.group(1)))
        elif m := RE_ABOVE.match(cond):
            rule.update(kind="zone", low=num(m.group(1)), high=None)
        elif m := RE_BETWEEN.match(cond):
            a, b = sorted((num(m.group(1)), num(m.group(2))))
            rule.update(kind="zone", low=a, high=b)
        else:
            errors.append(line)
            continue
        rule["id"] = re.sub(r"\s+", " ", line.upper())
        rules.append(rule)
    return rules, errors


def fetch_klines(symbol, limit):
    url = MEXC + "?" + urllib.parse.urlencode({"symbol": symbol, "interval": "1m", "limit": limit})
    req = urllib.request.Request(url, headers={"User-Agent": "preisalarm/1.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        data = json.load(r)
    # [openTime, open, high, low, close, volume, closeTime, quoteVolume]
    return [{"t": int(k[0]), "o": float(k[1]), "h": float(k[2]), "l": float(k[3]), "c": float(k[4])} for k in data]


def fmt(p):
    if p >= 100:
        return f"{p:,.2f}".replace(",", "'")
    return f"{p:.6g}"


def check_move(rule, candles, st, now_ms):
    """Prüft jedes 10-Min-Fenster (o. ä.), das seit dem letzten Lauf abgeschlossen wurde."""
    n = rule["minutes"]
    last = max(st.get("last_t", 0), now_ms - (MAX_LOOKBACK + 1) * 60_000)
    cooldown_until = st.get("cooldown_until", 0)
    hit = None
    for i in range(n, len(candles)):
        c = candles[i]
        if c["t"] <= last or c["t"] < cooldown_until:
            continue
        start = candles[i - n]["c"]
        change = (c["c"] / start - 1) * 100
        ok = (rule["direction"] >= 0 and change >= rule["pct"]) or \
             (rule["direction"] <= 0 and change <= -rule["pct"])
        if ok:
            hit = (change, c)
            cooldown_until = c["t"] + n * 60_000  # pro Bewegung nur einmal melden
    if candles:
        st["last_t"] = candles[-1]["t"]
    st["cooldown_until"] = cooldown_until
    if hit:
        change, c = hit
        mins_ago = max(0, round((now_ms - c["t"]) / 60_000) - 1)
        when = "gerade eben" if mins_ago <= 1 else f"vor {mins_ago} Min."
        return (f"{rule['symbol']} {change:+.2f}% in {n} Min.",
                f"Kurs {fmt(c['c'])} ({when}), jetzt {fmt(candles[-1]['c'])}. Regel: {rule['text']}")
    return None


def in_zone(rule, low, high):
    lo_ok = rule["low"] is None or high >= rule["low"]
    hi_ok = rule["high"] is None or low <= rule["high"]
    return lo_ok and hi_ok


def check_zone(rule, candles, st, now_ms):
    last = max(st.get("last_t", 0), now_ms - (MAX_LOOKBACK + 1) * 60_000)
    new = [c for c in candles if c["t"] > last] or candles[-1:]
    touched = any(in_zone(rule, c["l"], c["h"]) for c in new)
    was_inside = st.get("inside", False)
    price = candles[-1]["c"]
    st["inside"] = in_zone(rule, price, price)
    st["last_t"] = candles[-1]["t"]
    if touched and not was_inside:
        if rule["low"] is None:
            zone = f"unter {fmt(rule['high'])}"
        elif rule["high"] is None:
            zone = f"über {fmt(rule['low'])}"
        else:
            zone = f"{fmt(rule['low'])} bis {fmt(rule['high'])}"
        return (f"{rule['symbol']} in Zielzone ({zone})",
                f"Zone erreicht, aktueller Kurs {fmt(price)}. Regel: {rule['text']}")
    return None


def notify(topic, title, message, server, kind):
    # Titel als RFC 2047 kodiert, damit Umlaute und Emojis ankommen (von ntfy unterstützt)
    # Farbe wie in der App: grün = Preiszone, blau = Prozent-Bewegung
    tags = "green_circle" if kind == "zone" else "large_blue_circle"
    enc_title = "=?UTF-8?B?" + base64.b64encode(title.encode("utf-8")).decode() + "?="
    req = urllib.request.Request(
        f"{server.rstrip('/')}/{topic}", data=message.encode("utf-8"), method="POST",
        headers={"Title": enc_title, "Priority": "high", "Tags": tags})
    urllib.request.urlopen(req, timeout=20).read()


def main():
    rules_text = os.environ.get("ALARME", "").strip()
    if not rules_text and os.path.exists("alarme.txt"):
        with open("alarme.txt", encoding="utf-8") as f:
            rules_text = f.read()
    topic = os.environ.get("NTFY_TOPIC", "")
    server = os.environ.get("NTFY_SERVER", "https://ntfy.sh")
    dry = os.environ.get("DRY_RUN") == "1"
    if not topic and not dry:
        sys.exit("NTFY_TOPIC fehlt.")
    rules, errors = parse_rules(rules_text)
    for e in errors:
        print(f"WARNUNG: Regel nicht verstanden: {e!r}")
    if not rules:
        print("Keine Alarme eingetragen.")
        return

    try:
        with open(STATE_FILE) as f:
            state = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        state = {}

    now_ms = int(time.time() * 1000)
    need = {}
    for r in rules:
        need[r["symbol"]] = max(need.get(r["symbol"], 0), (r.get("minutes") or 0) + MAX_LOOKBACK)

    candles_by_symbol = {}
    for sym, limit in need.items():
        try:
            ks = fetch_klines(sym, min(limit + 1, 500))
            # Laufende (noch nicht abgeschlossene) Minute weglassen
            candles_by_symbol[sym] = [k for k in ks if k["t"] + 60_000 <= now_ms] or ks
            print(f"{sym}: {len(ks)} Kerzen, letzter Kurs {fmt(ks[-1]['c'])}")
        except Exception as ex:  # noqa: BLE001
            print(f"FEHLER beim Abruf von {sym}: {ex}")

    new_state = {}
    for r in rules:
        candles = candles_by_symbol.get(r["symbol"])
        st = dict(state.get(r["id"], {}))
        if candles:
            res = check_move(r, candles, st, now_ms) if r["kind"] == "move" else check_zone(r, candles, st, now_ms)
            if res:
                title, msg = res
                print(f"ALARM: {title} | {msg}")
                if not dry:
                    notify(topic, title, msg, server, r["kind"])
        new_state[r["id"]] = st

    with open(STATE_FILE, "w") as f:
        json.dump(new_state, f, indent=1)


if __name__ == "__main__":
    main()
