"""Findet die groessten BTC-Kursbewegungen innerhalb von 60 Minuten (rollendes Fenster, 1-Minuten-Kerzen)."""
import io, json, sys, zipfile, urllib.request
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import numpy as np

SYMBOL = "BTCUSDT"
BASE = "https://data.binance.vision/data/spot"
ENDE = date.today()
START = ENDE.replace(year=ENDE.year - 3)
FENSTER = 60          # Minuten
ABSTAND = 6 * 60      # Ereignisse naeher als 6 h gelten als dasselbe Ereignis
TZ = ZoneInfo("Europe/Zurich")

def lade(url):
    try:
        with urllib.request.urlopen(url, timeout=120) as r:
            z = zipfile.ZipFile(io.BytesIO(r.read()))
    except Exception as e:
        print("fehlt:", url, e, file=sys.stderr); return None
    return np.loadtxt(io.TextIOWrapper(z.open(z.namelist()[0])), delimiter=",", usecols=(0, 2, 3, 4))

teile = []
m = date(START.year, START.month, 1)
heute_monat = date(ENDE.year, ENDE.month, 1)
while m < heute_monat:
    a = lade(f"{BASE}/monthly/klines/{SYMBOL}/1m/{SYMBOL}-1m-{m:%Y-%m}.zip")
    if a is None:  # Monat noch nicht veroeffentlicht -> Tagesdateien
        d = m
        while d.month == m.month:
            b = lade(f"{BASE}/daily/klines/{SYMBOL}/1m/{SYMBOL}-1m-{d}.zip")
            if b is not None: teile.append(b)
            d += timedelta(days=1)
    else:
        teile.append(a)
    m = (m + timedelta(days=32)).replace(day=1)
d = heute_monat
while d < ENDE:
    b = lade(f"{BASE}/daily/klines/{SYMBOL}/1m/{SYMBOL}-1m-{d}.zip")
    if b is not None: teile.append(b)
    d += timedelta(days=1)

k = np.concatenate(teile)
t = k[:, 0]
t = np.where(t > 1e14, t / 1000, t)          # ab 2025 Mikrosekunden
k[:, 0] = t
k = k[np.argsort(k[:, 0])]
k = k[k[:, 0] >= datetime(START.year, START.month, START.day, tzinfo=timezone.utc).timestamp() * 1000]
ts, hoch, tief = k[:, 0], k[:, 1], k[:, 2]
n = len(k)
print("Kerzen:", n, file=sys.stderr)

from numpy.lib.stride_tricks import sliding_window_view as sw
pad_h = np.concatenate([hoch, np.full(FENSTER - 1, np.nan)])
pad_t = np.concatenate([tief, np.full(FENSTER - 1, np.nan)])
pad_ts = np.concatenate([ts, np.full(FENSTER - 1, np.inf)])
anstieg = np.empty(n); fall = np.empty(n); idx_h = np.empty(n, int); idx_t = np.empty(n, int)
for a in range(0, n, 100000):
    b = min(n, a + 100000); r = np.arange(b - a)
    g = sw(pad_ts[a:b + FENSTER - 1], FENSTER) - ts[a:b, None] < FENSTER * 60000
    wh = np.where(g, sw(pad_h[a:b + FENSTER - 1], FENSTER), -np.inf)
    wt = np.where(g, sw(pad_t[a:b + FENSTER - 1], FENSTER), np.inf)
    idx_h[a:b] = np.argmax(wh, axis=1); idx_t[a:b] = np.argmin(wt, axis=1)
    anstieg[a:b] = wh[r, idx_h[a:b]] / tief[a:b] - 1   # Tief am Start -> Hoch danach
    fall[a:b] = wt[r, idx_t[a:b]] / hoch[a:b] - 1      # Hoch am Start -> Tief danach

kand = []
for arr, idx, richtung in ((anstieg, idx_h, "Anstieg"), (fall, idx_t, "Fall")):
    top = np.argsort(-np.abs(arr))[:20000]
    for i in top:
        kand.append((abs(arr[i]), arr[i], int(i), int(i + idx[i]), richtung))
kand.sort(reverse=True)

gewaehlt = []
for betrag, wert, i, j, richtung in kand:
    if any(abs(ts[i] - ts[g[2]]) < ABSTAND * 60000 for g in gewaehlt):
        continue
    gewaehlt.append((betrag, wert, i, j, richtung))
    if len(gewaehlt) == 10: break

def zeit(ms): return datetime.fromtimestamp(ms / 1000, TZ)
erg = []
for rang, (betrag, wert, i, j, richtung) in enumerate(gewaehlt, 1):
    von = tief[i] if richtung == "Anstieg" else hoch[i]
    bis = hoch[j] if richtung == "Anstieg" else tief[j]
    erg.append(dict(rang=rang, richtung=richtung, prozent=round(wert * 100, 2),
                    start=zeit(ts[i]).strftime("%Y-%m-%d %H:%M"), ende=zeit(ts[j]).strftime("%H:%M"),
                    minuten=int((ts[j] - ts[i]) / 60000) + 1, von=round(von), bis=round(bis)))
# Zusatz: wie oft gab es Bewegungen ueber x % (je Ereignis einmal gezaehlt)
def zaehle(schwelle):
    c, letzt = 0, -1e18
    big = np.where(np.maximum(anstieg, -fall) >= schwelle)[0]
    for i in big:
        if ts[i] - letzt >= ABSTAND * 60000: c += 1; letzt = ts[i]
    return c
out = dict(zeitraum=f"{START} bis {ENDE}", kerzen=n, top10=erg,
           anzahl_ueber={f"{s}%": zaehle(s / 100) for s in (2, 3, 4, 5)})
json.dump(out, open("analyse/ergebnis.json", "w"), ensure_ascii=False, indent=1)
print(json.dumps(out, ensure_ascii=False, indent=1))
