from datetime import date, datetime
import io
import logging
from pathlib import Path
from uuid import uuid4

from PIL import Image, ImageOps

from app.database import db_session, default_db_dir
from app.utils.files import normalizar_caminho_picker

logger = logging.getLogger(__name__)

TIPOS_DOCUMENTO: tuple[str, ...] = (
    "Ocorrência",
    "Atestado",
    "Folga",
    "Ponto",
    "Outro",
)

EXTENSOES_DOCUMENTO: tuple[str, ...] = (".jpg", ".jpeg", ".png", ".webp")
MAX_LADO_PX = 1600
QUALIDADE_JPEG = 80


def obter_diretorio_documentos() -> Path:
    """Retorna a pasta privada onde ficam as fotos comprimidas dos documentos."""
    pasta = default_db_dir() / "documentos"
    pasta.mkdir(parents=True, exist_ok=True)
    return pasta


def comprimir_imagem_para_jpeg(
    origem: str | Path | bytes,
    destino: str | Path,
    max_lado: int = MAX_LADO_PX,
    qualidade: int = QUALIDADE_JPEG,
) -> Path:
    """Reduz a imagem para lado maior <= max_lado e salva em JPEG otimizado."""
    destino_path = Path(destino)
    destino_path.parent.mkdir(parents=True, exist_ok=True)

    if isinstance(origem, (bytes, bytearray)):
        if not origem:
            raise FileNotFoundError(
                "A foto selecionada está vazia. Selecione a imagem novamente."
            )
        fonte = io.BytesIO(origem)
    else:
        caminho_norm = normalizar_caminho_picker(str(origem))
        if not caminho_norm or not Path(caminho_norm).is_file():
            raise FileNotFoundError(
                "A foto selecionada não foi encontrada. Selecione a imagem novamente."
            )
        if Path(caminho_norm).stat().st_size <= 0:
            raise FileNotFoundError(
                "A foto selecionada está vazia. Selecione a imagem novamente."
            )
        fonte = Path(caminho_norm)
    with Image.open(fonte) as img_orig:
        img = ImageOps.exif_transpose(img_orig)

        if img.mode in ("RGBA", "LA") or (
            img.mode == "P" and "transparency" in img.info
        ):
            fundo = Image.new("RGB", img.size, (255, 255, 255))
            img_rgba = img.convert("RGBA")
            fundo.paste(img_rgba, mask=img_rgba.split()[-1])
            img = fundo
        elif img.mode != "RGB":
            img = img.convert("RGB")

        largura, altura = img.size
        maior = max(largura, altura)
        if maior > max_lado:
            escala = max_lado / float(maior)
            nova_larg = max(1, int(round(largura * escala)))
            nova_alt = max(1, int(round(altura * escala)))
            img = img.resize((nova_larg, nova_alt), Image.Resampling.LANCZOS)

        img.save(
            destino_path,
            format="JPEG",
            quality=qualidade,
            optimize=True,
        )

    if not destino_path.is_file() or destino_path.stat().st_size <= 0:
        raise OSError(f"Falha ao salvar imagem comprimida em {destino_path}.")

    return destino_path


def _validar_tipo(tipo: str) -> str:
    tipo_limpo = (tipo or "").strip()
    if tipo_limpo not in TIPOS_DOCUMENTO:
        raise ValueError(
            f"Tipo de documento inválido: '{tipo}'. "
            f"Use um de: {', '.join(TIPOS_DOCUMENTO)}."
        )
    return tipo_limpo


def adicionar_documento(
    tipo: str,
    data_doc: date,
    origem_foto: str | Path | bytes,
    observacao: str | None = None,
    evento_id: int | None = None,
) -> int:
    """Comprime a foto, grava na pasta de documentos e insere o registro no banco."""
    tipo_ok = _validar_tipo(tipo)
    obs_limpa = (observacao or "").strip() or None

    pasta = obter_diretorio_documentos()
    nome_arq = f"doc_{data_doc.strftime('%Y%m%d')}_{uuid4().hex[:8]}.jpg"
    destino = pasta / nome_arq
    comprimir_imagem_para_jpeg(origem_foto, destino)

    agora = datetime.now().isoformat()
    try:
        with db_session(commit=True) as conn:
            cur = conn.execute(
                "INSERT INTO documento "
                "(tipo, data, observacao, arquivo_path, evento_id, criado_em) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    tipo_ok,
                    data_doc.isoformat(),
                    obs_limpa,
                    str(destino),
                    evento_id,
                    agora,
                ),
            )
            return int(cur.lastrowid)
    except Exception:
        try:
            if destino.exists():
                destino.unlink()
        except OSError:
            pass
        raise


