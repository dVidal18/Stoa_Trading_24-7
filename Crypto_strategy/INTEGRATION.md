# Integración en Stoa Trading Bot — Crypto Trend Pullback v1

## Archivos que se agregan (no modifican nada existente)

```
Stoa_trading_24/
├── crypto_config.py          ← NUEVO
├── crypto_data.py            ← NUEVO
├── crypto_regime.py          ← REEMPLAZA el existente (renombrar viejo)
├── crypto_signals.py         ← NUEVO
├── crypto_risk_manager.py    ← NUEVO
├── crypto_logger.py          ← NUEVO
├── crypto_strategy.py        ← NUEVO (orquestador principal)
├── btc_context_filter.py     ← NUEVO
└── tests/
    └── test_crypto_strategy.py  ← NUEVO
```

## Paso 1 — Renombrar el crypto_regime.py existente

El bot actual tiene un `crypto_regime.py` que solo se usa desde `main_scheduler.py`
en el bloque `if market == "crypto"` de `run_cycle()`. Ese bloque va a quedar
desactivado, así que el archivo existente ya no se necesita.

```bash
cd Stoa_trading_24
mv crypto_regime.py crypto_regime_old.py
```

Luego copiar el nuevo `crypto_regime.py` aquí.

## Paso 2 — Copiar los nuevos archivos

```bash
cp crypto_config.py         Stoa_trading_24/
cp crypto_data.py           Stoa_trading_24/
cp crypto_regime.py         Stoa_trading_24/
cp crypto_signals.py        Stoa_trading_24/
cp crypto_risk_manager.py   Stoa_trading_24/
cp crypto_logger.py         Stoa_trading_24/
cp crypto_strategy.py       Stoa_trading_24/
cp btc_context_filter.py    Stoa_trading_24/
cp tests/test_crypto_strategy.py  Stoa_trading_24/tests/
```

## Paso 3 — Modificar main_scheduler.py (2 cambios mínimos)

### Cambio 3a — Registrar el nuevo ciclo en el scheduler

Al final de `main_scheduler.py`, en el bloque donde se registran los jobs,
agregar DESPUÉS del job `cycle_crypto` existente:

```python
# ── Nuevo ciclo crypto v1 (estrategia separada) ─────────────────────────────
from crypto_strategy import run_crypto_cycle as _run_crypto_v1
from crypto_config import CRYPTO_CYCLE_INTERVAL_MIN

scheduler.add_job(
    _run_crypto_v1, "interval",
    minutes=CRYPTO_CYCLE_INTERVAL_MIN,
    id="cycle_crypto_v1",
    name="Crypto Strategy v1 — Trend Pullback",
    max_instances=1, coalesce=True, misfire_grace_time=1800,
)
```

### Cambio 3b — Desactivar el bloque crypto en run_cycle() (opcional en v1)

Buscar este bloque en `run_cycle()` (línea ~1598):

```python
# ── Crypto regime overlay (solo market == "crypto") ───────────
if market == "crypto":
    from crypto_regime import (
        detect_crypto_regime,
        score_long_reversion,
    )
    ...
```

Envolver en comentario mientras la v1 está en paper testing:

```python
# DESACTIVADO — reemplazado por crypto_strategy.py (Crypto Trend Pullback v1)
# if market == "crypto":
#     ...
```

> **NOTA:** Esto desactiva las entradas crypto desde `run_cycle()`.
> Los exits del `_crypto_exit_monitor` siguen activos para posiciones heredadas.
> Solo desactivar cuando no haya posiciones abiertas desde el ciclo anterior.

## Paso 4 — Verificar dependencias

```bash
pip install ta yfinance pandas --break-system-packages
```

`ta` ya debería estar instalado (lo usa main_scheduler.py).

## Paso 5 — Ejecutar tests

```bash
cd Stoa_trading_24
python -m pytest tests/test_crypto_strategy.py -v
```

Todos los tests deben pasar antes de activar el scheduler.

## Paso 6 — Verificar logs

Una vez activo, los logs aparecen en:
- `logs/crypto_strategy.jsonl` — todos los eventos estructurados
- Consola: líneas con prefijo `[CRYPTO][SYMBOL]`

Ejemplos esperados:
```
[CRYPTO][BTC-USD] context=STRONG BTC:STRONG price=65000 ema50=63000 ema200=58000
[CRYPTO][BTC-USD] regime=BULLISH -> eligible
[CRYPTO][ETH-USD] regime=BULLISH -> eligible
[CRYPTO][ETH-USD] rejected: btc_filter_failed:btc_context_ok  ← si BTC ok, pasa
[CRYPTO][SOL-USD] rejected: atr_ratio_too_high (ratio=0.092 max=0.08)
[CRYPTO][ADA-USD] rejected: pullback_too_deep
[CRYPTO][AVAX-USD] entry_confirmed entry=28.5000 sl=27.1500 tp1=29.900 tp2=31.300 qty=3.460000
```

## Puntos de vigilancia en paper trading

1. **Verify cycle_crypto (viejo) vs cycle_crypto_v1 (nuevo) no entran en conflicto**
   — Ambos pueden estar activos simultáneamente en el scheduler si el viejo
   no fue desactivado. Si el viejo encuentra señales y las ejecuta, el nuevo
   verá esas posiciones en `open_symbols` y no las duplicará (el guard de
   "ya en posición" lo previene), pero los exits pueden ser manejados por
   dos sistemas. Recomendación: desactivar `cycle_crypto` viejo en el scheduler
   renombrando la función temporalmente.

2. **`_portfolio` en crypto_strategy.py es estado en memoria**
   — Si el proceso se reinicia, el estado se pierde. Agregar persistencia en JSON
   en v1.1 (mismo patrón que `_STATE_FILE` en main_scheduler.py).

3. **La sincronización con Alpaca en `_sync_portfolio_from_broker()`**
   — Solo actualiza `cash`. El conteo de posiciones abiertas depende del estado
   en memoria. Si hay un restart, reconciliar manualmente antes de activar.

4. **El filtro de extensión puede ser muy conservador en alts**
   — Si después de 2 semanas de paper trading ves que AVAX/LINK/ADA casi nunca
   pasan el filtro de pullback, revisar `PULLBACK_RSI_MAX` y
   `CRYPTO_MAX_EXTENSION_ATR` — pueden necesitar ajuste.
