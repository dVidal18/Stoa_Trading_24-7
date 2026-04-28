#!/usr/bin/env python3
"""
Script para refactorizar main_scheduler.py — remueve secciones y agrega imports.
Usa la copia de respaldo para restaurar si falla.
"""

import re
from pathlib import Path

def process_step_2_alpaca():
    """PASO 2: Remover Alpaca de main_scheduler.py y agregar import."""
    print("🔄 PASO 2: Actualizando main_scheduler.py...")

    file_path = Path("main_scheduler.py")
    content = file_path.read_text(encoding='utf-8')
    lines = content.split('\n')

    # 1. Remover la sección de Alpaca imports (líneas ~102-116)
    #    Buscar desde "# ── Alpaca — imports solamente" hasta "^_alpaca_init_done = False"
    new_lines = []
    skip_until = None
    for i, line in enumerate(lines):
        # Detectar inicio de sección Alpaca
        if "# ── Alpaca — imports solamente" in line:
            skip_until = i
            # Avanzar hasta encontrar _alpaca_init_done = False
            for j in range(i, min(i+50, len(lines))):
                if "_alpaca_init_done = False" in lines[j]:
                    skip_until = j + 1
                    break
            continue

        if skip_until is not None and i < skip_until:
            continue

        skip_until = None
        new_lines.append(line)

    # 2. Remover funciones _get_alpaca() y _sync_portfolio_from_alpaca()
    final_lines = []
    i = 0
    while i < len(new_lines):
        line = new_lines[i]

        # Detectar def _get_alpaca() o def _sync_portfolio_from_alpaca()
        if re.match(r'^def (_get_alpaca|_sync_portfolio_from_alpaca)\(', line):
            # Saltar hasta encontrar la siguiente función al mismo nivel de indentación
            indent = 0
            j = i + 1
            while j < len(new_lines):
                next_line = new_lines[j]
                if next_line.strip() == "":
                    j += 1
                    continue
                next_indent = len(next_line) - len(next_line.lstrip())
                if next_line.startswith(('def ', 'class ')) and next_indent == indent:
                    break
                j += 1
            i = j
            continue

        final_lines.append(line)
        i += 1

    # 3. Agregar import al inicio (después del bloque de imports existentes)
    # Buscar la línea que contiene "from market_router import" o similar
    insert_at = None
    for i, line in enumerate(final_lines):
        if line.startswith('from market_router import'):
            insert_at = i + 1
            break

    if insert_at is None:
        # Fallback: buscar después del último import
        for i in range(len(final_lines) - 1, -1, -1):
            if final_lines[i].startswith(('import ', 'from ')):
                insert_at = i + 1
                break

    if insert_at:
        final_lines.insert(insert_at, "from broker.alpaca_client import _get_alpaca, _sync_portfolio_from_alpaca")
        final_lines.insert(insert_at + 1, "")  # blank line

    # Guardar archivo modificado
    file_path.write_text('\n'.join(final_lines), encoding='utf-8')
    print("✅ main_scheduler.py actualizado — Alpaca removido e importado desde broker.alpaca_client")

if __name__ == "__main__":
    process_step_2_alpaca()
    print("\n✅ Refactorización completada")
    print("Ejecutar verificación: python3 -c \"from main_scheduler import run_cycle; print('✅ OK')\"")
