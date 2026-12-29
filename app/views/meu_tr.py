from datetime import date
import flet as ft

from app.components.tema import (
    FONT_CORPO,
    SP_MD,
    SP_SM,
    fmt_num,
    plural,
    tokens,
)
from app.components.ui import (
    barra_progresso,
    card,
    container_tela,
    kpi,
    subtitulo_tela,
    texto_legenda,
    titulo_secao,
)
from app.services import evento_service, producao_service, tr_service
from app.services.meta_service import calcular_metas
from app.utils.datas import para_br


def build(page: ft.Page) -> ft.Control:
    t = tokens(page)
    hoje = date.today()
    tr = tr_service.tr_por_data(hoje)
    if tr is None:
        return container_tela(
            page,
            [ft.Text("Sem TR ativo.", size=FONT_CORPO, color=t.text_muted)],
        )

    eventos = evento_service.listar_eventos(tr.data_inicio, tr.data_fim)
    realizado = producao_service.total_realizado(tr.id)
    info = calcular_metas(tr, realizado, eventos, hoje)

    pct_min = min(100.0, realizado / tr.meta_min * 100) if tr.meta_min else 0.0
    pct_max = min(100.0, realizado / tr.meta_max * 100) if tr.meta_max else 0.0

    dias_passados = max(1, (hoje - tr.data_inicio).days + 1)
    dias_totais = (tr.data_fim - tr.data_inicio).days + 1
    projecao = (
        int((realizado / dias_passados) * dias_totais)
        if dias_passados > 0
        else 0
    )

    meta_min_dia = info["meta_diaria_min"]
    meta_max_dia = info["meta_diaria_max"]
    meta_min_txt = fmt_num(meta_min_dia, casas=1) if meta_min_dia else "—"
    meta_max_txt = fmt_num(meta_max_dia, casas=1) if meta_max_dia else "—"

    tom_proj = "success" if projecao >= tr.meta_min else "danger"
    falta_min = int(info["falta_min"])
    falta_max = int(info["falta_max"])

    txt_falta_min = (
        "Meta mínima atingida."
        if falta_min <= 0
        else f"Faltam {plural(falta_min, 'imóvel', 'imóveis')}"
    )
    txt_falta_max = (
        "Meta máxima atingida."
        if falta_max <= 0
        else f"Faltam {plural(falta_max, 'imóvel', 'imóveis')}"
    )

    return container_tela(
        page,
        [
            subtitulo_tela(
                page,
                f"TR {tr.numero} · {para_br(tr.data_inicio)} a {para_br(tr.data_fim)}",
            ),
            ft.Row(
                [
                    kpi(
                        page,
                        "Realizado",
                        fmt_num(realizado),
                        "imóveis",
                        tom="primary",
                        icone=ft.Icons.HOME_OUTLINED,
                        expand=True,
                    ),
                    kpi(
                        page,
                        "Projeção",
                        fmt_num(projecao),
                        "no ritmo atual",
                        tom=tom_proj,
                        icone=ft.Icons.TRENDING_UP,
                        expand=True,
                    ),
                ],
                spacing=SP_MD,
            ),
            card(
                page,
                ft.Column(
                    [
                        barra_progresso(
                            pct_min,
                            page=page,
                            titulo=f"Meta mínima — {fmt_num(tr.meta_min)}",
                            tom="primary",
                        ),
                        texto_legenda(page, txt_falta_min),
                    ],
                    spacing=SP_SM,
                ),
            ),
            card(
                page,
                ft.Column(
                    [
                        barra_progresso(
                            pct_max,
                            page=page,
                            titulo=f"Meta máxima — {fmt_num(tr.meta_max)}",
                            tom="primary",
                        ),
                        texto_legenda(page, txt_falta_max),
                    ],
                    spacing=SP_SM,
                ),
            ),
            card(
                page,
                ft.Column(
                    [
                        titulo_secao(page, "Ritmo necessário até o fim do TR"),
                        ft.Row(
                            [
                                kpi(
                                    page,
                                    "Mín/dia",
                                    meta_min_txt,
                                    tom="primary",
                                    expand=True,
                                ),
                                kpi(
                                    page,
                                    "Máx/dia",
                                    meta_max_txt,
                                    tom="warning",
                                    expand=True,
                                ),
                            ],
                            spacing=SP_MD,
                        ),
                        texto_legenda(
                            page,
                            f"Capacidade restante: {fmt_num(info['capacidade'], casas=1)} dias úteis",
                        ),
                    ],
                    spacing=SP_SM,
                ),
            ),
        ],
    )
