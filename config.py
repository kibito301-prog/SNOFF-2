"""
Configuración centralizada del sistema.
Carga variables de entorno y define parámetros de la estrategia.
"""
import os
from dotenv import load_dotenv

load_dotenv()

# Huella de versión: se imprime al arrancar para detectar despliegues con archivos mezclados
CODE_VERSION = "sosnoff-bots-bingx v1.4.0"


def _env(name: str, default: str = "") -> str:
    """Lee una variable de entorno sin espacios ni comillas sobrantes (Railway Raw Editor)."""
    value = os.getenv(name, default).strip().strip('"').strip("'").strip()
    return value or default


# ═══════════════════════════════════════════════════════
# CREDENCIALES
# ═══════════════════════════════════════════════════════
BINGX_API_KEY = _env("BINGX_API_KEY")
BINGX_API_SECRET = _env("BINGX_API_SECRET")
TELEGRAM_BOT_TOKEN = _env("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = _env("TELEGRAM_CHAT_ID")

# ═══════════════════════════════════════════════════════
# GESTIÓN DE RIESGO (Filosofía Sosnoff)
# ═══════════════════════════════════════════════════════
TOTAL_CAPITAL_USDT = float(_env("TOTAL_CAPITAL_USDT", "1000"))
RISK_PER_TRADE_PERCENT = float(_env("RISK_PER_TRADE_PERCENT", "2.0"))
MAX_LEVERAGE = int(float(_env("MAX_LEVERAGE", "3")))

# ═══════════════════════════════════════════════════════
# UMBRALES DE DETECCIÓN
# ═══════════════════════════════════════════════════════
PUMP_THRESHOLD_PERCENT = float(_env("PUMP_THRESHOLD_PERCENT", "20.0"))
RSI_OVERBOUGHT = float(_env("RSI_OVERBOUGHT", "75"))
MIN_VOLUME_24H_USDT = float(_env("MIN_VOLUME_24H_USDT", "100000"))

# ═══════════════════════════════════════════════════════
# LISTA DE MONEDAS
# ═══════════════════════════════════════════════════════
WATCHLIST_RAW = _env("WATCHLIST", "BROKU,FRAX,GATO,POWER,MONTRA,FLOAT,ZESTU")
WATCHLIST = [coin.strip().upper() for coin in WATCHLIST_RAW.split(",") if coin.strip()]

# ═══════════════════════════════════════════════════════
# INTERVALOS Y TIMING
# ═══════════════════════════════════════════════════════
SCAN_INTERVAL_SECONDS = 300      # Cada cuánto escanear (5 min)
CANDLE_TIMEFRAME = "1h"          # Temporalidad para análisis
LOOKBACK_CANDLES = 100           # Velas hacia atrás (margen para RSI/ATR)
SIGNAL_COOLDOWN_HOURS = float(_env("SIGNAL_COOLDOWN_HOURS", "6"))  # Anti-spam: 1 señal por moneda cada N horas

# ═══════════════════════════════════════════════════════
# VALIDACIÓN (Bot 2)
# ═══════════════════════════════════════════════════════
MIN_WICK_RATIO = 1.5             # Mecha superior debe ser 1.5x el cuerpo
VOLUME_DIVERGENCE_LOOKBACK = 5   # Velas para comparar divergencia
OI_DROP_THRESHOLD_PERCENT = 10   # Caída mínima de OI para confirmar

# ═══════════════════════════════════════════════════════
# SISTEMA DE VOTACIÓN
# ═══════════════════════════════════════════════════════
MIN_VOTES_REQUIRED = int(_env("MIN_VOTES_REQUIRED", "2"))  # De 4 votos del Bot 2
REQUIRE_RED_CANDLE = _env("REQUIRE_RED_CANDLE", "true").lower() == "true"  # No shortear con la última vela verde
VOLUME_FADE_RATIO = 0.5          # Volumen < 50% del pico de las últimas 12 velas
MIN_ATR_EXTENSION = 2.0          # Precio a N ATR por encima del VWAP

# ═══════════════════════════════════════════════════════
# UNIVERSO Y MEMORIA DEL PUMP
# ═══════════════════════════════════════════════════════
SCAN_ALL_MARKETS = _env("SCAN_ALL_MARKETS", "true").lower() == "true"
EXCLUDE = {c.strip().upper() for c in _env("EXCLUDE").split(",") if c.strip()}
REQUESTS_PER_SECOND = float(_env("REQUESTS_PER_SECOND", "8"))   # Margen bajo el límite de BingX
SCAN_WORKERS = 8                 # Descargas en paralelo
PUMP_WINDOW_HOURS = int(_env("PUMP_WINDOW_HOURS", "6"))        # El pump sigue "vivo" N horas
MAX_RETRACE_PERCENT = float(_env("MAX_RETRACE_PERCENT", "30"))  # Si ya devolvió más, llegamos tarde
BTC_CONTEXT = _env("BTC_CONTEXT", "true").lower() == "true"

# ═══════════════════════════════════════════════════════
# FILTROS EXTRA Y SEGUIMIENTO (v1.3)
# ═══════════════════════════════════════════════════════
MIN_RR = float(_env("MIN_RR", "1.0"))                              # Recorrido al objetivo / riesgo hasta el stop
MIN_FUNDING_PERCENT = float(_env("MIN_FUNDING_PERCENT", "-0.3"))   # Funding más negativo = shorts saturados
TRACK_SIGNALS = _env("TRACK_SIGNALS", "true").lower() == "true"
TRACK_HOURS = float(_env("TRACK_HOURS", "24"))
SIGNALS_FILE = _env("SIGNALS_FILE", "signals.json")

# ═══════════════════════════════════════════════════════
# PRESIÓN DE VOLUMEN Y STOP (v1.4, ideas de Volume Pressure Plus)
# ═══════════════════════════════════════════════════════
PRESSURE_PERIOD = 8              # Velas para repartir el volumen entre compra y venta
PRESSURE_EXHAUST = 58.0          # La presión compradora llegó a este % en las últimas 6 velas...
PRESSURE_FLIP = 50.0             # ...y ahora cruzó por debajo de este %
REQUIRE_PRESSURE_FLIP = _env("REQUIRE_PRESSURE_FLIP", "false").lower() == "true"
STOP_ATR_BUFFER = float(_env("STOP_ATR_BUFFER", "1.0"))   # Stop = máximo + N ATR (mínimo 2%)
MAX_STOP_ATR = float(_env("MAX_STOP_ATR", "4.0"))         # Descarta si el stop queda a más de N ATR
COST_PERCENT = float(_env("COST_PERCENT", "0.2"))         # Comisiones + deslizamiento, ida y vuelta
