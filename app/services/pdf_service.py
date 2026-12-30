from datetime import date, datetime
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.components.ui import LABEL_TIPO_EVENTO
from app.services.producao_service import eficiencia_simples
from app.utils.datas import para_br

COR_PRIMARIA = colors.HexColor("#0B6E5D")
COR_ZEBRA = colors.HexColor("#F5F7F6")
COR_TOTAL = colors.HexColor("#E3F2EE")
COR_BORDA = colors.HexColor("#CCCCCC")
COR_TEXTO_SUAVE = colors.HexColor("#555555")

MARGEM = 15 * mm
LARGURA_PAISAGEM = landscape(A4)[0] - 2 * MARGEM  # 267 mm
LARGURA_RETRATO = A4[0] - 2 * MARGEM  # 180 mm


def fmt_int(valor: int | float) -> str:
    """Formata inteiro com separador de milhar brasileiro (ex.: 2.286)."""
    return f"{int(round(valor)):,}".replace(",", ".")


def fmt_dec(valor: float, casas: int = 1) -> str:
    """Formata decimal com vírgula e milhar com ponto (ex.: 19,7 / 1.234,5)."""
    s = f"{float(valor):,.{casas}f}"
    return s.replace(",", "_").replace(".", ",").replace("_", ".")


def fmt_pct(valor: float, casas: int = 1) -> str:
    """Formata percentual com vírgula decimal (ex.: 47,6%)."""
    return f"{fmt_dec(valor, casas=casas)}%"


class _CanvasComRodape(rl_canvas.Canvas):
    """Canvas ReportLab que imprime data/hora de geração e 'Página X de Y' em todas as páginas."""

    def __init__(self, *args, gerado_em: str = "", **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._saved_page_states: list[dict] = []
        self._gerado_em = gerado_em or datetime.now().strftime("%d/%m/%Y %H:%M")

    def showPage(self) -> None:
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self) -> None:
        total_paginas = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self._desenhar_rodape(total_paginas)
            super().showPage()
        super().save()

    def _desenhar_rodape(self, total_paginas: int) -> None:
        largura, _ = self._pagesize
        self.saveState()
        self.setStrokeColor(COR_BORDA)
        self.setLineWidth(0.5)
        y_linha = 12 * mm
        self.line(MARGEM, y_linha, largura - MARGEM, y_linha)

        self.setFont("Helvetica", 8)
        self.setFillColor(COR_TEXTO_SUAVE)
        self.drawString(
            MARGEM,
            8 * mm,
            f"Gerado em {self._gerado_em} · Diário ACE",
        )
        self.drawRightString(
            largura - MARGEM,
            8 * mm,
            f"Página {self._pageNumber} de {total_paginas}",
        )
        self.restoreState()


def _fabrica_canvas(gerado_em: str):
    def _criar(*args, **kwargs):
        return _CanvasComRodape(*args, gerado_em=gerado_em, **kwargs)

    return _criar


def _estilos() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()
    normal = ParagraphStyle(
        "normal_ace",
        parent=base["Normal"],
        fontSize=8.5,
        leading=11,
    )
    titulo = ParagraphStyle(
        "titulo_ace",
        parent=base["Title"],
        fontSize=15,
        leading=18,
        alignment=0,  # alinhado à esquerda com as tabelas
        textColor=COR_PRIMARIA,
        spaceAfter=3,
    )
    sub = ParagraphStyle(
        "sub_ace",
        parent=normal,
        fontSize=9.5,
        leading=12,
        textColor=COR_TEXTO_SUAVE,
        spaceAfter=8,
    )
    h2 = ParagraphStyle(
        "h2_ace",
        parent=normal,
        fontSize=11.5,
        leading=14,
        fontName="Helvetica-Bold",
        textColor=COR_PRIMARIA,
        spaceBefore=6,
        spaceAfter=4,
        keepWithNext=True,
    )
    nota = ParagraphStyle(
        "nota_ace",
        parent=normal,
        fontSize=7.8,
        leading=10,
        textColor=COR_TEXTO_SUAVE,
        spaceBefore=4,
        spaceAfter=4,
    )
    return {
        "titulo": titulo,
        "sub": sub,
        "normal": normal,
        "h2": h2,
        "nota": nota,
    }


def _p(texto: str | None, normal: ParagraphStyle) -> Paragraph:
    """Envolve texto escapado em Paragraph para quebra de linha segura em tabelas."""
    seguro = escape(str(texto)) if texto else ""
    return Paragraph(seguro, normal)


