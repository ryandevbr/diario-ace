from datetime import date
from typing import Callable
import flet as ft

from app.components.tema import (
    ALTURA_TOQUE_MIN,
    FONT_CORPO,
    FONT_KPI,
    FONT_LEGENDA,
    SP_MD,
    SP_SM,
    fmt_duracao,
    plural,
    tokens,
)
from app.components.ui import (
    botao_icone,
    botao_primario,
    botao_secundario,
    campo_data_picker,
    card,
    confirmar_exclusao,
    divisor,
    item_lista,
    snack,
    texto_legenda,
    titulo_secao,
)
from app.services import (
    bairro_service,
    banco_horas_service,
    evento_service,
    tr_service,
)
from app.utils.datas import de_br, para_br
from app.utils.files import materializar_arquivo_picker
from app.utils.files import obter_file_picker


def criar_secao_trs(page: ft.Page) -> tuple[ft.Container, Callable[[], None]]:
    """Constrói a seção de gerenciamento de TRs e retorna (container, recarregar_fn)."""
    anos = tr_service.anos_disponiveis()
    lista_trs = ft.Column(spacing=SP_SM)

    dropdown_ano = ft.Dropdown(
        label="Ano",
        options=[ft.dropdown.Option(key=str(a), text=str(a)) for a in anos],
        value=str(anos[0]) if anos else str(date.today().year),
    )

    def recarregar_trs() -> None:
        t = tokens(page)
        anos_atuais = tr_service.anos_disponiveis()
        dropdown_ano.options = [
            ft.dropdown.Option(key=str(a), text=str(a)) for a in anos_atuais
        ]
        if dropdown_ano.value not in {str(a) for a in anos_atuais}:
            dropdown_ano.value = str(anos_atuais[0])

        lista_trs.controls.clear()
        try:
            ano = int(dropdown_ano.value)
        except (TypeError, ValueError):
            ano = date.today().year
        trs = tr_service.listar_trs(ano)
        if not trs:
            lista_trs.controls.append(
                ft.Text(
                    "Nenhum TR cadastrado para este ano.",
                    size=FONT_CORPO,
                    color=t.text_muted,
                )
            )
            return
        for tr in trs:
            lista_trs.controls.append(_item_tr(page, tr, recarregar_trs))

    def on_mudar_ano(e) -> None:
        recarregar_trs()
        page.update()

    dropdown_ano.on_select = on_mudar_ano

    campo_novo_ano = ft.TextField(
        label="Criar TRs de outro ano",
        hint_text="Ex.: 2027",
        expand=True,
        keyboard_type=ft.KeyboardType.NUMBER,
    )

    def criar_ano(e) -> None:
        try:
            ano = int((campo_novo_ano.value or "").strip())
        except ValueError:
            snack(page, "Digite um ano válido (ex.: 2027).", tom="danger")
            return
        tr_service.seed_trs_do_ano(ano)
        snack(
            page,
            f"TRs de {ano} criados. Ajuste as datas conforme o calendário.",
        )
        campo_novo_ano.value = ""
        dropdown_ano.value = str(ano)
        recarregar_trs()
        page.update()

    recarregar_trs()

    secao = card(
        page,
        ft.Column(
            [
                titulo_secao(page, "TRs do ano"),
                texto_legenda(
                    page,
                    "Ajuste as datas conforme o calendário enviado pelos supervisores.",
                ),
                dropdown_ano,
                lista_trs,
                divisor(page),
                ft.Row(
                    [
                        campo_novo_ano,
                        botao_secundario(page, "Criar ano", on_click=criar_ano),
                    ],
                    spacing=SP_SM,
                ),
            ],
            spacing=SP_MD,
        ),
    )
    return secao, recarregar_trs


