import os
import sys
from typing import Any, Callable
import flet as ft

from app.components.tema import (
    ALTURA_TOQUE_MIN,
    FONT_LEGENDA,
    FONT_SECAO,
    SP_SM,
    SP_XS,
    fmt_num,
    tokens,
)
from app.components.ui import botao_icone, botao_secundario, chip_status, snack
from app.services import bairro_service
from app.utils.share import compartilhar_arquivo


def criar_stepper_numerico(
    page: ft.Page,
    label: str,
    valor_inicial: int | str = 0,
) -> tuple[ft.TextField, ft.Row]:
    """Campo numérico sem teto artificial com botões -/+ (>=48dp) para lançamento rápido."""
    campo = ft.TextField(
        label=label,
        value=str(valor_inicial),
        keyboard_type=ft.KeyboardType.NUMBER,
        text_align=ft.TextAlign.CENTER,
        expand=True,
    )

    def _ajustar(delta: int) -> None:
        try:
            atual = int((campo.value or "0").strip())
        except ValueError:
            atual = 0
        novo = max(0, atual + delta)
        campo.value = str(novo)
        if page:
            page.update()

    linha = ft.Row(
        [
            botao_icone(
                page,
                ft.Icons.REMOVE_CIRCLE_OUTLINE,
                lambda e: _ajustar(-1),
                tooltip="Diminuir 1",
                tom="neutro",
            ),
            campo,
            botao_icone(
                page,
                ft.Icons.ADD_CIRCLE_OUTLINE,
                lambda e: _ajustar(1),
                tooltip="Aumentar 1",
                tom="primary",
            ),
        ],
        spacing=SP_XS,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
    )
    return campo, linha