def _resolver_larguras(
    col_widths: list[float | None], largura_total: float
) -> list[float]:
    """Substitui coluna None pela largura restante exata, garantindo 100% da largura útil."""
    fixas = sum(w for w in col_widths if w is not None)
    qtd_none = sum(1 for w in col_widths if w is None)
    if qtd_none == 0:
        return [float(w) for w in col_widths]  # type: ignore[arg-type]
    restante = max(10 * mm, (largura_total - fixas) / qtd_none)
    return [float(w) if w is not None else restante for w in col_widths]


def _tabela_padrao(
    dados: list[list],
    col_widths: list[float | None],
    largura_total: float,
    colunas_numericas: tuple[int, ...] = (),
    ultima_linha_total: bool = False,
) -> Table:
    larguras = _resolver_larguras(col_widths, largura_total)
    tabela = Table(dados, colWidths=larguras, repeatRows=1, hAlign="LEFT")
    comandos: list[tuple] = [
        ("BACKGROUND", (0, 0), (-1, 0), COR_PRIMARIA),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8.2),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("GRID", (0, 0), (-1, -1), 0.25, COR_BORDA),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, COR_ZEBRA]),
    ]
    for idx_col in colunas_numericas:
        comandos.append(("ALIGN", (idx_col, 0), (idx_col, -1), "RIGHT"))

    if ultima_linha_total and len(dados) > 1:
        comandos.extend(
            [
                ("BACKGROUND", (0, -1), (-1, -1), COR_TOTAL),
                ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
                ("LINEABOVE", (0, -1), (-1, -1), 0.8, COR_PRIMARIA),
            ]
        )

    tabela.setStyle(TableStyle(comandos))
    return tabela


def _formatar_fracao(fracao: float) -> str:
    if fracao >= 1:
        return "dia todo"
    if fracao == 0.5:
        return "meio período"
    if fracao == 0.25:
        return "um quarto do dia"
    return fmt_pct(fracao * 100, casas=0)


def _formatar_evento(ev) -> str:
    def campo(obj, nome, default=None):
        if isinstance(obj, dict):
            return obj.get(nome, default)
        return getattr(obj, nome, default)

    tipo_raw = campo(ev, "tipo", "outro")
    tipo = LABEL_TIPO_EVENTO.get(tipo_raw, str(tipo_raw).capitalize())
    try:
        fracao = float(campo(ev, "fracao", 0) or 0)
    except (TypeError, ValueError):
        fracao = 0.0
    if fracao >= 1:
        return tipo
    return f"{tipo} ({_formatar_fracao(fracao)})"


def _iso(d) -> str:
    return d if isinstance(d, str) else d.isoformat()


def _nome_bairro_de(p: dict, bairros_por_id: dict) -> str:
    if p.get("bairro_nome"):
        return str(p["bairro_nome"])
    b_id = p.get("bairro_id")
    if b_id is not None:
        b = bairros_por_id.get(b_id)
        if b:
            return str(b.get("nome") if isinstance(b, dict) else b)
    return "não informado"


def _tabela_consolidado_bairros(
    producoes: list[dict],
    bairros_por_id: dict,
    normal: ParagraphStyle,
    largura_total: float,
) -> Table | None:
    contagem: dict[str, dict] = {}
    for p in producoes:
        nome = _nome_bairro_de(p, bairros_por_id)
        if nome not in contagem:
            contagem[nome] = {
                "trab": 0,
                "fech": 0,
                "resg": 0,
                "rec": 0,
                "dias": set(),
            }
        info = contagem[nome]
        qtd = int(p.get("quantidade", 0) or 0)
        info["trab"] += qtd
        info["fech"] += int(p.get("fechados", 0) or 0)
        info["resg"] += int(p.get("resgatados", 0) or 0)
        info["rec"] += int(p.get("recusados", 0) or 0)
        if qtd > 0:
            info["dias"].add(_iso(p["data"]))

    if not contagem:
        return None

    linhas: list[list] = [
        [
            "Bairro",
            "Trab.",
            "Fech.",
            "Resg.",
            "Rec.",
            "Dias c/ prod.",
            "Média/dia",
        ]
    ]
    tot_t = tot_f = tot_r = tot_re = 0
    todos_dias: set[str] = set()

    for bairro in sorted(contagem.keys(), key=str.lower):
        info = contagem[bairro]
        qtd_dias = len(info["dias"])
        media = info["trab"] / qtd_dias if qtd_dias else 0.0
        tot_t += info["trab"]
        tot_f += info["fech"]
        tot_r += info["resg"]
        tot_re += info["rec"]
        todos_dias.update(info["dias"])
        linhas.append(
            [
                _p(bairro, normal),
                fmt_int(info["trab"]),
                fmt_int(info["fech"]),
                fmt_int(info["resg"]),
                fmt_int(info["rec"]),
                fmt_int(qtd_dias),
                fmt_dec(media, casas=1) if qtd_dias else "—",
            ]
        )

    media_geral = tot_t / len(todos_dias) if todos_dias else 0.0
    linhas.append(
        [
            "Total",
            fmt_int(tot_t),
            fmt_int(tot_f),
            fmt_int(tot_r),
            fmt_int(tot_re),
            fmt_int(len(todos_dias)),
            fmt_dec(media_geral, casas=1) if todos_dias else "—",
        ]
    )

    return _tabela_padrao(
        linhas,
        [None, 24 * mm, 22 * mm, 22 * mm, 22 * mm, 28 * mm, 26 * mm],
        largura_total=largura_total,
        colunas_numericas=(1, 2, 3, 4, 5, 6),
        ultima_linha_total=True,
    )


