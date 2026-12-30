import logging
import os
from pathlib import Path
import sys
import tempfile
from typing import Callable
import flet as ft

from app.components.tema import ALTURA_TOQUE_MIN, FONT_CORPO, FONT_LEGENDA, SP_SM, tokens
from app.components.ui import botao_primario, botao_secundario, snack
from app.utils.files import obter_file_picker

logger = logging.getLogger(__name__)


def gerar_bytes_temporario(
    nome_arquivo: str,
    gerador: Callable[[str], object],
) -> tuple[bytes, str]:
    """Executa um gerador de arquivo em pasta temporária e devolve (bytes, caminho_temp)."""
    caminho_temp = os.path.join(tempfile.gettempdir(), nome_arquivo)
    gerador(caminho_temp)
    dados = Path(caminho_temp).read_bytes()
    return dados, caminho_temp


async def _salvar_arquivo_via_picker(
    page: ft.Page,
    nome_arquivo: str,
    dados_bytes: bytes,
    allowed_extensions: list[str],
    titulo_dialogo: str = "Salvar arquivo",
) -> str | None:
    """Salva bytes via FilePicker.save_file com src_bytes e retorna o caminho/URI ou None."""
    picker = obter_file_picker(page)
    try:
        caminho = await picker.save_file(
            dialog_title=titulo_dialogo,
            file_name=nome_arquivo,
            allowed_extensions=allowed_extensions,
            src_bytes=dados_bytes,
        )
    except Exception as ex:
        logger.exception("Erro ao salvar arquivo via FilePicker: %s", ex)
        snack(
            page,
            "Não foi possível salvar o arquivo. Tente novamente.",
            tom="danger",
        )
        return None

    if not caminho:
        snack(page, "Exportação cancelada.", tom="warning")
        return None

    # No desktop, save_file devolve o caminho escolhido e pode não gravar src_bytes sozinho
    if not str(caminho).startswith("content://"):
        try:
            destino = Path(caminho)
            if not destino.exists() or destino.stat().st_size == 0:
                destino.parent.mkdir(parents=True, exist_ok=True)
                destino.write_bytes(dados_bytes)
        except Exception as ex:
            logger.exception("Erro ao gravar arquivo em %s: %s", caminho, ex)
            snack(
                page,
                "Não foi possível gravar o arquivo no local escolhido.",
                tom="danger",
            )
            return None

    return str(caminho)


async def salvar_arquivo_com_picker(
    page: ft.Page,
    nome_arquivo: str,
    dados_bytes: bytes,
    allowed_extensions: list[str],
    titulo_dialogo: str = "Salvar arquivo",
    msg_sucesso: str = "Arquivo salvo com sucesso.",
) -> bool:
    """Salva bytes usando FilePicker.save_file com src_bytes (compatível com Android, iOS, web e desktop)."""
    caminho = await _salvar_arquivo_via_picker(
        page=page,
        nome_arquivo=nome_arquivo,
        dados_bytes=dados_bytes,
        allowed_extensions=allowed_extensions,
        titulo_dialogo=titulo_dialogo,
    )
    if not caminho:
        return False

    snack(page, msg_sucesso)
    return True


async def compartilhar_arquivo(
    page: ft.Page,
    caminho: str,
    mime_type: str = "application/pdf",
    texto: str = "",
) -> bool:
    """Compartilha um arquivo via sheet nativo do sistema.

    Retorna True se conseguiu, False se o serviço não está disponível.
    """
    try:
        if not getattr(page, "_share_service", None):
            share = ft.Share()
            page.services.append(share)
            page._share_service = share

        share = page._share_service
        arquivo = ft.ShareFile(path=caminho, mime_type=mime_type)
        await share.share_files(files=[arquivo], text=texto)
        return True
    except Exception as ex:
        logger.warning("Share indisponível: %s", ex)
        return False


def _obter_url_launcher(page: ft.Page) -> ft.UrlLauncher:
    launcher = getattr(page, "_url_launcher", None)
    if launcher is None:
        launcher = ft.UrlLauncher()
        page.services.append(launcher)
        page._url_launcher = launcher
    return launcher


async def abrir_pdf_no_sistema(
    page: ft.Page,
    caminho_salvo: str,
    caminho_fallback_share: str,
    texto_share: str = "",
) -> bool:
    """Abre o PDF salvo no visualizador do sistema; se bloqueado (ex.: Android), cai para a folha de compartilhamento."""
    caminho_str = str(caminho_salvo)

    # Desktop Windows com caminho local: abre direto no visualizador padrão
    if (
        not caminho_str.startswith(("content://", "file://"))
        and sys.platform == "win32"
        and hasattr(os, "startfile")
    ):
        try:
            os.startfile(caminho_str)
            return True
        except Exception as ex:
            logger.warning("Falha ao abrir PDF via os.startfile (%s): %s", caminho_str, ex)

    # Android (content://) ou outros sistemas: tenta UrlLauncher em app externo
    try:
        url = (
            caminho_str
            if caminho_str.startswith(("content://", "file://"))
            else Path(caminho_str).resolve().as_uri()
        )
        launcher = _obter_url_launcher(page)
        pode_abrir = await launcher.can_launch_url(url)
        if pode_abrir:
            await launcher.launch_url(
                url, mode=ft.LaunchMode.EXTERNAL_APPLICATION
            )
            return True
        logger.info(
            "Abertura direta indisponível para %s; usando folha de compartilhamento.",
            url,
        )
    except Exception as ex:
        logger.warning(
            "Abertura direta do PDF bloqueada (%s): %s", caminho_str, ex
        )

    # Fallback silencioso para folha de compartilhamento (lista visualizadores no Android)
    ok = await compartilhar_arquivo(
        page,
        caminho_fallback_share,
        mime_type="application/pdf",
        texto=texto_share,
    )
    if not ok:
        snack(
            page,
            "O PDF foi salvo, mas não foi possível abri-lo automaticamente neste aparelho.",
            tom="warning",
        )
    return ok