def criar_campos_producao(
    page: ft.Page,
    bairros: list[dict],
    atividades: list[str],
    valores_iniciais: dict[str, Any] | None = None,
    label_qtd: str = "Imóveis trabalhados",
    on_bairro_change: Callable[[int], None] | None = None,
) -> dict[str, Any]:
    """Cria e devolve os controles padronizados de formulário de produção."""
    valores = valores_iniciais or {}

    bairro_padrao = str(bairros[0]["id"]) if bairros else None
    if valores.get("bairro_id") is not None:
        bairro_padrao = str(valores["bairro_id"])

    atividade_padrao = valores.get("atividade") or "Tratamento"
    qtd_padrao = str(valores.get("quantidade", 0) or 0)
    fechados_padrao = str(valores.get("fechados", 0) or 0)
    resgatados_padrao = str(valores.get("resgatados", 0) or 0)
    recusados_padrao = str(valores.get("recusados", 0) or 0)
    obs_padrao = valores.get("observacao") or ""

    campo_qtd, qtd_ui = criar_stepper_numerico(page, label_qtd, qtd_padrao)
    dropdown_bairro = ft.Dropdown(
        label="Bairro",
        options=[
            ft.dropdown.Option(key=str(b["id"]), text=b["nome"]) for b in bairros
        ],
        value=bairro_padrao,
    )

    btn_croqui = botao_secundario(
        page,
        "Abrir croqui do bairro",
        on_click=None,
        icone=ft.Icons.MAP_OUTLINED,
    )
    btn_croqui.visible = False

    def _atualizar_estado_croqui(e=None) -> None:
        val = dropdown_bairro.value
        if not val:
            btn_croqui.visible = False
            if page:
                page.update()
            return

        b_info = bairro_service.buscar_por_id(int(val))
        croqui_path = b_info.get("croqui_path") if b_info else None

        if croqui_path and os.path.exists(croqui_path):
            btn_croqui.visible = True

            async def abrir_croqui(ev) -> None:
                try:
                    if croqui_path.lower().endswith(".pdf"):
                        if sys.platform == "win32":
                            os.startfile(croqui_path)
                        else:
                            await compartilhar_arquivo(
                                page,
                                croqui_path,
                                "application/pdf",
                                "Abrir Croqui",
                            )
                        return

                    def fechar_img(ev_f):
                        page.pop_dialog()
                        page.update()

                    imagem_zoom = ft.InteractiveViewer(
                        content=ft.Image(
                            src=croqui_path,
                            fit=ft.BoxFit.CONTAIN,
                        ),
                        boundary_margin=ft.Margin.all(20),
                        min_scale=0.5,
                        max_scale=5.0,
                        expand=True,
                    )

                    dialog_img = ft.AlertDialog(
                        content_padding=0,
                        title_padding=0,
                        actions_padding=0,
                        inset_padding=0,
                        content=ft.Container(
                            content=ft.Column(
                                [
                                    ft.Row(
                                        [
                                            ft.IconButton(
                                                icon=ft.Icons.CLOSE,
                                                icon_color="#FFFFFF",
                                                width=ALTURA_TOQUE_MIN,
                                                height=ALTURA_TOQUE_MIN,
                                                on_click=fechar_img,
                                            ),
                                            ft.Text(
                                                f"Croqui — {b_info.get('nome', '')}",
                                                size=FONT_SECAO,
                                                weight=ft.FontWeight.W_600,
                                                color="#FFFFFF",
                                            ),
                                        ],
                                        spacing=SP_SM,
                                    ),
                                    imagem_zoom,
                                ],
                                expand=True,
                            ),
                            bgcolor="#000000",
                            expand=True,
                            padding=SP_SM,
                        ),
                    )
                    page.show_dialog(dialog_img)
                    page.update()
                except Exception as ex:
                    snack(page, f"Erro ao abrir croqui: {ex}", tom="danger")

            btn_croqui.on_click = abrir_croqui
        else:
            btn_croqui.visible = False

        if page:
            page.update()

    def _bairro_alterado(e) -> None:
        if dropdown_bairro.value and on_bairro_change:
            on_bairro_change(int(dropdown_bairro.value))
        _atualizar_estado_croqui(e)

    dropdown_bairro.on_select = _bairro_alterado
    _atualizar_estado_croqui()

    container_bairro = ft.Column(
        [dropdown_bairro, btn_croqui],
        spacing=SP_SM,
    )

    dropdown_atividade = ft.Dropdown(
        label="Atividade",
        options=[ft.dropdown.Option(key=a, text=a) for a in atividades],
        value=atividade_padrao,
    )
    campo_fechados = ft.TextField(
        label="Fechados",
        value=fechados_padrao,
        keyboard_type=ft.KeyboardType.NUMBER,
        expand=True,
    )
    campo_resgatados = ft.TextField(
        label="Resgatados",
        value=resgatados_padrao,
        keyboard_type=ft.KeyboardType.NUMBER,
        expand=True,
    )
    campo_recusados = ft.TextField(
        label="Recusados",
        value=recusados_padrao,
        keyboard_type=ft.KeyboardType.NUMBER,
        expand=True,
    )
    campo_obs = ft.TextField(
        label="Observação (opcional)",
        value=obs_padrao,
    )
    linha_contadores = ft.Row(
        [campo_fechados, campo_resgatados, campo_recusados],
        spacing=SP_SM,
    )

    return {
        "qtd": campo_qtd,
        "qtd_ui": qtd_ui,
        "bairro": dropdown_bairro,
        "bairro_ui": container_bairro,
        "atividade": dropdown_atividade,
        "fechados": campo_fechados,
        "resgatados": campo_resgatados,
        "recusados": campo_recusados,
        "obs": campo_obs,
        "linha_contadores": linha_contadores,
        "atualizar_croqui": _atualizar_estado_croqui,
    }