def _tabela_consolidado_atividades(
    producoes: list[dict],
    normal: ParagraphStyle,
    largura_total: float,
) -> Table | None:
    contagem: dict[str, dict] = {}
    for p in producoes:
        ativ = (p.get("atividade") or "").strip() or "não informado"
        if ativ not in contagem:
            contagem[ativ] = {
                "trab": 0,
                "fech": 0,
                "resg": 0,
                "rec": 0,
                "dias": set(),
            }
        info = contagem[ativ]
        qtd = int(p.get("quantidade", 0) or 0)
        info["trab"] += qtd
        info["fech"] += int(p.get("fechados", 0) or 0)
        info["resg"] += int(p.get("resgatados", 0) or 0)
        info["rec"] += int(p.get("recusados", 0) or 0)
        if qtd > 0:
            info["dias"].add(_iso(p["data"]))

    if not contagem:
        return None

    linhas: list[list] = [
        [
            "Atividade",
            "Trab.",
            "Fech.",
            "Resg.",
            "Rec.",
            "Dias c/ prod.",
            "Média/dia",
        ]
    ]
    tot_t = tot_f = tot_r = tot_re = 0
    todos_dias: set[str] = set()

    for ativ in sorted(contagem.keys(), key=str.lower):
        info = contagem[ativ]
        qtd_dias = len(info["dias"])
        media = info["trab"] / qtd_dias if qtd_dias else 0.0
        tot_t += info["trab"]
        tot_f += info["fech"]
        tot_r += info["resg"]
        tot_re += info["rec"]
        todos_dias.update(info["dias"])
        linhas.append(
            [
                _p(ativ, normal),
                fmt_int(info["trab"]),
                fmt_int(info["fech"]),
                fmt_int(info["resg"]),
                fmt_int(info["rec"]),
                fmt_int(qtd_dias),
                fmt_dec(media, casas=1) if qtd_dias else "—",
            ]
        )

    media_geral = tot_t / len(todos_dias) if todos_dias else 0.0
    linhas.append(
        [
            "Total",
            fmt_int(tot_t),
            fmt_int(tot_f),
            fmt_int(tot_r),
            fmt_int(tot_re),
            fmt_int(len(todos_dias)),
            fmt_dec(media_geral, casas=1) if todos_dias else "—",
        ]
    )

    return _tabela_padrao(
        linhas,
        [None, 24 * mm, 22 * mm, 22 * mm, 22 * mm, 28 * mm, 26 * mm],
        largura_total=largura_total,
        colunas_numericas=(1, 2, 3, 4, 5, 6),
        ultima_linha_total=True,
    )


