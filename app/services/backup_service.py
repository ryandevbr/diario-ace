from datetime import datetime
import json
import logging
import os
from pathlib import Path
import shutil
import sys
import zipfile

from app.database import db_session, default_db_dir
from app.services import bairro_service, documento_service

logger = logging.getLogger(__name__)

VERSAO_BACKUP = 1
CHAVES_OBRIGATORIAS = ("tr", "producao", "evento", "motivo")
EXTENSOES_CROQUI = (".pdf", ".jpg", ".jpeg", ".png")
EXTENSOES_DOCUMENTO = documento_service.EXTENSOES_DOCUMENTO


def _listar_arquivos_por_extensao(
    pasta: Path, extensoes: tuple[str, ...]
) -> list[Path]:
    """Lista arquivos de uma pasta filtrando pelas extensões suportadas."""
    if not pasta.exists():
        return []
    return sorted(
        arq
        for arq in pasta.iterdir()
        if arq.is_file() and arq.suffix.lower() in extensoes
    )


def _listar_arquivos_croquis(pasta: Path) -> list[Path]:
    """Lista arquivos de croqui suportados (.pdf, .jpg, .jpeg, .png)."""
    return _listar_arquivos_por_extensao(pasta, EXTENSOES_CROQUI)


def _listar_arquivos_documentos(pasta: Path) -> list[Path]:
    """Lista fotos de documentos suportadas (.jpg, .jpeg, .png, .webp)."""
    return _listar_arquivos_por_extensao(pasta, EXTENSOES_DOCUMENTO)


def exportar_para_dict() -> dict:
    """Lê todos os dados operacionais do banco e devolve um dict serializável."""
    with db_session() as conn:
        trs = [dict(r) for r in conn.execute("SELECT * FROM tr").fetchall()]
        bairros = [dict(r) for r in conn.execute("SELECT * FROM bairro").fetchall()]
        producoes = [dict(r) for r in conn.execute("SELECT * FROM producao").fetchall()]
        eventos = [dict(r) for r in conn.execute("SELECT * FROM evento").fetchall()]
        motivos = [dict(r) for r in conn.execute("SELECT * FROM motivo").fetchall()]
        banco_horas = [
            dict(r) for r in conn.execute("SELECT * FROM banco_horas").fetchall()
        ]
        recuperacoes = [
            dict(r) for r in conn.execute("SELECT * FROM recuperacao").fetchall()
        ]
        quarteirao_ruas = [
            dict(r)
            for r in conn.execute("SELECT * FROM quarteirao_rua").fetchall()
        ]
        documentos = [
            dict(r) for r in conn.execute("SELECT * FROM documento").fetchall()
        ]
        configs = [dict(r) for r in conn.execute("SELECT * FROM config").fetchall()]

    return {
        "versao": VERSAO_BACKUP,
        "exportado_em": datetime.now().isoformat(),
        "tr": trs,
        "bairro": bairros,
        "producao": producoes,
        "evento": eventos,
        "motivo": motivos,
        "banco_horas": banco_horas,
        "recuperacao": recuperacoes,
        "quarteirao_rua": quarteirao_ruas,
        "documento": documentos,
        "config": configs,
    }


