import asyncio
from datetime import date, datetime
import flet as ft

from app.components.formularios import (
    atualizar_valores_formulario,
    criar_campos_producao,
    criar_stepper_numerico,
    extrair_valores_producao,
    resumo_contadores_chips,
)
from app.components.tema import (
    ALTURA_TOQUE_MIN,
    FONT_CORPO,
    FONT_LEGENDA,
    FONT_SECAO,
    PADDING_TELA,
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
    botao_primario,
    card,
    chip_status,
    chip_tipo_evento,
    divisor,
    item_lista,
    kpi,
    snack,
    subtitulo_tela,
    texto_legenda,
    titulo_secao,
)
from app.services import (
    arboviroses_service,
    atividade_service,
    bairro_service,
    banco_horas_service,
    config_service,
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
    conteudo = ft.Column(scroll=ft.ScrollMode.AUTO, expand=True, spacing=0, controls=[])
    estado_arbo: dict = {"resumo": None}
    slot_arboviroses = ft.Container(visible=False)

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
            "fechados": sum(int(p.get("fechados", 0) or 0) for p in producoes_hoje),
            "resgatados": sum(int(p.get("resgatados", 0) or 0) for p in producoes_hoje),
            "recusados": sum(int(p.get("recusados", 0) or 0) for p in producoes_hoje),
        }

        meta_min = int(round(info["meta_hoje_min"] or 0))
        meta_max = int(round(info["meta_hoje_max"] or 0))
        faltam_min = int(info.get("faltam_hoje_min", max(0, meta_min - produzido_hoje)))
        faltam_max = int(info.get("faltam_hoje_max", max(0, meta_max - produzido_hoje)))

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

        bairros = bairro_service.listar_ativos()
        atividades = atividade_service.listar()

        bairro_salvo_str = config_service.obter("ultimo_bairro_hoje")
        bairro_salvo_id = (
            int(bairro_salvo_str)
            if bairro_salvo_str
            else (bairros[0]["id"] if bairros else None)
        )

        prod_bairro_inicial = next(
            (
                p
                for p in producoes_hoje
                if p.get("bairro_id") == bairro_salvo_id
            ),
            {},
        )
        atividade_inicial = prod_bairro_inicial.get("atividade") or "Tratamento"
        valores_iniciais = (
            prod_bairro_inicial
            if prod_bairro_inicial
            else {
                "quantidade": 0,
                "bairro_id": bairro_salvo_id,
                "atividade": atividade_inicial,
            }
        )

        selecao_atual: dict = {
            "bairro_id": bairro_salvo_id,
            "atividade": atividade_inicial,
        }
        snapshot_salvo: dict = {
            "quantidade": int(valores_iniciais.get("quantidade", 0) or 0),
            "fechados": int(valores_iniciais.get("fechados", 0) or 0),
            "resgatados": int(valores_iniciais.get("resgatados", 0) or 0),
            "recusados": int(valores_iniciais.get("recusados", 0) or 0),
            "observacao": (valores_iniciais.get("observacao") or "").strip(),
        }

        def _estado_atual_formulario() -> dict:
            dados = extrair_valores_producao(campos)
            return {
                "quantidade": dados["quantidade"],
                "fechados": dados["fechados"],
                "resgatados": dados["resgatados"],
                "recusados": dados["recusados"],
                "observacao": (dados["observacao"] or "").strip(),
            }

        def _tem_alteracao_formulario() -> bool:
            try:
                return _estado_atual_formulario() != snapshot_salvo
            except (ValueError, TypeError):
                return True

        def _aplicar_selecao(b_id: int | None, ativ: str | None) -> None:
            selecao_atual["bairro_id"] = b_id
            selecao_atual["atividade"] = ativ or "Tratamento"
            if b_id is not None:
                config_service.definir("ultimo_bairro_hoje", str(b_id))
                campos["bairro"].value = str(b_id)
            campos["atividade"].value = selecao_atual["atividade"]

            ativ_chave = selecao_atual["atividade"].strip()
            prod_existente = next(
                (
                    p
                    for p in producoes_hoje
                    if p.get("bairro_id") == b_id
                    and (p.get("atividade") or "").strip() == ativ_chave
                ),
                None,
            )
            dados_alvo = (
                prod_existente
                if prod_existente
                else {
                    "quantidade": 0,
                    "bairro_id": b_id,
                    "atividade": selecao_atual["atividade"],
                    "fechados": 0,
                    "resgatados": 0,
                    "recusados": 0,
                    "observacao": "",
                }
            )
            atualizar_valores_formulario(campos, dados_alvo)
            snapshot_salvo.update(
                {
                    "quantidade": int(dados_alvo.get("quantidade", 0) or 0),
                    "fechados": int(dados_alvo.get("fechados", 0) or 0),
                    "resgatados": int(dados_alvo.get("resgatados", 0) or 0),
                    "recusados": int(dados_alvo.get("recusados", 0) or 0),
                    "observacao": (dados_alvo.get("observacao") or "").strip(),
                }
            )
            page._hoje_produzido_salvo = snapshot_salvo["quantidade"]
            campos["atualizar_croqui"]()
            page.update()

        def _persistir_selecao(
            b_id: int | None, ativ: str | None
        ) -> int:
            dados = extrair_valores_producao(campos)
            producao_service.registrar_producao(
                hoje,
                tr.id,
                dados["quantidade"],
                bairro_id=b_id,
                atividade=ativ,
                fechados=dados["fechados"],
                resgatados=dados["resgatados"],
                recusados=dados["recusados"],
                obs=dados["observacao"],
            )
            return dados["quantidade"]

        def _tentar_trocar_selecao(
            novo_bairro_id: int | None, nova_atividade: str | None
        ) -> None:
            if (
                novo_bairro_id == selecao_atual["bairro_id"]
                and (nova_atividade or "Tratamento") == selecao_atual["atividade"]
            ):
                campos["atualizar_croqui"]()
                return

            if not _tem_alteracao_formulario():
                _aplicar_selecao(novo_bairro_id, nova_atividade)
                return

            # Reverte visualmente até o usuário decidir
            if selecao_atual["bairro_id"] is not None:
                campos["bairro"].value = str(selecao_atual["bairro_id"])
            campos["atividade"].value = selecao_atual["atividade"]
            campos["atualizar_croqui"]()
            page.update()

            def _salvar_e_trocar(ev) -> None:
                page.pop_dialog()
                try:
                    _persistir_selecao(
                        selecao_atual["bairro_id"], selecao_atual["atividade"]
                    )
                except ValueError as ex:
                    snack(page, str(ex), tom="danger")
                    return
                if novo_bairro_id is not None:
                    config_service.definir(
                        "ultimo_bairro_hoje", str(novo_bairro_id)
                    )
                montar()
                page.update()

            def _descartar_e_trocar(ev) -> None:
                page.pop_dialog()
                _aplicar_selecao(novo_bairro_id, nova_atividade)

            dialog = ft.AlertDialog(
                title=ft.Text("Alteração não salva"),
                content=ft.Text(
                    "Você alterou os dados deste bairro sem salvar. "
                    "Deseja salvar antes de trocar?"
                ),
                actions=[
                    ft.TextButton(
                        "Cancelar",
                        height=ALTURA_TOQUE_MIN,
                        on_click=lambda ev: page.pop_dialog(),
                    ),
                    ft.TextButton(
                        "Descartar",
                        height=ALTURA_TOQUE_MIN,
                        on_click=_descartar_e_trocar,
                    ),
                    botao_primario(
                        page, "Salvar e trocar", on_click=_salvar_e_trocar
                    ),
                ],
            )
            page.show_dialog(dialog)

        def ao_mudar_bairro(b_id: int) -> None:
            _tentar_trocar_selecao(b_id, selecao_atual["atividade"])

        campos = criar_campos_producao(
            page,
            bairros,
            atividades,
            valores_iniciais=valores_iniciais,
            on_bairro_change=ao_mudar_bairro,
        )

        def ao_mudar_atividade(e) -> None:
            _tentar_trocar_selecao(
                selecao_atual["bairro_id"], campos["atividade"].value
            )

        campos["atividade"].on_select = ao_mudar_atividade

        def persistir_valores_atuais() -> int:
            return _persistir_selecao(
                selecao_atual["bairro_id"], selecao_atual["atividade"]
            )

        page._hoje_dropdown = campos["qtd"]
        page._hoje_produzido_salvo = snapshot_salvo["quantidade"]
        page._hoje_tem_alteracao_fn = _tem_alteracao_formulario
        page._hoje_salvar_fn = persistir_valores_atuais
        page._hoje_campos = campos

        def salvar(e) -> None:
            try:
                qtd = persistir_valores_atuais()
            except ValueError:
                snack(page, "Selecione um valor válido.", tom="danger")
                return
            snack(
                page,
                f"Salvo: {plural(qtd, 'imóvel', 'imóveis')} no bairro selecionado.",
            )
            montar()
            page.update()

        lista_lancados: list[ft.Control] = []
        for p in producoes_hoje:
            b_nome = next(
                (b["nome"] for b in bairros if b["id"] == p.get("bairro_id")),
                "Sem bairro",
            )
            ativ_p = (p.get("atividade") or "").strip()
            rotulo_b = f"{b_nome} ({ativ_p})" if ativ_p else b_nome
            qtd_p = int(p.get("quantidade", 0) or 0)
            lista_lancados.append(
                ft.Text(
                    f"• {rotulo_b}: {plural(qtd_p, 'imóvel', 'imóveis')}",
                    size=FONT_LEGENDA,
                    color=t.text_muted,
                )
            )

        widget_lancados = ft.Container(
            content=ft.Column(
                [
                    ft.Text(
                        "Lançamentos de hoje",
                        size=FONT_LEGENDA,
                        weight=ft.FontWeight.W_600,
                        color=t.text,
                    ),
                    *lista_lancados,
                ],
                spacing=SP_XS,
            ),
            visible=len(producoes_hoje) > 0,
            padding=ft.Padding.only(top=SP_SM),
        )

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

        if totais_hoje["fechados"] or totais_hoje["resgatados"] or totais_hoje["recusados"]:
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

        widgets.append(
            card(
                page,
                ft.Column(
                    [
                        titulo_secao(page, "Registrar produção"),
                        campos["bairro_ui"],
                        campos["atividade"],
                        campos["qtd_ui"],
                        campos["linha_contadores"],
                        campos["obs"],
                        ft.Row(
                            [
                                botao_primario(
                                    page,
                                    "Salvar produção do bairro",
                                    on_click=salvar,
                                    icone=ft.Icons.SAVE_OUTLINED,
                                    expand=True,
                                ),
                            ]
                        ),
                        widget_lancados,
                    ],
                    spacing=SP_MD,
                ),
            )
        )

        faltantes = producao_service.dias_sem_producao(hoje.year, hoje)
        if faltantes:
            widgets.append(_card_faltantes(page, faltantes, on_after_save=montar))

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
    on_after_save,
) -> ft.Control:
    """Card expansível (fechado por padrão) com contagem de dias sem registro."""
    t = tokens(page)

    def abrir_registro(d: date) -> None:
        tr = tr_service.tr_por_data(d)
        if tr is None:
            snack(page, "Sem TR cadastrado para essa data.", tom="danger")
            return

        campo_qtd, linha_qtd = criar_stepper_numerico(
            page, "Imóveis visitados", 0
        )
        campo_obs = ft.TextField(label="Observação (opcional)", value="")

        def salvar(ev) -> None:
            try:
                qtd = int((campo_qtd.value or "0").strip())
                if qtd < 0:
                    raise ValueError
            except ValueError:
                snack(page, "Digite uma quantidade válida.", tom="danger")
                return
            producao_service.registrar_producao(
                d,
                tr.id,
                qtd,
                obs=campo_obs.value.strip() or None,
            )
            page.pop_dialog()
            snack(
                page,
                f"Salvo: {plural(qtd, 'imóvel', 'imóveis')} em {para_br(d)}.",
            )
            on_after_save()
            page.update()

        dialog = ft.AlertDialog(
            title=ft.Text(
                f"Registrar {para_br(d)} ({DIAS_SEMANA[d.weekday()]})"
            ),
            content=ft.Column(
                [linha_qtd, campo_obs],
                tight=True,
                spacing=SP_MD,
                width=320,
            ),
            actions=[
                ft.TextButton(
                    "Cancelar",
                    height=ALTURA_TOQUE_MIN,
                    on_click=lambda e: page.pop_dialog(),
                ),
                botao_primario(page, "Salvar", on_click=salvar),
            ],
        )
        page.show_dialog(dialog)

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
            on_click=lambda e, dt=d: abrir_registro(dt),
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
