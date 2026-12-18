"""
SEGUIMIENTO Y ESTADÍSTICAS (idea del panel "hit rate" de Volume Pressure Plus).
Cada señal se mide contra niveles de 1R, 2R y 3R (1R = distancia entrada-stop).
- Si una vela toca el stop y un nivel a la vez, se cuenta el stop.
- La esperanza descuenta COST_PERCENT (comisiones + deslizamiento, ida y vuelta).
Si no montas un Volume en Railway, signals.json se borra en cada despliegue.
"""
import json
import logging
import time
from typing import Dict, List, Optional

import config
import utils

logger = logging.getLogger(__name__)
LEVELS = (1, 2, 3)
_signals = None


def score_trade(entry: float, stop: float, highs, lows, last_close: float, finished: bool) -> Optional[Dict]:
    """
    Short abierto en `entry` con stop en `stop`. Recorre las velas y devuelve el resultado
    cuando termina (stop, 3R o fin de tiempo); None si sigue abierto. Función pura.
    """
    risk = stop - entry
    if risk <= 0:
        return None
    hits = [False] * len(LEVELS)
    stopped, max_high, min_low = False, entry, entry
    for high, low in zip(highs, lows):
        high, low = float(high), float(low)
        max_high = max(max_high, high)
        if high >= stop:
            stopped = True
            break
        min_low = min(min_low, low)
        for i, k in enumerate(LEVELS):
            if low <= entry - k * risk:
                hits[i] = True
        if hits[-1]:
            break
    if not (stopped or hits[-1] or finished):
        return None
    last_r = (entry - float(last_close)) / risk
    # Nivel alcanzado: +k. Si no, -1 si saltó el stop; si el tiempo se agotó, la ganancia latente
    rs = [float(k) if hits[i] else (-1.0 if stopped else max(-1.0, last_r)) for i, k in enumerate(LEVELS)]
    return {'hits': hits, 'rs': rs, 'cost_r': config.COST_PERCENT / (risk / entry * 100),
            'stopped': stopped, 'last_r': last_r,
            'adverse': max_high / entry - 1, 'favor': 1 - min_low / entry}


def summary_lines(done: List[Dict]) -> List[str]:
    """Por cada nivel: % de señales que llegaron y esperanza en R tras costes."""
    n = len(done)
    lines = []
    for i, k in enumerate(LEVELS):
        wr = sum(d['hits'][i] for d in done) / n
        exp = sum(d['rs'][i] - d['cost_r'] for d in done) / n
        lines.append(f"Salir en {k}R: llegan {wr:.0%}, esperanza {exp:+.2f}R")
    return lines


def _load() -> list:
    global _signals
    if _signals is None:
        try:
            with open(config.SIGNALS_FILE) as f:
                _signals = json.load(f)
        except (OSError, ValueError):
            _signals = []
    return _signals


def _save():
    try:
        with open(config.SIGNALS_FILE, 'w') as f:
            json.dump(_signals, f)
    except OSError as e:
        logger.warning(f"No se pudo guardar {config.SIGNALS_FILE}: {e}")


def add(candidate: dict, plan: dict):
    """Anota una señal recién enviada."""
    if not plan:
        return
    _load().append({'coin': candidate['coin'], 'symbol': candidate['symbol'],
                    't': int(time.time() * 1000), 'entry': candidate['price'],
                    'stop': plan['stop'], 'status': 'open'})
    _save()


def _report(sig: dict) -> str:
    done = [s for s in _load() if 'rs' in s]
    reached = sum(sig['hits'])
    if sig['stopped']:
        title = "❌ Stop tocado" + (f" (antes llegó a {reached}R)" if reached else "")
    elif sig['hits'][-1]:
        title = f"✅ Llegó a {LEVELS[-1]}R"
    else:
        title = f"⏱ {config.TRACK_HOURS:g}h sin resolver: precio a {sig['last_r']:+.2f}R"
    n = len(done)
    stats = "\n".join(f"  • {line}" for line in summary_lines(done))
    note = "\n⚠️ Pocas señales: aún no es concluyente." if n < 30 else ""
    return (f"📋 <b>RESULTADO #{sig['coin']}</b>\n{title}\n"
            f"  • Máxima subida en contra: +{sig['adverse'] * 100:.1f}%\n"
            f"  • Máxima bajada a favor: -{sig['favor'] * 100:.1f}%\n\n"
            f"📈 <b>Acumulado</b> ({n} señal{'es' if n != 1 else ''}, neto de costes):\n{stats}{note}")


def update():
    """Revisa las señales abiertas y avisa de las que terminaron."""
    changed = False
    for sig in _load():
        if sig['status'] != 'open':
            continue
        df = utils.fetch_ohlcv(sig['symbol'], '5m', 300, since=sig['t'])
        if df is None or df.empty:
            continue
        finished = time.time() * 1000 - sig['t'] >= config.TRACK_HOURS * 3_600_000
        result = score_trade(sig['entry'], sig['stop'], df['high'].values, df['low'].values,
                             float(df['close'].iloc[-1]), finished)
        if result:
            sig.update(result, status='closed')
            utils.send_telegram_message(_report(sig))
            changed = True
    if changed:
        _save()
