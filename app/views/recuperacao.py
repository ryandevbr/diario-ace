from datetime import date
import logging
import flet as ft

from app.components.cadastro_recuperacao import abrir_cadastro_recuperacao
from app.components.tema import (
    ALTURA_TOQUE_MIN,
    FONT_CORPO,
    FONT_LEGENDA,
    FONT_SECAO,
    RAIO_BOTAO,
    SP_LG,
    SP_MD,
    SP_SM,
    SP_XS,
    plural,
    tokens,
)
from app.components.ui import (
    botao_icone,
    botao_primario,
    botao_secundario,
    card,
    chip_status,
    confirmar_exclusao,
    container_tela,
    item_lista,
    par_suave_do_tom,
    snack,
    subtitulo_tela,
    texto_legenda,
    titulo_secao,
)
from app.services import (
    bairro_service,
    pdf_service,
    quarteirao_service,
    recuperacao_service,
    tr_service,
)
from app.utils.datas import para_br
from app.utils.files import materializar_arquivo_picker, obter_file_picker
from app.utils.share import compartilhar_ou_salvar_pdf, salvar_pdf_com_picker

logger = logging.getLogger(__name__)

TOM_STATUS: dict[str, str] = {
    "fechado": "danger",
    "atendida": "success",
    "abandonada": "neutro",
    "recusado": "warning",
}

LABEL_STATUS: dict[str, str] = {
    "fechado": "Fechado",
    "atendida": "Atendida",
    "abandonada": "Abandonada",
    "recusado": "Recusado",
}


