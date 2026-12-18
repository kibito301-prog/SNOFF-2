"""
BOT 2: VALIDATOR
Confirma agotamiento del pump usando SOLO velas cerradas:
- Caída de volumen tras el clímax
- Mecha superior larga cerca del máximo
- Sobreextensión vs VWAP medida en ATR
- Ruptura del mínimo de la vela anterior
"""
import logging
from typing import Dict

import pandas as pd

import config
import utils

logger = logging.getLogger(__name__)


def _is_rejection(candle: pd.Series, peak: float) -> bool:
    """Mecha superior larga, relevante respecto al rango, y cerca del máximo."""
    rng = candle['high'] - candle['low']
    body = abs(candle['close'] - candle['open'])
    wick = candle['high'] - max(candle['close'], candle['open'])
    return bool(rng > 0 and wick >= config.MIN_WICK_RATIO * body
                and wick >= 0.4 * rng and candle['high'] >= peak * 0.97)


def _is_bearish_engulfing(last: pd.Series, prev: pd.Series, peak: float) -> bool:
    """Vela roja que envuelve a la verde anterior, cerca del máximo."""
    return bool(last['close'] < last['open'] and prev['close'] > prev['open']
                and last['close'] <= prev['open'] and last['open'] >= prev['close']
                and max(last['high'], prev['high']) >= peak * 0.97)


def evaluate(df: pd.DataFrame, price: float, peak: float) -> Dict:
    """Votos sobre velas CERRADAS. Función pura: la usan el bot y el backtest."""
    if len(df) < 20:
        return {'is_valid': False, 'votes': {}, 'affirmative_count': 0,
                'reasons': ["Faltan velas"], 'vwap': None, 'atr': None}

    last, prev = df.iloc[-1], df.iloc[-2]
    atr = float(utils.calculate_atr(df).iloc[-1])
    recent = df.tail(20)
    typical = (recent['high'] + recent['low'] + recent['close']) / 3
    vwap = float((typical * recent['volume']).sum() / recent['volume'].sum())

    # Presión compradora: pico alto en las últimas 6 velas y cruce reciente por debajo de 50
    pressure = utils.buy_pressure(df, config.PRESSURE_PERIOD)
    below = pressure < config.PRESSURE_FLIP
    crossed = bool((below & ~below.shift(1, fill_value=False)).tail(2).any())
    pressure_peak, pressure_now = float(pressure.tail(6).max()), float(pressure.iloc[-1])
    flip = bool(below.iloc[-1] and crossed and pressure_peak >= config.PRESSURE_EXHAUST)

    votes = {
        'volume_fade': bool(last['volume'] < df['volume'].tail(12).max() * config.VOLUME_FADE_RATIO),
        'rejection': _is_rejection(last, peak) or _is_rejection(prev, peak)
                     or _is_bearish_engulfing(last, prev, peak),
        'overextended': bool(atr > 0 and (price - vwap) / atr >= config.MIN_ATR_EXTENSION),
        'breakdown': bool(last['close'] < prev['low']),
        'pressure_flip': flip,
    }
    labels = {
        'volume_fade': "📉 El volumen se desinfla tras el clímax",
        'rejection': "🕯️ Rechazo en el máximo (mecha larga o envolvente bajista)",
        'overextended': f"📊 Precio {(price - vwap) / atr if atr else 0:.1f} ATR sobre el VWAP",
        'breakdown': "🔻 Cierra bajo el mínimo de la vela anterior",
        'pressure_flip': f"⚖️ Presión compradora agotada (pico {pressure_peak:.0f}%, ahora {pressure_now:.0f}%)",
    }
    count = sum(votes.values())
    red = bool(last['close'] < last['open'])
    return {
        'is_valid': bool(count >= config.MIN_VOTES_REQUIRED and (red or not config.REQUIRE_RED_CANDLE)
                         and (flip or not config.REQUIRE_PRESSURE_FLIP)),
        'votes': votes,
        'affirmative_count': count,
        # Sin "<" en los textos: el mensaje de Telegram va en HTML
        'reasons': [labels[k] for k, v in votes.items() if v],
        'vwap': vwap,
        'atr': atr,
        'pressure_peak': pressure_peak,
        'pressure_now': pressure_now,
    }


def validate_candidate(candidate: Dict) -> Dict:
    """Valida si el candidato muestra señales de agotamiento."""
    logger.info(f"Validando {candidate['coin']}...")
    closed = utils.drop_open_candle(candidate['df'], config.CANDLE_TIMEFRAME)
    return {'coin': candidate['coin'],
            **evaluate(closed, candidate['price'], candidate['high_24h'])}
