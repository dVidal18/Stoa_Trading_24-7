"""
Generador de Guía PDF — STOA Trading System
Diseñado para audiencia no técnica
"""
import os
from datetime import datetime
from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.lib.colors import HexColor, white, black
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
    HRFlowable, PageBreak, KeepTogether
)
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_JUSTIFY
from reportlab.platypus import Flowable


# ── COLORES ────────────────────────────────────────────────────────────────────
NAVY      = HexColor('#1e3a5f')
BLUE      = HexColor('#1e40af')
LIGHTBLUE = HexColor('#dbeafe')
TEAL      = HexColor('#0d9488')
LIGHTTEAL = HexColor('#ccfbf1')
GREEN     = HexColor('#16a34a')
LIGHTGREEN= HexColor('#dcfce7')
ORANGE    = HexColor('#ea580c')
LIGHTORANGE=HexColor('#ffedd5')
RED       = HexColor('#dc2626')
LIGHTRED  = HexColor('#fee2e2')
GRAY      = HexColor('#6b7280')
LIGHTGRAY = HexColor('#f3f4f6')
MIDGRAY   = HexColor('#e5e7eb')


# ── ESTILOS ────────────────────────────────────────────────────────────────────
def make_styles():
    return {
        'cover_title': ParagraphStyle('ct',
            fontName='Helvetica-Bold', fontSize=32, textColor=white,
            alignment=TA_CENTER, leading=38, spaceAfter=8),
        'cover_sub': ParagraphStyle('cs',
            fontName='Helvetica', fontSize=14, textColor=HexColor('#bfdbfe'),
            alignment=TA_CENTER, leading=18),
        'cover_date': ParagraphStyle('cd',
            fontName='Helvetica', fontSize=10, textColor=HexColor('#93c5fd'),
            alignment=TA_CENTER),
        'section': ParagraphStyle('sec',
            fontName='Helvetica-Bold', fontSize=16, textColor=NAVY,
            spaceBefore=20, spaceAfter=8, leading=20),
        'subsection': ParagraphStyle('sub',
            fontName='Helvetica-Bold', fontSize=12, textColor=BLUE,
            spaceBefore=12, spaceAfter=6, leading=15),
        'body': ParagraphStyle('body',
            fontName='Helvetica', fontSize=10, textColor=HexColor('#374151'),
            leading=15, spaceAfter=6, alignment=TA_JUSTIFY),
        'body_bold': ParagraphStyle('bb',
            fontName='Helvetica-Bold', fontSize=10, textColor=HexColor('#1f2937'),
            leading=15, spaceAfter=4),
        'callout': ParagraphStyle('call',
            fontName='Helvetica', fontSize=10, textColor=HexColor('#1e3a5f'),
            leading=14, leftIndent=12, rightIndent=12),
        'callout_bold': ParagraphStyle('callb',
            fontName='Helvetica-Bold', fontSize=10, textColor=NAVY,
            leading=14, leftIndent=12),
        'label': ParagraphStyle('lbl',
            fontName='Helvetica-Bold', fontSize=9, textColor=GRAY,
            leading=12, spaceAfter=2),
        'center': ParagraphStyle('cen',
            fontName='Helvetica', fontSize=10, textColor=HexColor('#374151'),
            alignment=TA_CENTER, leading=14),
        'small': ParagraphStyle('sm',
            fontName='Helvetica', fontSize=8, textColor=GRAY, leading=11),
        'footer': ParagraphStyle('ft',
            fontName='Helvetica', fontSize=8, textColor=GRAY,
            alignment=TA_CENTER),
    }


class ColorBox(Flowable):
    """Caja de color de fondo para secciones destacadas."""
    def __init__(self, width, height, color, radius=6):
        self.width = width
        self.height = height
        self.color = color
        self.radius = radius

    def draw(self):
        self.canv.setFillColor(self.color)
        self.canv.roundRect(0, 0, self.width, self.height, self.radius, fill=1, stroke=0)


def colored_block(story, styles, color_bg, lines, bold_first=False):
    """Bloque de texto sobre fondo de color."""
    data = []
    for i, line in enumerate(lines):
        st = styles['callout_bold'] if (i == 0 and bold_first) else styles['callout']
        data.append([Paragraph(line, st)])
    t = Table(data, colWidths=[6.5*inch])
    t.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,-1), color_bg),
        ('ROUNDEDCORNERS', [8]),
        ('TOPPADDING',    (0,0), (-1,-1), 10),
        ('BOTTOMPADDING', (0,0), (-1,-1), 10),
        ('LEFTPADDING',   (0,0), (-1,-1), 16),
        ('RIGHTPADDING',  (0,0), (-1,-1), 16),
    ]))
    story.append(t)
    story.append(Spacer(1, 8))