def build(page: ft.Page) -> ft.Control:
    t = tokens(page)
    hoje = date.today()
    tr = tr_service.tr_por_data(hoje)
    if tr is None:
        return container_tela(
            page,
            [
                ft.Text(
                    "Sem TR ativo para hoje.",
                    size=FONT_CORPO,
                    color=t.text_muted,
                )
            ],
        )

    picker = obter_file_picker(page)
    aba_ativa = {"valor": "enderecos"}
    filtro_atual: dict[str, str | int | None] = {
        "status": None,
        "quarteirao": None,
        "bairro_id": None,
    }

    botoes_aba = ft.Row(spacing=SP_SM)
    corpo_dinamico = ft.Column(spacing=SP_MD)

    # --- Estado da aba Endereços ---
    filtros_btns = ft.Row(spacing=SP_SM, wrap=True)
    lista = ft.Column(spacing=SP_SM, controls=[])
    resumo = texto_legenda(page, "")

    filtro_bairro_dd = ft.Dropdown(
        label="Filtrar por bairro",
        options=[ft.dropdown.Option(key="", text="Todos os bairros")],
        value="",
        expand=True,
    )
    filtro_quarteirao_dd = ft.Dropdown(
        label="Quarteirão",
        options=[ft.dropdown.Option(key="", text="Todos")],
        value="",
        expand=True,
    )

    def on_bairro_filtro_change(e) -> None:
        v = filtro_bairro_dd.value or ""
        filtro_atual["bairro_id"] = int(v) if v.isdigit() else None
        recarregar()

    def on_quarteirao_change(e) -> None:
        v = filtro_quarteirao_dd.value or ""
        filtro_atual["quarteirao"] = v or None
        recarregar()

    filtro_bairro_dd.on_select = on_bairro_filtro_change
    filtro_quarteirao_dd.on_select = on_quarteirao_change

    def _filtrar_itens(todos: list[dict]) -> list[dict]:
        itens = todos
        if filtro_atual["status"]:
            itens = [
                it for it in itens if it["status"] == filtro_atual["status"]
            ]
        if filtro_atual["bairro_id"] is not None:
            itens = [
                it
                for it in itens
                if it.get("bairro_id") == filtro_atual["bairro_id"]
            ]
        if filtro_atual["quarteirao"]:
            itens = [
                it
                for it in itens
                if it.get("quarteirao") == filtro_atual["quarteirao"]
            ]
        return itens

    def montar_filtros(todos: list[dict], contagem: dict[str, int]) -> None:
        pal = tokens(page)
        filtros_btns.controls.clear()
        opcoes = [
            (None, "Todas", "primary"),
            ("fechado", f"Fechadas ({contagem.get('fechado', 0)})", "danger"),
            ("atendida", f"Atendidas ({contagem.get('atendida', 0)})", "success"),
            ("abandonada", f"Abandonadas ({contagem.get('abandonada', 0)})", "neutro"),
            ("recusado", f"Recusados ({contagem.get('recusado', 0)})", "warning"),
        ]
        for valor, label, tom in opcoes:
            ativo = filtro_atual["status"] == valor
            fundo_suave, cor_texto_suave = par_suave_do_tom(page, tom)
            filtros_btns.controls.append(
                ft.TextButton(
                    label,
                    height=ALTURA_TOQUE_MIN,
                    on_click=lambda e, v=valor: definir_filtro(v),
                    style=ft.ButtonStyle(
                        bgcolor=fundo_suave if ativo else pal.surface,
                        color=cor_texto_suave if ativo else pal.text_muted,
                        side=ft.BorderSide(
                            1, cor_texto_suave if ativo else pal.border
                        ),
                        shape=ft.RoundedRectangleBorder(radius=RAIO_BOTAO),
                        padding=ft.Padding.symmetric(
                            horizontal=SP_MD, vertical=SP_SM
                        ),
                        text_style=ft.TextStyle(
                            size=FONT_LEGENDA,
                            weight=ft.FontWeight.W_600 if ativo else ft.FontWeight.W_500,
                        ),
                    ),
                )
            )

        bairros_presentes: dict[int, str] = {}
        for it in todos:
            if it.get("bairro_id") is not None:
                bairros_presentes[int(it["bairro_id"])] = (
                    it.get("bairro_nome") or f"Bairro #{it['bairro_id']}"
                )
        filtro_bairro_dd.options = [
            ft.dropdown.Option(key="", text="Todos os bairros"),
            *[
                ft.dropdown.Option(key=str(bid), text=bnome)
                for bid, bnome in sorted(
                    bairros_presentes.items(), key=lambda x: x[1].lower()
                )
            ],
        ]
        if filtro_atual["bairro_id"] in bairros_presentes:
            filtro_bairro_dd.value = str(filtro_atual["bairro_id"])
        else:
            filtro_atual["bairro_id"] = None
            filtro_bairro_dd.value = ""

        quarteiroes = sorted(
            {it.get("quarteirao") for it in todos if it.get("quarteirao")},
            key=lambda q: int(q) if str(q).isdigit() else 0,
        )
        filtro_quarteirao_dd.options = [
            ft.dropdown.Option(key="", text="Todos"),
            *[ft.dropdown.Option(key=q, text=f"Quadra {q}") for q in quarteiroes],
        ]
        if filtro_atual["quarteirao"] in quarteiroes:
            filtro_quarteirao_dd.value = filtro_atual["quarteirao"]
        else:
            filtro_atual["quarteirao"] = None
            filtro_quarteirao_dd.value = ""

    def definir_filtro(valor: str | None) -> None:
        filtro_atual["status"] = valor
        recarregar()

    def montar_resumo(contagem: dict[str, int]) -> None:
        total = sum(contagem.values())
        fech = contagem.get("fechado", 0)
        atend = contagem.get("atendida", 0)
        aband = contagem.get("abandonada", 0)
        resumo.value = (
            f"Total no TR: {plural(total, 'endereço', 'endereços')} — "
            f"{plural(fech, 'fechado', 'fechados')}, "
            f"{plural(atend, 'atendido', 'atendidos')}, "
            f"{plural(aband, 'abandonado', 'abandonados')}."
        )

    def montar_lista(itens_filtrados: list[dict]) -> None:
        pal = tokens(page)
        lista.controls.clear()
        if not itens_filtrados:
            lista.controls.append(
                ft.Text(
                    "Nenhum endereço cadastrado nesta categoria.",
                    size=FONT_CORPO,
                    color=pal.text_muted,
                )
            )
            return
        for item in itens_filtrados:
            lista.controls.append(_item_recuperacao(page, item, recarregar))

    def _itens_e_nome_pdf() -> tuple[list[dict], str]:
        todos = recuperacao_service.listar_por_tr(tr.id, None)
        itens = _filtrar_itens(todos)
        partes = []
        if filtro_atual["status"]:
            partes.append(str(filtro_atual["status"]))
        if filtro_atual["bairro_id"] is not None:
            partes.append(f"b{filtro_atual['bairro_id']}")
        if filtro_atual["quarteirao"]:
            partes.append(f"q{filtro_atual['quarteirao']}")
        sufixo = f"_{'_'.join(partes)}" if partes else ""
        nome = f"recuperacao_TR{tr.numero}{sufixo}_{date.today().isoformat()}.pdf"
        return itens, nome

    async def exportar_pdf(e) -> None:
        try:
            itens, nome = _itens_e_nome_pdf()
            await salvar_pdf_com_picker(
                page,
                nome,
                lambda caminho: pdf_service.exportar_recuperacao_pdf(
                    caminho, tr, itens
                ),
            )
        except Exception as ex:
            logger.exception("Erro ao exportar PDF de recuperação: %s", ex)
            snack(
                page,
                "Não foi possível salvar a lista em PDF. Tente novamente.",
                tom="danger",
            )

    async def compartilhar_pdf(e) -> None:
        try:
            itens, nome = _itens_e_nome_pdf()
            await compartilhar_ou_salvar_pdf(
                page,
                nome,
                f"Recuperação TR {tr.numero}",
                lambda caminho: pdf_service.exportar_recuperacao_pdf(
                    caminho, tr, itens
                ),
            )
        except Exception as ex:
            logger.exception("Erro ao compartilhar PDF de recuperação: %s", ex)
            snack(
                page,
                "Não foi possível compartilhar a lista em PDF. Tente novamente.",
                tom="danger",
            )

    def abrir_novo_endereco(e) -> None:
        abrir_cadastro_recuperacao(
            page=page,
            tr_id=tr.id,
            on_finish=lambda _: recarregar(),
        )

    # --- Estado da aba Quarteirões (croqui digital) ---
    estado_q: dict = {"bairro_id": None, "busca_rua": ""}

    async def importar_planilha_ruas(e) -> None:
        pal = tokens(page)
        try:
            arquivos = await picker.pick_files(
                dialog_title="Escolher planilha de ruas (.xlsx)",
                allow_multiple=False,
                allowed_extensions=["xlsx"],
                with_data=True,
            )
            if not arquivos:
                return
            copia = materializar_arquivo_picker(
                arquivos[0], prefixo="ruas_import_"
            )
            try:
                preview = quarteirao_service.ler_planilha_quarteiroes(
                    str(copia)
                )
            finally:
                copia.unlink(missing_ok=True)
        except quarteirao_service.QuarteiraoImportErro as ex:
            snack(page, str(ex), tom="danger")
            return
        except FileNotFoundError:
            snack(
                page,
                "A planilha selecionada não está disponível. Selecione novamente.",
                tom="warning",
            )
            return
        except Exception as ex:
            logger.exception("Erro ao ler planilha de quarteirões: %s", ex)
            snack(
                page,
                "Não foi possível ler a planilha. Verifique se o arquivo é .xlsx válido.",
                tom="danger",
            )
            return

        bairros_novos = preview["bairros_novos"]
        problemas = preview["linhas_problema"]
        chk_criar = ft.Checkbox(
            label=f"Criar bairros novos: {', '.join(bairros_novos)}",
            value=False,
            visible=len(bairros_novos) > 0,
        )

        linhas_prev: list[ft.Control] = [
            ft.Text(
                f"• {plural(preview['quarteiroes_novos'], 'quarteirão novo', 'quarteirões novos')}\n"
                f"• {plural(preview['quarteiroes_atualizados'], 'quarteirão atualizado', 'quarteirões atualizados')}\n"
                f"• {plural(len(problemas), 'linha com problema', 'linhas com problema')}",
                size=FONT_CORPO,
                color=pal.text,
            )
        ]
        if problemas:
            txt_prob = "\n".join(
                f"Linha {ln}: {mot}" for ln, mot in problemas[:6]
            )
            if len(problemas) > 6:
                txt_prob += f"\n... e mais {len(problemas) - 6}."
            linhas_prev.append(
                ft.Text(txt_prob, size=FONT_LEGENDA, color=pal.warning)
            )
        if bairros_novos:
            linhas_prev.append(chk_criar)

        def confirmar_imp(ev) -> None:
            page.pop_dialog()
            res = quarteirao_service.importar_quarteiroes(
                preview, criar_bairros_novos=bool(chk_criar.value)
            )
            if res["quarteiroes_salvos"] == 0 and res["ignorados_sem_bairro"] > 0:
                snack(
                    page,
                    "Nenhum quarteirão importado: marque 'Criar bairros novos' para incluir os bairros da planilha.",
                    tom="warning",
                )
            else:
                snack(
                    page,
                    f"Importados {plural(res['quarteiroes_salvos'], 'quarteirão', 'quarteirões')} "
                    f"({plural(res['ruas_salvas'], 'rua', 'ruas')}).",
                )
            recarregar()

        dialog = ft.AlertDialog(
            title=ft.Text(
                "Prévia da importação de ruas",
                size=FONT_SECAO,
                weight=ft.FontWeight.W_600,
            ),
            content=ft.Column(
                linhas_prev,
                tight=True,
                spacing=SP_SM,
                width=380,
                scroll=ft.ScrollMode.AUTO,
            ),
            actions=[
                ft.TextButton(
                    "Cancelar",
                    height=ALTURA_TOQUE_MIN,
                    on_click=lambda ev: page.pop_dialog(),
                ),
                botao_primario(page, "Importar", on_click=confirmar_imp),
            ],
        )
        page.show_dialog(dialog)
        page.update()

    def _montar_aba_enderecos() -> list[ft.Control]:
        pal = tokens(page)
        todos = recuperacao_service.listar_por_tr(tr.id, None)
        contagem: dict[str, int] = {}
        for it in todos:
            st = it["status"]
            contagem[st] = contagem.get(st, 0) + 1

        montar_resumo(contagem)
        montar_filtros(todos, contagem)
        montar_lista(_filtrar_itens(todos))

        btn_adicionar = ft.Button(
            "Adicionar endereço",
            icon=ft.Icons.ADD_LOCATION_ALT_OUTLINED,
            height=56,
            expand=True,
            on_click=abrir_novo_endereco,
            style=ft.ButtonStyle(
                bgcolor=pal.primary,
                color=pal.on_primary,
                shape=ft.RoundedRectangleBorder(radius=RAIO_BOTAO),
                padding=ft.Padding.symmetric(horizontal=SP_LG, vertical=SP_MD),
                text_style=ft.TextStyle(
                    size=FONT_SECAO, weight=ft.FontWeight.W_600
                ),
            ),
        )

        return [
            resumo,
            ft.Row([btn_adicionar]),
            ft.Row(
                [
                    botao_secundario(
                        page,
                        "Exportar PDF",
                        on_click=exportar_pdf,
                        icone=ft.Icons.PICTURE_AS_PDF_OUTLINED,
                        expand=True,
                    ),
                    botao_secundario(
                        page,
                        "Compartilhar",
                        on_click=compartilhar_pdf,
                        icone=ft.Icons.SHARE_OUTLINED,
                        expand=True,
                    ),
                ],
                spacing=SP_SM,
            ),
            card(
                page,
                ft.Column(
                    [
                        titulo_secao(page, "Filtrar endereços"),
                        filtros_btns,
                        ft.Row(
                            [filtro_bairro_dd, filtro_quarteirao_dd],
                            spacing=SP_SM,
                        ),
                    ],
                    spacing=SP_MD,
                ),
            ),
            lista,
        ]

    def _montar_aba_quarteiroes() -> list[ft.Control]:
        pal = tokens(page)
        bairros = bairro_service.listar_todos()
        if estado_q["bairro_id"] is None and bairros:
            estado_q["bairro_id"] = bairros[0]["id"]

        dd_bairro_q = ft.Dropdown(
            label="Bairro",
            options=[
                ft.dropdown.Option(key=str(b["id"]), text=b["nome"])
                for b in bairros
            ],
            value=str(estado_q["bairro_id"]) if estado_q["bairro_id"] else None,
        )

        def ao_mudar_bairro_q(e) -> None:
            if dd_bairro_q.value and dd_bairro_q.value.isdigit():
                estado_q["bairro_id"] = int(dd_bairro_q.value)
                recarregar()

        dd_bairro_q.on_select = ao_mudar_bairro_q

        lista_busca_col = ft.Column(spacing=SP_XS)

        def atualizar_busca_rua(termo: str) -> None:
            estado_q["busca_rua"] = termo
            lista_busca_col.controls.clear()
            if not termo.strip():
                return
            achados = quarteirao_service.buscar_por_rua(termo)
            if not achados:
                lista_busca_col.controls.append(
                    texto_legenda(page, "Nenhum quarteirão encontrado para essa rua.")
                )
                return
            for a in achados[:12]:
                lista_busca_col.controls.append(
                    item_lista(
                        page,
                        conteudo=ft.Text(
                            f"{a['bairro_nome']} · Quarteirão {a['quarteirao']} — {a['rua']}",
                            size=FONT_LEGENDA,
                            color=pal.text,
                        ),
                    )
                )

        campo_busca_rua = ft.TextField(
            label="Buscar rua (ex.: Guanabara)",
            value=estado_q["busca_rua"],
            prefix_icon=ft.Icons.SEARCH,
            on_change=lambda e: (
                atualizar_busca_rua(e.control.value or ""),
                page.update(),
            ),
        )
        atualizar_busca_rua(estado_q["busca_rua"])

        lista_qs = ft.Column(spacing=SP_SM)
        b_id_sel = estado_q["bairro_id"]
        if b_id_sel is not None:
            quarteiroes = quarteirao_service.listar_quarteiroes_do_bairro(b_id_sel)
            if not quarteiroes:
                lista_qs.controls.append(
                    texto_legenda(
                        page,
                        "Nenhum quarteirão cadastrado neste bairro. Importe uma planilha .xlsx acima.",
                    )
                )
            for q_info in quarteiroes:
                q_num = q_info["quarteirao"]

                def abrir_add_rua(ev, qn=q_num, bid=b_id_sel) -> None:
                    c_nova = ft.TextField(label="Nova rua")

                    def _salvar(ev2) -> None:
                        if not (c_nova.value or "").strip():
                            return
                        quarteirao_service.adicionar_rua(
                            bid, qn, c_nova.value.strip()
                        )
                        page.pop_dialog()
                        snack(page, "Rua adicionada ao quarteirão.")
                        recarregar()

                    page.show_dialog(
                        ft.AlertDialog(
                            title=ft.Text(f"Adicionar rua — Quarteirão {qn}"),
                            content=c_nova,
                            actions=[
                                ft.TextButton(
                                    "Cancelar",
                                    height=ALTURA_TOQUE_MIN,
                                    on_click=lambda _: page.pop_dialog(),
                                ),
                                botao_primario(page, "Salvar", on_click=_salvar),
                            ],
                        )
                    )

                linhas_ruas: list[ft.Control] = []
                for r_item in q_info["ruas"]:
                    def abrir_editar_rua(
                        ev, rid=r_item["id"], atual=r_item["rua"]
                    ) -> None:
                        c_edit = ft.TextField(label="Nome da rua", value=atual)

                        def _salvar(ev2) -> None:
                            if not (c_edit.value or "").strip():
                                return
                            quarteirao_service.atualizar_rua(
                                rid, c_edit.value.strip()
                            )
                            page.pop_dialog()
                            snack(page, "Rua atualizada.")
                            recarregar()

                        page.show_dialog(
                            ft.AlertDialog(
                                title=ft.Text("Editar rua"),
                                content=c_edit,
                                actions=[
                                    ft.TextButton(
                                        "Cancelar",
                                        height=ALTURA_TOQUE_MIN,
                                        on_click=lambda _: page.pop_dialog(),
                                    ),
                                    botao_primario(
                                        page, "Salvar", on_click=_salvar
                                    ),
                                ],
                            )
                        )

                    def pedir_remover_rua(
                        ev, rid=r_item["id"], nome=r_item["rua"]
                    ) -> None:
                        confirmar_exclusao(
                            page,
                            "Remover rua?",
                            f"Remover '{nome}' do quarteirão {q_num}?",
                            lambda: (
                                quarteirao_service.remover_rua(rid),
                                snack(page, "Rua removida.", tom="warning"),
                                recarregar(),
                            ),
                            label_confirmar="Remover",
                        )

                    linhas_ruas.append(
                        item_lista(
                            page,
                            conteudo=ft.Text(
                                r_item["rua"], size=FONT_CORPO, color=pal.text
                            ),
                            acoes=[
                                botao_icone(
                                    page,
                                    ft.Icons.EDIT_OUTLINED,
                                    abrir_editar_rua,
                                    tooltip="Editar rua",
                                ),
                                botao_icone(
                                    page,
                                    ft.Icons.DELETE_OUTLINE,
                                    pedir_remover_rua,
                                    tooltip="Remover rua",
                                    tom="danger",
                                ),
                            ],
                        )
                    )

                cab_q: list[ft.Control] = [
                    ft.Text(
                        f"Quarteirão {q_num}",
                        size=FONT_SECAO,
                        weight=ft.FontWeight.W_600,
                        color=pal.text,
                        expand=True,
                    )
                ]
                if q_info["percurso_fixo"]:
                    cab_q.append(
                        chip_status(page, "Percurso fixo", tom="warning")
                    )
                cab_q.append(
                    botao_icone(
                        page,
                        ft.Icons.ADD,
                        abrir_add_rua,
                        tooltip="Adicionar rua",
                        tom="primary",
                    )
                )

                lista_qs.controls.append(
                    card(
                        page,
                        ft.Column(
                            [
                                ft.Row(
                                    cab_q,
                                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                                ),
                                *linhas_ruas,
                            ],
                            spacing=SP_XS,
                        ),
                        padding=SP_MD,
                    )
                )

        return [
            ft.Row(
                [
                    botao_primario(
                        page,
                        "Importar ruas (.xlsx)",
                        icone=ft.Icons.UPLOAD_FILE_OUTLINED,
                        on_click=importar_planilha_ruas,
                        expand=True,
                    )
                ]
            ),
            card(
                page,
                ft.Column(
                    [
                        titulo_secao(page, "Consultar por rua"),
                        campo_busca_rua,
                        lista_busca_col,
                    ],
                    spacing=SP_SM,
                ),
            ),
            card(
                page,
                ft.Column(
                    [
                        titulo_secao(page, "Quarteirões por bairro"),
                        dd_bairro_q,
                    ],
                    spacing=SP_SM,
                ),
            ),
            lista_qs,
        ]

    def montar_botoes_aba() -> None:
        pal = tokens(page)
        botoes_aba.controls.clear()
        for val, lbl in [
            ("enderecos", "Endereços"),
            ("quarteiroes", "Quarteirões"),
        ]:
            ativo = aba_ativa["valor"] == val
            botoes_aba.controls.append(
                ft.TextButton(
                    lbl,
                    height=ALTURA_TOQUE_MIN,
                    expand=True,
                    on_click=lambda e, v=val: (
                        aba_ativa.__setitem__("valor", v),
                        recarregar(),
                    ),
                    style=ft.ButtonStyle(
                        bgcolor=pal.primary if ativo else pal.surface_alt,
                        color=pal.on_primary if ativo else pal.text,
                        side=None if ativo else ft.BorderSide(1, pal.border),
                        shape=ft.RoundedRectangleBorder(radius=RAIO_BOTAO),
                        text_style=ft.TextStyle(
                            size=FONT_CORPO,
                            weight=ft.FontWeight.W_600 if ativo else ft.FontWeight.W_500,
                        ),
                    ),
                )
            )

    def recarregar() -> None:
        montar_botoes_aba()
        if aba_ativa["valor"] == "quarteiroes":
            corpo_dinamico.controls = _montar_aba_quarteiroes()
        else:
            corpo_dinamico.controls = _montar_aba_enderecos()
        page.update()

    recarregar()

    return container_tela(
        page,
        [
            subtitulo_tela(
                page,
                f"TR {tr.numero} · {para_br(tr.data_inicio)} a {para_br(tr.data_fim)}",
            ),
            botoes_aba,
            corpo_dinamico,
        ],
    )


