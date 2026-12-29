import asyncio
from datetime import date, datetime
import flet as ft

from app.components.fluxo_producao import abrir_fluxo_producao
from app.components.formularios import resumo_contadores_chips
from app.components.tema import (
    FONT_CORPO,
    FONT_LEGENDA,
    FONT_SECAO,
    PADDING_TELA,
    RAIO_BOTAO,
    RAIO_CARD,
    SP_LG,
    SP_MD,
    SP_SM,
    SP_XS,
    fmt_num,
    plural,
    tokens,
)
from app.components.ui import (
    card,
    chip_status,
    chip_tipo_evento,
    divisor,
    item_lista,
    kpi,
    subtitulo_tela,
    texto_legenda,
    titulo_secao,
)
from app.services import (
    arboviroses_service,
    bairro_service,
    banco_horas_service,
    evento_service,
    producao_service,
    tr_service,
)
from app.services.meta_service import meta_do_dia
from app.utils.datas import para_br

DIAS_SEMANA = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]
LIMITE_META_DIARIA_ATINGIVEL = 45


def _cor_alerta_arbovirose(page: ft.Page, nivel: int) -> str:
    t = tokens(page)
    if nivel == 1:
        return t.success
    if nivel in (2, 3):
        return t.warning
    return t.danger


def _formatar_data_curta_iso(valor: str | None) -> str | None:
    if not valor:
        return None
    try:
        dt = datetime.fromisoformat(valor)
        return dt.strftime("%d/%m")
    except ValueError:
        return None


def _formatar_data_modelo(valor: str | None) -> str | None:
    if not valor:
        return None
    try:
        return para_br(date.fromisoformat(valor[:10]))
    except ValueError:
        return valor