def _item_tr(page: ft.Page, tr, recarregar: Callable[[], None]) -> ft.Control:
    t = tokens(page)

    def abrir_edicao(e) -> None:
        pal = tokens(page)
        campo_ini, linha_ini = campo_data_picker(
            page, tr.data_inicio, label="Início (DD/MM/AAAA)"
        )
        campo_fim, linha_fim = campo_data_picker(
            page, tr.data_fim, label="Fim (DD/MM/AAAA)"
        )
        campo_min = ft.TextField(
            label="Meta mínima",
            value=str(tr.meta_min),
            keyboard_type=ft.KeyboardType.NUMBER,
        )
        campo_max = ft.TextField(
            label="Meta máxima",
            value=str(tr.meta_max),
            keyboard_type=ft.KeyboardType.NUMBER,
        )
        campo_inicial = ft.TextField(
            label="Produção inicial",
            value=str(getattr(tr, "producao_inicial", 0)),
            keyboard_type=ft.KeyboardType.NUMBER,
        )
        erro = ft.Text("", size=FONT_LEGENDA, color=pal.danger)

        def salvar(ev) -> None:
            try:
                ini = de_br(campo_ini.value)
                fim = de_br(campo_fim.value)
                meta_min = int((campo_min.value or "").strip())
                meta_max = int((campo_max.value or "").strip())
                inicial = int((campo_inicial.value or "0").strip())
            except ValueError:
                erro.value = "Verifique datas e valores numéricos."
                page.update()
                return
            if ini > fim:
                erro.value = (
                    "A data de início não pode ser posterior à data de fim."
                )
                page.update()
                return
            if meta_min > meta_max:
                erro.value = "A meta mínima não pode ser maior que a máxima."
                page.update()
                return
            if inicial < 0:
                erro.value = "A produção inicial não pode ser negativa."
                page.update()
                return

            try:
                tr_service.atualizar_tr(
                    tr.id, ini, fim, meta_min, meta_max, inicial
                )
            except ValueError as ex:
                erro.value = str(ex)
                page.update()
                return
            page.pop_dialog()
            snack(page, f"TR {tr.numero} atualizado.")
            recarregar()
            page.update()

        dialog = ft.AlertDialog(
            title=ft.Text(f"Editar TR {tr.numero} — {tr.ano}"),
            content=ft.Column(
                [
                    linha_ini,
                    linha_fim,
                    campo_min,
                    campo_max,
                    campo_inicial,
                    erro,
                ],
                tight=True,
                spacing=SP_MD,
                width=380,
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

    inicial_txt = (
        f" · inicial: {tr.producao_inicial}"
        if getattr(tr, "producao_inicial", 0) > 0
        else ""
    )

    return item_lista(
        page,
        conteudo=ft.Column(
            [
                ft.Text(
                    f"TR {tr.numero}",
                    size=FONT_CORPO,
                    weight=ft.FontWeight.W_600,
                    color=t.text,
                ),
                ft.Text(
                    f"{para_br(tr.data_inicio)} a {para_br(tr.data_fim)}",
                    size=FONT_LEGENDA,
                    color=t.text_muted,
                ),
                ft.Text(
                    f"Meta: {tr.meta_min}–{tr.meta_max}{inicial_txt}",
                    size=FONT_LEGENDA,
                    color=t.text_muted,
                ),
            ],
            spacing=2,
        ),
        acoes=[
            botao_icone(
                page,
                ft.Icons.EDIT_OUTLINED,
                abrir_edicao,
                tooltip=f"Editar TR {tr.numero}",
                tom="neutro",
            )
        ],
    )


def criar_secao_bairros(
    page: ft.Page,
) -> tuple[ft.Container, Callable[[], None]]:
    """Constrói a seção de gerenciamento de Bairros e retorna (container, recarregar_fn)."""
    lista_bairros = ft.Column(spacing=SP_SM)
    campo_novo_bairro = ft.TextField(
        label="Novo bairro",
        hint_text="Ex.: Centro",
        expand=True,
    )

    def recarregar_bairros() -> None:
        t = tokens(page)
        lista_bairros.controls.clear()
        bairros = bairro_service.listar_todos()
        if not bairros:
            lista_bairros.controls.append(
                ft.Text(
                    "Nenhum bairro cadastrado.",
                    size=FONT_CORPO,
                    color=t.text_muted,
                )
            )
            return
        for b in bairros:
            lista_bairros.controls.append(
                _item_bairro(page, b, recarregar_bairros)
            )

    def criar_bairro(e) -> None:
        nome = (campo_novo_bairro.value or "").strip()
        if not nome:
            snack(page, "Digite um nome.", tom="danger")
            return
        if bairro_service.buscar_por_nome(nome):
            snack(page, f"'{nome}' já existe.", tom="warning")
            return
        bairro_service.criar(nome)
        campo_novo_bairro.value = ""
        snack(page, f"Bairro '{nome}' criado.")
        recarregar_bairros()
        page.update()

    def carregar_timoteo(e) -> None:
        inseridos = bairro_service.carregar_bairros_timoteo()
        if inseridos > 0:
            snack(
                page,
                f"{plural(inseridos, 'bairro', 'bairros')} de Timóteo carregados.",
            )
        else:
            snack(page, "Os bairros de Timóteo já estavam cadastrados.")
        recarregar_bairros()
        page.update()

    recarregar_bairros()

    secao = card(
        page,
        ft.Column(
            [
                titulo_secao(page, "Bairros"),
                texto_legenda(
                    page, "Bairros usados nos formulários de produção."
                ),
                ft.Row(
                    [
                        campo_novo_bairro,
                        botao_secundario(
                            page, "Adicionar", on_click=criar_bairro
                        ),
                    ],
                    spacing=SP_SM,
                ),
                ft.Row(
                    [
                        botao_secundario(
                            page,
                            "Carregar bairros de Timóteo",
                            icone=ft.Icons.LOCATION_CITY_OUTLINED,
                            on_click=carregar_timoteo,
                            expand=True,
                        ),
                    ]
                ),
                divisor(page),
                lista_bairros,
            ],
            spacing=SP_MD,
        ),
    )
    return secao, recarregar_bairros


def _item_bairro(page: ft.Page, b: dict, recarregar) -> ft.Control:
    t = tokens(page)
    ativo = bool(b.get("ativo", 1))
    tem_croqui = bool(b.get("croqui_path"))
    picker = obter_file_picker(page)

    def alternar(e) -> None:
        bairro_service.alternar_ativo(b["id"], not ativo)
        snack(
            page,
            f"'{b['nome']}' agora está {'inativo' if ativo else 'ativo'}.",
        )
        recarregar()
        page.update()

    def renomear(e) -> None:
        pal = tokens(page)
        campo = ft.TextField(label="Novo nome", value=b["nome"])
        erro = ft.Text("", size=FONT_LEGENDA, color=pal.danger)

        def salvar(ev) -> None:
            novo = (campo.value or "").strip()
            if not novo:
                erro.value = "Nome não pode ser vazio."
                page.update()
                return
            outro = bairro_service.buscar_por_nome(novo)
            if outro and outro["id"] != b["id"]:
                erro.value = "Já existe outro bairro com esse nome."
                page.update()
                return
            bairro_service.renomear(b["id"], novo)
            page.pop_dialog()
            snack(page, "Bairro renomeado.")
            recarregar()
            page.update()

        dialog = ft.AlertDialog(
            title=ft.Text(f"Renomear '{b['nome']}'"),
            content=ft.Column([campo, erro], tight=True, spacing=SP_MD, width=320),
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

    async def anexar_croqui(e) -> None:
        try:
            arquivos = await picker.pick_files(
                dialog_title="Escolher croqui (imagem ou PDF)",
                allow_multiple=False,
                allowed_extensions=["jpg", "jpeg", "png", "pdf"],
                with_data=True,
            )
            if not arquivos:
                return
            copia = materializar_arquivo_picker(
                arquivos[0], prefixo="croqui_import_"
            )
            try:
                bairro_service.salvar_croqui(b["id"], str(copia))
            finally:
                copia.unlink(missing_ok=True)
            snack(page, f"Croqui anexado ao bairro {b['nome']}.")
            recarregar()
            page.update()
        except Exception as ex:
            snack(page, f"Erro ao salvar croqui: {ex}", tom="danger")

    def remover_croqui_action(e) -> None:
        def _remover() -> None:
            bairro_service.remover_croqui(b["id"])
            snack(page, "Croqui removido.", tom="warning")
            recarregar()
            page.update()

        confirmar_exclusao(
            page,
            "Remover croqui?",
            f"Remover o croqui anexado ao bairro {b['nome']}?",
            _remover,
            label_confirmar="Remover",
        )

    acoes: list[ft.Control] = [
        botao_icone(
            page,
            ft.Icons.EDIT_OUTLINED,
            renomear,
            tooltip="Renomear bairro",
            tom="neutro",
        ),
    ]

    if tem_croqui:
        acoes.extend(
            [
                botao_icone(
                    page,
                    ft.Icons.MAP_OUTLINED,
                    anexar_croqui,
                    tooltip="Trocar croqui",
                    tom="primary",
                ),
                botao_icone(
                    page,
                    ft.Icons.DELETE_OUTLINE,
                    remover_croqui_action,
                    tooltip="Remover croqui",
                    tom="danger",
                ),
            ]
        )
    else:
        acoes.append(
            botao_icone(
                page,
                ft.Icons.UPLOAD_FILE_OUTLINED,
                anexar_croqui,
                tooltip="Anexar croqui",
                tom="neutro",
            )
        )

    acoes.append(
        ft.Switch(
            value=ativo,
            on_change=alternar,
            active_color=t.primary,
        )
    )

    return item_lista(
        page,
        conteudo=ft.Text(
            b["nome"],
            size=FONT_CORPO,
            color=t.text if ativo else t.text_muted,
        ),
        acoes=acoes,
    )


def criar_secao_banco_horas(
    page: ft.Page,
    picker: ft.FilePicker,
) -> tuple[ft.Container, Callable[[], None]]:
    """Constrói a seção do Banco de Horas e retorna (container, recarregar_fn)."""
    saldo_lbl = ft.Text("", size=FONT_KPI, weight=ft.FontWeight.W_600)
    totais_lbl = texto_legenda(page, "")
    lista_bh = ft.Column(spacing=SP_SM)

    def recarregar_bh() -> None:
        t = tokens(page)
        info = banco_horas_service.resumo_saldo()
        saldo_lbl.value = (
            f"{info['sinal']}{info['hhmm']}"
            + (f" ({info['dias']})" if info["horas"] != 0 else "")
        )
        saldo_lbl.color = t.success if info["horas"] >= 0 else t.danger

        ano_atual = date.today().year
        tot = banco_horas_service.total_por_tipo(ano_atual)
        totais_lbl.value = (
            f"Em {ano_atual}: +{banco_horas_service.formatar_horas(tot['trabalhada'])} "
            f"trabalhadas, −{banco_horas_service.formatar_horas(tot['compensacao'])} "
            f"compensadas. Equivalente a "
            f"{banco_horas_service.formatar_dias(info['horas'])} de folga."
        )

        atualizar_hdr = getattr(page, "_atualizar_header_bh", None)
        if callable(atualizar_hdr):
            atualizar_hdr()

        lista_bh.controls.clear()
        movs = banco_horas_service.listar_todos()
        if not movs:
            lista_bh.controls.append(
                ft.Text(
                    "Nenhuma movimentação cadastrada.",
                    size=FONT_CORPO,
                    color=t.text_muted,
                )
            )
            return
        for m in movs:
            lista_bh.controls.append(_item_banco_horas(page, m, recarregar_bh))

    async def importar_extrato(e) -> None:
        pal = tokens(page)
        try:
            arquivos = await picker.pick_files(
                dialog_title="Escolher extrato",
                allow_multiple=False,
                allowed_extensions=["csv", "xlsx", "xlsm"],
                with_data=True,
            )
            if not arquivos:
                return
            copia = materializar_arquivo_picker(
                arquivos[0], prefixo="extrato_import_"
            )
            try:
                linhas = banco_horas_service.ler_planilha(str(copia))
            finally:
                copia.unlink(missing_ok=True)
            if not linhas:
                snack(page, "Nenhuma linha encontrada.", tom="warning")
                return

            preview = "\n".join(
                f"• {para_br(l['data'])} — "
                f"{'+' if l['tipo'] == 'trabalhada' else '−'}"
                f"{banco_horas_service.formatar_horas(l['horas'])} "
                f"({l['tipo']})"
                for l in linhas[:5]
            )
            resto = len(linhas) - min(5, len(linhas))
            if resto > 0:
                preview += f"\n... e mais {plural(resto, 'linha', 'linhas')}."

            def confirmar(ev) -> None:
                page.pop_dialog()
                try:
                    resumo = banco_horas_service.importar_linhas(
                        linhas, substituir=True
                    )
                    snack(
                        page,
                        f"Importadas {plural(resumo['inseridos'], 'movimentação', 'movimentações')}.",
                    )
                    recarregar_bh()
                    page.update()
                except Exception as ex:
                    snack(page, f"Erro: {ex}", tom="danger")

            dialog = ft.AlertDialog(
                title=ft.Text("Importar extrato"),
                content=ft.Column(
                    [
                        ft.Text(
                            f"{plural(len(linhas), 'movimentação encontrada', 'movimentações encontradas')}.",
                            size=FONT_CORPO,
                        ),
                        ft.Text(
                            preview, size=FONT_LEGENDA, color=pal.text_muted
                        ),
                        ft.Text(
                            "A importação substitui TODAS as movimentações atuais. "
                            "Faça um backup antes se quiser preservar.",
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

        except banco_horas_service.BancoHorasErro as ex:
            snack(page, f"Erro no extrato: {ex}", tom="danger")
        except Exception as ex:
            snack(page, f"Erro inesperado: {ex}", tom="danger")

    recarregar_bh()

    secao = card(
        page,
        ft.Column(
            [
                titulo_secao(page, "Banco de Horas"),
                texto_legenda(
                    page,
                    "Controle de horas extras trabalhadas e compensações.",
                ),
                texto_legenda(page, "Saldo atual"),
                saldo_lbl,
                totais_lbl,
                ft.Row(
                    [
                        botao_primario(
                            page,
                            "Nova movimentação",
                            icone=ft.Icons.ADD,
                            on_click=lambda e: _abrir_dialogo_movimentacao(
                                page, recarregar_bh
                            ),
                            expand=True,
                        ),
                        botao_secundario(
                            page,
                            "Importar extrato",
                            icone=ft.Icons.UPLOAD_FILE_OUTLINED,
                            on_click=importar_extrato,
                            expand=True,
                        ),
                    ],
                    spacing=SP_SM,
                ),
                divisor(page),
                titulo_secao(page, "Movimentações"),
                lista_bh,
            ],
            spacing=SP_MD,
        ),
    )
    return secao, recarregar_bh


def _abrir_dialogo_movimentacao(
    page: ft.Page,
    recarregar: Callable[[], None],
    mov_existente: dict | None = None,
) -> None:
    """Abre diálogo para criar ou editar uma movimentação do Banco de Horas."""
    pal = tokens(page)
    editando = mov_existente is not None
    data_ini = (
        date.fromisoformat(mov_existente["data"]) if editando else date.today()
    )
    horas_ini = (
        banco_horas_service.formatar_horas(mov_existente["horas"])
        if editando
        else "08:00"
    )
    tipo_ini = mov_existente["tipo"] if editando else "trabalhada"
    desc_ini = (mov_existente.get("descricao") or "") if editando else ""

    campo_data, linha_data = campo_data_picker(page, data_ini)
    campo_horas = ft.TextField(
        label="Horas (HH:MM)",
        hint_text="Ex.: 08:00",
        value=horas_ini,
    )
    dropdown_tipo = ft.Dropdown(
        label="Tipo",
        options=[
            ft.dropdown.Option(key="trabalhada", text="Horas trabalhadas"),
            ft.dropdown.Option(key="compensacao", text="Compensação"),
        ],
        value=tipo_ini,
    )
    campo_desc = ft.TextField(label="Descrição (opcional)", value=desc_ini)
    erro = ft.Text("", size=FONT_LEGENDA, color=pal.danger)

    def salvar(ev) -> None:
        try:
            d = de_br(campo_data.value)
        except ValueError:
            erro.value = "Data inválida."
            page.update()
            return
        try:
            horas = banco_horas_service.parse_horas(campo_horas.value)
            desc = (campo_desc.value or "").strip() or None
            if editando:
                banco_horas_service.atualizar(
                    mov_existente["id"],
                    d,
                    horas,
                    dropdown_tipo.value,
                    desc,
                )
            else:
                banco_horas_service.adicionar(
                    d, horas, dropdown_tipo.value, desc
                )
        except Exception as ex:
            erro.value = str(ex)
            page.update()
            return

        page.pop_dialog()
        snack(
            page,
            "Movimentação atualizada."
            if editando
            else "Movimentação registrada.",
        )
        recarregar()
        page.update()

        if not editando and dropdown_tipo.value == "compensacao":
            _sugerir_evento_calendario(page, d, horas, desc)

    dialog = ft.AlertDialog(
        title=ft.Text(
            "Editar movimentação" if editando else "Nova movimentação"
        ),
        content=ft.Column(
            [
                linha_data,
                campo_horas,
                dropdown_tipo,
                campo_desc,
                erro,
            ],
            tight=True,
            spacing=SP_MD,
            width=380,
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


def _item_banco_horas(
    page: ft.Page,
    m: dict,
    recarregar: Callable[[], None],
) -> ft.Control:
    t = tokens(page)
    positivo = m["tipo"] == "trabalhada"
    sinal = "+" if positivo else "−"
    cor = t.success if positivo else t.danger
    data_br = para_br(date.fromisoformat(m["data"]))
    horas_txt = banco_horas_service.formatar_horas(m["horas"])

    def excluir(e) -> None:
        def _remover() -> None:
            banco_horas_service.remover(m["id"])
            snack(page, "Movimentação removida.", tom="warning")
            recarregar()
            page.update()

        confirmar_exclusao(
            page,
            "Excluir movimentação?",
            f"{data_br} — {sinal}{horas_txt}",
            _remover,
        )

    detalhes: list[ft.Control] = [
        ft.Text(
            data_br,
            weight=ft.FontWeight.W_600,
            size=FONT_CORPO,
            color=t.text,
        ),
        ft.Text(
            f"{sinal}{horas_txt} · {banco_horas_service.LABEL_TIPO.get(m['tipo'], m['tipo'])}",
            size=FONT_LEGENDA,
            color=cor,
            weight=ft.FontWeight.W_600,
        ),
    ]
    if m.get("descricao"):
        detalhes.append(
            ft.Text(
                m["descricao"], size=FONT_LEGENDA, color=t.text_muted
            )
        )

    return item_lista(
        page,
        conteudo=ft.Column(detalhes, spacing=2),
        acoes=[
            botao_icone(
                page,
                ft.Icons.EDIT_OUTLINED,
                lambda e: _abrir_dialogo_movimentacao(
                    page, recarregar, mov_existente=m
                ),
                tooltip="Editar movimentação",
                tom="neutro",
            ),
            botao_icone(
                page,
                ft.Icons.DELETE_OUTLINE,
                excluir,
                tooltip="Excluir movimentação",
                tom="danger",
            ),
        ],
    )


def _sugerir_evento_calendario(
    page: ft.Page,
    d: date,
    horas: float,
    obs: str | None,
) -> None:
    """Depois de lançar compensação no BH, sugere criar evento no calendário."""
    tr = tr_service.tr_por_data(d)
    if tr is None:
        return

    fracao = min(1.0, horas / 8.0)

    def confirmar(ev) -> None:
        page.pop_dialog()
        try:
            evento_service.adicionar_evento(
                d,
                "compensacao",
                fracao,
                obs or "Folga referente ao banco de horas",
            )
            snack(page, "Evento adicionado ao calendário.")
        except Exception as ex:
            snack(page, f"Erro: {ex}", tom="danger")

    dialog = ft.AlertDialog(
        title=ft.Text("Criar evento no calendário?"),
        content=ft.Text(
            f"Deseja registrar esse dia como compensação no calendário "
            f"({fmt_duracao(fracao).lower()})? Isso ajusta o cálculo das metas.",
            size=FONT_CORPO,
        ),
        actions=[
            ft.TextButton(
                "Não",
                height=ALTURA_TOQUE_MIN,
                on_click=lambda ev: page.pop_dialog(),
            ),
            botao_primario(page, "Sim, criar", on_click=confirmar),
        ],
    )
    page.show_dialog(dialog)