def _row_to_dict(r) -> dict:
    return {
        "id": r["id"],
        "tipo": r["tipo"],
        "data": date.fromisoformat(r["data"]),
        "observacao": r["observacao"],
        "arquivo_path": r["arquivo_path"],
        "evento_id": r["evento_id"],
        "criado_em": r["criado_em"],
        "evento_data": (
            date.fromisoformat(r["evento_data"]) if r["evento_data"] else None
        ),
        "evento_tipo": r["evento_tipo"],
        "evento_observacao": r["evento_observacao"],
    }


def listar_documentos(
    tipo: str | None = None,
    busca: str | None = None,
) -> list[dict]:
    """Lista documentos mais recentes primeiro, com filtro opcional por tipo e busca na observação."""
    filtros: list[str] = []
    params: list = []

    if tipo and tipo != "Todos":
        filtros.append("d.tipo = ?")
        params.append(tipo)

    termo = (busca or "").strip().lower()
    if termo:
        filtros.append("LOWER(COALESCE(d.observacao, '')) LIKE ?")
        params.append(f"%{termo}%")

    where_sql = f"WHERE {' AND '.join(filtros)}" if filtros else ""
    sql = f"""
        SELECT
            d.id, d.tipo, d.data, d.observacao, d.arquivo_path,
            d.evento_id, d.criado_em,
            e.data AS evento_data,
            e.tipo AS evento_tipo,
            e.observacao AS evento_observacao
        FROM documento d
        LEFT JOIN evento e ON e.id = d.evento_id
        {where_sql}
        ORDER BY d.data DESC, d.id DESC
    """
    with db_session() as conn:
        rows = conn.execute(sql, params).fetchall()
    return [_row_to_dict(r) for r in rows]


def buscar_por_id(doc_id: int) -> dict | None:
    sql = """
        SELECT
            d.id, d.tipo, d.data, d.observacao, d.arquivo_path,
            d.evento_id, d.criado_em,
            e.data AS evento_data,
            e.tipo AS evento_tipo,
            e.observacao AS evento_observacao
        FROM documento d
        LEFT JOIN evento e ON e.id = d.evento_id
        WHERE d.id = ?
    """
    with db_session() as conn:
        row = conn.execute(sql, (doc_id,)).fetchone()
    return _row_to_dict(row) if row else None


def atualizar_documento(
    doc_id: int,
    tipo: str,
    data_doc: date,
    observacao: str | None = None,
    evento_id: int | None = None,
) -> None:
    """Atualiza metadados do documento (tipo, data, observação e vínculo com evento)."""
    tipo_ok = _validar_tipo(tipo)
    obs_limpa = (observacao or "").strip() or None
    with db_session(commit=True) as conn:
        conn.execute(
            "UPDATE documento "
            "SET tipo=?, data=?, observacao=?, evento_id=? "
            "WHERE id=?",
            (tipo_ok, data_doc.isoformat(), obs_limpa, evento_id, doc_id),
        )


def remover_documento(doc_id: int) -> None:
    """Remove o registro do banco e apaga o arquivo da foto em disco."""
    with db_session(commit=True) as conn:
        row = conn.execute(
            "SELECT arquivo_path FROM documento WHERE id=?", (doc_id,)
        ).fetchone()
        conn.execute("DELETE FROM documento WHERE id=?", (doc_id,))

    if row and row["arquivo_path"]:
        try:
            arq = Path(row["arquivo_path"])
            if arq.is_file():
                arq.unlink()
        except OSError as ex:
            logger.warning("Não foi possível remover foto do documento: %s", ex)
