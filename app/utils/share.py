import logging
import os
from pathlib import Path
import tempfile
from typing import Callable
import flet as ft

from app.components.ui import snack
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


async def salvar_arquivo_com_picker(
    page: ft.Page,
    nome_arquivo: str,
    dados_bytes: bytes,
    allowed_extensions: list[str],
    titulo_dialogo: str = "Salvar arquivo",
    msg_sucesso: str = "Arquivo salvo com sucesso.",
) -> bool:
    """Salva bytes usando FilePicker.save_file com src_bytes (compatível com Android, iOS, web e desktop)."""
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
        return False

    if not caminho:
        snack(page, "Exportação cancelada.", tom="warning")
        return False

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


async def salvar_pdf_com_picker(
    page: ft.Page,
    nome_arquivo: str,
    gerador_pdf: Callable[[str], None],
    titulo_dialogo: str = "Salvar PDF",
    msg_sucesso: str = "Relatório salvo com sucesso.",
) -> None:
    """Gera o PDF em bytes e salva via FilePicker com src_bytes (funciona no Android e desktop)."""
    try:
        dados_bytes, _ = gerar_bytes_temporario(nome_arquivo, gerador_pdf)
    except Exception as ex:
        logger.exception("Erro ao gerar PDF (%s): %s", nome_arquivo, ex)
        snack(
            page,
            "Não foi possível gerar o relatório em PDF. Tente novamente.",
            tom="danger",
        )
        return

    await salvar_arquivo_com_picker(
        page=page,
        nome_arquivo=nome_arquivo,
        dados_bytes=dados_bytes,
        allowed_extensions=["pdf"],
        titulo_dialogo=titulo_dialogo,
        msg_sucesso=msg_sucesso,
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
        salvou = await salvar_arquivo_com_picker(
            page=page,
            nome_arquivo=nome_arquivo,
            dados_bytes=dados_bytes,
            allowed_extensions=["pdf"],
            titulo_dialogo=titulo_dialogo,
            msg_sucesso=msg_sucesso,
        )
        if not salvou:
            snack(page, "Compartilhamento indisponível.", tom="warning")