def info_table(story, rows, col_widths, header=None, header_color=BLUE):
    """Tabla de información con estilo."""
    cell_style = ParagraphStyle('cell', fontName='Helvetica', fontSize=9,
                                textColor=HexColor('#374151'), leading=12)
    hdr_style  = ParagraphStyle('hdr',  fontName='Helvetica-Bold', fontSize=9,
                                textColor=white, leading=12)

    def to_para(val, style):
        return Paragraph(str(val), style) if not hasattr(val, 'wrapOn') else val

    data = []
    if header:
        data.append([to_para(h, hdr_style) for h in header[0]])

    for row in rows:
        data.append([to_para(cell, cell_style) for cell in row])

    style = [
        ('GRID',        (0,0), (-1,-1), 0.5, MIDGRAY),
        ('ROWBACKGROUNDS', (0, 0 if not header else 1), (-1,-1), [white, LIGHTGRAY]),
        ('FONTNAME',    (0,0), (-1,-1), 'Helvetica'),
        ('FONTSIZE',    (0,0), (-1,-1), 9),
        ('TOPPADDING',  (0,0), (-1,-1), 7),
        ('BOTTOMPADDING',(0,0),(-1,-1), 7),
        ('LEFTPADDING', (0,0), (-1,-1), 10),
        ('RIGHTPADDING',(0,0), (-1,-1), 10),
        ('VALIGN',      (0,0), (-1,-1), 'MIDDLE'),
        ('TEXTCOLOR',   (0,0), (-1,-1), HexColor('#374151')),
    ]
    if header:
        style += [
            ('BACKGROUND',  (0,0), (-1,0), header_color),
            ('TEXTCOLOR',   (0,0), (-1,0), white),
            ('FONTNAME',    (0,0), (-1,0), 'Helvetica-Bold'),
        ]

    t = Table(data, colWidths=col_widths)
    t.setStyle(TableStyle(style))
    story.append(t)
    story.append(Spacer(1, 10))


def divider(story, color=MIDGRAY):
    story.append(HRFlowable(width="100%", thickness=1, color=color, spaceAfter=6, spaceBefore=6))


def section_header(story, styles, text, icon=""):
    story.append(Spacer(1, 6))
    full = f"{icon}  {text}" if icon else text
    story.append(Paragraph(full, styles['section']))
    divider(story, LIGHTBLUE)