def _renderizar_card_arboviroses(page: ft.Page, resumo: dict) -> ft.Control:
    """Renderiza o card compacto de arboviroses seguindo o sistema de design."""
    t = tokens(page)
    itens = resumo.get("itens") or []
    if not itens:
        return ft.Container(
            padding=ft.Padding.symmetric(horizontal=SP_MD, vertical=SP_SM),
            border_radius=RAIO_CARD,
            bgcolor=t.surface_alt,
            border=ft.Border.all(1, t.border),
            content=ft.Text(
                "Arboviroses: sem dados (sem conexão)",
                size=FONT_LEGENDA,
                color=t.text_muted,
            ),
        )

    semanas_distintas = {(i["ano"], i["semana"]) for i in itens}
    mesma_semana = len(semanas_distintas) == 1

    if mesma_semana:
        ref = itens[0]
        periodo_txt = f" ({ref['periodo']})" if ref.get("periodo") else ""
        titulo = (
            f"Arboviroses em {resumo['municipio']} · "
            f"SE {ref['semana']}/{ref['ano']}{periodo_txt}"
        )
    else:
        titulo = f"Arboviroses em {resumo['municipio']}"

    linhas: list[ft.Control] = [
        ft.Text(
            titulo,
            size=FONT_LEGENDA,
            weight=ft.FontWeight.W_600,
            color=t.text,
        ),
    ]

    for item in itens:
        cor_alerta = _cor_alerta_arbovirose(page, item.get("nivel", 1))
        casos = item["casos"]
        rotulo_notif = "notificado" if casos == 1 else "notificados"

        est_txt = ""
        if item.get("casos_est") is not None:
            if (
                item.get("casos_est_min") is not None
                and item.get("casos_est_max") is not None
            ):
                est_txt = (
                    f" (estimados: {item['casos_est']}, "
                    f"intervalo {item['casos_est_min']}–{item['casos_est_max']})"
                )
            else:
                est_txt = f" (estimados: {item['casos_est']})"

        se_inline = ""
        if not mesma_semana:
            p_txt = f" ({item['periodo']})" if item.get("periodo") else ""
            se_inline = f" · SE {item['semana']}/{item['ano']}{p_txt}"

        linha_principal = ft.Text(
            size=FONT_LEGENDA,
            color=t.text,
            spans=[
                ft.TextSpan(
                    f"● {item['nome']} (alerta {item['nivel_nome']})",
                    style=ft.TextStyle(
                        color=cor_alerta,
                        weight=ft.FontWeight.W_600,
                    ),
                ),
                ft.TextSpan(
                    f": {casos} {rotulo_notif} na semana{est_txt}{se_inline}"
                ),
            ],
        )

        partes_comp: list[str] = []
        if item.get("casos_ano_anterior") is not None:
            if item["semana_comparacao"] != item["semana"]:
                partes_comp.append(
                    f"SE {item['semana_comparacao']}/{item['ano_anterior']}: "
                    f"{item['casos_ano_anterior']}"
                )
            else:
                partes_comp.append(
                    f"Mesma semana em {item['ano_anterior']}: "
                    f"{item['casos_ano_anterior']}"
                )
        partes_comp.append(
            f"Acumulado {item['ano']}: {item['acumulado_atual']}"
        )
        if item.get("acumulado_anterior") is not None:
            partes_comp.append(
                f"até a SE {item['semana_comparacao']}/{item['ano_anterior']}: "
                f"{item['acumulado_anterior']}"
            )

        linha_comp = ft.Container(
            padding=ft.Padding.only(left=SP_MD),
            content=ft.Text(
                " · ".join(partes_comp),
                size=FONT_LEGENDA,
                color=t.text_muted,
            ),
        )
        linhas.append(ft.Column([linha_principal, linha_comp], spacing=2))

    falhas = resumo.get("falhas") or []
    if falhas:
        linhas.append(
            ft.Text(
                f"{', '.join(falhas)}: indisponível no momento",
                size=FONT_LEGENDA,
                color=t.text_muted,
            )
        )

    partes_rodape = [
        "Fonte: InfoDengue · dados preliminares, sujeitos a revisão"
    ]
    data_modelo = _formatar_data_modelo(resumo.get("versao_modelo"))
    if data_modelo:
        partes_rodape.append(f"modelo {data_modelo}")
    data_offline = _formatar_data_curta_iso(resumo.get("data_offline"))
    if data_offline:
        partes_rodape.append(f"dados de {data_offline}")

    linhas.append(
        ft.Text(
            " · ".join(partes_rodape),
            size=FONT_LEGENDA,
            color=t.text_muted,
        )
    )

    return card(page, ft.Column(linhas, spacing=SP_XS), padding=SP_MD)


def _chip_banco_horas(page: ft.Page) -> ft.Control | None:
    try:
        info = banco_horas_service.resumo_saldo()
        if info["horas"] == 0:
            return None
        tom = "success" if info["horas"] > 0 else "danger"
        return chip_status(
            page,
            f"BH {info['sinal']}{info['hhmm']}",
            tom=tom,
            icone=ft.Icons.SCHEDULE,
        )
    except Exception:
        return None


def _texto_faltam(n: int, complemento: str) -> str:
    verbo = "Falta" if n == 1 else "Faltam"
    return f"{verbo} {plural(n, 'imóvel', 'imóveis')} {complemento}"