def exportar_historico_pdf(
    caminho: str | Path,
    tr,
    producoes: list[dict],
    eventos: list[dict] | None = None,
    bairros_por_id: dict | None = None,
) -> None:
    """Gera o relatório completo de um TR (paisagem A4)."""
    eventos = eventos or []
    bairros_por_id = bairros_por_id or {}
    gerado_em = datetime.now().strftime("%d/%m/%Y %H:%M")

    doc = SimpleDocTemplate(
        str(caminho),
        pagesize=landscape(A4),
        leftMargin=MARGEM,
        rightMargin=MARGEM,
        topMargin=MARGEM,
        bottomMargin=18 * mm,
        title=f"Diário ACE - Produção TR {tr.numero}",
    )
    est = _estilos()
    normal = est["normal"]
    elementos: list = []

    elementos.append(
        Paragraph(f"Diário ACE — Relatório do TR {tr.numero}/{tr.ano}", est["titulo"])
    )
    elementos.append(
        Paragraph(
            f"Período: {para_br(tr.data_inicio)} a {para_br(tr.data_fim)} · "
            f"Meta: {fmt_int(tr.meta_min)}–{fmt_int(tr.meta_max)} imóveis",
            est["sub"],
        )
    )

    # Agrupa produções por data
    prod_por_data: dict[str, dict] = {}
    for p in producoes:
        dt = _iso(p["data"])
        if dt not in prod_por_data:
            prod_por_data[dt] = {
                "trab": 0,
                "fech": 0,
                "resg": 0,
                "rec": 0,
                "bairros": set(),
                "atividades": set(),
                "obs": [],
                "tem_reg": True,
            }
        slot = prod_por_data[dt]
        slot["trab"] += int(p.get("quantidade", 0) or 0)
        slot["fech"] += int(p.get("fechados", 0) or 0)
        slot["resg"] += int(p.get("resgatados", 0) or 0)
        slot["rec"] += int(p.get("recusados", 0) or 0)
        slot["bairros"].add(_nome_bairro_de(p, bairros_por_id))
        ativ = (p.get("atividade") or "").strip() or "não informado"
        slot["atividades"].add(ativ)
        if p.get("observacao"):
            slot["obs"].append(str(p["observacao"]))

    # Agrupa eventos por data
    ev_por_data: dict[str, list] = {}
    for ev in eventos:
        chave = _iso(ev["data"] if isinstance(ev, dict) else ev.data)
        ev_por_data.setdefault(chave, []).append(ev)

    todas_datas = sorted(set(prod_por_data.keys()) | set(ev_por_data.keys()))

    tot_trab = sum(v["trab"] for v in prod_por_data.values())
    tot_fech = sum(v["fech"] for v in prod_por_data.values())
    tot_resg = sum(v["resg"] for v in prod_por_data.values())
    tot_rec = sum(v["rec"] for v in prod_por_data.values())
    inicial = int(getattr(tr, "producao_inicial", 0) or 0)
    total_geral = tot_trab + inicial

    dias_com_prod = sum(1 for v in prod_por_data.values() if v["trab"] > 0)
    dias_zerados_ou_evento = sum(
        1
        for dt in todas_datas
        if prod_por_data.get(dt, {}).get("trab", 0) == 0
    )
    media_prod = tot_trab / dias_com_prod if dias_com_prod else 0.0
    pct_min = (total_geral / tr.meta_min * 100) if tr.meta_min else 0.0
    pct_max = (total_geral / tr.meta_max * 100) if tr.meta_max else 0.0
    efic_geral = eficiencia_simples(tot_trab, tot_fech, tot_rec)

    # Cabeçalho honesto e completo
    linhas_resumo = [
        [
            "Trabalhados (lançados)",
            "Produção inicial",
            "Total no TR",
            "Meta mínima",
            "Meta máxima",
            "Dias c/ produção",
            "Dias zerados/evento",
            "Média (dias c/ prod.)",
        ],
        [
            fmt_int(tot_trab),
            fmt_int(inicial),
            fmt_int(total_geral),
            f"{fmt_int(total_geral)} / {fmt_int(tr.meta_min)} ({fmt_pct(pct_min)})",
            f"{fmt_int(total_geral)} / {fmt_int(tr.meta_max)} ({fmt_pct(pct_max)})",
            fmt_int(dias_com_prod),
            fmt_int(dias_zerados_ou_evento),
            fmt_dec(media_prod, casas=1) if dias_com_prod else "—",
        ],
    ]
    elementos.append(
        _tabela_padrao(
            linhas_resumo,
            [29 * mm, 24 * mm, 24 * mm, 44 * mm, 44 * mm, 28 * mm, 34 * mm, None],
            largura_total=LARGURA_PAISAGEM,
            colunas_numericas=(0, 1, 2, 5, 6, 7),
        )
    )
    elementos.append(Spacer(1, 5 * mm))

    elementos.append(Paragraph("Produção diária e eventos", est["h2"]))

    if todas_datas:
        dados_tab: list[list] = [
            [
                "Data",
                "Bairro(s)",
                "Atividade(s)",
                "Trab.",
                "Fech.",
                "Resg.",
                "Rec.",
                "Efic.",
                "Eventos / Motivo",
                "Obs.",
            ]
        ]

        for dt in todas_datas:
            p = prod_por_data.get(dt)
            if p is not None:
                trab = p["trab"]
                fech = p["fech"]
                resg = p["resg"]
                rec = p["rec"]
                bairros_str = ", ".join(sorted(p["bairros"]))
                atividades_str = ", ".join(sorted(p["atividades"]))
                obs_str = " | ".join(p["obs"])
                efic_dia = (
                    fmt_pct(eficiencia_simples(trab, fech, rec), casas=0)
                    if (trab + fech + rec) > 0
                    else "—"
                )
            else:
                trab = fech = resg = rec = 0
                bairros_str = "—"
                atividades_str = "—"
                obs_str = ""
                efic_dia = "—"

            evs = ev_por_data.get(dt, [])
            ev_txt = ", ".join(_formatar_evento(e) for e in evs)

            dados_tab.append(
                [
                    para_br(date.fromisoformat(dt)),
                    _p(bairros_str, normal),
                    _p(atividades_str, normal),
                    fmt_int(trab),
                    fmt_int(fech),
                    fmt_int(resg),
                    fmt_int(rec),
                    efic_dia,
                    _p(ev_txt, normal),
                    _p(obs_str, normal),
                ]
            )

        dados_tab.append(
            [
                "Total",
                "",
                "",
                fmt_int(tot_trab),
                fmt_int(tot_fech),
                fmt_int(tot_resg),
                fmt_int(tot_rec),
                (
                    fmt_pct(efic_geral, casas=1)
                    if (tot_trab + tot_fech + tot_rec) > 0
                    else "—"
                ),
                f"{fmt_int(len(eventos))} evento(s)" if eventos else "",
                "",
            ]
        )

        elementos.append(
            _tabela_padrao(
                dados_tab,
                [
                    21 * mm,
                    38 * mm,
                    34 * mm,
                    14 * mm,
                    14 * mm,
                    14 * mm,
                    14 * mm,
                    16 * mm,
                    44 * mm,
                    None,
                ],
                largura_total=LARGURA_PAISAGEM,
                colunas_numericas=(3, 4, 5, 6, 7),
                ultima_linha_total=True,
            )
        )
        elementos.append(
            Paragraph(
                "Fórmula da eficiência: Trabalhados / (Trabalhados + Fechados + Recusados) × 100.",
                est["nota"],
            )
        )
    else:
        elementos.append(Paragraph("Nenhuma produção lançada neste TR.", normal))

    # Consolidados no fim do relatório do TR
    tab_b = _tabela_consolidado_bairros(
        producoes, bairros_por_id, normal, LARGURA_PAISAGEM
    )
    if tab_b is not None:
        elementos.append(Spacer(1, 4 * mm))
        elementos.append(Paragraph("Consolidado por bairro", est["h2"]))
        elementos.append(tab_b)

    tab_a = _tabela_consolidado_atividades(
        producoes, normal, LARGURA_PAISAGEM
    )
    if tab_a is not None:
        elementos.append(Spacer(1, 4 * mm))
        elementos.append(Paragraph("Consolidado por atividade", est["h2"]))
        elementos.append(tab_a)

    doc.build(elementos, canvasmaker=_fabrica_canvas(gerado_em))