def _mostrar_dialogo_pdf_salvo(
    page: ft.Page,
    nome_arquivo: str,
    caminho_salvo: str,
    caminho_temp: str,
    msg_sucesso: str,
    texto_share: str = "",
) -> None:
    """Mostra confirmação pós-salvamento com ações Abrir, Compartilhar e Fechar."""
    pal = tokens(page)

    def _fechar(e=None) -> None:
        page.pop_dialog()

    async def _abrir(e=None) -> None:
        page.pop_dialog()
        await abrir_pdf_no_sistema(
            page=page,
            caminho_salvo=caminho_salvo,
            caminho_fallback_share=caminho_temp,
            texto_share=texto_share or nome_arquivo,
        )

    async def _compartilhar(e=None) -> None:
        page.pop_dialog()
        ok = await compartilhar_arquivo(
            page,
            caminho_temp,
            mime_type="application/pdf",
            texto=texto_share or nome_arquivo,
        )
        if not ok:
            snack(
                page,
                "Compartilhamento indisponível neste aparelho.",
                tom="warning",
            )

    dialog = ft.AlertDialog(
        title=ft.Text("PDF salvo"),
        content=ft.Column(
            [
                ft.Text(msg_sucesso, size=FONT_CORPO, color=pal.text),
                ft.Text(nome_arquivo, size=FONT_LEGENDA, color=pal.text_muted),
            ],
            tight=True,
            spacing=SP_SM,
            width=340,
        ),
        actions=[
            ft.TextButton(
                "Fechar",
                height=ALTURA_TOQUE_MIN,
                on_click=_fechar,
            ),
            botao_secundario(page, "Compartilhar", on_click=_compartilhar),
            botao_primario(page, "Abrir", on_click=_abrir),
        ],
    )
    page.show_dialog(dialog)


async def salvar_pdf_com_picker(
    page: ft.Page,
    nome_arquivo: str,
    gerador_pdf: Callable[[str], None],
    titulo_dialogo: str = "Salvar PDF",
    msg_sucesso: str = "Relatório salvo com sucesso.",
    texto_share: str = "",
) -> None:
    """Gera o PDF em bytes, salva via FilePicker com src_bytes e oferece Abrir/Compartilhar/Fechar."""
    try:
        dados_bytes, caminho_temp = gerar_bytes_temporario(
            nome_arquivo, gerador_pdf
        )
    except Exception as ex:
        logger.exception("Erro ao gerar PDF (%s): %s", nome_arquivo, ex)
        snack(
            page,
            "Não foi possível gerar o relatório em PDF. Tente novamente.",
            tom="danger",
        )
        return

    caminho_salvo = await _salvar_arquivo_via_picker(
        page=page,
        nome_arquivo=nome_arquivo,
        dados_bytes=dados_bytes,
        allowed_extensions=["pdf"],
        titulo_dialogo=titulo_dialogo,
    )
    if not caminho_salvo:
        return

    _mostrar_dialogo_pdf_salvo(
        page=page,
        nome_arquivo=nome_arquivo,
        caminho_salvo=caminho_salvo,
        caminho_temp=caminho_temp,
        msg_sucesso=msg_sucesso,
        texto_share=texto_share or nome_arquivo,
    )


async def compartilhar_ou_salvar_pdf(
    page: ft.Page,
    nome_arquivo: str,
    texto_share: str,
    gerador_pdf: Callable[[str], None],
    titulo_dialogo: str = "Salvar PDF",
    msg_sucesso: str = "Relatório salvo com sucesso.",
) -> None:
    """Gera o PDF em pasta temporária, tenta compartilhar e faz fallback para salvar com src_bytes."""
    try:
        dados_bytes, caminho_temp = gerar_bytes_temporario(
            nome_arquivo, gerador_pdf
        )
    except Exception as ex:
        logger.exception("Erro ao gerar PDF para compartilhamento: %s", ex)
        snack(
            page,
            "Não foi possível gerar o relatório em PDF. Tente novamente.",
            tom="danger",
        )
        return

    ok = await compartilhar_arquivo(page, caminho_temp, texto=texto_share)
    if not ok:
        caminho_salvo = await _salvar_arquivo_via_picker(
            page=page,
            nome_arquivo=nome_arquivo,
            dados_bytes=dados_bytes,
            allowed_extensions=["pdf"],
            titulo_dialogo=titulo_dialogo,
        )
        if not caminho_salvo:
            return

        _mostrar_dialogo_pdf_salvo(
            page=page,
            nome_arquivo=nome_arquivo,
            caminho_salvo=caminho_salvo,
            caminho_temp=caminho_temp,
            msg_sucesso=msg_sucesso,
            texto_share=texto_share,
        )