def build(page: ft.Page) -> ft.Control:
    conteudo = ft.Column(
        scroll=ft.ScrollMode.AUTO, expand=True, spacing=0, controls=[]
    )
    estado_arbo: dict = {"resumo": None}
    slot_arboviroses = ft.Container(visible=False)

    # Sem formulário inline na tela Hoje -> sem estado pendente de saída
    page._hoje_dropdown = None
    page._hoje_tem_alteracao_fn = None
    page._hoje_salvar_fn = None

    async def _carregar_arboviroses() -> None:
        try:
            resumo = await asyncio.to_thread(
                arboviroses_service.obter_resumo_arboviroses
            )
            estado_arbo["resumo"] = resumo
            slot_arboviroses.content = _renderizar_card_arboviroses(page, resumo)
            slot_arboviroses.visible = True
            page.update()
        except Exception:
            pass

    def _recarregar_e_atualizar() -> None:
        montar()
        page.update()

    def _abrir_fluxo_novo(e=None) -> None:
        abrir_fluxo_producao(page, on_saved=_recarregar_e_atualizar)

    def _abrir_fluxo_data(d: date) -> None:
        abrir_fluxo_producao(
            page, data_inicial=d, on_saved=_recarregar_e_atualizar
        )

    def _abrir_edicao_registro(reg: dict) -> None:
        abrir_fluxo_producao(
            page, registro_edicao=reg, on_saved=_recarregar_e_atualizar
        )

    def montar() -> None:
        t = tokens(page)
        hoje = date.today()
        tr = tr_service.tr_por_data(hoje)

        if tr is None:
            conteudo.controls = [
                ft.Container(
                    padding=PADDING_TELA,
                    content=ft.Text(
                        "Nenhum TR cadastrado para hoje.",
                        size=FONT_CORPO,
                        color=t.text_muted,
                    ),
                )
            ]
            return

        eventos = evento_service.listar_eventos(tr.data_inicio, tr.data_fim)
        realizado = producao_service.total_realizado(tr.id)
        producoes_hoje = producao_service.listar_producoes_do_dia(hoje)

        produzido_hoje = sum(
            int(p.get("quantidade", 0) or 0) for p in producoes_hoje
        )
        info = meta_do_dia(
            tr, realizado, eventos, hoje, produzido_hoje=produzido_hoje
        )
        totais_hoje = {
            "quantidade": produzido_hoje,
            "fechados": sum(
                int(p.get("fechados", 0) or 0) for p in producoes_hoje
            ),
            "resgatados": sum(
                int(p.get("resgatados", 0) or 0) for p in producoes_hoje
            ),
            "recusados": sum(
                int(p.get("recusados", 0) or 0) for p in producoes_hoje
            ),
        }

        meta_min = int(round(info["meta_hoje_min"] or 0))
        meta_max = int(round(info["meta_hoje_max"] or 0))
        faltam_min = int(
            info.get("faltam_hoje_min", max(0, meta_min - produzido_hoje))
        )
        faltam_max = int(
            info.get("faltam_hoje_max", max(0, meta_max - produzido_hoje))
        )

        if produzido_hoje >= meta_max and meta_max > 0:
            cor_meta = t.success
            status_meta = "Meta do dia batida."
            icone_meta = ft.Icons.CHECK_CIRCLE_OUTLINE
        elif meta_min > 0 and produzido_hoje >= meta_min:
            cor_meta = t.warning
            status_meta = _texto_faltam(faltam_max, "para a meta máxima.")
            icone_meta = ft.Icons.EMOJI_EVENTS_OUTLINED
        elif faltam_min > LIMITE_META_DIARIA_ATINGIVEL:
            cor_meta = t.warning
            status_meta = (
                f"Meta diária ({fmt_num(meta_min)} imóveis) acima do atingível em um dia. "
                "Mantenha o ritmo possível e verifique eventos pendentes."
            )
            icone_meta = ft.Icons.INFO_OUTLINE
        else:
            cor_meta = t.danger
            status_meta = _texto_faltam(faltam_min, "para a meta mínima.")
            icone_meta = ft.Icons.TRENDING_UP

        inicial_visivel = getattr(tr, "producao_inicial", 0) > 0
        chip_bh = _chip_banco_horas(page)

        linha_contexto: list[ft.Control] = [
            subtitulo_tela(page, f"{para_br(hoje)} · TR {tr.numero}"),
        ]
        if chip_bh is not None:
            linha_contexto.append(chip_bh)

        chips_contadores = resumo_contadores_chips(
            produzido_hoje,
            totais_hoje,
            producao_service.eficiencia_simples,
            page=page,
        )

        if estado_arbo["resumo"] is not None:
            slot_arboviroses.content = _renderizar_card_arboviroses(
                page, estado_arbo["resumo"]
            )
            slot_arboviroses.visible = True

        btn_registrar = ft.Button(
            "Registrar produção",
            icon=ft.Icons.ADD_CIRCLE_OUTLINE,
            height=56,
            expand=True,
            on_click=_abrir_fluxo_novo,
            style=ft.ButtonStyle(
                bgcolor=t.primary,
                color=t.on_primary,
                shape=ft.RoundedRectangleBorder(radius=RAIO_BOTAO),
                padding=ft.Padding.symmetric(horizontal=SP_LG, vertical=SP_MD),
                text_style=ft.TextStyle(
                    size=FONT_SECAO, weight=ft.FontWeight.W_600
                ),
            ),
        )

        widgets: list[ft.Control] = [
            ft.Row(
                linha_contexto,
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                wrap=True,
            ),
            ft.Row(
                [
                    kpi(
                        page,
                        "Hoje",
                        fmt_num(produzido_hoje),
                        "imóveis",
                        tom="primary",
                        icone=ft.Icons.HOME_OUTLINED,
                        expand=True,
                    ),
                    kpi(
                        page,
                        "No TR",
                        fmt_num(realizado),
                        f"de {fmt_num(tr.meta_min)}–{fmt_num(tr.meta_max)}",
                        tom="primary",
                        icone=ft.Icons.INSIGHTS,
                        expand=True,
                    ),
                ],
                spacing=SP_MD,
            ),
        ]

        if inicial_visivel:
            widgets.append(
                texto_legenda(
                    page,
                    f"Inclui {plural(tr.producao_inicial, 'imóvel lançado', 'imóveis lançados')} como produção inicial.",
                )
            )

        if (
            totais_hoje["fechados"]
            or totais_hoje["resgatados"]
            or totais_hoje["recusados"]
        ):
            widgets.append(chips_contadores)

        widgets.append(slot_arboviroses)

        widgets.append(
            card(
                page,
                ft.Column(
                    [
                        ft.Row(
                            [
                                ft.Icon(icone_meta, color=cor_meta, size=24),
                                ft.Text(
                                    f"Meta de hoje: {fmt_num(meta_min)}–{fmt_num(meta_max)}",
                                    size=FONT_SECAO,
                                    weight=ft.FontWeight.W_600,
                                    color=t.text,
                                    expand=True,
                                ),
                            ],
                            spacing=SP_SM,
                        ),
                        ft.Text(
                            status_meta,
                            size=FONT_CORPO,
                            color=cor_meta,
                        ),
                        divisor(page),
                        texto_legenda(
                            page,
                            f"Peso do dia: {fmt_num(info['peso_hoje'], casas=2)}",
                        ),
                    ],
                    spacing=SP_SM,
                ),
            )
        )

        # Botão primário grande e único no lugar do antigo formulário inline
        widgets.append(ft.Row([btn_registrar]))

        if producoes_hoje:
            bairros_map = {
                b["id"]: b["nome"] for b in bairro_service.listar_todos()
            }
            itens_hoje: list[ft.Control] = []
            for p in producoes_hoje:
                b_nome = bairros_map.get(p.get("bairro_id"), "Sem bairro")
                ativ_p = (p.get("atividade") or "").strip()
                rotulo_b = f"{b_nome} · {ativ_p}" if ativ_p else b_nome
                qtd_p = int(p.get("quantidade", 0) or 0)
                itens_hoje.append(
                    item_lista(
                        page,
                        on_click=lambda e, reg=p: _abrir_edicao_registro(reg),
                        conteudo=ft.Column(
                            [
                                ft.Text(
                                    rotulo_b,
                                    size=FONT_CORPO,
                                    weight=ft.FontWeight.W_600,
                                    color=t.text,
                                ),
                                ft.Text(
                                    plural(qtd_p, "imóvel", "imóveis"),
                                    size=FONT_LEGENDA,
                                    color=t.text_muted,
                                ),
                            ],
                            spacing=2,
                        ),
                        acoes=[
                            ft.Icon(
                                ft.Icons.EDIT_OUTLINED,
                                size=18,
                                color=t.text_muted,
                            )
                        ],
                    )
                )
            widgets.append(
                card(
                    page,
                    ft.Column(
                        [
                            titulo_secao(page, "Lançamentos de hoje"),
                            *itens_hoje,
                        ],
                        spacing=SP_SM,
                    ),
                )
            )

        faltantes = producao_service.dias_sem_producao(hoje.year, hoje)
        if faltantes:
            widgets.append(
                _card_faltantes(
                    page, faltantes, ao_selecionar_dia=_abrir_fluxo_data
                )
            )

        conteudo.controls = [
            ft.Container(
                padding=PADDING_TELA,
                content=ft.Column(widgets, spacing=SP_MD),
            )
        ]

    montar()
    page.run_task(_carregar_arboviroses)
    return conteudo


