#!/bin/bash
cd "$(dirname "$0")"

PID_FILE="logs/agent.pid"

_get_pid() {
    pgrep -if "python.*main_scheduler.py" | head -1
}

case "${1:-}" in
    --status)
        PID=$(_get_pid)
        if [ -n "$PID" ]; then
            UPTIME=$(ps -o etime= -p "$PID" 2>/dev/null | tr -d ' ')
            echo "✅ Agente corriendo — PID $PID  uptime $UPTIME"
        else
            echo "❌ Agente no está corriendo"
        fi
        exit 0
        ;;
    --stop)
        PID=$(_get_pid)
        if [ -n "$PID" ]; then
            kill "$PID" && echo "🛑 Agente PID $PID detenido"
            rm -f "$PID_FILE"
        else
            echo "ℹ️  No hay agente corriendo"
        fi
        exit 0
        ;;
    --restart)
        PID=$(_get_pid)
        if [ -n "$PID" ]; then
            kill "$PID" && echo "🛑 Agente anterior (PID $PID) detenido"
            rm -f "$PID_FILE"
            sleep 1
        fi
        ;;
esac

# Verificar que no haya instancia ya corriendo (arranque normal)
EXISTING=$(_get_pid)
if [ -n "$EXISTING" ]; then
    echo "⚠️  Ya hay un agente corriendo con PID $EXISTING"
    echo "   Usa ./start.sh --status  para ver estado"
    echo "   Usa ./start.sh --restart para reiniciar"
    exit 1
fi

echo "🚀 Iniciando STOA Trading Agent..."
mkdir -p logs
python3 main_scheduler.py >> logs/agent_stdout.log 2>&1 &
PID=$!
echo $PID > "$PID_FILE"
echo "✅ Agente iniciado con PID $PID"
echo "   Logs: tail -f logs/agent_stdout.log"