# ══════════════════════════════════════════════════════════════════════════════
def build_pdf():
    path = '/Users/stoabot/Agents_STOA/Stoa_trading_24/reports/GUIA_STOA_TRADING.pdf'
    os.makedirs(os.path.dirname(path), exist_ok=True)

    doc = SimpleDocTemplate(path, pagesize=letter,
                            topMargin=0.6*inch, bottomMargin=0.6*inch,
                            leftMargin=0.85*inch, rightMargin=0.85*inch)
    styles = make_styles()
    story  = []

    # ── PORTADA ───────────────────────────────────────────────────────────────
    cover_lines = [
        Paragraph('STOA', styles['cover_title']),
        Paragraph('Trading System', styles['cover_title']),
        Paragraph(' ', styles['cover_sub']),
        Paragraph('Guía Completa de Funcionamiento', styles['cover_sub']),
        Paragraph('Cómo opera tu agente autónomo de inversión', styles['cover_sub']),
        Paragraph(' ', styles['cover_sub']),
        Paragraph(f'Generado el {datetime.now().strftime("%d de %B, %Y")}', styles['cover_date']),
    ]
    cover_table = Table([[p] for p in cover_lines], colWidths=[7.3*inch])
    cover_table.setStyle(TableStyle([
        ('BACKGROUND',    (0,0), (-1,-1), NAVY),
        ('TOPPADDING',    (0,0), (0,0),   50),
        ('BOTTOMPADDING', (-1,-1), (-1,-1), 50),
        ('TOPPADDING',    (0,1), (-1,-1), 4),
        ('BOTTOMPADDING', (0,0), (-1,-2), 4),
        ('LEFTPADDING',   (0,0), (-1,-1), 40),
        ('RIGHTPADDING',  (0,0), (-1,-1), 40),
        ('ALIGN',         (0,0), (-1,-1), 'CENTER'),
    ]))
    story.append(cover_table)
    story.append(Spacer(1, 20))

    # Cuadro de resumen rápido
    colored_block(story, styles, LIGHTBLUE, [
        '📌  Resumen Ejecutivo',
        'STOA es un agente de inversión autónomo que analiza los mercados financieros cada 15 minutos, '
        'toma decisiones de compra y venta basadas en indicadores técnicos y un modelo de inteligencia '
        'artificial, y ejecuta órdenes automáticamente en una cuenta de práctica (Paper Trading). '
        'Todo queda registrado y puedes consultarlo por Telegram en cualquier momento.'
    ], bold_first=True)

    story.append(PageBreak())

    # ── SECCIÓN 1: QUÉ ES ─────────────────────────────────────────────────────
    section_header(story, styles, '¿Qué es STOA Trading?', '🤖')

    story.append(Paragraph(
        'STOA es como tener un analista financiero trabajando las 24 horas, 5 días a la semana. '
        'Revisa los precios de acciones y criptomonedas, calcula indicadores matemáticos, consulta '
        'a una inteligencia artificial, y decide cuándo comprar o vender — todo de forma automática.',
        styles['body']))
    story.append(Spacer(1, 6))

    story.append(Paragraph('Lo que hace en cada ciclo (cada 15 minutos):', styles['subsection']))
    steps = [
        ['1', 'Sincronizar', 'Actualiza el saldo y posiciones reales desde el broker (Alpaca).'],
        ['2', 'Analizar',    'Descarga precios de las últimas 200 jornadas y calcula indicadores técnicos.'],
        ['3', 'Puntuar',     'Asigna un score de -150 a +150 a cada acción (positivo = alcista, negativo = bajista).'],
        ['4', 'Decidir',     'Si el score supera el umbral configurado, pide confirmación a la IA.'],
        ['5', 'Ejecutar',    'Coloca la orden de compra o venta en el broker automáticamente.'],
        ['6', 'Registrar',   'Guarda cada decisión en un archivo de auditoría y envía resumen por Telegram.'],
    ]

    para_rows = []
    for s in steps:
        para_rows.append([
            Table([[Paragraph(s[0], ParagraphStyle('n', fontName='Helvetica-Bold', fontSize=11,
                    textColor=white, alignment=TA_CENTER))]],
                  colWidths=[0.3*inch], rowHeights=[0.3*inch],
                  style=[('BACKGROUND',(0,0),(-1,-1),BLUE),('VALIGN',(0,0),(-1,-1),'MIDDLE')]),
            Paragraph(f'<b>{s[1]}</b>', styles['body_bold']),
            Paragraph(s[2], styles['body']),
        ])
    t = Table(para_rows, colWidths=[0.45*inch, 1.2*inch, 4.85*inch])
    t.setStyle(TableStyle([
        ('VALIGN',      (0,0),(-1,-1),'MIDDLE'),
        ('TOPPADDING',  (0,0),(-1,-1), 8),
        ('BOTTOMPADDING',(0,0),(-1,-1), 8),
        ('ROWBACKGROUNDS',(0,0),(-1,-1),[white, LIGHTGRAY]),
        ('GRID',        (0,0),(-1,-1), 0.5, MIDGRAY),
        ('LEFTPADDING', (0,0),(-1,-1), 8),
        ('RIGHTPADDING',(0,0),(-1,-1), 8),
    ]))
    story.append(t)

    # ── SECCIÓN 2: MERCADOS ───────────────────────────────────────────────────
    section_header(story, styles, 'Mercados donde Opera', '🌍')

    story.append(Paragraph(
        'El sistema opera en 4 mercados financieros distintos, cada uno con su propio capital '
        'asignado y horario de operación:', styles['body']))
    story.append(Spacer(1, 6))

    info_table(story, [
        ['🇺🇸 USA',    '$176,225',  'Alpaca Paper',  'Lun–Vie  9:30–16:00 EST',  'Acciones del NYSE/NASDAQ'],
        ['🌏 Asia',    '$500,000',  'IBKR Paper',    'Dom–Jue 18:00–04:00 EST',  'Japón, Hong Kong, Shanghai'],
        ['🇪🇺 Europa', '$500,000',  'IBKR Paper',    'Lun–Vie  8:00–16:30 EST',  'Londres, Frankfurt'],
        ['₿ Crypto',   '$58,000',   'Alpaca Paper',  '24/7 todos los días',      'BTC, ETH, SOL, AVAX…'],
        ['💱 Forex',   '$50,000',   'Simulado',      'Lun–Vie  1:00–17:00 EST',  'Pares EUR/USD, etc.'],
    ],
    col_widths=[0.9*inch, 0.9*inch, 1.1*inch, 1.8*inch, 1.8*inch],
    header=[['Mercado','Capital','Broker','Horario','Activos']],
    header_color=NAVY)

    colored_block(story, styles, LIGHTGREEN, [
        '✅  Capital Total en Gestión: $1,284,225 USD',
        'Todos los mercados operan en modo Paper Trading (dinero simulado). '
        'No hay riesgo de pérdida de dinero real.'
    ], bold_first=True)

    story.append(PageBreak())

    # ── SECCIÓN 3: CAPITAL Y POSICIONES ───────────────────────────────────────
    section_header(story, styles, 'Estado Actual del Portafolio', '💼')

    story.append(Paragraph(
        'A continuación el estado real del sistema al momento de generar esta guía:', styles['body']))
    story.append(Spacer(1, 6))

    info_table(story, [
        ['USA',    '$176,225', '$22,505', '2 (AMD, INTC)', '+$1,523 (+8.3% en INTC)'],
        ['Asia',   '$500,000', '$0',      '0',             '—'],
        ['Europa', '$500,000', '$0',      '0',             '—'],
        ['Crypto', '$58,000',  '$0',      '0',             '—'],
        ['Forex',  '$50,000',  '$0',      '0',             '—'],
    ],
    col_widths=[0.9*inch, 1.1*inch, 1.1*inch, 1.5*inch, 1.9*inch],
    header=[['Mercado','Cash','En Posiciones','Posiciones Abiertas','P&L Actual']],
    header_color=TEAL)

    story.append(Paragraph('Posiciones Abiertas en USA:', styles['subsection']))
    info_table(story, [
        ['AMD',  '45 acciones', '$220.64', '$229.06', '+$376  (+3.8%)',  'Esperando +5% para scale-out'],
        ['INTC', '221 acciones','$50.97',  '$55.19',  '+$1,145 (+8.3%)', 'Ya hizo 2 ventas parciales (scale-out)'],
    ],
    col_widths=[0.7*inch, 1.1*inch, 0.9*inch, 0.9*inch, 1.1*inch, 1.8*inch],
    header=[['Símbolo','Cantidad','Precio Entrada','Precio Actual','Ganancia','Nota']],
    header_color=GREEN)

    # ── SECCIÓN 4: ESTRATEGIA DE COMPRA ───────────────────────────────────────
    section_header(story, styles, '¿Cuándo Compra el Sistema?', '📈')

    story.append(Paragraph(
        'El sistema NO compra aleatoriamente. Para que ejecute una compra, deben cumplirse '
        'TODOS estos requisitos al mismo tiempo:', styles['body']))
    story.append(Spacer(1, 8))

    requisitos = [
        ('1. Score positivo alto',
         'El sistema calcula un "score" entre -150 y +150 para cada acción. '
         'Solo compra si el score supera el umbral configurado (normalmente 80 puntos).'),
        ('2. Tendencia alcista confirmada (EMAs)',
         'Las medias móviles exponenciales (EMA20, EMA50, EMA200) deben estar '
         'alineadas hacia arriba. Si la tendencia es bajista, rechaza la compra.'),
        ('3. Momentum positivo (RSI + MACD)',
         'El RSI mide si una acción tiene impulso alcista. El MACD confirma '
         'que el movimiento tiene fuerza real, no es una trampa.'),
        ('4. Volumen alto',
         'Si hay pocas personas comprando/vendiendo esa acción, el sistema desconfía '
         'y prefiere no entrar.'),
        ('5. Capital disponible',
         'No puede usar más del 20% del capital de un mercado en una sola posición, '
         'y no puede abrir más de 3 posiciones al mismo tiempo.'),
        ('6. IA confirma la señal',
         'Finalmente, Claude (la inteligencia artificial) revisa todos los datos y '
         'debe dar al menos 65% de confianza para ejecutar la orden.'),
    ]

    for titulo, desc in requisitos:
        data = [
            [Paragraph(f'<b>{titulo}</b>', styles['callout_bold'])],
            [Paragraph(desc, styles['callout'])],
        ]
        t = Table(data, colWidths=[6.5*inch])
        t.setStyle(TableStyle([
            ('BACKGROUND', (0,0), (-1,-1), LIGHTBLUE),
            ('TOPPADDING',    (0,0), (0,0), 8),
            ('BOTTOMPADDING', (0,0), (0,0), 2),
            ('TOPPADDING',    (0,1), (-1,-1), 2),
            ('BOTTOMPADDING', (0,1), (-1,-1), 8),
            ('LEFTPADDING',   (0,0), (-1,-1), 14),
            ('RIGHTPADDING',  (0,0), (-1,-1), 14),
        ]))
        story.append(KeepTogether([t, Spacer(1,5)]))

    story.append(PageBreak())

    # ── SECCIÓN 5: ESTRATEGIA DE SALIDA ───────────────────────────────────────
    section_header(story, styles, '¿Cuándo Vende el Sistema?', '📉')

    story.append(Paragraph(
        'El sistema tiene 6 formas de salir de una posición. Se ejecuta la que primero se cumpla:',
        styles['body']))
    story.append(Spacer(1, 8))

    exits = [
        ('🎯 Take Profit (Objetivo de Ganancia)',
         LIGHTGREEN, GREEN,
         'Modo SWING (conservador): cierra al +10% de ganancia\n'
         'Modo QUICK (activo):      cierra al +4% de ganancia\n'
         'Ejemplo: Compró AMD @ $220.64 → Vende automáticamente si llega a $242.70 (+10%)'),
        ('🛑 Stop Loss (Límite de Pérdida)',
         LIGHTRED, RED,
         'Modo SWING: cierra si cae -5% (pérdida máxima permitida)\n'
         'Modo QUICK: cierra si cae -2%\n'
         'Ejemplo: AMD comprado @ $220.64 → Vende automáticamente si baja a $209.61'),
        ('📊 Scale-Out (Ventas Parciales Escalonadas)',
         LIGHTTEAL, TEAL,
         'En lugar de vender TODO de golpe, vende en partes para asegurar ganancia:\n'
         '• Cuando gana +3%: vende el 25% de la posición\n'
         '• Cuando gana +5%: vende otro 25%\n'
         '• Cuando gana +8%: vende otro 25%\n'
         '• El 25% restante lo mantiene con trailing stop'),
        ('🔄 Trailing Stop (Sigue la Ganancia)',
         LIGHTORANGE, ORANGE,
         'Se activa cuando la posición gana +5%. A partir de ahí "sigue" el precio:\n'
         'Si el precio sube más → el stop sube también\n'
         'Si el precio baja 3% desde su máximo → VENDE\n'
         'Objetivo: capturar la mayor ganancia posible sin cerrar demasiado pronto'),
        ('⏰ Time Stop (Cierre por Tiempo)',
         LIGHTBLUE, BLUE,
         'Si una posición no se resuelve en el tiempo máximo, cierra automáticamente:\n'
         '• Modo SWING:       48 horas máximo\n'
         '• Modo QUICK:       12 horas máximo\n'
         '• Crypto SWING:     96 horas máximo\n'
         'Evita quedarse atascado en posiciones "dormidas"'),
        ('🤖 Señal de Venta IA (SHORT Signal)',
         LIGHTGRAY, GRAY,
         'Si la inteligencia artificial detecta un score muy negativo (< -80) '
         'y el sistema tiene una posición abierta en ese símbolo → vende.\n'
         'Nota: el sistema NO abre posiciones cortas (short). Solo es long.'),
    ]

    for titulo, bg, text_color, desc in exits:
        lines_in = desc.split('\n')
        paras = [Paragraph(f'<b>{titulo}</b>',
                           ParagraphStyle('et', fontName='Helvetica-Bold', fontSize=10,
                                          textColor=text_color, leading=14, leftIndent=12))]
        paras.append(Spacer(1,3))
        for ln in lines_in:
            paras.append(Paragraph(ln, styles['callout']))
        t = Table([[p] for p in paras], colWidths=[6.5*inch])
        t.setStyle(TableStyle([
            ('BACKGROUND', (0,0), (-1,-1), bg),
            ('TOPPADDING',    (0,0), (-1,-1), 4),
            ('BOTTOMPADDING', (0,0), (-1,-1), 4),
            ('LEFTPADDING',   (0,0), (-1,-1), 14),
            ('RIGHTPADDING',  (0,0), (-1,-1), 14),
        ]))
        story.append(KeepTogether([t, Spacer(1,7)]))

    story.append(PageBreak())

    # ── SECCIÓN 6: SISTEMA DE PROTECCIÓN ─────────────────────────────────────
    section_header(story, styles, 'Sistema de Protección de Capital', '🛡️')

    story.append(Paragraph(
        'El sistema tiene 5 capas de seguridad que actúan de forma independiente '
        'para proteger el portafolio:', styles['body']))
    story.append(Spacer(1, 8))

    capas = [
        ['1', 'Tamaño de Posición',
         'Máximo 20% del capital de un mercado\npor posición. (USA: máx $35,200 por compra)',
         '20% máx'],
        ['2', 'Máx. Posiciones Simultáneas',
         'No puede tener más de 3 posiciones\nabiertas al mismo tiempo por mercado.',
         '3 posiciones'],
        ['3', 'Confianza Mínima de IA',
         'La IA debe tener al menos 65% de\nconfianza para autorizar una orden.',
         '65% mínimo'],
        ['4', 'Circuit Breaker Diario',
         'Si el portafolio cae más de 10% en un\ndía → BLOQUEA todas las operaciones.',
         '-10% límite'],
        ['5', 'Auditoría Completa',
         'Cada decisión queda registrada con\ntimestamp, razón y resultado.',
         'Log completo'],
    ]

    for capa in capas:
        num, nombre, desc, valor = capa
        row = [
            Table([[Paragraph(f'<b>{num}</b>', ParagraphStyle('n2', fontName='Helvetica-Bold',
                    fontSize=14, textColor=white, alignment=TA_CENTER, leading=18))]],
                  colWidths=[0.45*inch], rowHeights=[0.45*inch],
                  style=[('BACKGROUND',(0,0),(-1,-1), NAVY), ('VALIGN',(0,0),(-1,-1),'MIDDLE'),
                         ('ROUNDEDCORNERS',[4])]),
            Paragraph(f'<b>{nombre}</b><br/>{desc}',
                      ParagraphStyle('capb', fontName='Helvetica', fontSize=9,
                                     textColor=HexColor('#374151'), leading=13)),
            Table([[Paragraph(f'<b>{valor}</b>',
                              ParagraphStyle('val', fontName='Helvetica-Bold', fontSize=9,
                                             textColor=BLUE, alignment=TA_CENTER))]],
                  colWidths=[1*inch],
                  style=[('BACKGROUND',(0,0),(-1,-1), LIGHTBLUE),
                         ('TOPPADDING',(0,0),(-1,-1),6),('BOTTOMPADDING',(0,0),(-1,-1),6),
                         ('VALIGN',(0,0),(-1,-1),'MIDDLE')]),
        ]
        t = Table([row], colWidths=[0.55*inch, 5*inch, 1.1*inch])
        t.setStyle(TableStyle([
            ('VALIGN',      (0,0),(-1,-1),'MIDDLE'),
            ('TOPPADDING',  (0,0),(-1,-1), 10),
            ('BOTTOMPADDING',(0,0),(-1,-1), 10),
            ('LEFTPADDING', (0,0),(-1,-1), 8),
            ('RIGHTPADDING',(0,0),(-1,-1), 8),
            ('ROWBACKGROUNDS',(0,0),(-1,-1),[white]),
            ('BOX',         (0,0),(-1,-1), 1, MIDGRAY),
        ]))
        story.append(KeepTogether([t, Spacer(1, 5)]))

    story.append(Spacer(1, 10))
    colored_block(story, styles, LIGHTRED, [
        '⚠️  Circuit Breaker — ¿Qué pasa si el mercado colapsa?',
        'Si en un solo día el portafolio de cualquier mercado cae más del 10%, el sistema '
        'DETIENE TODAS las nuevas compras para ese mercado. No se puede desactivar manualmente. '
        'Se resetea automáticamente a medianoche UTC. Durante el bloqueo, las posiciones '
        'abiertas siguen monitoreándose y se cierran si alcanzan stop loss.'
    ], bold_first=True)

    story.append(PageBreak())

    # ── SECCIÓN 7: CÓMO INTERPRETAR EL SCORE ─────────────────────────────────
    section_header(story, styles, 'Cómo Funciona el Score de Señal', '📊')

    story.append(Paragraph(
        'Antes de tomar cualquier decisión, el sistema calcula un score numérico para '
        'cada acción. Este score va de -150 a +150:', styles['body']))
    story.append(Spacer(1, 8))

    score_data = [
        ['+80 a +150', '🟢 Señal de COMPRA fuerte', 'Sistema compra si hay capital disponible'],
        ['+45 a +79',  '🟡 Señal positiva débil',   'Puede comprar en modo Exploración'],
        ['-44 a +44',  '⚪ Zona neutral (HOLD)',     'No hace nada, espera'],
        ['-45 a -79',  '🟠 Señal negativa débil',   'Monitorea si hay posición abierta'],
        ['-80 a -150', '🔴 Señal de VENTA fuerte',  'Vende posición existente (si la hay)'],
    ]
    para_score = [[Paragraph(r[0], ParagraphStyle('sc', fontName='Helvetica-Bold', fontSize=9,
                             textColor=NAVY, alignment=TA_CENTER)),
                   Paragraph(r[1], styles['body']),
                   Paragraph(r[2], styles['body'])] for r in score_data]
    t = Table(para_score, colWidths=[1.2*inch, 2.3*inch, 3*inch])
    t.setStyle(TableStyle([
        ('GRID',          (0,0),(-1,-1), 0.5, MIDGRAY),
        ('ROWBACKGROUNDS',(0,0),(-1,-1),[LIGHTGREEN, LIGHTGREEN, LIGHTGRAY, LIGHTORANGE, LIGHTRED]),
        ('TOPPADDING',    (0,0),(-1,-1), 8),
        ('BOTTOMPADDING', (0,0),(-1,-1), 8),
        ('LEFTPADDING',   (0,0),(-1,-1), 10),
        ('RIGHTPADDING',  (0,0),(-1,-1), 10),
        ('VALIGN',        (0,0),(-1,-1), 'MIDDLE'),
    ]))
    story.append(t)

    story.append(Spacer(1, 10))
    story.append(Paragraph('¿Cómo se calcula el score?', styles['subsection']))

    componentes = [
        ['Tendencia (EMA)',      '±30 pts', 'Medias móviles a 20, 50 y 200 días alineadas hacia arriba o abajo'],
        ['Momentum (RSI)',       '±25 pts', 'Mide la fuerza del movimiento (sobrecomprado/sobrevendido)'],
        ['Confirmación (MACD)', '±20 pts', 'Confirma si el cambio de tendencia es real'],
        ['Volatilidad (ATR)',    '±15 pts', 'Ajusta según cuánto se mueve normalmente la acción'],
        ['Volumen',              '±10 pts', 'Verifica si hay interés real en el movimiento'],
        ['Contexto macro',       '±20 pts', 'Sentimiento general del mercado (VIX, tendencia S&P 500)'],
        ['Earnings / Eventos',  '±20 pts', 'Penaliza si hay resultados próximos o noticias especiales'],
    ]
    para_comp = [[Paragraph(c[0], styles['body_bold']),
                  Paragraph(c[1], ParagraphStyle('pts', fontName='Helvetica-Bold', fontSize=9,
                             textColor=BLUE, alignment=TA_CENTER)),
                  Paragraph(c[2], styles['body'])] for c in componentes]
    t2 = Table(para_comp, colWidths=[1.8*inch, 0.8*inch, 3.9*inch])
    t2.setStyle(TableStyle([
        ('GRID',           (0,0),(-1,-1), 0.5, MIDGRAY),
        ('ROWBACKGROUNDS', (0,0),(-1,-1), [white, LIGHTGRAY]),
        ('TOPPADDING',     (0,0),(-1,-1), 7),
        ('BOTTOMPADDING',  (0,0),(-1,-1), 7),
        ('LEFTPADDING',    (0,0),(-1,-1), 10),
        ('RIGHTPADDING',   (0,0),(-1,-1), 10),
        ('VALIGN',         (0,0),(-1,-1), 'MIDDLE'),
    ]))
    story.append(t2)

    story.append(PageBreak())

    # ── SECCIÓN 8: TELEGRAM ───────────────────────────────────────────────────
    section_header(story, styles, 'Control por Telegram', '📱')

    story.append(Paragraph(
        'Puedes consultar el estado del sistema y dar órdenes directamente desde Telegram. '
        'El bot responde en tiempo real:', styles['body']))
    story.append(Spacer(1, 8))

    comandos = [
        ['/estado',    'Ver saldo, posiciones y P&L actual de todos los mercados'],
        ['/posiciones','Listar todas las posiciones abiertas con precio de entrada'],
        ['/mercados',  'Ver qué mercados están activos en este momento'],
        ['/stop',      'Activar kill switch — detiene operaciones de un mercado o todos'],
        ['/ayuda',     'Ver lista completa de comandos disponibles'],
    ]
    para_cmd = [[Paragraph(c[0], ParagraphStyle('cmd', fontName='Courier-Bold', fontSize=10,
                            textColor=NAVY, leftIndent=6)),
                 Paragraph(c[1], styles['body'])] for c in comandos]
    t = Table(para_cmd, colWidths=[1.5*inch, 5*inch])
    t.setStyle(TableStyle([
        ('GRID',          (0,0),(-1,-1), 0.5, MIDGRAY),
        ('ROWBACKGROUNDS',(0,0),(-1,-1),[white, LIGHTBLUE]),
        ('TOPPADDING',    (0,0),(-1,-1), 9),
        ('BOTTOMPADDING', (0,0),(-1,-1), 9),
        ('LEFTPADDING',   (0,0),(-1,-1), 10),
        ('RIGHTPADDING',  (0,0),(-1,-1), 10),
        ('VALIGN',        (0,0),(-1,-1), 'MIDDLE'),
    ]))
    story.append(t)

    story.append(Spacer(1, 12))
    colored_block(story, styles, LIGHTTEAL, [
        '📊  Ejemplo de mensaje /estado',
        'Estado del portafolio — 17:34 UTC',
        '✅ USA — Total: $198,730 | Cash: $176,225 | Pos: 2 | P&L: 📈+$1,523',
        '✅ ASIA — Total: $500,000 | Cash: $500,000 | Pos: 0 | P&L: 📈+0.0%',
        '✅ EUROPE — Total: $500,000 | Cash: $500,000 | Pos: 0 | P&L: 📈+0.0%',
        '✅ CRYPTO — Total: $58,000 | Cash: $58,000 | Pos: 0 | P&L: 📈+0.0%',
    ], bold_first=True)

    # ── SECCIÓN 9: LO QUE NO HACE ─────────────────────────────────────────────
    section_header(story, styles, 'Limitaciones — Lo que NO Hace', '⛔')

    story.append(Paragraph(
        'Es igual de importante saber qué NO hace el sistema para entender su alcance:',
        styles['body']))
    story.append(Spacer(1, 8))

    nohace = [
        ('No opera con dinero real',
         'Usa cuentas de práctica (Paper Trading). Las ganancias y pérdidas son simuladas.'),
        ('No abre posiciones cortas (short)',
         'Solo compra acciones. No apuesta a la baja del mercado.'),
        ('No usa apalancamiento',
         'Solo opera con el capital disponible, nunca más que eso.'),
        ('No opera en fin de semana',
         'Respeta los horarios de cada mercado. Crypto sí opera 24/7.'),
        ('No ignora el stop loss',
         'Jamás cancela un stop loss. La pérdida máxima está siempre limitada.'),
        ('No predice el futuro',
         'Analiza patrones técnicos históricos. No garantiza ningún resultado.'),
        ('No modifica el circuit breaker',
         'Si se activa el corte del 10%, NO se puede desactivar manualmente hasta medianoche.'),
    ]

    no_rows = []
    for titulo, desc in nohace:
        no_rows.append([
            Paragraph('✗', ParagraphStyle('x', fontName='Helvetica-Bold', fontSize=14,
                      textColor=RED, alignment=TA_CENTER)),
            Paragraph(f'<b>{titulo}</b><br/>{desc}',
                      ParagraphStyle('nd', fontName='Helvetica', fontSize=9,
                                     textColor=HexColor('#374151'), leading=13)),
        ])
    t = Table(no_rows, colWidths=[0.4*inch, 6.1*inch])
    t.setStyle(TableStyle([
        ('VALIGN',        (0,0),(-1,-1),'MIDDLE'),
        ('ROWBACKGROUNDS',(0,0),(-1,-1),[white, LIGHTGRAY]),
        ('GRID',          (0,0),(-1,-1), 0.5, MIDGRAY),
        ('TOPPADDING',    (0,0),(-1,-1), 9),
        ('BOTTOMPADDING', (0,0),(-1,-1), 9),
        ('LEFTPADDING',   (0,0),(-1,-1), 8),
        ('RIGHTPADDING',  (0,0),(-1,-1), 8),
    ]))
    story.append(t)

    # ── SECCIÓN 10: RESUMEN FINAL ─────────────────────────────────────────────
    story.append(PageBreak())
    section_header(story, styles, 'Resumen Ejecutivo', '📋')

    resumen = [
        ['Modelo de IA',         'Claude Haiku 4.5 (Anthropic)'],
        ['Mercados activos',     '4 — USA, Asia, Europa, Crypto'],
        ['Capital total',        '$1,284,225 USD (Paper Trading)'],
        ['Frecuencia',           'Análisis cada 15 minutos'],
        ['Modo operación',       'SWING (conservador)'],
        ['Riesgo máx/posición',  '20% del capital del mercado'],
        ['Máx. posiciones',      '3 por mercado simultáneamente'],
        ['Take Profit',          '+10% (SWING) / +4% (QUICK)'],
        ['Stop Loss',            '-5% (SWING) / -2% (QUICK)'],
        ['Venta parcial',        '+3%, +5%, +8% (25% cada nivel)'],
        ['Trailing Stop',        'Activa a +5%, distancia 3%'],
        ['Time Stop',            '48h SWING / 12h QUICK / 96h Crypto'],
        ['Auditoría',            'JSON Lines (trading_audit.jsonl)'],
        ['Interfaz de control',  'Telegram Bot'],
    ]
    para_res = [[Paragraph(r[0], styles['body_bold']),
                 Paragraph(r[1], styles['body'])] for r in resumen]
    t = Table(para_res, colWidths=[2.5*inch, 4*inch])
    t.setStyle(TableStyle([
        ('GRID',           (0,0),(-1,-1), 0.5, MIDGRAY),
        ('ROWBACKGROUNDS', (0,0),(-1,-1), [LIGHTBLUE, white]),
        ('TOPPADDING',     (0,0),(-1,-1), 8),
        ('BOTTOMPADDING',  (0,0),(-1,-1), 8),
        ('LEFTPADDING',    (0,0),(-1,-1), 12),
        ('RIGHTPADDING',   (0,0),(-1,-1), 12),
        ('VALIGN',         (0,0),(-1,-1), 'MIDDLE'),
    ]))
    story.append(t)

    story.append(Spacer(1, 16))
    colored_block(story, styles, NAVY, [
        'Conclusión',
        'STOA es un sistema de trading conservador, autónomo y long-only, con múltiples '
        'capas de protección de capital. Opera en 4 mercados globales con lógica técnica '
        'respaldada por inteligencia artificial. Todo queda auditado y controlable por Telegram.'
    ], bold_first=True)

    # ── BUILD ─────────────────────────────────────────────────────────────────
    doc.build(story)
    return path


path = build_pdf()
import os
size = os.path.getsize(path) / 1024
print(f"✅ PDF generado: {path}")
print(f"📄 Tamaño: {size:.1f} KB")