def extrair_valores_producao(campos: dict[str, Any]) -> dict[str, Any]:
    """Lê e converte com segurança os valores preenchidos nos controles de produção."""
    qtd = int(campos["qtd"].value or "0")

    try:
        fechados = int(campos["fechados"].value or "0")
        resgatados = int(campos["resgatados"].value or "0")
        recusados = int(campos["recusados"].value or "0")
    except (ValueError, TypeError):
        fechados = resgatados = recusados = 0

    try:
        val_bairro = campos["bairro"].value
        bairro_id = int(val_bairro) if val_bairro else None
    except (ValueError, TypeError):
        bairro_id = None

    obs_ctrl = campos.get("obs")
    obs = (obs_ctrl.value or "").strip() or None if obs_ctrl is not None else None

    return {
        "quantidade": qtd,
        "bairro_id": bairro_id,
        "atividade": campos["atividade"].value,
        "fechados": fechados,
        "resgatados": resgatados,
        "recusados": recusados,
        "observacao": obs,
    }


def resumo_contadores_chips(
    produzido_hoje: int,
    totais: dict[str, Any],
    eficiencia_fn: Callable[[int, int, int], float],
    page: ft.Page | None = None,
) -> ft.Control:
    """Exibe chips suaves de Fechados, Resgatados, Recusados e eficiência."""
    fechados = totais.get("fechados", 0) or 0
    resgatados = totais.get("resgatados", 0) or 0
    recusados = totais.get("recusados", 0) or 0

    if fechados == 0 and resgatados == 0 and recusados == 0:
        return ft.Container()

    efic = eficiencia_fn(produzido_hoje, fechados, recusados)
    cor_texto = tokens(page).text_muted if page is not None else "#4F5753"

    if page is not None:
        controles: list[ft.Control] = [
            chip_status(page, f"Fechados: {fechados}", tom="danger"),
            chip_status(page, f"Resgatados: {resgatados}", tom="success"),
            chip_status(page, f"Recusados: {recusados}", tom="warning"),
            ft.Text(
                f"Eficiência: {fmt_num(efic, casas=1)}%",
                size=FONT_LEGENDA,
                color=cor_texto,
            ),
        ]
    else:
        controles = [
            ft.Text(
                f"Fechados: {fechados} · Resgatados: {resgatados} · "
                f"Recusados: {recusados} · Eficiência: {fmt_num(efic, casas=1)}%",
                size=FONT_LEGENDA,
                color=cor_texto,
            )
        ]

    return ft.Row(
        controles,
        spacing=SP_SM,
        wrap=True,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
    )


def resumo_contadores_texto(
    p: dict[str, Any],
    eficiencia_fn: Callable[[int, int, int], float],
    page: ft.Page | None = None,
) -> ft.Control:
    """Exibe linha compacta de contadores para cards de histórico."""
    fechados = p.get("fechados", 0) or 0
    resgatados = p.get("resgatados", 0) or 0
    recusados = p.get("recusados", 0) or 0

    if fechados == 0 and resgatados == 0 and recusados == 0:
        return ft.Container()

    efic = eficiencia_fn(p.get("quantidade", 0) or 0, fechados, recusados)
    cor_texto = tokens(page).text_muted if page is not None else "#4F5753"
    return ft.Text(
        f"Fechados: {fechados} · Resgatados: {resgatados} · "
        f"Recusados: {recusados} · Eficiência: {fmt_num(efic, casas=0)}%",
        size=FONT_LEGENDA,
        color=cor_texto,
    )


def atualizar_valores_formulario(
    campos: dict[str, Any], valores: dict[str, Any]
) -> None:
    """Preenche os campos do formulário com os dados de um registro existente ou limpa."""
    campos["qtd"].value = str(valores.get("quantidade", 0) or 0)
    campos["atividade"].value = valores.get("atividade") or "Tratamento"
    campos["fechados"].value = str(valores.get("fechados", 0) or 0)
    campos["resgatados"].value = str(valores.get("resgatados", 0) or 0)
    campos["recusados"].value = str(valores.get("recusados", 0) or 0)
    campos["obs"].value = valores.get("observacao") or ""
