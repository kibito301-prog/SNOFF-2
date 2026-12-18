"""
BOT 3: SIGNAL AGGREGATOR
Recibe candidatos validados, calcula tamaño de posición estilo Sosnoff,
y envía señal detallada a Telegram.
"""
import logging
from datetime import datetime
from typing import Dict, Optional
import config
import utils

logger = logging.getLogger(__name__)


def build_trade_plan(candidate: Dict, validation: Dict) -> Optional[Dict]:
    """Stop, objetivos y niveles R. Devuelve None si la operación no cumple los filtros de riesgo."""
    price = candidate['price']
    peak = candidate['high_24h']
    atr = validation.get('atr') or 0
    # Stop: máximo + STOP_ATR_BUFFER ATR (mínimo 2%). Más volatilidad = stop más lejos = menos tamaño
    stop = peak + max(config.STOP_ATR_BUFFER * atr, peak * 0.02)
    risk = stop - price
    if risk <= 0 or (atr > 0 and risk > config.MAX_STOP_ATR * atr):
        return None

    targets = [("50% del pump", (peak + candidate['base_price']) / 2)]
    vwap = validation.get('vwap')
    if vwap:
        targets.append(("VWAP", vwap))
    targets = sorted([t for t in targets if t[1] < price], key=lambda t: -t[1])
    if not targets or (price - targets[0][1]) / risk < config.MIN_RR:
        return None
    r_levels = [(k, price - k * risk) for k in (1, 2, 3) if price - k * risk > 0]
    return {'stop': stop, 'targets': targets, 'r_levels': r_levels}


def build_signal_message(candidate: Dict, validation: Dict, plan: Dict,
                         funding: Optional[float] = None, btc: Optional[str] = None) -> str:
    """
    Construye el mensaje HTML detallado para Telegram.
    """
    coin = candidate['coin']
    price = candidate['price']
    pump_pct = candidate['price_change_24h']
    rsi = candidate['rsi']

    high_24h = candidate['high_24h']
    stop_price = plan['stop']

    # Tamaño de posición (Sosnoff: 1-2% del capital)
    pos = utils.calculate_position_size(price, stop_price)

    # Risk/Reward sobre el objetivo más cercano
    risk_pct = ((stop_price - price) / price) * 100
    target_lines = "\n".join(
        f"  • Target {i} ({name}): <code>${value:.8f}</code> (+{(price - value) / price * 100:.2f}%)"
        for i, (name, value) in enumerate(plan['targets'], 1))
    rr_ratio = ((price - plan['targets'][0][1]) / price * 100) / risk_pct

    # Funding: negativo significa que los shorts pagan y hay muchos (riesgo de squeeze)
    if funding is None:
        funding_line = ""
    else:
        warn = " ⚠️ los shorts pagan: riesgo de squeeze" if funding < 0 else " (a favor del short)"
        funding_line = f"\n  • Funding: <b>{funding:+.4f}%</b>{warn}"
    btc_line = f"\n  • BTC: {btc}" if btc else ""
    p_peak, p_now = validation.get('pressure_peak'), validation.get('pressure_now')
    pressure_line = (f"\n  • Presión compradora: pico {p_peak:.0f}% → ahora {p_now:.0f}%"
                     if p_peak is not None and p_peak == p_peak and p_now == p_now else "")
    r_line = " · ".join(f"{k}R <code>${v:.8f}</code>" for k, v in plan['r_levels'])

    # Timestamp
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")

    # Construir razones
    reasons_text = "\n".join([f"  • {r}" for r in validation.get('reasons', [])])

    # Aviso si el tope de apalancamiento recortó el tamaño
    capped_note = "\n  ⚠️ Tamaño recortado por el tope de apalancamiento" if pos.get('capped') else ""

    message = f"""
🚨 <b>SEÑAL SOSNOFF — FADE THE PUMP</b> 🚨

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
<b>🪙 Moneda:</b> #{coin}/USDT (Perpetuo)
<b>📅 Fecha:</b> {now}
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

📊 <b>CONTEXTO DEL PUMP</b>
  • Precio actual: <code>${price:.8f}</code>
  • Subida 24h (pico reciente): <b>+{pump_pct:.1f}%</b> 🔥
  • RSI (14): <b>{rsi:.1f}</b> (pico reciente {candidate["rsi_peak"]:.1f})
  • Máximo 24h: <code>${high_24h:.8f}</code>{pressure_line}{funding_line}{btc_line}

✅ <b>VALIDACIÓN (Bot 2)</b>
  • Votos afirmativos: <b>{validation['affirmative_count']}/{len(validation['votes'])}</b>
{reasons_text}

💰 <b>OPERACIÓN SUGERIDA (SHORT)</b>
  • Entrada: <code>${price:.8f}</code>
  • Stop Loss: <code>${stop_price:.8f}</code> ({risk_pct:.2f}% en contra)
{target_lines}
  • Niveles R (1R = riesgo hasta el stop): {r_line}
  • Risk/Reward: <b>1:{rr_ratio:.2f}</b>

🎯 <b>TAMAÑO DE POSICIÓN (Sosnoff)</b>
  • Capital total: ${config.TOTAL_CAPITAL_USDT:,.2f}
  • Riesgo por trade: {config.RISK_PER_TRADE_PERCENT}% = <b>${pos['risk_usdt']:,.2f}</b>
  • Tamaño sugerido: <code>{pos['size']:.6f} {coin}</code>
  • Nocional: ${pos['notional']:,.2f}
  • Apalancamiento máx: <b>{pos['leverage']:.1f}x</b>{capped_note}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
⚠️ <b>RECORDATORIOS SOSNOFF</b>
  ❌ NO uses stop-loss automático (scam wicks)
  ✅ Cierra 50% en el Target 1
  ✅ Si rompe máximo con volumen → cierra manual
  ✅ Tu única protección es el TAMAÑO pequeño
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

<i>Este bot NO es consejo financiero. Opera bajo tu propio riesgo.</i>
"""
    return message.strip()


