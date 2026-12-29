from datetime import date
from pathlib import Path
from unittest.mock import MagicMock
import flet as ft
import pytest

import app.database as database
from app.components.fluxo_producao import (
    FluxoProducaoController,
    abrir_fluxo_producao,
    normalizar_entrada_numerica,
    ordenar_atividades_por_uso,
    ordenar_bairros_por_uso,
)
from app.services import bairro_service, producao_service, tr_service


@pytest.fixture()
def temp_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    db_file = tmp_path / "test_fluxo.db"
    monkeypatch.setattr(database, "DB_PATH", db_file)
    monkeypatch.setattr(database, "default_db_dir", lambda: tmp_path)
    monkeypatch.setattr(bairro_service, "default_db_dir", lambda: tmp_path)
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


def test_fluxo_completo_salva_chave_e_atualiza_totais(temp_db: Path) -> None:
    page, dialogos = _mock_page()
    b_id = bairro_service.criar("Bairro dos Vieiras")
    bairro = bairro_service.buscar_por_id(b_id)
    assert bairro is not None

    atualizado = {"chamado": False}
    dia = date(2026, 3, 10)
    ctrl = FluxoProducaoController(
        page,
        on_saved=lambda: atualizado.__setitem__("chamado", True),
        hoje_ref=dia,
    )
    ctrl.abrir()
    assert ctrl.etapa == 1

    # Etapa 1 -> 2 (data)
    assert ctrl.escolher_data(dia) is True
    assert ctrl.etapa == 2

    # Etapa 2 -> 3 (bairro)
    ctrl.escolher_bairro(bairro)
    assert ctrl.etapa == 3
    assert "Bairro dos Vieiras" in ctrl.resumo_escolhas()

    # Etapa 3 -> 4 (atividade)
    ctrl.escolher_atividade("Tratamento")
    assert ctrl.etapa == 4
    assert ctrl.existente is None

    # Etapa 4: preenche números e salva
    ctrl._campos_etapa4["quantidade"].value = "28"
    ctrl._campos_etapa4["fechados"].value = "3"
    ctrl._campos_etapa4["resgatados"].value = "1"
    ctrl._campos_etapa4["recusados"].value = "2"
    ctrl._campos_etapa4["observacao"].value = "Quarteirão 12 finalizado"

    assert ctrl.salvar() is True
    assert atualizado["chamado"] is True

    totais = producao_service.totais_do_dia(dia)
    assert totais == {
        "quantidade": 28,
        "fechados": 3,
        "resgatados": 1,
        "recusados": 2,
    }
    reg = producao_service.buscar_por_chave(dia, b_id, "Tratamento")
    assert reg is not None
    assert reg["observacao"] == "Quarteirão 12 finalizado"

    # Valida também ação Desfazer do snackbar
    producao_service.desfazer_lancamento(None, dia, b_id, "Tratamento")
    assert producao_service.producao_do_dia(dia) is None


def test_fluxo_carrega_existente_como_edicao_e_atualiza_sem_duplicar(
    temp_db: Path,
) -> None:
    page, _ = _mock_page()
    tr1 = tr_service.listar_trs(2026)[0]
    b_id = bairro_service.criar("Timirim")
    bairro = bairro_service.buscar_por_id(b_id)
    assert bairro is not None
    dia = date(2026, 1, 15)

    producao_service.registrar_producao(
        dia,
        tr1.id,
        quantidade=18,
        bairro_id=b_id,
        atividade="Tratamento",
        fechados=2,
        resgatados=1,
        recusados=0,
        obs="Manhã",
    )

    ctrl = FluxoProducaoController(page, hoje_ref=dia)
    ctrl.abrir()
    ctrl.escolher_data(dia)
    ctrl.escolher_bairro(bairro)
    ctrl.escolher_atividade("Tratamento")

    # Carregou valores existentes e sinalizou edição
    assert ctrl.etapa == 4
    assert ctrl.existente is not None
    assert ctrl.numeros["quantidade"] == "18"
    assert ctrl.numeros["fechados"] == "2"
    assert ctrl.numeros["observacao"] == "Manhã"

    # Atualiza para 30 imóveis e salva -> não duplica registro
    ctrl._campos_etapa4["quantidade"].value = "30"
    ctrl._campos_etapa4["observacao"].value = "Dia completo"
    assert ctrl.salvar() is True

    regs = producao_service.listar_producoes_do_dia(dia)
    assert len(regs) == 1
    assert regs[0]["quantidade"] == 30
    assert regs[0]["observacao"] == "Dia completo"


