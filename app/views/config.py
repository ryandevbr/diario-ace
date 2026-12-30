from datetime import date
import logging
import flet as ft

from app.components.tema import (
    ALTURA_TOQUE_MIN,
    FONT_CORPO,
    RAIO_BOTAO,
    SP_MD,
    SP_SM,
    TEMA_PADRAO,
    plural,
    resolver_theme_mode,
    tokens,
)
from app.components.ui import (
    botao_primario,
    botao_secundario,
    card,
    container_tela,
    snack,
    subtitulo_tela,
    texto_legenda,
    titulo_secao,
)
from app.services import backup_service, config_service, quarteirao_service
from app.utils.files import materializar_arquivo_picker, obter_file_picker
from app.utils.share import gerar_bytes_temporario, salvar_arquivo_com_picker
from app.views.config_secoes import (
    criar_secao_bairros,
    criar_secao_banco_horas,
    criar_secao_trs,
)

logger = logging.getLogger(__name__)

LABEL_TEMA = {
    "light": "Claro",
    "dark": "Escuro",
    "system": "Sistema",
}


def build(page: ft.Page) -> ft.Control:
    picker = obter_file_picker(page)

    secao_trs, recarregar_trs = criar_secao_trs(page)
    secao_bairros, recarregar_bairros = criar_secao_bairros(page)
    secao_banco_horas, recarregar_bh = criar_secao_banco_horas(page, picker)

    # ============ SEÇÃO: Aparência ============
    modo_atual = {"valor": config_service.obter("tema", TEMA_PADRAO)}
    linha_botoes_tema = ft.Row(spacing=SP_SM)

    def montar_botoes_tema() -> None:
        t = tokens(page)
        linha_botoes_tema.controls.clear()
        for valor, label in [
            ("light", "Claro"),
            ("dark", "Escuro"),
            ("system", "Sistema"),
        ]:
            ativo = modo_atual["valor"] == valor
            linha_botoes_tema.controls.append(
                ft.TextButton(
                    label,
                    height=ALTURA_TOQUE_MIN,
                    expand=True,
                    on_click=lambda e, v=valor: mudar_tema(v),
                    style=ft.ButtonStyle(
                        bgcolor=t.primary if ativo else t.surface_alt,
                        color=t.on_primary if ativo else t.text,
                        side=None if ativo else ft.BorderSide(1, t.border),
                        shape=ft.RoundedRectangleBorder(radius=RAIO_BOTAO),
                        padding=ft.Padding.symmetric(
                            horizontal=SP_MD, vertical=SP_SM
                        ),
                        text_style=ft.TextStyle(
                            size=FONT_CORPO,
                            weight=ft.FontWeight.W_600 if ativo else ft.FontWeight.W_500,
                        ),
                    ),
                )
            )

    def mudar_tema(novo_modo: str) -> None:
        config_service.definir("tema", novo_modo)
        modo_atual["valor"] = novo_modo
        atualizar_global = getattr(page, "_atualizar_tema_global", None)
        if callable(atualizar_global):
            atualizar_global(novo_modo)
        else:
            page.theme_mode = resolver_theme_mode(novo_modo)
            montar_botoes_tema()
            recarregar_bairros()
            recarregar_bh()
            page.update()
        snack(
            page,
            f"Tema alterado para {LABEL_TEMA.get(novo_modo, novo_modo)}.",
        )

    montar_botoes_tema()

    secao_aparencia = card(
        page,
        ft.Column(
            [
                titulo_secao(page, "Aparência"),
                texto_legenda(
                    page,
                    "Tema claro é o padrão para melhor leitura sob sol.",
                ),
                linha_botoes_tema,
            ],
            spacing=SP_SM,
        ),
    )

    # ============ SEÇÃO: Backup ============
    async def exportar(e) -> None:
        try:
            nome = f"backup_ace_{date.today().isoformat()}.zip"
            dados_bytes, _ = gerar_bytes_temporario(
                nome, backup_service.exportar_para_arquivo
            )
        except Exception as ex:
            logger.exception("Erro ao gerar backup ZIP: %s", ex)
            snack(
                page,
                "Não foi possível preparar o backup. Tente novamente.",
                tom="danger",
            )
            return

        await salvar_arquivo_com_picker(
            page=page,
            nome_arquivo=nome,
            dados_bytes=dados_bytes,
            allowed_extensions=["zip", "json"],
            titulo_dialogo="Salvar backup (dados, croquis e documentos)",
            msg_sucesso="Backup (com croquis e documentos) salvo com sucesso.",
        )

    async def importar(e) -> None:
        try:
            arquivos = await picker.pick_files(
                dialog_title="Escolher backup (.zip ou .json)",
                allow_multiple=False,
                allowed_extensions=["zip", "json"],
                with_data=True,
            )
            if not arquivos:
                snack(page, "Importação cancelada.", tom="warning")
                return
            copia = materializar_arquivo_picker(
                arquivos[0], prefixo="backup_import_"
            )
            try:
                resumo = backup_service.importar_de_arquivo(
                    copia, substituir=True
                )
            finally:
                copia.unlink(missing_ok=True)
            croquis_txt = (
                f", {resumo.get('croquis', 0)} croquis"
                if resumo.get("croquis")
                else ""
            )
            docs_txt = (
                f", {resumo.get('documento', 0)} documentos"
                if resumo.get("documento")
                else ""
            )
            snack(
                page,
                f"Importado: {resumo['tr']} TRs, {resumo['producao']} produções, "
                f"{resumo['evento']} eventos{croquis_txt}{docs_txt}.",
            )
            novo_tema = config_service.obter("tema", TEMA_PADRAO)
            atualizar_global = getattr(page, "_atualizar_tema_global", None)
            if callable(atualizar_global):
                atualizar_global(novo_tema)
            else:
                modo_atual["valor"] = novo_tema
                page.theme_mode = resolver_theme_mode(novo_tema)
                montar_botoes_tema()
                recarregar_trs()
                recarregar_bairros()
                recarregar_bh()
                page.update()
        except Exception as ex:
            snack(page, f"Erro ao importar: {ex}", tom="danger")

    def confirmar_importacao(e) -> None:
        dialog = ft.AlertDialog(
            title=ft.Text("Importar backup?"),
            content=ft.Text(
                "Isso vai substituir TODOS os dados atuais e restaurar os croquis "
                "e documentos incluídos no arquivo (.zip ou .json). "
                "Faça um backup antes, se quiser preservar o que já existe.",
                size=FONT_CORPO,
            ),
            actions=[
                ft.TextButton(
                    "Cancelar",
                    height=ALTURA_TOQUE_MIN,
                    on_click=lambda ev: page.pop_dialog(),
                ),
                botao_primario(
                    page,
                    "Escolher arquivo",
                    on_click=lambda ev: (
                        page.pop_dialog(),
                        page.run_task(importar, ev),
                    ),
                ),
            ],
        )
        page.show_dialog(dialog)

    secao_backup = card(
        page,
        ft.Column(
            [
                titulo_secao(page, "Backup"),
                texto_legenda(
                    page,
                    "Exporte seus dados, croquis dos bairros e documentos em um arquivo ZIP.",
                ),
                ft.Row(
                    [
                        botao_primario(
                            page,
                            "Exportar backup",
                            icone=ft.Icons.DOWNLOAD_OUTLINED,
                            on_click=exportar,
                            expand=True,
                        ),
                        botao_secundario(
                            page,
                            "Importar",
                            icone=ft.Icons.UPLOAD_OUTLINED,
                            on_click=confirmar_importacao,
                            expand=True,
                        ),
                    ],
                    spacing=SP_SM,
                ),
            ],
            spacing=SP_MD,
        ),
    )

    # ============ SEÇÃO: Base de ruas ============
    def carregar_ruas_iniciais(e) -> None:
        try:
            res = quarteirao_service.carregar_dados_iniciais()
            recarregar_bairros()
            tot_q = plural(
                res["total_quarteiroes_base"], "quarteirão", "quarteirões"
            )
            tot_r = plural(res["total_ruas_base"], "rua", "ruas")
            if not res["alterado"]:
                snack(
                    page,
                    f"Base já está atualizada ({tot_q} e {tot_r} no total). Nenhuma alteração.",
                )
            else:
                novos_q = plural(
                    res["quarteiroes_novos"],
                    "quarteirão novo",
                    "quarteirões novos",
                )
                novas_r = plural(res["ruas_novas"], "rua nova", "ruas novas")
                snack(
                    page,
                    f"Carregados {novos_q} e {novas_r}. Total na base: {tot_q} e {tot_r}.",
                )
            page.update()
        except Exception as ex:
            logger.exception("Erro ao carregar base de ruas iniciais: %s", ex)
            snack(
                page,
                "Não foi possível carregar os dados iniciais de ruas.",
                tom="danger",
            )

    secao_base_ruas = card(
        page,
        ft.Column(
            [
                titulo_secao(page, "Base de ruas"),
                texto_legenda(
                    page,
                    "Carrega os dados embutidos no app (Cachoeira do Vale, Q1–Q56) "
                    "para o cadastro guiado de recuperação, sem duplicar dados.",
                ),
                ft.Row(
                    [
                        botao_secundario(
                            page,
                            "Carregar dados iniciais",
                            icone=ft.Icons.MAP_OUTLINED,
                            on_click=carregar_ruas_iniciais,
                            expand=True,
                        )
                    ]
                ),
            ],
            spacing=SP_MD,
        ),
    )

    return container_tela(
        page,
        [
            subtitulo_tela(
                page, "Gerencie TRs, bairros, banco de horas, tema e backup."
            ),
            secao_aparencia,
            secao_backup,
            secao_base_ruas,
            secao_trs,
            secao_bairros,
            secao_banco_horas,
        ],
    )
