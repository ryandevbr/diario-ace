import asyncio
from datetime import date
import logging
import os
from pathlib import Path
import sys
import traceback
from typing import Callable

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import flet as ft

from app.components.tema import (
    ALTURA_TOQUE_MIN,
    FONT_CORPO,
    FONT_LEGENDA,
    FONT_SECAO,
    FONT_TITULO,
    RAIO_BOTAO,
    SP_LG,
    SP_MD,
    SP_SM,
    SP_XS,
    TEMA_PADRAO,
    aplicar_tema_pagina,
    tokens,
)
from app.components.ui import snack
from app.database import init_db
from app.services import (
    backup_service,
    banco_horas_service,
    config_service,
    producao_service,
    tr_service,
    update_service,
)
from app.utils.share import compartilhar_arquivo
from app.views import (
    boletim,
    calculadora,
    calendario,
    config,
    documentos,
    historico,
    hoje,
    meu_tr,
    recuperacao,
)

logger = logging.getLogger(__name__)


def _obter_build_atual(padrao: int = 11) -> int:
    """Lê o build_number do pyproject.toml para manter sincronizado."""
    try:
        import tomllib

        caminho_toml = Path(__file__).resolve().parent / "pyproject.toml"
        with open(caminho_toml, "rb") as f:
            dados = tomllib.load(f)
        return int(
            dados.get("tool", {}).get("flet", {}).get("build_number", padrao)
        )
    except Exception:
        return padrao


BUILD_ATUAL = _obter_build_atual()
MIME_APK = "application/vnd.android.package-archive"

RENDERIZADORES_ABA = (
    hoje.build,
    boletim.build,
    meu_tr.build,
    calendario.build,
    historico.build,
    recuperacao.build,
    documentos.build,
    calculadora.build,
    config.build,
)

ABAS = (
    (0, "Hoje", ft.Icons.TODAY_OUTLINED, ft.Icons.TODAY),
    (1, "Boletim", ft.Icons.ASSIGNMENT_OUTLINED, ft.Icons.ASSIGNMENT),
    (2, "Meu TR", ft.Icons.INSIGHTS_OUTLINED, ft.Icons.INSIGHTS),
    (3, "Calendário", ft.Icons.CALENDAR_MONTH_OUTLINED, ft.Icons.CALENDAR_MONTH),
    (4, "Histórico", ft.Icons.HISTORY_OUTLINED, ft.Icons.HISTORY),
    (5, "Recuperação", ft.Icons.LOCATION_ON_OUTLINED, ft.Icons.LOCATION_ON),
    (6, "Documentos", ft.Icons.FOLDER_OPEN_OUTLINED, ft.Icons.FOLDER_OPEN),
    (7, "Calc. Larvicida", ft.Icons.WATER_DROP_OUTLINED, ft.Icons.WATER_DROP),
    (8, "Configurações", ft.Icons.SETTINGS_OUTLINED, ft.Icons.SETTINGS),
)


async def _abrir_instalador_apk(page: ft.Page, caminho_apk: str) -> None:
    """Abre o instalador de pacotes do Android usando Share (FileProvider)."""
    try:
        ok = await compartilhar_arquivo(
            page,
            caminho_apk,
            mime_type=MIME_APK,
            texto="Instalar atualização do Diário ACE",
        )
        if not ok:
            snack(page, "Não foi possível abrir o instalador.", tom="danger")
    except Exception as ex:
        logger.warning("Erro ao abrir instalador: %s", ex)
        snack(page, f"Erro: {ex}", tom="danger")