def _item_recuperacao(page: ft.Page, item: dict, recarregar) -> ft.Control:
    t = tokens(page)
    status = item["status"]
    tom = TOM_STATUS.get(status, "neutro")

    partes_rua = [item["rua"], item["numero"]]
    endereco = ", ".join(p for p in partes_rua if p)

    origem_partes: list[str] = []
    if item.get("bairro_nome"):
        origem_partes.append(str(item["bairro_nome"]))
    if item.get("data_origem"):
        try:
            origem_partes.append(
                f"fechado em {para_br(date.fromisoformat(item['data_origem'][:10]))}"
            )
        except ValueError:
            origem_partes.append(str(item["data_origem"]))
    origem_txt = " · ".join(origem_partes)

    local = []
    if item.get("quarteirao"):
        local.append(f"Quarteirão {item['quarteirao']}")
    if item.get("lado"):
        local.append(item["lado"])
    local_txt = " · ".join(local)

    def mudar_status(novo: str) -> None:
        if novo == "atendida":
            if item.get("resgate_contado"):
                recuperacao_service.marcar_atendida_e_resgatar(
                    item["id"], contar_resgate=False
                )
                snack(
                    page,
                    "Marcado como atendida (resgate já contabilizado anteriormente).",
                )
                recarregar()
                return

            def _confirmar_resgate(contar: bool) -> None:
                page.pop_dialog()
                res = recuperacao_service.marcar_atendida_e_resgatar(
                    item["id"], contar_resgate=contar
                )
                if res.get("resgate_somado"):
                    snack(
                        page,
                        "Marcado como atendida e +1 resgatado somado na produção de hoje.",
                    )
                else:
                    snack(page, "Marcado como atendida.")
                recarregar()

            dialog = ft.AlertDialog(
                title=ft.Text(
                    "Contar como resgatado?",
                    size=FONT_SECAO,
                    weight=ft.FontWeight.W_600,
                    color=t.text,
                ),
                content=ft.Text(
                    "Contar como resgatado na produção de hoje?",
                    size=FONT_CORPO,
                    color=t.text_muted,
                ),
                actions=[
                    ft.TextButton(
                        "Não",
                        height=ALTURA_TOQUE_MIN,
                        on_click=lambda ev: _confirmar_resgate(False),
                    ),
                    botao_primario(
                        page,
                        "Sim",
                        on_click=lambda ev: _confirmar_resgate(True),
                    ),
                ],
            )
            page.show_dialog(dialog)
            page.update()
            return

        recuperacao_service.atualizar_status(item["id"], novo)
        snack(page, f"Marcado como {LABEL_STATUS[novo].lower()}.")
        recarregar()

    def excluir(e) -> None:
        def _remover() -> None:
            recuperacao_service.remover(item["id"])
            snack(page, "Endereço removido.", tom="warning")
            recarregar()

        confirmar_exclusao(
            page,
            "Excluir endereço?",
            endereco,
            _remover,
        )

    def botao_status(valor: str, label: str, icone: str) -> ft.TextButton:
        ativo = valor == status
        tom_btn = TOM_STATUS.get(valor, "neutro")
        fundo_suave, cor_txt_suave = par_suave_do_tom(page, tom_btn)
        return ft.TextButton(
            label,
            icon=icone,
            height=ALTURA_TOQUE_MIN,
            on_click=lambda e, v=valor: mudar_status(v),
            style=ft.ButtonStyle(
                bgcolor=fundo_suave if ativo else t.surface_alt,
                color=cor_txt_suave if ativo else t.text_muted,
                side=ft.BorderSide(
                    1, cor_txt_suave if ativo else t.border
                ),
                shape=ft.RoundedRectangleBorder(radius=RAIO_BOTAO),
                padding=ft.Padding.symmetric(horizontal=SP_MD, vertical=SP_SM),
                text_style=ft.TextStyle(
                    size=FONT_LEGENDA,
                    weight=ft.FontWeight.W_600 if ativo else ft.FontWeight.W_500,
                ),
            ),
        )

    detalhes: list[ft.Control] = [
        ft.Text(
            endereco,
            weight=ft.FontWeight.W_600,
            size=FONT_CORPO,
            color=t.text,
        )
    ]
    if origem_txt:
        detalhes.append(
            ft.Text(origem_txt, size=FONT_LEGENDA, color=t.primary)
        )
    if local_txt:
        detalhes.append(
            ft.Text(local_txt, size=FONT_LEGENDA, color=t.text_muted)
        )
    if item.get("resgate_contado") and item.get("data_resgate"):
        try:
            dt_resg = para_br(date.fromisoformat(item["data_resgate"][:10]))
        except ValueError:
            dt_resg = str(item["data_resgate"])
        detalhes.append(
            ft.Text(
                f"Resgate contado em {dt_resg}",
                size=FONT_LEGENDA,
                color=t.success,
            )
        )
    if item.get("observacao"):
        detalhes.append(
            ft.Text(
                item["observacao"], size=FONT_LEGENDA, color=t.text_muted
            )
        )

    return card(
        page,
        ft.Column(
            [
                ft.Row(
                    [
                        ft.Column(detalhes, spacing=2, expand=True),
                        chip_status(page, LABEL_STATUS[status], tom=tom),
                        botao_icone(
                            page,
                            ft.Icons.DELETE_OUTLINE,
                            excluir,
                            tooltip="Excluir endereço",
                            tom="danger",
                        ),
                    ],
                    spacing=SP_SM,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                ft.Row(
                    [
                        botao_status("fechado", "Fechada", ft.Icons.LOCK_OUTLINE),
                        botao_status(
                            "atendida",
                            "Atendida",
                            ft.Icons.CHECK_CIRCLE_OUTLINE,
                        ),
                        botao_status("abandonada", "Abandonada", ft.Icons.BLOCK),
                        botao_status(
                            "recusado", "Recusado", ft.Icons.DO_NOT_DISTURB
                        ),
                    ],
                    spacing=SP_SM,
                    wrap=True,
                ),
            ],
            spacing=SP_SM,
        ),
        padding=SP_MD,
    )
