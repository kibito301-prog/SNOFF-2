"""
SEGUIMIENTO: registra cada señal enviada y avisa por Telegram de cómo termina
(objetivo, stop o TRACK_HOURS), con el resultado acumulado en múltiplos de R.
1R = lo arriesgado hasta el stop. No incluye comisiones ni deslizamiento.
Si no montas un Volume en Railway, el archivo se borra en cada despliegue.
"""
import json
import logging
import time

import config
import utils

logger = logging.getLogger(__name__)
_signals = None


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
    _load().append({
        'coin': candidate['coin'], 'symbol': candidate['symbol'],
        't': int(time.time() * 1000), 'entry': candidate['price'],
        'stop': plan['stop'], 'target': plan['targets'][0][1],
        'max_high': candidate['price'], 'status': 'open', 'r': None,
    })
    _save()


def _resolve(sig: dict):
    """(estado, R) si la señal ya terminó; None si sigue abierta. Si toca stop y objetivo a la vez, cuenta el stop."""
    df = utils.fetch_ohlcv(sig['symbol'], '5m', 300, since=sig['t'])
    if df is None or df.empty:
        return None
    risk = sig['stop'] - sig['entry']
    for high, low in zip(df['high'], df['low']):
        sig['max_high'] = max(sig['max_high'], float(high))
        if high >= sig['stop']:
            return 'stop', -1.0
        if low <= sig['target']:
            return 'target', (sig['entry'] - sig['target']) / risk
    if time.time() * 1000 - sig['t'] >= config.TRACK_HOURS * 3_600_000:
        return 'timeout', (sig['entry'] - float(df['close'].iloc[-1])) / risk
    return None


def _report(sig: dict) -> str:
    done = [s for s in _load() if s['status'] != 'open']
    wins = sum(s['r'] > 0 for s in done)
    title = {'target': "✅ Objetivo alcanzado", 'stop': "❌ Stop tocado",
             'timeout': f"⏱ {config.TRACK_HOURS:g}h sin resolver"}[sig['status']]
    return (f"📋 <b>RESULTADO #{sig['coin']}</b>\n"
            f"{title}: <b>{sig['r']:+.2f}R</b>\n"
            f"  • Máxima subida en contra: +{(sig['max_high'] / sig['entry'] - 1) * 100:.1f}%\n\n"
            f"📈 <b>Acumulado</b>: {len(done)} señales, {wins / len(done):.0%} ganadoras, "
            f"<b>{sum(s['r'] for s in done):+.1f}R</b>")


def update():
    """Revisa las señales abiertas y avisa de las que terminaron."""
    changed = False
    for sig in _load():
        if sig['status'] != 'open':
            continue
        result = _resolve(sig)
        if result:
            sig['status'], sig['r'] = result
            utils.send_telegram_message(_report(sig))
            changed = True
    if changed:
        _save()