def checar_atualizacao(page: ft.Page) -> None:
    """Verifica na inicialização se há nova versão disponível (apenas no Android)."""
    es_android = (
        os.environ.get("FLET_PLATFORM", "").lower() == "android"
        or update_service.eh_android()
    )
    if not es_android:
        print("Checagem de atualização ignorada no desktop.")
        return

    async def _executar_checagem() -> None:
        dados = await asyncio.to_thread(
            update_service.verificar_atualizacao, build_atual=BUILD_ATUAL
        )
        if not dados:
            return

        await asyncio.sleep(0.1)

        changelog = (dados.get("changelog") or "Melhorias e correções.").strip()
        texto_aviso = (
            f"Nova versão disponível!\n\n{changelog}\n\nDeseja atualizar agora?"
        )
        texto_progresso = ft.Text(
            "Baixando atualização... Aguarde.",
            size=FONT_CORPO,
            text_align=ft.TextAlign.CENTER,
        )

        async def confirmar_atualizacao(ev) -> None:
            dialog.modal = True
            dialog.actions = []
            dialog.content = ft.Column(
                [
                    ft.ProgressRing(),
                    texto_progresso,
                ],
                tight=True,
                spacing=SP_LG,
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            )
            page.update()

            ultimo_mb_exibido = {"valor": -1}

            def ao_progresso(baixado: int, total: int) -> None:
                mb_atual = baixado // (1024 * 1024)
                if mb_atual == ultimo_mb_exibido["valor"] and baixado != total:
                    return
                ultimo_mb_exibido["valor"] = mb_atual
                mb_fmt = baixado / (1024 * 1024)
                if total > 0:
                    total_fmt = total / (1024 * 1024)
                    pct = int((baixado / total) * 100)
                    texto_progresso.value = (
                        f"Baixando atualização... {pct}% "
                        f"({mb_fmt:.1f} / {total_fmt:.1f} MB)"
                    )
                else:
                    texto_progresso.value = (
                        f"Baixando atualização... ({mb_fmt:.1f} MB)"
                    )
                try:
                    page.update()
                except Exception:
                    pass

            try:
                destino = await asyncio.to_thread(
                    update_service.obter_destino_apk
                )
                caminho_apk = await asyncio.to_thread(
                    update_service.baixar_apk,
                    dados["apk_url"],
                    str(destino),
                    on_progress=ao_progresso,
                )
                page.pop_dialog()
                page.update()
                await _abrir_instalador_apk(page, caminho_apk)
            except Exception as ex:
                logger.warning("Erro durante atualização do app: %s", ex)
                try:
                    page.pop_dialog()
                    page.update()
                except Exception:
                    pass
                snack(
                    page,
                    f"Erro ao baixar atualização: {ex}",
                    tom="danger",
                )

        dialog = ft.AlertDialog(
            title=ft.Text("Atualização disponível"),
            content=ft.Text(texto_aviso),
            actions=[
                ft.TextButton("Não", on_click=lambda ev: page.pop_dialog()),
                ft.Button("Sim", on_click=confirmar_atualizacao),
            ],
        )
        page.show_dialog(dialog)

    page.run_task(_executar_checagem)


