from datetime import date
import json
from pathlib import Path
import sqlite3
from types import SimpleNamespace
import zipfile

from PIL import Image
import pytest

import app.database as database
from app.services import (
    backup_service,
    bairro_service,
    documento_service,
    evento_service,
    tr_service,
)
from app.utils import files as files_utils


@pytest.fixture()
def temp_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    db_file = tmp_path / "test_documentos_ace.db"
    monkeypatch.setattr(database, "DB_PATH", db_file)
    monkeypatch.setattr(database, "default_db_dir", lambda: tmp_path)
    monkeypatch.setattr(bairro_service, "default_db_dir", lambda: tmp_path)
    monkeypatch.setattr(backup_service, "default_db_dir", lambda: tmp_path)
    monkeypatch.setattr(documento_service, "default_db_dir", lambda: tmp_path)
    database.init_db()
    tr_service.seed_trs_do_ano(2026)
    return db_file


def _criar_foto_teste(caminho: Path, largura: int = 800, altura: int = 600) -> Path:
    img = Image.new("RGB", (largura, altura), color=(240, 240, 240))
    px = img.load()
    # Padrão simples para simular documento com texto/linhas
    for y in range(0, altura, 20):
        for x in range(0, largura, 4):
            px[x, y] = (30, 30, 30)
    img.save(caminho, format="PNG")
    return caminho


