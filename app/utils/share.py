import logging
import os
from pathlib import Path
import re
import sys
import tempfile
from typing import Callable
import flet as ft

from app.components.tema import ALTURA_TOQUE_MIN, FONT_CORPO, FONT_LEGENDA, SP_SM, tokens
from app.components.ui import botao_primario, botao_secundario, snack
from app.database import default_db_dir
from app.utils.files import obter_file_picker

logger = logging.getLogger(__name__)

_RE_DRIVE_WINDOWS = re.compile(r"^[A-Za-z]:[\\/]")


def _eh_caminho_windows_invalido(caminho: str) -> bool:
    """Detecta caminhos absolutos do Windows (ex.: C:\\...) rodando fora do Windows."""
    return os.name != "nt" and bool(_RE_DRIVE_WINDOWS.match(caminho.strip()))


def _pasta_gravavel(pasta: Path) -> bool:
    """Cria a pasta se necessário e confirma que é gravável em tempo de execução."""
    try:
        os.makedirs(pasta, exist_ok=True)
        teste = pasta / ".ace_write_test"
        teste.write_bytes(b"ok")
        teste.unlink()
        return True
    except Exception:
        return False


def obter_diretorio_temporario() -> Path:
    """Resolve uma pasta temporária gravável em tempo de execução no dispositivo atual."""
    candidatos: list[Path] = []

    env_temp = (os.environ.get("FLET_APP_STORAGE_TEMP") or "").strip()
    if env_temp and not _eh_caminho_windows_invalido(env_temp):
        candidatos.append(Path(env_temp))

    env_data = (os.environ.get("FLET_APP_STORAGE_DATA") or "").strip()
    if env_data and not _eh_caminho_windows_invalido(env_data):
        candidatos.append(Path(env_data) / "temp")

    db_dir = default_db_dir()
    if not _eh_caminho_windows_invalido(str(db_dir)):
        candidatos.append(db_dir / "temp")

    sys_tmp = tempfile.gettempdir()
    if sys_tmp and not _eh_caminho_windows_invalido(sys_tmp):
        candidatos.append(Path(sys_tmp) / "diario_ace")

    for pasta in candidatos:
        if _pasta_gravavel(pasta):
            return pasta

    raise OSError("Nenhuma pasta temporária gravável disponível no dispositivo.")


def gerar_bytes_temporario(
    nome_arquivo: str,
    gerador: Callable[[str], object],
) -> tuple[bytes, str]:
    """Gera o arquivo em pasta temporária validada, checa existência/tamanho > 0 e devolve (bytes, caminho_temp)."""
    pasta = obter_diretorio_temporario()
    os.makedirs(pasta, exist_ok=True)
    caminho_temp = str(pasta / Path(nome_arquivo).name)
    gerador(caminho_temp)

    arq = Path(caminho_temp)
    if not arq.is_file() or arq.stat().st_size <= 0:
        raise FileNotFoundError(
            f"Arquivo gerado está ausente ou vazio: {caminho_temp}"
        )

    dados = arq.read_bytes()
    if not dados:
        raise ValueError(f"Arquivo gerado sem conteúdo: {caminho_temp}")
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
                os.makedirs(destino.parent, exist_ok=True)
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
    dados_bytes: bytes | None = None,
    nome_arquivo: str | None = None,
) -> bool:
    """Compartilha um arquivo via sheet nativo do sistema usando bytes validados.

    Nunca chama o serviço de compartilhamento com arquivo inexistente ou vazio.
    Retorna True se conseguiu, False se indisponível ou inválido.
    """
    bytes_para_enviar = dados_bytes
    if bytes_para_enviar is None:
        arq = Path(caminho)
        if not arq.is_file() or arq.stat().st_size <= 0:
            logger.warning(
                "Compartilhamento abortado: arquivo inexistente ou vazio (%s).",
                caminho,
            )
            return False
        bytes_para_enviar = arq.read_bytes()

    if not bytes_para_enviar:
        logger.warning("Compartilhamento abortado: conteúdo vazio.")
        return False

    nome_final = Path(nome_arquivo or caminho).name
    try:
        if not getattr(page, "_share_service", None):
            share = ft.Share()
            page.services.append(share)
            page._share_service = share

        share = page._share_service
        arquivo = ft.ShareFile.from_bytes(
            data=bytes_para_enviar,
            mime_type=mime_type,
            name=nome_final,
        )
        await share.share_files(files=[arquivo], text=texto)
        return True
    except Exception as ex:
        logger.warning("Share indisponível: %s", ex)
        return False


def _eh_mobile(page: ft.Page) -> bool:
    plat = getattr(page, "platform", None)
    if plat is not None and hasattr(plat, "is_mobile"):
        try:
            if plat.is_mobile():
                return True
        except Exception:
            pass
    return sys.platform in ("android", "ios") or "ANDROID_ARGUMENT" in os.environ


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
    dados_bytes: bytes | None = None,
    nome_arquivo: str | None = None,
) -> bool:
    """Abre o PDF salvo (caminho/URI do seletor) no visualizador do sistema; se bloqueado, cai para compartilhamento."""
    caminho_str = str(caminho_salvo)

    # Desktop Windows com caminho local: abre o arquivo salvo diretamente no visualizador padrão
    if (
        not _eh_mobile(page)
        and not caminho_str.startswith(("content://", "file://"))
        and sys.platform == "win32"
        and hasattr(os, "startfile")
    ):
        arq_salvo = Path(caminho_str)
        if arq_salvo.is_file() and arq_salvo.stat().st_size > 0:
            try:
                os.startfile(caminho_str)
                return True
            except Exception as ex:
                logger.warning(
                    "Falha ao abrir PDF via os.startfile (%s): %s",
                    caminho_str,
                    ex,
                )

    # Android (content://) ou outros sistemas: tenta UrlLauncher com o caminho/URI salvo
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
        dados_bytes=dados_bytes,
        nome_arquivo=nome_arquivo,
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
    dados_bytes: bytes | None = None,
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
            dados_bytes=dados_bytes,
            nome_arquivo=nome_arquivo,
        )

    async def _compartilhar(e=None) -> None:
        page.pop_dialog()
        ok = await compartilhar_arquivo(
            page,
            caminho_temp,
            mime_type="application/pdf",
            texto=texto_share or nome_arquivo,
            dados_bytes=dados_bytes,
            nome_arquivo=nome_arquivo,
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
    """Gera o PDF em pasta temporária validada, salva via FilePicker com src_bytes e oferece Abrir/Compartilhar/Fechar."""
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
        dados_bytes=dados_bytes,
    )


async def compartilhar_ou_salvar_pdf(
    page: ft.Page,
    nome_arquivo: str,
    texto_share: str,
    gerador_pdf: Callable[[str], None],
    titulo_dialogo: str = "Salvar PDF",
    msg_sucesso: str = "Relatório salvo com sucesso.",
) -> None:
    """Gera o PDF em pasta temporária validada, compartilha via bytes e faz fallback para salvar com src_bytes."""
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

    ok = await compartilhar_arquivo(
        page,
        caminho_temp,
        texto=texto_share,
        dados_bytes=dados_bytes,
        nome_arquivo=nome_arquivo,
    )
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
            dados_bytes=dados_bytes,
        )