def process_signal(candidate: Dict, validation: Dict) -> bool:
    """
    Procesa una señal validada y la envía a Telegram.
    """
    try:
        plan = build_trade_plan(candidate, validation)
        if plan is None:
            logger.info(f"{candidate['coin']}: descartada, sin objetivo válido o recorrido/riesgo menor que {config.MIN_RR:g}")
            return False
        funding = utils.fetch_funding_percent(candidate['symbol'])
        if funding is not None and funding <= config.MIN_FUNDING_PERCENT:
            logger.info(f"{candidate['coin']}: descartada, funding {funding:+.3f}% (shorts saturados)")
            return False
        btc = utils.fetch_btc_context() if config.BTC_CONTEXT else None
        message = build_signal_message(candidate, validation, plan, funding, btc)
        success = utils.send_telegram_message(message)

        if success:
            logger.info(f"✅ Señal de {candidate['coin']} enviada a Telegram")
        else:
            logger.error(f"❌ Error enviando señal de {candidate['coin']}")

        return success
    except Exception as e:
        logger.error(f"Error procesando señal: {e}")
        return False


def send_startup_message():
    """Mensaje de inicio al arrancar el bot."""
    try:
        missing = utils.missing_symbols(config.WATCHLIST)
    except Exception as e:
        logger.warning(f"No se pudo comprobar la watchlist: {e}")
        missing = []
    universe = "solo watchlist"
    if config.SCAN_ALL_MARKETS:
        try:
            universe = f"todas las cripto de BingX ({len(utils.list_all_coins())} monedas)"
        except Exception as e:
            logger.warning(f"No se pudo contar las monedas: {e}")
            universe = "todas las cripto de BingX"
    missing_line = f"\n  ⚠️ Sin perpetuo en BingX: {', '.join(missing)}" if missing else ""
    msg = f"""
🤖 <b>Comité de Bots Sosnoff — ONLINE</b>

✅ Bot 1 (Scanner): Activo
✅ Bot 2 (Validator): Activo
✅ Bot 3 (Signal): Activo

📋 <b>Configuración:</b>
  • Versión: {config.CODE_VERSION}
  • Universo: {universe}
  • Watchlist: {', '.join(config.WATCHLIST)}{missing_line}
  • Umbral pump: {config.PUMP_THRESHOLD_PERCENT}%
  • RSI sobrecompra: {config.RSI_OVERBOUGHT}
  • Capital: ${config.TOTAL_CAPITAL_USDT:,.2f}
  • Riesgo/trade: {config.RISK_PER_TRADE_PERCENT}%
  • Intervalo escaneo: {config.SCAN_INTERVAL_SECONDS}s

🔍 Esperando pumps extremos...
"""
    utils.send_telegram_message(msg.strip())