def exportar_para_arquivo(caminho: str | Path) -> Path:
    """Cria um arquivo .zip contendo dados.json, croquis e fotos de documentos."""
    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    dados = exportar_para_dict()
    json_str = json.dumps(dados, ensure_ascii=False, indent=2)

    croquis_dir = bairro_service.obter_diretorio_croquis()
    arquivos_croqui = _listar_arquivos_croquis(croquis_dir)
    docs_dir = documento_service.obter_diretorio_documentos()
    arquivos_doc = _listar_arquivos_documentos(docs_dir)

    with zipfile.ZipFile(caminho, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("dados.json", json_str)
        for arq in arquivos_croqui:
            zf.write(arq, arcname=f"croquis/{arq.name}")
        for arq in arquivos_doc:
            zf.write(arq, arcname=f"documentos/{arq.name}")

    return caminho


CAMPOS_OBRIGATORIOS_TABELA: dict[str, tuple[str, ...]] = {
    "motivo": ("id", "nome"),
    "tr": ("id", "ano", "numero", "data_inicio", "data_fim", "meta_min", "meta_max"),
    "producao": ("id", "data", "tr_id", "quantidade", "criado_em", "atualizado_em"),
    "evento": ("id", "data", "tipo", "fracao", "criado_em"),
    "bairro": ("id", "nome"),
    "banco_horas": ("id", "data", "horas", "tipo", "criado_em"),
    "recuperacao": ("id", "tr_id", "rua", "numero", "criado_em", "atualizado_em"),
    "quarteirao_rua": ("id", "bairro_id", "quarteirao", "rua", "rua_norm"),
    "documento": ("id", "tipo", "data", "arquivo_path", "criado_em"),
    "config": ("chave",),
}

PREFIXO_CACHE_LOCAL = "arboviroses_cache_"


def validar_backup(dados: dict) -> None:
    """Valida versão, tabelas e campos obrigatórios de cada registro antes de restaurar."""
    if not isinstance(dados, dict):
        raise ValueError("Arquivo não é um JSON de backup válido.")
    if dados.get("versao") != VERSAO_BACKUP:
        raise ValueError(
            f"Versão de backup incompatível: {dados.get('versao')} "
            f"(esperado {VERSAO_BACKUP})."
        )
    for chave in CHAVES_OBRIGATORIAS:
        if chave not in dados or not isinstance(dados[chave], list):
            raise ValueError(f"Backup sem a chave obrigatória: {chave}.")

    for tabela, campos in CAMPOS_OBRIGATORIOS_TABELA.items():
        if tabela not in dados or dados[tabela] is None:
            continue
        registros = dados[tabela]
        if not isinstance(registros, list):
            raise ValueError(f"Tabela '{tabela}' inválida no backup.")
        for idx, reg in enumerate(registros):
            if not isinstance(reg, dict):
                raise ValueError(
                    f"Registro inválido na tabela '{tabela}' (posição {idx})."
                )
            for campo in campos:
                if campo not in reg or reg[campo] is None:
                    raise ValueError(
                        f"Campo obrigatório '{campo}' ausente em '{tabela}' (posição {idx})."
                    )


def _ler_pasta_do_zip(
    zf: zipfile.ZipFile, pasta_zip: str, extensoes: tuple[str, ...]
) -> dict[str, bytes]:
    """Lê arquivos de uma subpasta do ZIP em memória sem gravar em disco."""
    arquivos: dict[str, bytes] = {}
    for member in zf.infolist():
        if member.is_dir():
            continue
        partes = Path(member.filename).parts
        if (
            len(partes) == 2
            and partes[0] == pasta_zip
            and Path(partes[1]).suffix.lower() in extensoes
        ):
            nome_arq = Path(partes[1]).name
            arquivos[nome_arq] = zf.read(member)
    return arquivos


def _ler_croquis_do_zip(zf: zipfile.ZipFile) -> dict[str, bytes]:
    """Lê os croquis (PDF/imagem) de croquis/ do ZIP em memória sem gravar em disco."""
    return _ler_pasta_do_zip(zf, "croquis", EXTENSOES_CROQUI)


def _ler_documentos_do_zip(zf: zipfile.ZipFile) -> dict[str, bytes]:
    """Lê fotos de documentos de documentos/ do ZIP em memória sem gravar em disco."""
    return _ler_pasta_do_zip(zf, "documentos", EXTENSOES_DOCUMENTO)


def _gravar_documentos_extraidos(docs_em_memoria: dict[str, bytes]) -> set[str]:
    """Grava fotos de documentos já validadas na pasta privada de documentos."""
    if not docs_em_memoria:
        return set()
    docs_dir = documento_service.obter_diretorio_documentos()
    extraidos: set[str] = set()
    for nome_arq, conteudo in docs_em_memoria.items():
        destino = docs_dir / nome_arq
        destino.write_bytes(conteudo)
        extraidos.add(nome_arq)
    return extraidos


def _gravar_croquis_extraidos(croquis_em_memoria: dict[str, bytes]) -> set[str]:
    """Grava os croquis já validados na pasta privada (e pública no Android)."""
    if not croquis_em_memoria:
        return set()
    croquis_dir = bairro_service.obter_diretorio_croquis()
    pasta_pub = bairro_service.obter_diretorio_croquis_publico()
    extraidos: set[str] = set()

    for nome_arq, conteudo in croquis_em_memoria.items():
        destino_priv = croquis_dir / nome_arq
        destino_priv.write_bytes(conteudo)
        extraidos.add(nome_arq)

        if pasta_pub:
            try:
                shutil.copy2(destino_priv, pasta_pub / nome_arq)
            except Exception as ex:
                logger.warning(
                    "Não foi possível copiar croqui restaurado para pasta pública: %s",
                    ex,
                )

    return extraidos


def importar_de_arquivo(caminho: str | Path, substituir: bool = True) -> dict:
    """Lê o backup (.zip ou .json legado), valida tudo antes de alterar banco/arquivos.

    Quando substituir=True, substitui também as configurações da tabela `config`,
    preservando chaves de cache local (ex.: `arboviroses_cache_*`).
    """
    caminho = Path(caminho)
    croquis_em_memoria: dict[str, bytes] = {}
    docs_em_memoria: dict[str, bytes] = {}

    if caminho.suffix.lower() == ".zip" or zipfile.is_zipfile(caminho):
        with zipfile.ZipFile(caminho, "r") as zf:
            nomes = zf.namelist()
            if "dados.json" not in nomes:
                raise ValueError(
                    "Arquivo ZIP de backup inválido: 'dados.json' não encontrado."
                )
            conteudo_json = zf.read("dados.json").decode("utf-8")
            dados = json.loads(conteudo_json)
            validar_backup(dados)
            croquis_em_memoria = _ler_croquis_do_zip(zf)
            docs_em_memoria = _ler_documentos_do_zip(zf)
    else:
        dados = json.loads(caminho.read_text(encoding="utf-8"))
        validar_backup(dados)

    bairros = dados.get("bairro")
    banco_horas = dados.get("banco_horas")
    recuperacoes = dados.get("recuperacao")
    quarteirao_ruas = dados.get("quarteirao_rua")
    documentos = dados.get("documento")
    configs = dados.get("config")
    croquis_dir = bairro_service.obter_diretorio_croquis()
    docs_dir = documento_service.obter_diretorio_documentos()
    croquis_extraidos: set[str] = set()
    docs_extraidos: set[str] = set()

    with db_session(commit=True) as conn:
        cur = conn.cursor()
        if substituir:
            # Ordem respeitando integridade referencial (FKs)
            cur.execute("DELETE FROM producao")
            cur.execute("DELETE FROM recuperacao")
            if isinstance(quarteirao_ruas, list):
                cur.execute("DELETE FROM quarteirao_rua")
            if isinstance(documentos, list):
                cur.execute("DELETE FROM documento")
            cur.execute("DELETE FROM evento")
            cur.execute("DELETE FROM tr")
            cur.execute("DELETE FROM motivo")
            if isinstance(bairros, list):
                cur.execute("DELETE FROM quarteirao_rua")
                cur.execute("DELETE FROM bairro")
            if isinstance(banco_horas, list):
                cur.execute("DELETE FROM banco_horas")
            if isinstance(configs, list):
                cur.execute(
                    "DELETE FROM config WHERE chave NOT LIKE ?",
                    (f"{PREFIXO_CACHE_LOCAL}%",),
                )

        for m in dados["motivo"]:
            cur.execute(
                "INSERT OR IGNORE INTO motivo (id, nome, ativo) VALUES (?, ?, ?)",
                (m["id"], m["nome"], m.get("ativo", 1)),
            )

        if isinstance(bairros, list):
            agora_iso = datetime.now().isoformat()
            for b in bairros:
                cur.execute(
                    "INSERT OR REPLACE INTO bairro "
                    "(id, nome, ativo, criado_em, croqui_path) "
                    "VALUES (?, ?, ?, ?, NULL)",
                    (
                        b["id"],
                        b["nome"],
                        b.get("ativo", 1),
                        b.get("criado_em") or agora_iso,
                    ),
                )

        for t in dados["tr"]:
            cur.execute(
                "INSERT OR REPLACE INTO tr "
                "(id, ano, numero, data_inicio, data_fim, meta_min, meta_max, producao_inicial) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    t["id"],
                    t["ano"],
                    t["numero"],
                    t["data_inicio"],
                    t["data_fim"],
                    t["meta_min"],
                    t["meta_max"],
                    t.get("producao_inicial", 0) or 0,
                ),
            )

        for p in dados["producao"]:
            cur.execute(
                "INSERT OR REPLACE INTO producao "
                "(id, data, tr_id, bairro_id, atividade, quantidade, "
                "fechados, resgatados, recusados, pendencia, motivo_id, "
                "observacao, criado_em, atualizado_em) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    p["id"],
                    p["data"],
                    p["tr_id"],
                    p.get("bairro_id"),
                    p.get("atividade"),
                    p["quantidade"],
                    p.get("fechados", 0) or 0,
                    p.get("resgatados", 0) or 0,
                    p.get("recusados", 0) or 0,
                    p.get("pendencia"),
                    p.get("motivo_id"),
                    p.get("observacao"),
                    p["criado_em"],
                    p["atualizado_em"],
                ),
            )

        for e in dados["evento"]:
            cur.execute(
                "INSERT OR REPLACE INTO evento "
                "(id, data, tipo, fracao, observacao, criado_em) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    e["id"],
                    e["data"],
                    e["tipo"],
                    e["fracao"],
                    e.get("observacao"),
                    e["criado_em"],
                ),
            )

        if isinstance(banco_horas, list):
            for bh in banco_horas:
                cur.execute(
                    "INSERT OR REPLACE INTO banco_horas "
                    "(id, data, horas, tipo, descricao, criado_em) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (
                        bh["id"],
                        bh["data"],
                        bh["horas"],
                        bh["tipo"],
                        bh.get("descricao"),
                        bh["criado_em"],
                    ),
                )

        if isinstance(recuperacoes, list):
            for rec in recuperacoes:
                cur.execute(
                    "INSERT OR REPLACE INTO recuperacao "
                    "(id, tr_id, bairro_id, data_origem, producao_id, "
                    "quarteirao, lado, rua, numero, status, observacao, "
                    "resgate_contado, data_resgate, criado_em, atualizado_em) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        rec["id"],
                        rec["tr_id"],
                        rec.get("bairro_id"),
                        rec.get("data_origem"),
                        rec.get("producao_id"),
                        rec.get("quarteirao"),
                        rec.get("lado"),
                        rec["rua"],
                        rec["numero"],
                        rec.get("status", "fechado"),
                        rec.get("observacao"),
                        int(rec.get("resgate_contado", 0) or 0),
                        rec.get("data_resgate"),
                        rec["criado_em"],
                        rec["atualizado_em"],
                    ),
                )

        if isinstance(quarteirao_ruas, list):
            agora_iso = datetime.now().isoformat()
            for qr in quarteirao_ruas:
                cur.execute(
                    "INSERT OR REPLACE INTO quarteirao_rua "
                    "(id, bairro_id, quarteirao, rua, rua_norm, ordem, "
                    "percurso_fixo, criado_em, atualizado_em) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        qr["id"],
                        qr["bairro_id"],
                        str(qr["quarteirao"]),
                        qr["rua"],
                        qr["rua_norm"],
                        int(qr.get("ordem", 0) or 0),
                        int(qr.get("percurso_fixo", 0) or 0),
                        qr.get("criado_em") or agora_iso,
                        qr.get("atualizado_em") or agora_iso,
                    ),
                )

        if isinstance(configs, list):
            for cfg in configs:
                chave_cfg = cfg.get("chave")
                if chave_cfg and not str(chave_cfg).startswith(PREFIXO_CACHE_LOCAL):
                    cur.execute(
                        "INSERT OR REPLACE INTO config (chave, valor) VALUES (?, ?)",
                        (chave_cfg, cfg.get("valor")),
                    )

        # Grava croquis e fotos de documentos em disco somente após as inserções no banco
        croquis_extraidos = _gravar_croquis_extraidos(croquis_em_memoria)
        docs_extraidos = _gravar_documentos_extraidos(docs_em_memoria)

        if isinstance(documentos, list):
            for doc in documentos:
                arq_salvo = doc.get("arquivo_path") or ""
                doc_local = ""
                if arq_salvo:
                    candidato = docs_dir / Path(arq_salvo).name
                    if candidato.is_file():
                        doc_local = str(candidato)
                if not doc_local:
                    logger.warning(
                        "Arquivo de documento ausente no backup (id=%s): %s",
                        doc.get("id"),
                        arq_salvo,
                    )
                cur.execute(
                    "INSERT OR REPLACE INTO documento "
                    "(id, tipo, data, observacao, arquivo_path, evento_id, criado_em) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (
                        doc["id"],
                        doc["tipo"],
                        doc["data"],
                        doc.get("observacao"),
                        doc_local,
                        doc.get("evento_id"),
                        doc["criado_em"],
                    ),
                )

        if isinstance(bairros, list):
            for b in bairros:
                croqui_local = None
                croqui_salvo = b.get("croqui_path")
                if croqui_salvo:
                    candidato = croquis_dir / Path(croqui_salvo).name
                    if candidato.is_file():
                        croqui_local = str(candidato)
                if croqui_local is None:
                    for ext in EXTENSOES_CROQUI:
                        nome_padrao = f"croqui_{b['id']}{ext}"
                        candidato = croquis_dir / nome_padrao
                        if nome_padrao in croquis_extraidos and candidato.is_file():
                            croqui_local = str(candidato)
                            break
                if croqui_local is not None:
                    cur.execute(
                        "UPDATE bairro SET croqui_path=? WHERE id=?",
                        (croqui_local, b["id"]),
                    )

    return {
        "tr": len(dados["tr"]),
        "producao": len(dados["producao"]),
        "evento": len(dados["evento"]),
        "motivo": len(dados["motivo"]),
        "bairro": len(bairros) if isinstance(bairros, list) else 0,
        "banco_horas": len(banco_horas) if isinstance(banco_horas, list) else 0,
        "recuperacao": len(recuperacoes) if isinstance(recuperacoes, list) else 0,
        "documento": len(documentos) if isinstance(documentos, list) else 0,
        "croquis": len(croquis_extraidos),
        "documentos_arquivos": len(docs_extraidos),
    }