def exportar_recuperacao_pdf(
    caminho: str | Path,
    tr,
    itens: list[dict],
) -> None:
    """Gera o PDF da lista de recuperação (retrato A4)."""
    gerado_em = datetime.now().strftime("%d/%m/%Y %H:%M")
    doc = SimpleDocTemplate(
        str(caminho),
        pagesize=A4,
        leftMargin=MARGEM,
        rightMargin=MARGEM,
        topMargin=MARGEM,
        bottomMargin=18 * mm,
        title=f"Diário ACE - Recuperação TR {tr.numero}",
    )
    est = _estilos()
    normal = est["normal"]
    elementos: list = []

    elementos.append(
        Paragraph(f"Diário ACE — Lista de Recuperação (TR {tr.numero}/{tr.ano})", est["titulo"])
    )
    elementos.append(
        Paragraph(
            f"Período: {para_br(tr.data_inicio)} a {para_br(tr.data_fim)}",
            est["sub"],
        )
    )

    contagem = {"fechado": 0, "atendida": 0, "abandonada": 0, "recusado": 0}
    for it in itens:
        if it["status"] in contagem:
            contagem[it["status"]] += 1

    elementos.append(
        Paragraph(
            f"Total de endereços: <b>{fmt_int(len(itens))}</b> — "
            f"Fechados: <b>{fmt_int(contagem['fechado'])}</b>, "
            f"Atendidos: <b>{fmt_int(contagem['atendida'])}</b>, "
            f"Abandonados: <b>{fmt_int(contagem['abandonada'])}</b>, "
            f"Recusados: <b>{fmt_int(contagem['recusado'])}</b>.",
            normal,
        )
    )
    elementos.append(Spacer(1, 5 * mm))

    if itens:
        dados: list[list] = [
            ["Bairro", "Origem", "Quadra", "Lado", "Rua", "Núm.", "Status", "Obs."]
        ]
        for it in itens:
            dt_orig = ""
            if it.get("data_origem"):
                try:
                    dt_orig = para_br(
                        date.fromisoformat(str(it["data_origem"])[:10])
                    )
                except ValueError:
                    dt_orig = str(it["data_origem"])
            dados.append(
                [
                    _p(it.get("bairro_nome") or "não informado", normal),
                    dt_orig or "—",
                    it.get("quarteirao") or "—",
                    it.get("lado") or "—",
                    _p(it.get("rua") or "", normal),
                    _p(it.get("numero") or "", normal),
                    it["status"].capitalize(),
                    _p(it.get("observacao") or "", normal),
                ]
            )
        elementos.append(
            _tabela_padrao(
                dados,
                [28 * mm, 19 * mm, 13 * mm, 13 * mm, 36 * mm, 15 * mm, 20 * mm, None],
                largura_total=LARGURA_RETRATO,
            )
        )
    else:
        elementos.append(
            Paragraph("Nenhum endereço cadastrado neste TR.", normal)
        )

    doc.build(elementos, canvasmaker=_fabrica_canvas(gerado_em))