def main(page: ft.Page) -> None:
    page.window.prevent_close = True
    page.title = "Diário ACE"
    page.padding = 0

    init_db()
    tr_service.seed_trs_do_ano(date.today().year)

    modo_salvo = config_service.obter("tema", TEMA_PADRAO)
    aplicar_tema_pagina(page, modo_salvo)

    try:
        backup_service.fazer_backup_automatico()
    except Exception as ex:
        logger.warning("Backup automático falhou: %s", ex)

    body = ft.Container(expand=True)
    titulo_appbar = ft.Text(
        "Hoje",
        size=FONT_TITULO,
        weight=ft.FontWeight.W_600,
    )
    drawer_bh_valor = ft.Text("", size=FONT_CORPO, weight=ft.FontWeight.W_600)
    drawer_bh_detalhe = ft.Text("", size=FONT_LEGENDA)
    drawer_bh_box = ft.Container(visible=False)
    drawer_titulo = ft.Text(
        "Diário ACE", size=FONT_TITULO, weight=ft.FontWeight.W_600
    )
    drawer_subtitulo = ft.Text(
        "Agente de Combate a Endemias", size=FONT_LEGENDA
    )
    btn_menu = ft.IconButton(
        icon=ft.Icons.MENU,
        width=ALTURA_TOQUE_MIN,
        height=ALTURA_TOQUE_MIN,
        tooltip="Abrir menu",
    )
    btn_sair = ft.TextButton(
        "Sair do App",
        icon=ft.Icons.LOGOUT,
        height=ALTURA_TOQUE_MIN,
    )

    def atualizar_header_bh() -> None:
        t = tokens(page)
        try:
            info = banco_horas_service.resumo_saldo()
            if info["horas"] == 0:
                drawer_bh_box.visible = False
            else:
                drawer_bh_box.visible = True
                cor = t.success if info["horas"] >= 0 else t.danger
                drawer_bh_valor.value = f"{info['sinal']}{info['hhmm']}"
                drawer_bh_valor.color = cor
                drawer_bh_detalhe.value = f"Banco de horas · {info['dias']}"
                drawer_bh_detalhe.color = t.text_muted
                drawer_bh_box.bgcolor = t.surface_alt
                drawer_bh_box.border = ft.Border.all(1, t.border)
        except Exception as ex:
            logger.warning("Erro ao atualizar saldo BH: %s", ex)
            drawer_bh_box.visible = False

    page._atualizar_header_bh = atualizar_header_bh

    def aplicar_cores_chrome() -> None:
        t = tokens(page)
        page.bgcolor = t.bg
        titulo_appbar.color = t.text
        btn_menu.icon_color = t.primary
        if page.appbar is not None:
            page.appbar.bgcolor = t.surface
            page.appbar.color = t.text
        drawer_titulo.color = t.primary
        drawer_subtitulo.color = t.text_muted
        btn_sair.icon_color = t.danger
        btn_sair.style = ft.ButtonStyle(color=t.danger)
        if page.drawer is not None:
            page.drawer.bgcolor = t.surface
            page.drawer.indicator_color = t.primary_soft
        atualizar_header_bh()

    def _construir_view(construtor) -> ft.Control:
        try:
            return construtor(page)
        except Exception as ex:
            tb = traceback.format_exc()
            print(tb, file=sys.stderr, flush=True)
            logger.exception("Erro ao construir view: %s", ex)
            t = tokens(page)
            return ft.Container(
                padding=SP_LG,
                content=ft.Column(
                    [
                        ft.Text(
                            "Erro ao carregar tela",
                            size=FONT_SECAO,
                            weight=ft.FontWeight.W_600,
                            color=t.danger,
                        ),
                        ft.Text(
                            str(ex),
                            size=FONT_CORPO,
                            color=t.text,
                            selectable=True,
                        ),
                        ft.Text(
                            tb,
                            size=FONT_LEGENDA,
                            color=t.text_muted,
                            selectable=True,
                        ),
                    ],
                    spacing=SP_SM,
                    scroll=ft.ScrollMode.AUTO,
                ),
            )

    def _trocar_aba(idx: int) -> None:
        page._current_tab = idx
        construtor = (
            RENDERIZADORES_ABA[idx]
            if 0 <= idx < len(RENDERIZADORES_ABA)
            else config.build
        )
        aplicar_cores_chrome()
        body.content = _construir_view(construtor)

        for i, label, _, _ in ABAS:
            if i == idx:
                titulo_appbar.value = label
                break

        if page.drawer is not None:
            page.drawer.selected_index = idx

        page.update()

    page._ir_para_aba = _trocar_aba

    def atualizar_tema_global(novo_modo: str) -> None:
        aplicar_tema_pagina(page, novo_modo)
        aplicar_cores_chrome()
        _trocar_aba(getattr(page, "_current_tab", 0))

    page._atualizar_tema_global = atualizar_tema_global

    def _valor_atual_hoje() -> int:
        dropdown = getattr(page, "_hoje_dropdown", None)
        if dropdown is None:
            return 0
        try:
            return int(dropdown.value or "0")
        except (ValueError, TypeError):
            return 0

    def _tem_alteracao_nao_salva() -> bool:
        checar_fn = getattr(page, "_hoje_tem_alteracao_fn", None)
        if callable(checar_fn):
            try:
                return bool(checar_fn())
            except Exception:
                return False
        dropdown = getattr(page, "_hoje_dropdown", None)
        if dropdown is None:
            return False
        salvo = getattr(page, "_hoje_produzido_salvo", 0)
        return _valor_atual_hoje() != salvo

    def _salvar_producao_pendente() -> None:
        try:
            salvar_fn = getattr(page, "_hoje_salvar_fn", None)
            if callable(salvar_fn):
                salvar_fn()
                return
            hoje_ = date.today()
            tr = tr_service.tr_por_data(hoje_)
            if tr is not None:
                producao_service.registrar_producao(
                    hoje_, tr.id, _valor_atual_hoje()
                )
        except Exception as ex:
            logger.warning("Erro ao salvar pendente: %s", ex)

    def _pedir_confirmacao_saida(
        mensagem: str,
        label_descartar: str,
        acao_continuar: Callable[[], None],
    ) -> None:
        def salvar_e_continuar(ev):
            page.pop_dialog()
            _salvar_producao_pendente()
            acao_continuar()

        def descartar_e_continuar(ev):
            page.pop_dialog()
            acao_continuar()

        dialog = ft.AlertDialog(
            title=ft.Text("Produção não salva"),
            content=ft.Text(mensagem),
            actions=[
                ft.TextButton(
                    "Cancelar", on_click=lambda ev: page.pop_dialog()
                ),
                ft.TextButton(label_descartar, on_click=descartar_e_continuar),
                ft.Button("Salvar e sair", on_click=salvar_e_continuar),
            ],
        )
        page.show_dialog(dialog)

    def _pedir_confirmacao_troca_aba(idx_destino: int) -> None:
        _pedir_confirmacao_saida(
            "Você alterou o valor de imóveis visitados hoje, mas não salvou. "
            "O que deseja fazer?",
            "Descartar",
            lambda: _trocar_aba(idx_destino),
        )

    def _pedir_confirmacao_fechar_app() -> None:
        _pedir_confirmacao_saida(
            "Você alterou o valor de imóveis visitados hoje, mas não salvou. "
            "O que deseja fazer antes de fechar?",
            "Descartar e sair",
            lambda: page.window.destroy(),
        )

    def _pode_sair_do_app() -> bool:
        atual = getattr(page, "_current_tab", 0)
        if atual != 0:
            return True
        return not _tem_alteracao_nao_salva()

    def _tentar_sair() -> None:
        if _pode_sair_do_app():
            try:
                page.window.destroy()
            except Exception:
                pass
        else:
            _pedir_confirmacao_fechar_app()

    btn_sair.on_click = lambda e: _tentar_sair()

    async def abrir_menu(e) -> None:
        atualizar_header_bh()
        await page.show_drawer()

    btn_menu.on_click = abrir_menu

    async def selecionar_aba_menu(e) -> None:
        await page.close_drawer()

        idx = e.control.selected_index
        atual = getattr(page, "_current_tab", 0)
        if atual == 0 and idx != 0 and _tem_alteracao_nao_salva():
            _pedir_confirmacao_troca_aba(idx)
            return

        _trocar_aba(idx)

    drawer_bh_box.padding = ft.Padding.symmetric(
        horizontal=SP_MD, vertical=SP_SM
    )
    drawer_bh_box.margin = ft.Margin.symmetric(horizontal=SP_MD, vertical=SP_XS)
    drawer_bh_box.border_radius = RAIO_BOTAO
    drawer_bh_box.content = ft.Column(
        [drawer_bh_detalhe, drawer_bh_valor],
        spacing=2,
    )

    page.drawer = ft.NavigationDrawer(
        selected_index=0,
        on_change=selecionar_aba_menu,
        controls=[
            ft.Container(
                padding=ft.Padding.only(
                    left=SP_LG, right=SP_LG, top=SP_LG, bottom=SP_MD
                ),
                content=ft.Column(
                    [drawer_titulo, drawer_subtitulo],
                    spacing=SP_XS,
                ),
            ),
            ft.Divider(height=1),
            *[
                ft.NavigationDrawerDestination(
                    icon=icone,
                    selected_icon=icone_sel,
                    label=label,
                )
                for _, label, icone, icone_sel in ABAS
            ],
            ft.Divider(height=1),
            drawer_bh_box,
            ft.Container(
                padding=ft.Padding.symmetric(horizontal=SP_MD, vertical=SP_XS),
                content=btn_sair,
            ),
        ],
    )

    # AppBar nativa respeita automaticamente a barra de status (safe area) no Android
    page.appbar = ft.AppBar(
        leading=btn_menu,
        leading_width=56,
        title=titulo_appbar,
        center_title=False,
        elevation=0,
        toolbar_height=56,
    )

    def on_window_event(e) -> None:
        if e.data == "close":
            _tentar_sair()

    def on_view_pop(e) -> bool:
        if _pode_sair_do_app():
            return False
        _pedir_confirmacao_fechar_app()
        return True

    page.window.on_event = on_window_event
    page.on_view_pop = on_view_pop

    # Inicializa a tela Hoje
    page._current_tab = 0
    aplicar_cores_chrome()
    body.content = _construir_view(hoje.build)
    titulo_appbar.value = "Hoje"

    checar_atualizacao(page)

    page.add(
        ft.SafeArea(
            avoid_intrusions_top=False,
            expand=True,
            content=body,
        )
    )


if __name__ == "__main__":
    ft.run(main)