def _pasta_backup_publica() -> Path | None:
    """Tenta achar uma pasta pública acessível no Android (Documents/BackupACE)."""
    if sys.platform not in ("android", "ios") and "ANDROID_ARGUMENT" not in os.environ:
        return None

    candidatos = [
        Path("/storage/emulated/0/Documents/BackupACE"),
        Path("/storage/emulated/0/Download/BackupACE"),
    ]
    for p in candidatos:
        try:
            p.mkdir(parents=True, exist_ok=True)
            teste = p / ".write_test"
            teste.write_text("ok")
            teste.unlink()
            return p
        except Exception:
            continue
    return None


def _listar_backups_auto(pasta: Path) -> list[Path]:
    arquivos = list(pasta.glob("auto_*.zip")) + list(pasta.glob("auto_*.json"))
    return sorted(arquivos, key=lambda p: p.name)


def _limpar_backups_antigos(pasta: Path, manter: int) -> None:
    todos = _listar_backups_auto(pasta)
    if len(todos) > manter:
        for antigo in todos[:-manter]:
            try:
                antigo.unlink()
            except OSError:
                pass


def _sincronizar_croquis_publicos(pasta_pub: Path) -> None:
    """Garante que a subpasta croquis/ em Documents/BackupACE tenha cópia dos croquis."""
    croquis_priv = bairro_service.obter_diretorio_croquis()
    arquivos = _listar_arquivos_croquis(croquis_priv)
    if not arquivos:
        return
    croquis_pub = pasta_pub / "croquis"
    croquis_pub.mkdir(parents=True, exist_ok=True)
    for arq in arquivos:
        shutil.copy2(arq, croquis_pub / arq.name)


def fazer_backup_automatico(
    manter: int = 7,
    intervalo_horas: int = 24,
) -> Path | None:
    """Cria backup ZIP automático se passou mais de `intervalo_horas` desde o último."""
    backups_dir = default_db_dir() / "backups"
    backups_dir.mkdir(parents=True, exist_ok=True)

    existentes = _listar_backups_auto(backups_dir)
    if existentes:
        try:
            mtime = existentes[-1].stat().st_mtime
            if (datetime.now().timestamp() - mtime) < intervalo_horas * 3600:
                return None
        except OSError:
            pass

    nome = f"auto_{datetime.now().strftime('%Y%m%d_%H%M%S')}.zip"
    caminho = backups_dir / nome
    exportar_para_arquivo(caminho)
    _limpar_backups_antigos(backups_dir, manter)

    pasta_pub = _pasta_backup_publica()
    if pasta_pub:
        try:
            exportar_para_arquivo(pasta_pub / nome)
            _sincronizar_croquis_publicos(pasta_pub)
            _limpar_backups_antigos(pasta_pub, manter)
        except Exception as ex:
            logger.warning("Não foi possível salvar cópia pública: %s", ex)

    return caminho
