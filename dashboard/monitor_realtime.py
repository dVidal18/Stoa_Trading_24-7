#!/usr/bin/env python3
"""
MONITOR REALTIME - Dashboard para ver decisiones y P&L en vivo

Ejecutar:
    python3 monitor_realtime.py          # Modo continuo (actualiza cada 5 seg)
    python3 monitor_realtime.py --once   # Una sola vez
    python3 monitor_realtime.py --json   # Salida JSON (para scripts)
"""

import json
import os
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from collections import defaultdict

# ========================================================================
# CONFIGURACIÓN
# ========================================================================

AUDIT_LOG = "logs/trading_audit.jsonl"
REFRESH_INTERVAL = 5  # segundos

# ========================================================================
# FUNCIONES AUXILIARES
# ========================================================================

def read_audit_log(filename=AUDIT_LOG):
    """Lee y parsea el audit log en formato JSONL"""
    if not Path(filename).exists():
        return []
    
    entries = []
    try:
        with open(filename, 'r') as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        entry = json.loads(line)
                        entries.append(entry)
                    except json.JSONDecodeError:
                        continue
    except Exception as e:
        print(f"Error reading log: {e}")
    
    return entries


def get_last_n_trades(entries, n=10):
    """Retorna los últimos N trades"""
    return entries[-n:] if len(entries) > n else entries


def get_stats_by_market(entries):
    """Calcula estadísticas por mercado"""
    stats = defaultdict(lambda: {
        'total_decisions': 0,
        'buys': 0,
        'sells': 0,
        'holds': 0,
        'entries': []
    })
    
    for entry in entries:
        market = entry.get('market', 'unknown')
        action = entry.get('action', '').upper()
        stats[market]['total_decisions'] += 1
        
        if action == 'BUY':
            stats[market]['buys'] += 1
        elif action == 'SELL':
            stats[market]['sells'] += 1
        elif action == 'HOLD':
            stats[market]['holds'] += 1
        
        stats[market]['entries'].append(entry)
    
    return dict(stats)


def get_win_rate(entries):
    """Calcula win rate (trades ganadores vs perdedores)"""
    closed_trades = [e for e in entries if e.get('event_type') == 'TRADE_CLOSED']
    
    if not closed_trades:
        return None
    
    winners = sum(1 for t in closed_trades if t.get('pnl_pct', 0) > 0)
    return winners / len(closed_trades) * 100


def get_portfolio_pnl(entries):
    """Calcula P&L acumulado del portfolio"""
    closed_trades = [e for e in entries if e.get('event_type') == 'TRADE_CLOSED']
    total_pnl = sum(t.get('pnl_pct', 0) for t in closed_trades)
    total_pnl_usd = sum(t.get('pnl_usd', 0) for t in closed_trades)
    
    return {
        'trades': len(closed_trades),
        'pnl_pct': total_pnl,
        'pnl_usd': total_pnl_usd
    }


def format_timestamp(iso_string):
    """Convierte ISO timestamp a formato legible"""
    try:
        dt = datetime.fromisoformat(iso_string.replace('Z', '+00:00'))
        return dt.strftime('%H:%M:%S')
    except:
        return iso_string[-8:]


