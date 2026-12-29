from dataclasses import asdict
from datetime import date
import flet as ft

from app.components.formularios import (
    criar_campos_producao,
    extrair_valores_producao,
)
from app.components.tema import (
    ALTURA_TOQUE_MIN,
    FONT_CORPO,
    FONT_LEGENDA,
    RAIO_BOTAO,
    SP_MD,
    SP_SM,
    SP_XS,
    fmt_num,
    plural,
    tokens,
)
from app.components.ui import (
    botao_primario,
    campo_data_picker,
    card,
    container_tela,
    divisor,
    snack,
    subtitulo_tela,
)
from app.services import (
    atividade_service,
    bairro_service,
    evento_service,
    import_service,
    pdf_service,
    producao_service,
    relatorio_service,
    tr_service,
)
from app.utils.datas import de_br, para_br
from app.utils.files import obter_file_picker
from app.utils.share import compartilhar_ou_salvar_pdf, salvar_pdf_com_picker
from app.views.historico_semanal import criar_item_producao, montar_visao_semanal


def build(page: ft.Page) -> ft.Control:
    t = tokens(page)
    hoje = date.today()
    todos = tr_service.listar_todos_trs()
    modo_visao = {"valor": "diario"}

    if not todos:
        return container_tela(
            page,
            [ft.Text("Nenhum TR cadastrado.", size=FONT_CORPO, color=t.text_muted)],
        )

    trs_por_ano: dict[int, list] = {}
    for tr_item in todos:
        trs_por_ano.setdefault(tr_item.ano, []).append(tr_item)
    for ano in trs_por_ano:
        trs_por_ano[ano].sort(key=lambda x: x.numero)

    anos_disponiveis = sorted(trs_por_ano.keys(), reverse=True)

    tr_ativo = tr_service.tr_por_data(hoje)
    ano_inicial = tr_ativo.ano if tr_ativo else anos_disponiveis[0]
    numero_inicial = (
        tr_ativo.numero if tr_ativo else trs_por_ano[ano_inicial][0].numero
    )

    estado = {"ano": ano_inicial, "numero": numero_inicial}
    picker = obter_file_picker(page)

    def tr_selecionado():
        lista = trs_por_ano.get(estado["ano"], [])
        return next((item for item in lista if item.numero == estado["numero"]), None)

    botoes_visao = ft.Row(spacing=SP_SM)

    def montar_botoes_visao() -> None:
        pal = tokens(page)
        botoes_visao.controls.clear()
        for valor, label in [("diario", "Diário"), ("semanal", "Semanal")]:
            ativo = modo_visao["valor"] == valor
            botoes_visao.controls.append(
                ft.TextButton(
                    label,
                    height=ALTURA_TOQUE_MIN,
                    expand=True,
                    on_click=lambda e, v=valor: definir_visao(v),
                    style=ft.ButtonStyle(
                        bgcolor=pal.primary if ativo else pal.surface_alt,
                        color=pal.on_primary if ativo else pal.text,
                        side=None if ativo else ft.BorderSide(1, pal.border),
                        shape=ft.RoundedRectangleBorder(radius=RAIO_BOTAO),
                        padding=ft.Padding.symmetric(horizontal=SP_MD, vertical=SP_SM),
                        text_style=ft.TextStyle(
                            size=FONT_CORPO,
                            weight=ft.FontWeight.W_600 if ativo else ft.FontWeight.W_500,
                        ),
                    ),
                )
            )

    def definir_visao(valor: str) -> None:
        modo_visao["valor"] = valor
        recarregar()
        page.update()

    montar_botoes_visao()

    lista_widget = ft.Column(spacing=SP_SM)
    total_lbl = subtitulo_tela(page, "")

    dropdown_ano = ft.Dropdown(
        label="Ano",
        options=[
            ft.dropdown.Option(key=str(a), text=str(a))
            for a in anos_disponiveis
        ],
        value=str(estado["ano"]),
        expand=True,
    )

    dropdown_numero = ft.Dropdown(
        label="TR",
        options=[],
        value=str(estado["numero"]),
        expand=True,
    )

    def atualizar_dropdown_numero() -> None:
        trs = trs_por_ano.get(estado["ano"], [])
        dropdown_numero.options = [
            ft.dropdown.Option(key=str(item.numero), text=f"TR {item.numero}")
            for item in trs
        ]
        numeros = {item.numero for item in trs}
        if estado["numero"] not in numeros:
            estado["numero"] = trs[0].numero if trs else 1
        dropdown_numero.value = str(estado["numero"])

    def on_ano_change(e) -> None:
        try:
            estado["ano"] = int(dropdown_ano.value)
        except (TypeError, ValueError):
            return
        atualizar_dropdown_numero()
        recarregar()
        page.update()

    def on_numero_change(e) -> None:
        try:
            estado["numero"] = int(dropdown_numero.value)
        except (TypeError, ValueError):
            return
        recarregar()
        page.update()

    dropdown_ano.on_select = on_ano_change
    dropdown_numero.on_select = on_numero_change
    atualizar_dropdown_numero()

    def recarregar() -> None:
        pal = tokens(page)
        tr = tr_selecionado()
        lista_widget.controls.clear()
        montar_botoes_visao()

        if tr is None:
            total_lbl.value = "TR não encontrado."
            return

        producoes = producao_service.listar_producoes_do_tr(tr.id)
        soma = sum(p["quantidade"] for p in producoes)
        dias_distintos = len({p["data"] for p in producoes})
        total_lbl.value = (
            f"TR {tr.numero} · {para_br(tr.data_inicio)} a {para_br(tr.data_fim)} · "
            f"{plural(soma, 'imóvel', 'imóveis')} em {plural(dias_distintos, 'dia', 'dias')}"
        )

        if not producoes:
            lista_widget.controls.append(
                ft.Text(
                    "Nenhuma produção registrada neste TR.",
                    size=FONT_CORPO,
                    color=pal.text_muted,
                )
            )
            return

        bairros_map = {
            b["id"]: b["nome"] for b in bairro_service.listar_todos()
        }

        if modo_visao["valor"] == "semanal":
            montar_visao_semanal(page, producoes, bairros_map, lista_widget)
        else:
            for p in producoes:
                lista_widget.controls.append(
                    criar_item_producao(page, p, bairros_map, recarregar)
                )

    def abrir_novo_lancamento(e) -> None:
        pal = tokens(page)
        tr = tr_selecionado()
        if tr is None:
            snack(page, "Nenhum TR selecionado.", tom="danger")
            return
        data_padrao = max(tr.data_inicio, min(hoje, tr.data_fim))

        campo_data, linha_data = campo_data_picker(page, data_padrao)
        bairros = bairro_service.listar_ativos()
        atividades = atividade_service.listar()
        campos = criar_campos_producao(page, bairros, atividades)
        erro = ft.Text("", size=FONT_LEGENDA, color=pal.danger)

        def salvar(ev) -> None:
            try:
                d = de_br(campo_data.value)
            except ValueError:
                erro.value = "Data inválida."
                page.update()
                return

            if d < tr.data_inicio or d > tr.data_fim:
                erro.value = "A data precisa estar dentro do TR selecionado."
                page.update()
                return

            if d > hoje:
                erro.value = "Não é possível lançar produção futura."
                page.update()
                return

            try:
                dados = extrair_valores_producao(campos)
            except ValueError:
                erro.value = "Quantidade inválida."
                page.update()
                return

            producao_service.registrar_producao(
                d,
                tr.id,
                dados["quantidade"],
                bairro_id=dados["bairro_id"],
                atividade=dados["atividade"],
                fechados=dados["fechados"],
                resgatados=dados["resgatados"],
                recusados=dados["recusados"],
                obs=dados["observacao"],
            )

            page.pop_dialog()
            snack(
                page,
                f"Lançado: {plural(dados['quantidade'], 'imóvel', 'imóveis')} em {para_br(d)}.",
            )
            recarregar()
            page.update()

        dialog = ft.AlertDialog(
            title=ft.Text(f"Novo lançamento — TR {tr.numero}/{tr.ano}"),
            content=ft.Column(
                [
                    linha_data,
                    campos["qtd_ui"],
                    campos["bairro_ui"],
                    campos["atividade"],
                    campos["linha_contadores"],
                    campos["obs"],
                    erro,
                ],
                tight=True,
                spacing=SP_MD,
                width=360,
                scroll=ft.ScrollMode.AUTO,
            ),
            actions=[
                ft.TextButton(
                    "Cancelar",
                    height=ALTURA_TOQUE_MIN,
                    on_click=lambda ev: page.pop_dialog(),
                ),
                botao_primario(page, "Salvar", on_click=salvar),
            ],
        )
        page.show_dialog(dialog)

    def _preparar_dados_pdf_historico(tr):
        producoes = producao_service.listar_producoes_do_tr(tr.id)
        eventos = [
            asdict(ev)
            for ev in evento_service.listar_eventos(
                tr.data_inicio, tr.data_fim
            )
        ]
        bairros_por_id = {b["id"]: b for b in bairro_service.listar_todos()}
        nome = f"producao_TR{tr.numero}_{tr.ano}_{date.today().isoformat()}.pdf"
        return producoes, eventos, bairros_por_id, nome

    async def exportar_pdf(e) -> None:
        pal = tokens(page)
        tr = tr_selecionado()
        if tr is None:
            snack(page, "Nenhum TR selecionado.", tom="danger")
            return

        producoes, eventos, bairros_por_id, nome = (
            _preparar_dados_pdf_historico(tr)
        )
        total = sum(p["quantidade"] for p in producoes)
        resumo_txt = (
            f"TR {tr.numero}/{tr.ano}\n"
            f"Período: {para_br(tr.data_inicio)} a {para_br(tr.data_fim)}\n"
            f"{plural(len(producoes), 'dia', 'dias')} com produção\n"
            f"{plural(total, 'imóvel', 'imóveis')} no total\n"
            f"{plural(len(eventos), 'evento', 'eventos')} no período"
        )

        async def _salvar():
            try:
                await salvar_pdf_com_picker(
                    page,
                    nome,
                    lambda caminho: pdf_service.exportar_historico_pdf(
                        caminho, tr, producoes, eventos, bairros_por_id
                    ),
                )
            except Exception as ex:
                snack(page, f"Erro ao gerar PDF: {ex}", tom="danger")

        def confirmar(ev):
            page.pop_dialog()
            page.run_task(_salvar)

        dialog = ft.AlertDialog(
            title=ft.Text("Gerar PDF do Histórico?"),
            content=ft.Column(
                [
                    ft.Text("Confira antes de gerar:", size=FONT_CORPO),
                    ft.Text(resumo_txt, size=FONT_LEGENDA, color=pal.text_muted),
                ],
                tight=True,
                spacing=SP_SM,
                width=340,
            ),
            actions=[
                ft.TextButton(
                    "Cancelar",
                    height=ALTURA_TOQUE_MIN,
                    on_click=lambda ev: page.pop_dialog(),
                ),
                botao_primario(page, "Gerar PDF", on_click=confirmar),
            ],
        )
        page.show_dialog(dialog)

    async def compartilhar_pdf(e) -> None:
        tr = tr_selecionado()
        if tr is None:
            snack(page, "Nenhum TR selecionado.", tom="danger")
            return
        try:
            producoes, eventos, bairros_por_id, nome = (
                _preparar_dados_pdf_historico(tr)
            )
            await compartilhar_ou_salvar_pdf(
                page,
                nome,
                f"Produção TR {tr.numero} — {tr.ano}",
                lambda caminho: pdf_service.exportar_historico_pdf(
                    caminho, tr, producoes, eventos, bairros_por_id
                ),
            )
        except Exception as ex:
            snack(page, f"Erro ao compartilhar: {ex}", tom="danger")

    def exportar_relatorio_anual(e) -> None:
        pal = tokens(page)
        ano = estado["ano"]

        async def _salvar():
            try:
                dados = relatorio_service.dados_do_ano(ano)
                nome = f"relatorio_anual_{ano}_{date.today().isoformat()}.pdf"
                await salvar_pdf_com_picker(
                    page,
                    nome,
                    lambda caminho: pdf_service.exportar_relatorio_anual_pdf(
                        caminho, dados
                    ),
                    titulo_dialogo="Salvar relatório anual",
                    msg_sucesso="Relatório salvo em",
                )
            except Exception as ex:
                snack(page, f"Erro ao gerar relatório: {ex}", tom="danger")

        def confirmar(ev):
            page.pop_dialog()
            page.run_task(_salvar)

        dialog = ft.AlertDialog(
            title=ft.Text("Gerar Relatório Anual?"),
            content=ft.Column(
                [
                    ft.Text(f"Ano: {ano}", size=FONT_CORPO),
                    ft.Text(
                        "Inclui todos os TRs, consolidado por bairro e por atividade.",
                        size=FONT_CORPO,
                    ),
                    ft.Text(
                        "O PDF fica em paisagem e pode ter várias páginas.",
                        size=FONT_LEGENDA,
                        color=pal.text_muted,
                    ),
                ],
                tight=True,
                spacing=SP_XS,
                width=340,
            ),
            actions=[
                ft.TextButton(
                    "Cancelar",
                    height=ALTURA_TOQUE_MIN,
                    on_click=lambda ev: page.pop_dialog(),
                ),
                botao_primario(page, "Gerar PDF", on_click=confirmar),
            ],
        )
        page.show_dialog(dialog)

    async def compartilhar_relatorio_anual(e) -> None:
        try:
            ano = estado["ano"]
            dados = relatorio_service.dados_do_ano(ano)
            nome = f"relatorio_anual_{ano}_{date.today().isoformat()}.pdf"
            await compartilhar_ou_salvar_pdf(
                page,
                nome,
                f"Relatório anual {ano} — Diário ACE",
                lambda caminho: pdf_service.exportar_relatorio_anual_pdf(
                    caminho, dados
                ),
                titulo_dialogo="Salvar relatório",
                msg_sucesso="Relatório salvo em",
            )
        except Exception as ex:
            snack(page, f"Erro ao compartilhar relatório: {ex}", tom="danger")

    async def importar_planilha(e) -> None:
        pal = tokens(page)
        try:
            arquivos = await picker.pick_files(
                dialog_title="Escolher planilha",
                allow_multiple=False,
                allowed_extensions=["csv", "xlsx", "xlsm"],
            )
            if not arquivos:
                return

            linhas = import_service.ler_planilha(arquivos[0].path)
            if not linhas:
                snack(
                    page,
                    "Nenhuma linha encontrada na planilha.",
                    tom="warning",
                )
                return

            preview = linhas[:5]
            preview_txt = "\n".join(
                f"• {para_br(l['data'])}: {plural(l['quantidade'], 'imóvel', 'imóveis')}"
                + (f" ({l['observacao']})" if l["observacao"] else "")
                for l in preview
            )
            resto = len(linhas) - len(preview)
            if resto > 0:
                preview_txt += f"\n... e mais {plural(resto, 'lançamento', 'lançamentos')}."

            def confirmar(ev):
                page.pop_dialog()
                try:
                    resumo = import_service.importar_linhas(linhas)
                    partes = [
                        f"{resumo['inseridos']} inseridos",
                        f"{resumo['atualizados']} atualizados",
                    ]
                    if resumo["ignorados"]:
                        partes.append(f"{len(resumo['ignorados'])} ignorados")
                    snack(
                        page,
                        "Importação concluída: " + ", ".join(partes) + ".",
                        tom="success",
                    )
                    recarregar()
                    page.update()
                except Exception as ex:
                    snack(page, f"Erro ao importar: {ex}", tom="danger")

            dialog = ft.AlertDialog(
                title=ft.Text("Importar planilha"),
                content=ft.Column(
                    [
                        ft.Text(
                            f"Encontrados {plural(len(linhas), 'lançamento', 'lançamentos')}.",
                            size=FONT_CORPO,
                        ),
                        ft.Text(
                            preview_txt,
                            size=FONT_LEGENDA,
                            color=pal.text_muted,
                        ),
                        ft.Text(
                            "Datas que já existem no sistema serão sobrescritas. "
                            "A importação considera todos os TRs, não apenas o selecionado.",
                            size=FONT_LEGENDA,
                            color=pal.warning,
                        ),
                    ],
                    tight=True,
                    spacing=SP_SM,
                    width=380,
                ),
                actions=[
                    ft.TextButton(
                        "Cancelar",
                        height=ALTURA_TOQUE_MIN,
                        on_click=lambda ev: page.pop_dialog(),
                    ),
                    botao_primario(page, "Importar", on_click=confirmar),
                ],
            )
            page.show_dialog(dialog)

        except import_service.ImportacaoErro as ex:
            snack(page, f"Erro na planilha: {ex}", tom="danger")
        except Exception as ex:
            snack(page, f"Erro inesperado: {ex}", tom="danger")

    menu_exportar = ft.PopupMenuButton(
        tooltip="Exportar e importar",
        content=ft.Container(
            height=ALTURA_TOQUE_MIN,
            padding=ft.Padding.symmetric(horizontal=SP_MD),
            border_radius=RAIO_BOTAO,
            bgcolor=t.surface,
            border=ft.Border.all(1, t.border),
            content=ft.Row(
                [
                    ft.Icon(ft.Icons.IOS_SHARE, size=18, color=t.text),
                    ft.Text(
                        "Exportar",
                        size=FONT_CORPO,
                        weight=ft.FontWeight.W_500,
                        color=t.text,
                    ),
                    ft.Icon(
                        ft.Icons.ARROW_DROP_DOWN, size=20, color=t.text_muted
                    ),
                ],
                spacing=SP_XS,
                tight=True,
            ),
        ),
        items=[
            ft.PopupMenuItem(
                icon=ft.Icons.PICTURE_AS_PDF_OUTLINED,
                content="Exportar PDF do TR",
                on_click=exportar_pdf,
            ),
            ft.PopupMenuItem(
                icon=ft.Icons.SHARE_OUTLINED,
                content="Compartilhar PDF do TR",
                on_click=compartilhar_pdf,
            ),
            ft.PopupMenuItem(),
            ft.PopupMenuItem(
                icon=ft.Icons.ASSESSMENT_OUTLINED,
                content="Relatório anual (PDF)",
                on_click=exportar_relatorio_anual,
            ),
            ft.PopupMenuItem(
                icon=ft.Icons.SHARE_OUTLINED,
                content="Compartilhar relatório anual",
                on_click=compartilhar_relatorio_anual,
            ),
            ft.PopupMenuItem(),
            ft.PopupMenuItem(
                icon=ft.Icons.UPLOAD_FILE_OUTLINED,
                content="Importar planilha",
                on_click=importar_planilha,
            ),
        ],
    )

    recarregar()

    return container_tela(
        page,
        [
            total_lbl,
            card(
                page,
                ft.Column(
                    [
                        ft.Row([dropdown_ano, dropdown_numero], spacing=SP_SM),
                        botoes_visao,
                        ft.Row(
                            [
                                botao_primario(
                                    page,
                                    "Novo lançamento",
                                    on_click=abrir_novo_lancamento,
                                    icone=ft.Icons.ADD,
                                    expand=True,
                                ),
                                menu_exportar,
                            ],
                            spacing=SP_SM,
                        ),
                    ],
                    spacing=SP_MD,
                ),
            ),
            card(
                page,
                ft.Column(
                    [
                        lista_widget,
                    ],
                    spacing=SP_SM,
                ),
            ),
        ],
    )