def test_fluxo_cancelar_nao_grava_e_voltar_mantem_escolhas(
    temp_db: Path,
) -> None:
    page, dialogos = _mock_page()
    b_id = bairro_service.criar("Centro")
    bairro = bairro_service.buscar_por_id(b_id)
    assert bairro is not None
    dia = date(2026, 2, 10)

    ctrl = FluxoProducaoController(page, hoje_ref=dia)
    ctrl.abrir()
    ctrl.escolher_data(dia)
    ctrl.escolher_bairro(bairro)
    ctrl.escolher_atividade("LIRAa")
    ctrl._campos_etapa4["quantidade"].value = "22"

    # Voltar da etapa 4 -> 3 -> 2 mantém as escolhas feitas
    ctrl.voltar()
    assert ctrl.etapa == 3
    assert ctrl.data_selecionada == dia
    assert ctrl.bairro_id == b_id

    ctrl.voltar()
    assert ctrl.etapa == 2
    assert ctrl.data_selecionada == dia

    # Tentar fechar no meio abre diálogo de confirmação
    qtd_dialogos_antes = len(dialogos)
    ctrl.pedir_fechar()
    assert len(dialogos) == qtd_dialogos_antes + 1

    # Confirma descarte -> nada gravado no banco
    btn_descartar = dialogos[-1].actions[1]
    btn_descartar.on_click(None)
    assert producao_service.listar_producoes_do_dia(dia) == []


def test_dia_sem_registro_abre_fluxo_com_data_pre_selecionada(
    temp_db: Path,
) -> None:
    page, _ = _mock_page()
    dia_faltante = date(2026, 1, 12)
    ctrl = abrir_fluxo_producao(page, data_inicial=dia_faltante)

    # Pula etapa 1 (calendário) e abre direto na etapa 2 (bairro) com a data fixada
    assert ctrl.etapa == 2
    assert ctrl.data_selecionada == dia_faltante
    assert "12/01/2026" in ctrl.resumo_escolhas()


def test_fluxo_rejeita_negativo_sem_sair_nem_perder_campos(
    temp_db: Path,
) -> None:
    page, _ = _mock_page()
    b_id = bairro_service.criar("Olaria")
    bairro = bairro_service.buscar_por_id(b_id)
    assert bairro is not None
    dia = date(2026, 1, 20)

    ctrl = FluxoProducaoController(page, hoje_ref=dia)
    ctrl.abrir()
    ctrl.escolher_data(dia)
    ctrl.escolher_bairro(bairro)
    ctrl.escolher_atividade("Tratamento")

    ctrl._campos_etapa4["quantidade"].value = "-5"
    ctrl._campos_etapa4["observacao"].value = "Texto preservado"
    assert ctrl.salvar() is False
    assert ctrl.etapa == 4
    assert "negativo" in ctrl.erro_etapa4.lower()
    assert ctrl.numeros["observacao"] == "Texto preservado"
    assert producao_service.listar_producoes_do_dia(dia) == []


def test_ordenacao_inteligente_bairros_e_atividades() -> None:
    bairros = [
        {"id": 1, "nome": "Zebra"},
        {"id": 2, "nome": "Ana Moura"},
        {"id": 3, "nome": "Timirim"},
    ]
    ord_b = ordenar_bairros_por_uso(bairros, recentes=[3, 1])
    assert [b["nome"] for b in ord_b] == ["Timirim", "Zebra", "Ana Moura"]

    ativs = ["Tratamento", "Levantamento de Índice", "P.E. (Ponto Estratégico)"]
    ord_a = ordenar_atividades_por_uso(ativs, recentes=["P.E. (Ponto Estratégico)"])
    assert ord_a[0] == "P.E. (Ponto Estratégico)"