def print_header():
    """Imprime header del dashboard"""
    print("\n" + "=" * 100)
    print("📊 STOA BOT - MONITOR REALTIME")
    print("=" * 100)
    print(f"Actualizado: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print()


def print_market_stats(stats):
    """Imprime estadísticas por mercado"""
    print("📈 ESTADÍSTICAS POR MERCADO:")
    print("-" * 100)
    print(f"{'Mercado':<12} {'Decisiones':<15} {'BUY':<10} {'SELL':<10} {'HOLD':<10}")
    print("-" * 100)
    
    for market in sorted(stats.keys()):
        data = stats[market]
        print(f"{market.upper():<12} {data['total_decisions']:<15} "
              f"{data['buys']:<10} {data['sells']:<10} {data['holds']:<10}")
    print()


def print_recent_trades(entries, limit=10):
    """Imprime los últimos trades"""
    recent = get_last_n_trades(entries, limit)
    
    print(f"📋 ÚLTIMAS {len(recent)} DECISIONES:")
    print("-" * 100)
    print(f"{'Hora':<10} {'Mercado':<10} {'Símbolo':<10} {'Acción':<8} {'Score':<8} {'Confianza':<12} {'Razón':<40}")
    print("-" * 100)
    
    for entry in recent:
        timestamp = format_timestamp(entry.get('timestamp', ''))
        market = entry.get('market', 'N/A')[:10]
        symbol = entry.get('symbol', 'N/A')[:10]
        action = entry.get('action', 'N/A')[:8]
        score = entry.get('technical_score', 'N/A')
        confidence = entry.get('confidence', 0)
        reason = entry.get('reason', '')[:40]
        
        # Color para acciones
        if action == 'BUY':
            action_display = f"🟢 {action}"
        elif action == 'SELL':
            action_display = f"🔴 {action}"
        else:
            action_display = f"⚪ {action}"
        
        score_str = f"{score}" if isinstance(score, int) else "N/A"
        conf_str = f"{confidence:.0%}" if confidence else "N/A"
        
        print(f"{timestamp:<10} {market:<10} {symbol:<10} {action_display:<15} "
              f"{score_str:<8} {conf_str:<12} {reason:<40}")
    print()


def print_portfolio_summary(entries):
    """Imprime resumen del portfolio"""
    pnl = get_portfolio_pnl(entries)
    win_rate = get_win_rate(entries)
    
    print("💰 RESUMEN PORTFOLIO:")
    print("-" * 100)
    
    if pnl['trades'] > 0:
        print(f"Trades cerrados: {pnl['trades']}")
        print(f"P&L Total: {pnl['pnl_usd']:+.2f} USD ({pnl['pnl_pct']:+.2f}%)")
        if win_rate:
            print(f"Win Rate: {win_rate:.1f}%")
    else:
        print("Sin trades cerrados aún (acumulando en paper trading)")
    print()


def print_market_status():
    """Imprime estado de mercados (frozen/active)"""
    try:
        from market_router import REGION_CONFIG
        
        print("🌍 ESTADO DE MERCADOS:")
        print("-" * 100)
        
        for region, config in REGION_CONFIG.items():
            status = "🔴 FROZEN" if config.get("frozen") else "🟢 ACTIVE"
            mult = config.get("position_size_mult", 1.0)
            print(f"{region.upper():<12} {status:<15} Pos size: {mult:.0%}")
        print()
    except Exception as e:
        print(f"⚠️  Error leyendo estado de mercados: {e}\n")


def print_strategy_distribution(entries):
    """Imprime distribución de estrategias detectadas"""
    strategies = defaultdict(int)
    
    for entry in entries:
        strategy = entry.get('strategy_type', 'UNKNOWN')
        strategies[strategy] += 1
    
    print("🎯 ESTRATEGIAS DETECTADAS:")
    print("-" * 100)
    print(f"{'Estrategia':<20} {'Cantidad':<10} {'Porcentaje':<10}")
    print("-" * 100)
    
    total = sum(strategies.values())
    for strategy in sorted(strategies.keys()):
        count = strategies[strategy]
        pct = (count / total * 100) if total > 0 else 0
        print(f"{strategy:<20} {count:<10} {pct:.1f}%")
    print()


def print_json_output(entries):
    """Imprime output en formato JSON (para scripts)"""
    stats = get_stats_by_market(entries)
    pnl = get_portfolio_pnl(entries)
    
    output = {
        'timestamp': datetime.now().isoformat(),
        'total_decisions': len(entries),
        'portfolio': pnl,
        'stats_by_market': {
            market: {
                'decisions': data['total_decisions'],
                'buys': data['buys'],
                'sells': data['sells'],
                'holds': data['holds']
            }
            for market, data in stats.items()
        },
        'last_decision': entries[-1] if entries else None
    }
    
    print(json.dumps(output, indent=2))


def print_footer():
    """Imprime footer del dashboard"""
    print("=" * 100)
    print("💡 Comandos útiles:")
    print("  tail -20 logs/trading_audit.jsonl | jq '.'                    # Ver últimos 20 eventos")
    print("  tail -f logs/trading_audit.jsonl | jq '.timestamp + \" | \" + .action'  # Stream en vivo")
    print("  python3 monitor_realtime.py --once                             # Un solo refresco")
    print("  python3 monitor_realtime.py --json                             # Output JSON")
    print("=" * 100 + "\n")


# ========================================================================
# MAIN
# ========================================================================

def main():
    args = sys.argv[1:] if len(sys.argv) > 1 else []
    
    # Modo JSON
    if '--json' in args:
        entries = read_audit_log()
        print_json_output(entries)
        return
    
    # Modo una sola vez
    if '--once' in args:
        entries = read_audit_log()
        print_header()
        print_market_status()
        stats = get_stats_by_market(entries)
        print_market_stats(stats)
        print_strategy_distribution(entries)
        print_portfolio_summary(entries)
        print_recent_trades(entries, limit=20)
        print_footer()
        return
    
    # Modo continuo (default)
    try:
        while True:
            # Limpiar pantalla
            os.system('clear' if os.name == 'posix' else 'cls')
            
            entries = read_audit_log()
            
            print_header()
            print_market_status()
            
            stats = get_stats_by_market(entries)
            print_market_stats(stats)
            
            print_strategy_distribution(entries)
            print_portfolio_summary(entries)
            print_recent_trades(entries, limit=15)
            
            print(f"⏳ Siguiente actualización en {REFRESH_INTERVAL}s (Ctrl+C para salir)")
            
            time.sleep(REFRESH_INTERVAL)
    
    except KeyboardInterrupt:
        print("\n✅ Monitor detenido")
        sys.exit(0)


if __name__ == "__main__":
    main()