def exportar_relatorio_anual_pdf(
    caminho: str | Path,
    dados: dict,
    hoje_ref: date | None = None,
) -> None:
    """Gera o relatório anual enxuto (consolidados por TR, bairro, atividade e eventos)."""
    ano = dados["ano"]
    trs = dados["trs"]
    hoje = hoje_ref or date.today()
    gerado_em = datetime.now().strftime("%d/%m/%Y %H:%M")

    doc = SimpleDocTemplate(
        str(caminho),
        pagesize=landscape(A4),
        leftMargin=MARGEM,
        rightMargin=MARGEM,
        topMargin=MARGEM,
        bottomMargin=18 * mm,
        title=f"Diário ACE - Relatório Anual {ano}",
    )
    est = _estilos()
    normal = est["normal"]
    elementos: list = []

    elementos.append(
        Paragraph(f"Diário ACE — Relatório Anual {ano}", est["titulo"])
    )

    # Contexto dos TRs no ano (concluídos, em andamento, futuros)
    trs_concluidos = sum(1 for r in trs if r["tr"].data_fim < hoje)
    trs_andamento = sum(
        1 for r in trs if r["tr"].data_inicio <= hoje <= r["tr"].data_fim
    )
    trs_futuros = sum(1 for r in trs if r["tr"].data_inicio > hoje)
    trs_com_prod = sum(
        1 for r in trs if r["dias_trabalhados"] > 0 or r["tr"].producao_inicial > 0
    )
    ano_fechado = trs_futuros == 0 and trs_andamento == 0
    todos_com_reg = trs_com_prod == len(trs) and len(trs) > 0

    ctx_trs = (
        f"{fmt_int(trs_concluidos)} concluído(s), "
        f"{fmt_int(trs_andamento)} em andamento, "
        f"{fmt_int(trs_futuros)} futuro(s) · "
        f"{fmt_int(trs_com_prod)} de {fmt_int(len(trs))} com produção"
    )
    elementos.append(Paragraph(f"Situação do ano: {ctx_trs}", est["sub"]))

    # Totais de fechados, resgatados e recusados no ano + separação de eventos ocorridos vs futuros
    todas_prods = [p for r in trs for p in r["producoes"]]
    tot_fech_ano = sum(int(p.get("fechados", 0) or 0) for p in todas_prods)
    tot_resg_ano = sum(int(p.get("resgatados", 0) or 0) for p in todas_prods)
    tot_rec_ano = sum(int(p.get("recusados", 0) or 0) for p in todas_prods)

    eventos_ocorridos: dict[str, int] = {}
    eventos_futuros: dict[str, int] = {}
    total_ev_ocorridos = 0
    total_ev_futuros = 0
    for r in trs:
        for ev in r["eventos"]:
            ev_data = ev.data if not isinstance(ev, dict) else date.fromisoformat(_iso(ev["data"]))
            ev_tipo = ev.tipo if not isinstance(ev, dict) else ev.get("tipo", "outro")
            if ev_data <= hoje:
                eventos_ocorridos[ev_tipo] = eventos_ocorridos.get(ev_tipo, 0) + 1
                total_ev_ocorridos += 1
            else:
                eventos_futuros[ev_tipo] = eventos_futuros.get(ev_tipo, 0) + 1
                total_ev_futuros += 1

    # Resumo geral do ano
    elementos.append(Paragraph("Resumo geral do ano", est["h2"]))

    total = dados["total_ano"]
    meta_min = dados["meta_min_ano"]
    meta_max = dados["meta_max_ano"]

    if ano_fechado and todos_com_reg and meta_min:
        meta_min_txt = f"{fmt_int(meta_min)} ({fmt_pct(total / meta_min * 100)} atingido)"
        meta_max_txt = f"{fmt_int(meta_max)} ({fmt_pct(total / meta_max * 100)} atingido)"
    else:
        meta_min_txt = (
            f"{fmt_int(meta_min)} (ano parcial — {fmt_int(trs_com_prod)} "
            f"de {fmt_int(len(trs))} TRs com produção)"
        )
        meta_max_txt = (
            f"{fmt_int(meta_max)} (referência anual completa)"
        )

    resumo: list[list] = [
        ["Indicador", "Valor"],
        ["Imóveis trabalhados no ano", fmt_int(total)],
        [
            "Fechados / Resgatados / Recusados",
            f"Fechados: {fmt_int(tot_fech_ano)} · "
            f"Resgatados: {fmt_int(tot_resg_ano)} · "
            f"Recusados: {fmt_int(tot_rec_ano)}",
        ],
        ["Meta mínima anual", meta_min_txt],
        ["Meta máxima anual", meta_max_txt],
        ["Dias com produção", fmt_int(dados["dias_trabalhados_ano"])],
        [
            "Média diária (dias com produção)",
            f"{fmt_dec(dados['media_diaria'], casas=1)} imóveis/dia"
            if dados["dias_trabalhados_ano"]
            else "—",
        ],
        ["Eventos ocorridos até a geração", fmt_int(total_ev_ocorridos)],
    ]
    if dados.get("dias_pe_ano", 0) > 0:
        resumo.append(
            ["Dias em P.E. (Ponto Estratégico)", fmt_int(dados["dias_pe_ano"])]
        )
    if dados["melhor_dia"]:
        md = dados["melhor_dia"]
        resumo.append(
            [
                "Melhor dia do ano",
                f"{para_br(date.fromisoformat(md['data']))} — {fmt_int(md['quantidade'])} imóveis",
            ]
        )

    elementos.append(
        _tabela_padrao(resumo, [75 * mm, None], largura_total=LARGURA_PAISAGEM)
    )
    elementos.append(Spacer(1, 5 * mm))

    # Consolidado por TR (tabela única enxuta)
    elementos.append(Paragraph("Consolidado por TR", est["h2"]))
    linhas_tr: list[list] = [
        [
            "TR",
            "Período",
            "Situação",
            "Trab.",
            "Fech.",
            "Resg.",
            "Rec.",
            "Dias c/ prod.",
            "Média/dia",
            "% Meta mín.",
        ]
    ]
    soma_trab_tr = 0
    soma_dias_tr = 0
    for item in trs:
        tr = item["tr"]
        if tr.data_fim < hoje:
            sit = "Concluído"
        elif tr.data_inicio <= hoje <= tr.data_fim:
            sit = "Em andamento"
        else:
            sit = "Futuro"

        tot_tr = item["total"]
        prods_tr = item["producoes"]
        f_tr = sum(int(p.get("fechados", 0) or 0) for p in prods_tr)
        r_tr = sum(int(p.get("resgatados", 0) or 0) for p in prods_tr)
        re_tr = sum(int(p.get("recusados", 0) or 0) for p in prods_tr)
        d_tr = item["dias_trabalhados"]
        med_tr = item["total_diario"] / d_tr if d_tr else 0.0
        pct_tr = (tot_tr / tr.meta_min * 100) if tr.meta_min else 0.0

        soma_trab_tr += tot_tr
        soma_dias_tr += d_tr

        linhas_tr.append(
            [
                f"TR {tr.numero}",
                f"{para_br(tr.data_inicio)} a {para_br(tr.data_fim)}",
                sit,
                fmt_int(tot_tr),
                fmt_int(f_tr),
                fmt_int(r_tr),
                fmt_int(re_tr),
                fmt_int(d_tr),
                fmt_dec(med_tr, casas=1) if d_tr else "—",
                fmt_pct(pct_tr) if (tot_tr > 0 or sit == "Concluído") else "—",
            ]
        )

    med_ano_tr = dados["media_diaria"] if dados["dias_trabalhados_ano"] else 0.0
    linhas_tr.append(
        [
            "Total",
            f"Ano {ano}",
            f"{fmt_int(trs_com_prod)}/{fmt_int(len(trs))} c/ prod.",
            fmt_int(soma_trab_tr),
            fmt_int(tot_fech_ano),
            fmt_int(tot_resg_ano),
            fmt_int(tot_rec_ano),
            fmt_int(soma_dias_tr),
            fmt_dec(med_ano_tr, casas=1) if dados["dias_trabalhados_ano"] else "—",
            fmt_pct(total / meta_min * 100) if (ano_fechado and todos_com_reg and meta_min) else "—",
        ]
    )

    elementos.append(
        _tabela_padrao(
            linhas_tr,
            [
                16 * mm,
                46 * mm,
                28 * mm,
                22 * mm,
                20 * mm,
                20 * mm,
                20 * mm,
                26 * mm,
                24 * mm,
                None,
            ],
            largura_total=LARGURA_PAISAGEM,
            colunas_numericas=(3, 4, 5, 6, 7, 8, 9),
            ultima_linha_total=True,
        )
    )
    elementos.append(Spacer(1, 5 * mm))

    # Consolidado por bairro (largura útil total)
    tab_b = _tabela_consolidado_bairros(
        todas_prods, {}, normal, LARGURA_PAISAGEM
    )
    if tab_b is not None:
        elementos.append(Paragraph("Consolidado por bairro", est["h2"]))
        elementos.append(tab_b)
        elementos.append(Spacer(1, 5 * mm))

    # Consolidado por atividade (largura útil total)
    tab_a = _tabela_consolidado_atividades(
        todas_prods, normal, LARGURA_PAISAGEM
    )
    if tab_a is not None:
        elementos.append(Paragraph("Consolidado por atividade", est["h2"]))
        elementos.append(tab_a)
        elementos.append(Spacer(1, 5 * mm))

    # Eventos ocorridos por tipo (excluindo futuros)
    if eventos_ocorridos:
        elementos.append(Paragraph("Eventos ocorridos no ano (por tipo)", est["h2"]))
        linhas_ev: list[list] = [["Tipo de evento", "Quantidade"]]
        for tipo, qtd in sorted(
            eventos_ocorridos.items(), key=lambda x: (-x[1], x[0])
        ):
            linhas_ev.append(
                [LABEL_TIPO_EVENTO.get(tipo, tipo.capitalize()), fmt_int(qtd)]
            )
        linhas_ev.append(["Total", fmt_int(total_ev_ocorridos)])
        elementos.append(
            _tabela_padrao(
                linhas_ev,
                [None, 40 * mm],
                largura_total=LARGURA_PAISAGEM,
                colunas_numericas=(1,),
                ultima_linha_total=True,
            )
        )
        elementos.append(Spacer(1, 4 * mm))

    # Eventos futuros separados em seção própria
    if eventos_futuros:
        elementos.append(
            Paragraph("Eventos programados (datas futuras)", est["h2"])
        )
        linhas_fut: list[list] = [["Tipo de evento", "Quantidade"]]
        for tipo, qtd in sorted(
            eventos_futuros.items(), key=lambda x: (-x[1], x[0])
        ):
            linhas_fut.append(
                [LABEL_TIPO_EVENTO.get(tipo, tipo.capitalize()), fmt_int(qtd)]
            )
        linhas_fut.append(["Total programado", fmt_int(total_ev_futuros)])
        elementos.append(
            _tabela_padrao(
                linhas_fut,
                [None, 40 * mm],
                largura_total=LARGURA_PAISAGEM,
                colunas_numericas=(1,),
                ultima_linha_total=True,
            )
        )

    doc.build(elementos, canvasmaker=_fabrica_canvas(gerado_em))