def test_etapa_4_seleciona_tudo_ao_focar_sem_zero_a_esquerda_e_vazio_volta_zero(
    temp_db: Path,
) -> None:
    assert normalizar_entrada_numerica("05") == "5"
    assert normalizar_entrada_numerica("00") == "0"
    assert normalizar_entrada_numerica("007") == "7"
    assert normalizar_entrada_numerica("") == ""

    page, _ = _mock_page()
    tr1 = tr_service.listar_trs(2026)[0]
    b_id = bairro_service.criar("Centro")
    bairro = bairro_service.buscar_por_id(b_id)
    assert bairro is not None
    dia = date(2026, 1, 18)

    producao_service.registrar_producao(
        dia, tr1.id, quantidade=18, bairro_id=b_id, atividade="Tratamento"
    )

    ctrl = FluxoProducaoController(page, hoje_ref=dia)
    ctrl.abrir()
    ctrl.escolher_data(dia)
    ctrl.escolher_bairro(bairro)
    ctrl.escolher_atividade("Tratamento")

    campo_qtd = ctrl._campos_etapa4["quantidade"]
    campo_fech = ctrl._campos_etapa4["fechados"]

    # Campo inicial com autofocus já vem com o texto inteiro selecionado ("18")
    assert campo_qtd.selection == ft.TextSelection(base_offset=0, extent_offset=2)

    # Ao focar outro campo (ex.: "0" ou edição "25"), seleciona todo o conteúdo
    campo_fech.value = "25"
    campo_fech.on_focus(None)
    assert campo_fech.selection == ft.TextSelection(base_offset=0, extent_offset=2)

    # Digitar "05" remove zero à esquerda -> "5"
    campo_fech.value = "05"
    ev_change = MagicMock()
    ev_change.control = campo_fech
    campo_fech.on_change(ev_change)
    assert campo_fech.value == "5"
    assert ctrl.numeros["fechados"] == "5"

    # Deixar vazio ao sair (blur) restaura "0" e salva como 0
    campo_fech.value = ""
    campo_fech.on_blur(None)
    assert campo_fech.value == "0"
    assert ctrl.numeros["fechados"] == "0"

    assert ctrl.salvar() is True
    salvo = producao_service.buscar_por_chave(dia, b_id, "Tratamento")
    assert salvo is not None
    assert salvo["fechados"] == 0


def test_historico_novo_lancamento_reutiliza_fluxo_e_mantem_filtros(
    temp_db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.views import historico as historico_view

    page, _ = _mock_page()
    b_id = bairro_service.criar("Centro")
    bairro = bairro_service.buscar_por_id(b_id)
    assert bairro is not None

    capturado: dict = {}
    original_abrir = abrir_fluxo_producao

    def _spy_abrir(p, on_saved=None, data_inicial=None, registro_edicao=None):
        ctrl = original_abrir(
            p,
            on_saved=on_saved,
            data_inicial=data_inicial,
            registro_edicao=registro_edicao,
        )
        capturado["ctrl"] = ctrl
        return ctrl

    monkeypatch.setattr(historico_view, "abrir_fluxo_producao", _spy_abrir)

    tela = historico_view.build(page)
    # Localiza o card de controles no Histórico (dropdowns + visão + botão Novo lançamento)
    coluna_tela = tela.controls[0].content
    card_controles = coluna_tela.controls[1].content
    linha_dd = card_controles.controls[0]
    botoes_visao = card_controles.controls[1]
    linha_acoes = card_controles.controls[2]

    # Seleciona TR 1 e modo Semanal antes de abrir "Novo lançamento"
    dd_tr = linha_dd.controls[1]
    dd_tr.value = "1"
    dd_tr.on_select(None)
    btn_semanal = botoes_visao.controls[1]
    btn_semanal.on_click(None)

    btn_novo = linha_acoes.controls[0]
    btn_novo.on_click(None)

    ctrl = capturado["ctrl"]
    assert ctrl.etapa == 1  # abre fluxo completo na etapa 1 (calendário)
    dia_tr1 = date(2026, 1, 14)
    ctrl.escolher_data(dia_tr1)
    ctrl.escolher_bairro(bairro)
    ctrl.escolher_atividade("Tratamento")
    ctrl._campos_etapa4["quantidade"].value = "21"
    assert ctrl.salvar() is True

    # Histórico atualizado mantendo TR 1 e modo Semanal
    assert dd_tr.value == "1"
    assert producao_service.producao_do_dia(dia_tr1) == 21
    assert "21 imóveis" in coluna_tela.controls[0].value