def test_migracao_banco_antigo_cria_tabela_documento_e_preserva_dados(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    db_file = tmp_path / "banco_antigo.db"
    monkeypatch.setattr(database, "DB_PATH", db_file)
    monkeypatch.setattr(database, "default_db_dir", lambda: tmp_path)
    monkeypatch.setattr(documento_service, "default_db_dir", lambda: tmp_path)

    # Cria banco antigo SEM tabela documento
    conn = sqlite3.connect(db_file)
    conn.executescript(
        """
        CREATE TABLE tr (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ano INTEGER NOT NULL,
            numero INTEGER NOT NULL,
            data_inicio TEXT NOT NULL,
            data_fim TEXT NOT NULL,
            meta_min INTEGER NOT NULL DEFAULT 800,
            meta_max INTEGER NOT NULL DEFAULT 1000,
            UNIQUE(ano, numero)
        );
        CREATE TABLE motivo (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nome TEXT NOT NULL UNIQUE,
            ativo INTEGER NOT NULL DEFAULT 1
        );
        CREATE TABLE bairro (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nome TEXT NOT NULL UNIQUE,
            ativo INTEGER NOT NULL DEFAULT 1,
            criado_em TEXT NOT NULL
        );
        CREATE TABLE producao (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            data TEXT NOT NULL,
            tr_id INTEGER NOT NULL,
            quantidade INTEGER NOT NULL DEFAULT 0,
            motivo_id INTEGER,
            observacao TEXT,
            criado_em TEXT NOT NULL,
            atualizado_em TEXT NOT NULL
        );
        CREATE TABLE evento (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            data TEXT NOT NULL,
            tipo TEXT NOT NULL,
            fracao REAL NOT NULL DEFAULT 1.0,
            observacao TEXT,
            criado_em TEXT NOT NULL
        );
        CREATE TABLE recuperacao (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tr_id INTEGER NOT NULL,
            quarteirao TEXT,
            lado TEXT,
            rua TEXT NOT NULL,
            numero TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'fechado',
            observacao TEXT,
            criado_em TEXT NOT NULL,
            atualizado_em TEXT NOT NULL
        );
        INSERT INTO tr (ano, numero, data_inicio, data_fim)
        VALUES (2026, 1, '2026-01-01', '2026-02-28');
        INSERT INTO evento (data, tipo, fracao, observacao, criado_em)
        VALUES ('2026-01-15', 'atestado', 1.0, 'Consulta médica', '2026-01-15T10:00:00');
        """
    )
    conn.commit()
    conn.close()

    # Roda migração
    database.init_db()

    # Dados antigos preservados e tabela documento criada
    with database.db_session() as conn2:
        tabelas = {
            r[0]
            for r in conn2.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        assert "documento" in tabelas
        ev = conn2.execute("SELECT * FROM evento").fetchone()
        assert ev["observacao"] == "Consulta médica"

    foto = _criar_foto_teste(tmp_path / "atestado.png")
    doc_id = documento_service.adicionar_documento(
        tipo="Atestado",
        data_doc=date(2026, 1, 15),
        origem_foto=foto,
        observacao="Atestado preservado pós-migração",
        evento_id=1,
    )
    doc = documento_service.buscar_por_id(doc_id)
    assert doc is not None
    assert doc["evento_id"] == 1
    assert doc["evento_tipo"] == "atestado"


def test_crud_documentos_filtro_tipo_busca_observacao_e_vinculo_evento(
    tmp_path: Path, temp_db: Path
):
    ev_id = evento_service.adicionar_evento(
        date(2026, 3, 10), "folga", 1.0, "Folga autorizada"
    )
    foto1 = _criar_foto_teste(tmp_path / "foto1.png")
    foto2 = _criar_foto_teste(tmp_path / "foto2.png")

    id1 = documento_service.adicionar_documento(
        tipo="Ocorrência",
        data_doc=date(2026, 3, 5),
        origem_foto=foto1,
        observacao="Ponto biométrico falhou na entrada",
    )
    id2 = documento_service.adicionar_documento(
        tipo="Folga",
        data_doc=date(2026, 3, 10),
        origem_foto=foto2,
        observacao="Formulário assinado pela chefia",
        evento_id=ev_id,
    )

    # Mais recentes primeiro
    todos = documento_service.listar_documentos()
    assert [d["id"] for d in todos] == [id2, id1]
    assert todos[0]["evento_id"] == ev_id
    assert todos[0]["evento_tipo"] == "folga"
    assert todos[0]["evento_data"] == date(2026, 3, 10)

    # Filtro por tipo
    so_folga = documento_service.listar_documentos(tipo="Folga")
    assert [d["id"] for d in so_folga] == [id2]

    # Busca por texto na observação (case-insensitive)
    busca_ponto = documento_service.listar_documentos(busca="BIOMÉTRICO")
    assert [d["id"] for d in busca_ponto] == [id1]

    # Editar tipo, data e observação
    documento_service.atualizar_documento(
        doc_id=id1,
        tipo="Ponto",
        data_doc=date(2026, 3, 6),
        observacao="Justificativa de ponto entregue",
        evento_id=None,
    )
    editado = documento_service.buscar_por_id(id1)
    assert editado["tipo"] == "Ponto"
    assert editado["data"] == date(2026, 3, 6)
    assert editado["observacao"] == "Justificativa de ponto entregue"

    # Excluir remove registro e arquivo do disco
    arq_id1 = Path(editado["arquivo_path"])
    assert arq_id1.is_file()
    documento_service.remover_documento(id1)
    assert documento_service.buscar_por_id(id1) is None
    assert not arq_id1.exists()


def test_compressao_reduz_imagem_grande_mantendo_registro_valido(
    tmp_path: Path, temp_db: Path
):
    # Imagem grande simulando câmera de alta resolução (3200x2400)
    foto_grande = _criar_foto_teste(
        tmp_path / "camera_12mp.png", largura=3200, altura=2400
    )
    tamanho_orig = foto_grande.stat().st_size

    doc_id = documento_service.adicionar_documento(
        tipo="Atestado",
        data_doc=date(2026, 4, 2),
        origem_foto=foto_grande,
        observacao="Atestado fotografado em alta resolução",
    )
    doc = documento_service.buscar_por_id(doc_id)
    assert doc is not None
    arq_salvo = Path(doc["arquivo_path"])
    assert arq_salvo.is_file()
    assert arq_salvo.suffix.lower() == ".jpg"

    with Image.open(arq_salvo) as img_comp:
        assert img_comp.format == "JPEG"
        assert max(img_comp.size) == documento_service.MAX_LADO_PX
        assert img_comp.size == (1600, 1200)

    # Arquivo comprimido existe e é legível
    assert arq_salvo.stat().st_size > 0
    assert arq_salvo.stat().st_size <= tamanho_orig or arq_salvo.stat().st_size < 500_000


def test_backup_zip_inclui_e_restaura_documentos_e_aceita_backup_antigo(
    tmp_path: Path, temp_db: Path
):
    ev_id = evento_service.adicionar_evento(
        date(2026, 5, 12), "atestado", 1.0, "Atestado odontológico"
    )
    foto = _criar_foto_teste(tmp_path / "doc_backup.png", 1200, 900)
    doc_id = documento_service.adicionar_documento(
        tipo="Atestado",
        data_doc=date(2026, 5, 12),
        origem_foto=foto,
        observacao="Comprovante odontológico",
        evento_id=ev_id,
    )
    doc_orig = documento_service.buscar_por_id(doc_id)
    nome_arq = Path(doc_orig["arquivo_path"]).name

    # Exportar backup ZIP
    zip_path = tmp_path / "backup_com_docs.zip"
    backup_service.exportar_para_arquivo(zip_path)
    assert zip_path.is_file()

    with zipfile.ZipFile(zip_path, "r") as zf:
        nomes = zf.namelist()
        assert f"documentos/{nome_arq}" in nomes
        dados_json = json.loads(zf.read("dados.json").decode("utf-8"))
        assert len(dados_json["documento"]) == 1

    # Remove documento do banco e do disco, depois restaura
    documento_service.remover_documento(doc_id)
    assert documento_service.listar_documentos() == []
    assert not Path(doc_orig["arquivo_path"]).exists()

    resumo = backup_service.importar_de_arquivo(zip_path, substituir=True)
    assert resumo["documento"] == 1
    assert resumo["documentos_arquivos"] == 1

    restaurados = documento_service.listar_documentos()
    assert len(restaurados) == 1
    assert restaurados[0]["tipo"] == "Atestado"
    assert restaurados[0]["observacao"] == "Comprovante odontológico"
    assert restaurados[0]["evento_id"] == ev_id
    assert Path(restaurados[0]["arquivo_path"]).is_file()
    assert Path(restaurados[0]["arquivo_path"]).stat().st_size > 0

    # Backup antigo SEM a chave 'documento' restaura sem erro
    dados_antigos = backup_service.exportar_para_dict()
    dados_antigos.pop("documento", None)
    backup_antigo_json = tmp_path / "backup_antigo.json"
    backup_antigo_json.write_text(
        json.dumps(dados_antigos, ensure_ascii=False), encoding="utf-8"
    )
    resumo_antigo = backup_service.importar_de_arquivo(
        backup_antigo_json, substituir=True
    )
    assert resumo_antigo["documento"] == 0


def test_picker_normaliza_caminho_android_e_copia_imediata_evita_perda_do_cache(
    tmp_path: Path, temp_db: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(files_utils, "default_db_dir", lambda: tmp_path)

    # 1) Normalização de caminho Android em POSIX (sem barras invertidas)
    with monkeypatch.context() as mp:
        mp.setattr(files_utils.os, "name", "posix")
        norm = files_utils.normalizar_caminho_picker(
            r"\data\user\0\com.appveyor.flet\cache\file_picker\1798651629333\241554.jpg"
        )
        assert norm == "/data/user/0/com.appveyor.flet/cache/file_picker/1798651629333/241554.jpg"
        norm2 = files_utils.normalizar_caminho_picker(
            r"data\user\0\com.yferms.diarioace\cache\foto.jpg"
        )
        assert norm2 == "/data/user/0/com.yferms.diarioace/cache/foto.jpg"

    # 2) Arquivo vindo do picker com bytes (mesmo com path inexistente do cache Android)
    foto_tmp = _criar_foto_teste(tmp_path / "galeria_android.png", 900, 700)
    arq_picker_bytes = SimpleNamespace(
        name="241554.jpg",
        path=r"\data\user\0\com.appveyor.flet\cache\file_picker\1798651629333\241554.jpg",
        bytes=foto_tmp.read_bytes(),
    )
    copia = files_utils.materializar_arquivo_picker(arq_picker_bytes)
    assert copia.is_file()
    doc_id = documento_service.adicionar_documento(
        tipo="Ocorrência",
        data_doc=date(2026, 6, 1),
        origem_foto=copia,
        observacao="Importado via bytes do picker",
    )
    doc = documento_service.buscar_por_id(doc_id)
    assert doc is not None
    assert Path(doc["arquivo_path"]).is_file()

    # 3) Arquivo vindo do picker via path: copiar na seleção sobrevive à limpeza do cache
    cache_simulado = _criar_foto_teste(tmp_path / "cache_temporario.png", 600, 500)
    arq_picker_path = SimpleNamespace(
        name="cache_temporario.png",
        path=str(cache_simulado),
        bytes=None,
    )
    copia2 = files_utils.materializar_arquivo_picker(arq_picker_path)
    # Simula o Android limpando cache/file_picker antes do usuário tocar em Salvar
    cache_simulado.unlink()
    assert not cache_simulado.exists()
    assert copia2.is_file()

    doc_id2 = documento_service.adicionar_documento(
        tipo="Ponto",
        data_doc=date(2026, 6, 2),
        origem_foto=copia2,
        observacao="Sobreviveu à limpeza do cache",
    )
    assert documento_service.buscar_por_id(doc_id2) is not None

    # 4) Arquivo ausente e sem bytes -> FileNotFoundError claro em português
    arq_sumido = SimpleNamespace(
        name="sumido.jpg",
        path=str(tmp_path / "nao_existe.jpg"),
        bytes=None,
    )
    with pytest.raises(FileNotFoundError, match="Selecione novamente"):
        files_utils.materializar_arquivo_picker(arq_sumido)


def test_altura_preview_documento_acompanha_proporcao_paisagem_e_retrato(
    tmp_path: Path,
):
    from app.views.documentos import _calcular_dimensoes_imagem

    # Foto paisagem 16:9 -> ocupa largura total e altura proporcional (sem espaço vazio)
    paisagem = _criar_foto_teste(tmp_path / "paisagem.png", 1600, 900)
    larg_p, alt_p = _calcular_dimensoes_imagem(
        paisagem.read_bytes(), largura_maxima=320, altura_maxima=380
    )
    assert (larg_p, alt_p) == (320, 180)

    # Foto retrato 3:4 -> ajusta à altura máxima preservando proporção (sem cortar nem barra cinza)
    retrato = _criar_foto_teste(tmp_path / "retrato.png", 1200, 1600)
    larg_r, alt_r = _calcular_dimensoes_imagem(
        retrato.read_bytes(), largura_maxima=320, altura_maxima=380
    )
    assert (larg_r, alt_r) == (285, 380)

    # Foto retrato muito longa -> limitada à altura máxima preservando proporção
    longa = _criar_foto_teste(tmp_path / "longa.png", 800, 2400)
    larg_l, alt_l = _calcular_dimensoes_imagem(
        longa.read_bytes(), largura_maxima=320, altura_maxima=380
    )
    assert (larg_l, alt_l) == (127, 380)
