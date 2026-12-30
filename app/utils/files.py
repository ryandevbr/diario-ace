import logging
import os
from pathlib import Path
import shutil
from uuid import uuid4
import flet as ft

from app.database import default_db_dir

logger = logging.getLogger(__name__)


def obter_file_picker(page: ft.Page) -> ft.FilePicker:
    """Devolve um FilePicker compartilhado por page."""
    if not getattr(page, "_shared_file_picker", None):
        picker = ft.FilePicker()
        page.services.append(picker)
        page._shared_file_picker = picker
    return page._shared_file_picker


def normalizar_caminho_picker(caminho: str | None) -> str | None:
    """Normaliza o caminho retornado pelo FilePicker respeitando o SO do dispositivo.

    Em Android/POSIX, garante separadores `/` e barra inicial (ex.: `/data/user/...`),
    nunca aplicando barras invertidas de Windows.
    """
    if not caminho:
        return None
    texto = str(caminho).strip()
    if not texto:
        return None

    if os.name != "nt":
        texto = texto.replace("\\", "/")
        if not texto.startswith("/") and (
            texto.startswith("data/")
            or texto.startswith("storage/")
            or texto.startswith("sdcard/")
            or texto.startswith("mnt/")
        ):
            texto = "/" + texto
    return texto


def _pasta_staging_picker() -> Path:
    pasta = default_db_dir() / "staging_picker"
    os.makedirs(pasta, exist_ok=True)
    return pasta


def materializar_arquivo_picker(
    arquivo,
    pasta_destino: Path | None = None,
    prefixo: str = "import_",
) -> Path:
    """Copia imediatamente o arquivo escolhido no FilePicker para a pasta de dados do app.

    Prioriza `arquivo.bytes` (evita perda quando o Android limpa `cache/file_picker`
    e evita mismatch de caminhos em modo remoto) e faz fallback para `arquivo.path`
    normalizado e validado em disco.
    """
    destino_dir = pasta_destino or _pasta_staging_picker()
    os.makedirs(destino_dir, exist_ok=True)

    nome_orig = getattr(arquivo, "name", None) or ""
    if not nome_orig:
        caminho_raw = getattr(arquivo, "path", None) or "arquivo"
        nome_orig = str(caminho_raw).replace("\\", "/").rsplit("/", 1)[-1]
    nome_seguro = "".join(
        c if c.isalnum() or c in (".", "_", "-") else "_" for c in nome_orig
    ).strip("_") or "arquivo"

    destino = destino_dir / f"{prefixo}{uuid4().hex[:8]}_{nome_seguro}"

    dados = getattr(arquivo, "bytes", None)
    if dados:
        destino.write_bytes(bytes(dados))
        if not destino.is_file() or destino.stat().st_size <= 0:
            raise FileNotFoundError(
                "Não foi possível gravar o arquivo selecionado."
            )
        return destino

    caminho_norm = normalizar_caminho_picker(getattr(arquivo, "path", None))
    if not caminho_norm or not os.path.isfile(caminho_norm):
        raise FileNotFoundError(
            "O arquivo selecionado não está mais disponível. Selecione novamente."
        )

    if os.path.getsize(caminho_norm) <= 0:
        raise FileNotFoundError(
            "O arquivo selecionado está vazio. Selecione novamente."
        )

    shutil.copy2(caminho_norm, destino)
    if not destino.is_file() or destino.stat().st_size <= 0:
        raise FileNotFoundError(
            "Não foi possível copiar o arquivo selecionado."
        )
    return destino