def _card_faltantes(
    page: ft.Page,
    faltantes: list[dict],
    ao_selecionar_dia,
) -> ft.Control:
    """Card expansível (fechado por padrão) que abre o fluxo guiado na data escolhida."""
    t = tokens(page)
    total = len(faltantes)
    visiveis = faltantes[:10]
    restantes = total - len(visiveis)

    def _item_faltante(f: dict) -> ft.Control:
        d = f["data"]
        eventos = f["eventos"]
        texto_data = f"{para_br(d)} ({DIAS_SEMANA[d.weekday()]})"
        chips = [chip_tipo_evento(ev.tipo, page=page) for ev in eventos]

        return item_lista(
            page,
            on_click=lambda e, dt=d: ao_selecionar_dia(dt),
            conteudo=ft.Row(
                spacing=SP_SM,
                wrap=True,
                controls=[
                    ft.Text(
                        texto_data,
                        size=FONT_CORPO,
                        weight=ft.FontWeight.W_500,
                        color=t.text,
                    ),
                    *chips,
                ],
            ),
            acoes=[
                ft.Icon(
                    ft.Icons.CHEVRON_RIGHT,
                    size=20,
                    color=t.text_muted,
                )
            ],
        )

    itens_controles: list[ft.Control] = [_item_faltante(f) for f in visiveis]
    if restantes > 0:
        itens_controles.append(
            texto_legenda(
                page,
                f"E mais {plural(restantes, 'dia', 'dias')}. Veja o restante em Histórico.",
            )
        )

    tile = ft.ExpansionTile(
        expanded=False,
        leading=ft.Icon(
            ft.Icons.WARNING_AMBER_ROUNDED,
            color=t.warning,
            size=22,
        ),
        title=ft.Text(
            f"{plural(total, 'dia', 'dias')} sem registro",
            size=FONT_CORPO,
            weight=ft.FontWeight.W_600,
            color=t.text,
        ),
        subtitle=ft.Text(
            "Toque para ver e lançar dias úteis pendentes",
            size=FONT_LEGENDA,
            color=t.text_muted,
        ),
        tile_padding=ft.Padding.symmetric(horizontal=SP_MD, vertical=SP_XS),
        controls_padding=ft.Padding.only(
            left=SP_MD, right=SP_MD, bottom=SP_MD
        ),
        collapsed_text_color=t.text,
        text_color=t.text,
        icon_color=t.text_muted,
        collapsed_icon_color=t.text_muted,
        shape=ft.RoundedRectangleBorder(radius=RAIO_CARD),
        collapsed_shape=ft.RoundedRectangleBorder(radius=RAIO_CARD),
        controls=[ft.Column(itens_controles, spacing=SP_SM)],
    )

    return card(page, tile, padding=0)
