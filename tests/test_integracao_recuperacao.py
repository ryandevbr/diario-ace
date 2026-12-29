from datetime import date
import json
from pathlib import Path
import sqlite3
from unittest.mock import MagicMock
import flet as ft
import pytest

import app.database as database
from app.components.cadastro_recuperacao import CadastroRecuperacaoSequencial
from app.components.fluxo_producao import FluxoProducaoController
from app.services import (
    backup_service,
    bairro_service,
    pdf_service,
    producao_service,
    recuperacao_service,
    tr_service,
)


@pytest.fixture()
def temp_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    db_file = tmp_path / "test_integ_rec.db"
    monkeypatch.setattr(database, "DB_PATH", db_file)
    monkeypatch.setattr(database, "default_db_dir", lambda: tmp_path)
    monkeypatch.setattr(bairro_service, "default_db_dir", lambda: tmp_path)
    monkeypatch.setattr(backup_service, "default_db_dir", lambda: tmp_path)
    database.init_db()
    tr_service.seed_trs_do_ano(2026)
    return db_file


def _mock_page() -> tuple[MagicMock, list]:
    dialogos: list = []
    page = MagicMock()
    page.services = []
    page.width = 420
    page.height = 760
    page.theme_mode = ft.ThemeMode.LIGHT
    page.platform_brightness = ft.Brightness.LIGHT
    page.show_dialog = lambda d: dialogos.append(d)
    page.pop_dialog = lambda: dialogos.pop() if dialogos else None
    return page, dialogos


