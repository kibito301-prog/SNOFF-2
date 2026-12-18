"""
Backtest de las señales con velas 1h de BingX. No envía nada ni opera.

  python backtest.py --days 30             reglas actuales
  python backtest.py --days 30 --old       reglas v1.0 (aproximadas: solo velas cerradas)
  python backtest.py --days 30 --compare   variantes de parámetros sobre los mismos datos
  python backtest.py --coins GATO,FRAX

Límites: solo monedas que HOY siguen listadas (sesgo de supervivencia), filtradas por el
volumen actual, sin funding. Con pocas señales el resultado no es concluyente, y probar
muchas variantes sobre los mismos datos favorece el sobreajuste.
"""
import argparse
import logging

import config
import utils
import tracker
import bot_scanner
import bot_validator
import bot_signal

WARMUP = 100
HOLD_HOURS = 24

# Una variación cada vez sobre la configuración actual
VARIANTS = [
    ("base", {}),
    ("exige giro de presión", {'REQUIRE_PRESSURE_FLIP': True}),
    ("3 votos", {'MIN_VOTES_REQUIRED': 3}),
    ("1 voto", {'MIN_VOTES_REQUIRED': 1}),
    ("sin exigir vela roja", {'REQUIRE_RED_CANDLE': False}),
    ("stop +0.5 ATR", {'STOP_ATR_BUFFER': 0.5}),
    ("stop +2 ATR", {'STOP_ATR_BUFFER': 2.0}),
    ("tope de stop 3 ATR", {'MAX_STOP_ATR': 3.0}),
    ("sin tope de stop", {'MAX_STOP_ATR': 99.0}),
    ("recorrido/riesgo 1.5", {'MIN_RR': 1.5}),
    ("sin filtro recorrido/riesgo", {'MIN_RR': 0.0}),
    ("pump desde 15%", {'PUMP_THRESHOLD_PERCENT': 15.0}),
    ("pump desde 30%", {'PUMP_THRESHOLD_PERCENT': 30.0}),
    ("RSI pico 70", {'RSI_OVERBOUGHT': 70.0}),
]


def signal_new(w):
    pump = bot_scanner.detect_pump(w)
    if not pump:
        return None
    val = bot_validator.evaluate(w, pump['price'], pump['high_24h'])
    if not val['is_valid']:
        return None
    plan = bot_signal.build_trade_plan(pump, val)
    return plan and plan['stop']


def signal_old(w):
    price = float(w['close'].iloc[-1])
    change = utils.calculate_price_change_percent(w, 24)
    if not (change >= config.PUMP_THRESHOLD_PERCENT
            and utils.calculate_rsi(w).iloc[-1] >= config.RSI_OVERBOUGHT
            and (w['volume'] * w['close']).tail(24).sum() >= config.MIN_VOLUME_24H_USDT):
        return None
    r = w.tail(20)
    vwap = (r['volume'] * (r['high'] + r['low'] + r['close']) / 3).sum() / r['volume'].sum()
    votes = (utils.detect_volume_divergence(r, config.VOLUME_DIVERGENCE_LOOKBACK),
             utils.detect_long_upper_wick(r, config.MIN_WICK_RATIO),
             (price - vwap) / r['close'].std() > 2.0)
    return w['high'].tail(24).max() * 1.02 if sum(votes) >= 2 else None


def simulate(df, rule):
    """Recorre el histórico de una moneda y devuelve un resultado por señal."""
    results, next_ok = [], 0
    hot = (df['close'].pct_change(24) * 100).rolling(config.PUMP_WINDOW_HOURS, min_periods=1).max()
    for i in range(WARMUP - 1, len(df) - HOLD_HOURS):
        if i < next_ok or not hot.iloc[i] >= config.PUMP_THRESHOLD_PERCENT:
            continue
        stop = rule(df.iloc[i - WARMUP + 1:i + 1])
        if not stop:
            continue
        future = df.iloc[i + 1:i + 1 + HOLD_HOURS]
        res = tracker.score_trade(float(df['close'].iloc[i]), stop, future['high'].values,
                                  future['low'].values, float(future['close'].iloc[-1]), True)
        if res:
            results.append(res)
            next_ok = i + int(config.SIGNAL_COOLDOWN_HOURS)
    return results


def run_variant(datasets, rule, overrides):
    saved = {k: getattr(config, k) for k in overrides}
    try:
        for k, v in overrides.items():
            setattr(config, k, v)
        return [r for df in datasets for r in simulate(df, rule)]
    finally:
        for k, v in saved.items():
            setattr(config, k, v)


def table_row(name, results, days):
    n = len(results)
    if not n:
        return f"{name:<28} sin señales"
    cells = " | ".join(
        f"{k}R {sum(r['hits'][i] for r in results) / n:>4.0%} E{sum(r['rs'][i] - r['cost_r'] for r in results) / n:+.2f}"
        for i, k in enumerate(tracker.LEVELS))
    return f"{name:<28} {n:>4} ({n / days:>4.1f}/día) | {cells}"


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--days', type=int, default=30)
    p.add_argument('--coins', help="lista separada por comas")
    p.add_argument('--old', action='store_true')
    p.add_argument('--compare', action='store_true')
    args = p.parse_args()
    logging.getLogger().setLevel(logging.WARNING)

    if args.coins:
        symbols = [utils.format_symbol(c.strip()) for c in args.coins.split(',')]
    else:
        tickers = utils.get_exchange().fetch_tickers()
        symbols = [s for s, t in tickers.items() if utils.is_crypto_perp(s)
                   and (t.get('quoteVolume') or 0) >= config.MIN_VOLUME_24H_USDT]

    days = min(args.days, 54)  # BingX devuelve como máximo 1440 velas
    limit = WARMUP + days * 24 + HOLD_HOURS
    datasets = []
    for n, symbol in enumerate(symbols, 1):
        print(f"\r{n}/{len(symbols)} {symbol:<30}", end='', flush=True)
        df = utils.fetch_ohlcv(symbol, '1h', limit)
        if df is not None and len(df) > WARMUP + HOLD_HOURS:
            datasets.append(utils.drop_open_candle(df, '1h'))
    print(f"\n\n{len(datasets)} monedas | {days} días | costes {config.COST_PERCENT}% ida y vuelta\n")

    if args.compare:
        print("E = esperanza por señal en R, tras costes (1R = lo arriesgado hasta el stop)")
        for name, overrides in VARIANTS:
            print(table_row(name, run_variant(datasets, signal_new, overrides), days))
        print("\nOjo: con menos de ~30 señales por fila, la diferencia entre filas es ruido.")
        return

    results = run_variant(datasets, signal_old if args.old else signal_new, {})
    print(f"Reglas: {'v1.0' if args.old else 'actuales'}")
    if not results:
        print("Sin señales.")
        return
    n = len(results)
    print(f"Señales: {n} ({n / days:.1f} al día)")
    for line in tracker.summary_lines(results):
        print(line)
    for level in (0.2, 0.5, 1.0):
        print(f"Sin stop, subieron más de {level:.0%} en contra en {HOLD_HOURS}h: "
              f"{sum(r['adverse'] > level for r in results) / n:.0%}")


if __name__ == '__main__':
    main()