def test_migracao_banco_antigo_preserva_registros_de_recuperacao(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_antigo = tmp_path / "legado.db"
    conn = sqlite3.connect(db_antigo)
    conn.executescript(
        """
        CREATE TABLE tr (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ano INTEGER NOT NULL,
            numero INTEGER NOT NULL,
            data_inicio TEXT NOT NULL,
            data_fim TEXT NOT NULL,
            meta_min INTEGER NOT NULL DEFAULT 800,
            meta_max INTEGER NOT NULL DEFAULT 1000
        );
        INSERT INTO tr (id, ano, numero, data_inicio, data_fim)
        VALUES (1, 2026, 1, '2026-01-01', '2026-02-28');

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
        INSERT INTO recuperacao (tr_id, quarteirao, lado, rua, numero, status, observacao, criado_em, atualizado_em)
        VALUES (1, '12', 'Lado 1', 'Rua Antiga', '45', 'fechado', 'Portão trancado', '2026-01-05T10:00:00', '2026-01-05T10:00:00');
        """
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(database, "DB_PATH", db_antigo)
    monkeypatch.setattr(database, "default_db_dir", lambda: tmp_path)
    database.init_db()

    itens = recuperacao_service.listar_por_tr(1)
    assert len(itens) == 1
    assert itens[0]["rua"] == "Rua Antiga"
    assert itens[0]["numero"] == "45"
    assert itens[0]["bairro_id"] is None
    assert itens[0]["data_origem"] is None
    assert itens[0]["producao_id"] is None
    assert itens[0]["resgate_contado"] == 0
    assert itens[0]["data_resgate"] is None


def test_fluxo_1_fechados_oferece_cadastro_agora_nao_e_2_de_3(
    temp_db: Path,
) -> None:
    page, dialogos = _mock_page()
    b_id = bairro_service.criar("Timirim")
    bairro = bairro_service.buscar_por_id(b_id)
    assert bairro is not None
    dia = date(2026, 1, 20)

    # 1. Salvar com fechados=3 oferece cadastro; clicar "Agora não" não grava endereço
    ctrl = FluxoProducaoController(page, hoje_ref=dia)
    ctrl.abrir()
    ctrl.escolher_data(dia)
    ctrl.escolher_bairro(bairro)
    ctrl.escolher_atividade("Tratamento")
    ctrl._campos_etapa4["quantidade"].value = "20"
    ctrl._campos_etapa4["fechados"].value = "3"
    assert ctrl.salvar() is True

    # Produção salva e diálogo de oferta aberto
    prod = producao_service.buscar_por_chave(dia, b_id, "Tratamento")
    assert prod is not None
    assert prod["quantidade"] == 20
    assert prod["fechados"] == 3
    dialogo_oferta = next(
        d for d in dialogos if isinstance(d, ft.AlertDialog)
    )
    assert "3 imóveis fechados" in dialogo_oferta.content.value

    # "Agora não" fecha sem gravar nenhum endereço
    dialogo_oferta.actions[0].on_click(None)
    assert recuperacao_service.listar_por_tr(prod["tr_id"]) == []

    # 2. Cadastrar 2 de 3 endereços em sequência e concluir antes
    cad = CadastroRecuperacaoSequencial(
        page=page,
        tr_id=prod["tr_id"],
        bairro_id=b_id,
        bairro_nome="Timirim",
        data_origem=dia,
        producao_id=prod["id"],
        total_previsto=3,
    )
    cad.abrir()
    assert "1 de 3" in cad.lbl_progresso.value

    cad.campo_rua.value = "rua das flores"
    cad.campo_numero.value = "100"
    assert cad.salvar_atual() is True
    assert "2 de 3" in cad.lbl_progresso.value
    # Autocomplete já conhece a rua cadastrada nesse bairro
    assert "Rua das Flores" in recuperacao_service.listar_ruas_do_bairro(b_id)

    cad.campo_numero.value = "104A"
    assert cad.salvar_atual() is True
    cad.concluir()

    recs = recuperacao_service.listar_por_tr(prod["tr_id"], bairro_id=b_id)
    assert len(recs) == 2
    for r in recs:
        assert r["bairro_id"] == b_id
        assert r["bairro_nome"] == "Timirim"
        assert r["data_origem"] == dia.isoformat()
        assert r["producao_id"] == prod["id"]
        assert r["status"] == "fechado"


def test_fluxo_1_edicao_aumento_pergunta_so_diferenca_e_reducao_nao_apaga(
    temp_db: Path,
) -> None:
    page, dialogos = _mock_page()
    tr1 = tr_service.listar_trs(2026)[0]
    b_id = bairro_service.criar("Centro")
    bairro = bairro_service.buscar_por_id(b_id)
    assert bairro is not None
    dia = date(2026, 1, 21)

    producao_service.registrar_producao(
        dia, tr1.id, quantidade=15, bairro_id=b_id, atividade="Tratamento", fechados=2
    )
    prod = producao_service.buscar_por_chave(dia, b_id, "Tratamento")
    assert prod is not None
    recuperacao_service.adicionar(
        tr1.id, "5", "Lado 1", "Rua A", "10", bairro_id=b_id, data_origem=dia, producao_id=prod["id"]
    )
    recuperacao_service.adicionar(
        tr1.id, "5", "Lado 1", "Rua A", "12", bairro_id=b_id, data_origem=dia, producao_id=prod["id"]
    )

    # Edição aumentando fechados de 2 para 5 -> pergunta só pela diferença (3)
    ctrl_inc = FluxoProducaoController(page, registro_edicao=prod, hoje_ref=dia)
    ctrl_inc.abrir()
    ctrl_inc._campos_etapa4["fechados"].value = "5"
    dialogos.clear()
    assert ctrl_inc.salvar() is True
    ofertas = [d for d in dialogos if isinstance(d, ft.AlertDialog)]
    assert len(ofertas) == 1
    assert "3 imóveis fechados" in ofertas[0].content.value

    # Edição diminuindo fechados de 5 para 1 -> NÃO apaga endereços nem oferece cadastro
    prod_atual = producao_service.buscar_por_chave(dia, b_id, "Tratamento")
    assert prod_atual is not None
    ctrl_dec = FluxoProducaoController(page, registro_edicao=prod_atual, hoje_ref=dia)
    ctrl_dec.abrir()
    ctrl_dec._campos_etapa4["fechados"].value = "1"
    dialogos.clear()
    assert ctrl_dec.salvar() is True
    assert not [d for d in dialogos if isinstance(d, ft.AlertDialog)]
    assert len(recuperacao_service.listar_por_tr(tr1.id)) == 2


def test_fluxo_2_atendida_sim_soma_uma_unica_vez_e_nao_nao_altera_producao(
    temp_db: Path,
) -> None:
    tr1 = tr_service.listar_trs(2026)[0]
    b_id = bairro_service.criar("Olaria")
    dia_origem = date(2026, 1, 10)
    dia_resgate = date(2026, 1, 15)

    # Lançamento original com atividade LIRAa
    producao_service.registrar_producao(
        dia_origem, tr1.id, quantidade=10, bairro_id=b_id, atividade="LIRAa", fechados=2
    )
    prod_orig = producao_service.buscar_por_chave(dia_origem, b_id, "LIRAa")
    assert prod_orig is not None

    rec1 = recuperacao_service.adicionar(
        tr1.id, "3", "Lado 2", "Rua B", "20",
        bairro_id=b_id, data_origem=dia_origem, producao_id=prod_orig["id"],
    )
    rec2 = recuperacao_service.adicionar(
        tr1.id, "3", "Lado 2", "Rua B", "22",
        bairro_id=b_id, data_origem=dia_origem, producao_id=prod_orig["id"],
    )

    # Atendida + Não -> muda status, mas não cria nem altera produção do dia
    r_nao = recuperacao_service.marcar_atendida_e_resgatar(
        rec2, contar_resgate=False, data_resgate=dia_resgate
    )
    assert r_nao["resgate_somado"] is False
    assert producao_service.listar_producoes_do_dia(dia_resgate) == []

    # Atendida + Sim -> cria produção do dia (com atividade original LIRAa) e soma 1 resgatado
    r_sim = recuperacao_service.marcar_atendida_e_resgatar(
        rec1, contar_resgate=True, data_resgate=dia_resgate
    )
    assert r_sim["resgate_somado"] is True
    assert r_sim["atividade"] == "LIRAa"
    prod_dia = producao_service.buscar_por_chave(dia_resgate, b_id, "LIRAa")
    assert prod_dia is not None
    assert prod_dia["quantidade"] == 0
    assert prod_dia["resgatados"] == 1

    # Reverter para fechado e marcar atendida + Sim de novo NÃO duplica o resgate
    recuperacao_service.atualizar_status(rec1, "fechado")
    r_repetido = recuperacao_service.marcar_atendida_e_resgatar(
        rec1, contar_resgate=True, data_resgate=dia_resgate
    )
    assert r_repetido["resgate_somado"] is False
    assert r_repetido["ja_contado"] is True
    prod_dia_apos = producao_service.buscar_por_chave(dia_resgate, b_id, "LIRAa")
    assert prod_dia_apos is not None
    assert prod_dia_apos["resgatados"] == 1


def test_backup_novo_e_antigo_e_pdf_recuperacao_com_bairro_e_origem(
    temp_db: Path, tmp_path: Path
) -> None:
    tr1 = tr_service.listar_trs(2026)[0]
    b_id = bairro_service.criar("Quitandinha")
    dia = date(2026, 1, 18)

    producao_service.registrar_producao(
        dia, tr1.id, quantidade=12, bairro_id=b_id, atividade="Tratamento", fechados=1
    )
    prod = producao_service.buscar_por_chave(dia, b_id, "Tratamento")
    assert prod is not None
    rec_id = recuperacao_service.adicionar(
        tr1.id, "8", "Lado 1", "Rua Nova", "50",
        observacao="Cachorro no quintal",
        bairro_id=b_id, data_origem=dia, producao_id=prod["id"],
    )
    recuperacao_service.marcar_atendida_e_resgatar(
        rec_id, contar_resgate=True, data_resgate=date(2026, 1, 19)
    )

    # PDF com bairro e data de origem
    pdf_path = tmp_path / "rec_completo.pdf"
    pdf_service.exportar_recuperacao_pdf(
        pdf_path, tr1, recuperacao_service.listar_por_tr(tr1.id)
    )
    assert pdf_path.exists() and pdf_path.stat().st_size > 0

    # Backup ZIP preserva os novos campos
    arq_zip = tmp_path / "backup_rec_novo.zip"
    backup_service.exportar_para_arquivo(arq_zip)
    backup_service.importar_de_arquivo(arq_zip, substituir=True)

    restaurado = recuperacao_service.buscar_por_id(rec_id)
    assert restaurado is not None
    assert restaurado["bairro_id"] == b_id
    assert restaurado["bairro_nome"] == "Quitandinha"
    assert restaurado["data_origem"] == dia.isoformat()
    assert restaurado["producao_id"] == prod["id"]
    assert restaurado["resgate_contado"] == 1
    assert restaurado["data_resgate"] == "2026-01-19"

    # Backup antigo JSON sem os novos campos restaura sem erro
    dados_antigos = backup_service.exportar_para_dict()
    for r in dados_antigos["recuperacao"]:
        for campo in (
            "bairro_id",
            "data_origem",
            "producao_id",
            "resgate_contado",
            "data_resgate",
        ):
            r.pop(campo, None)
    arq_antigo = tmp_path / "backup_rec_antigo.json"
    arq_antigo.write_text(json.dumps(dados_antigos), encoding="utf-8")

    backup_service.importar_de_arquivo(arq_antigo, substituir=True)
    antigo_rest = recuperacao_service.buscar_por_id(rec_id)
    assert antigo_rest is not None
    assert antigo_rest["bairro_id"] is None
    assert antigo_rest["resgate_contado"] == 0
