from datetime import date
from pathlib import Path
from unittest.mock import MagicMock
import flet as ft
import openpyxl
import pytest

import app.database as database
from app.components.cadastro_recuperacao import (
    CadastroRecuperacaoGuiado,
    abrir_cadastro_recuperacao,
)
from app.services import (
    backup_service,
    bairro_service,
    quarteirao_service,
    recuperacao_service,
    tr_service,
)


@pytest.fixture()
def temp_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    db_file = tmp_path / "test_quarteiroes.db"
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


def _criar_xlsx_teste(caminho: Path, linhas: list[list]) -> Path:
    wb = openpyxl.Workbook()
    ws = wb.active
    for row in linhas:
        ws.append(row)
    wb.save(caminho)
    wb.close()
    return caminho


def test_importacao_xlsx_ruas_variaveis_bairro_novo_existente_e_linhas_invalidas(
    temp_db: Path, tmp_path: Path
) -> None:
    # Bairro já existente com acento/caixa diferente do Excel
    b_cdv = bairro_service.criar("Cachoeira do Vale")

    xlsx = _criar_xlsx_teste(
        tmp_path / "diario-ace-ruas-cdv-teste-q1-q15.xlsx",
        [
            [
                "Bairro",
                "Quarteirão",
                "Rua 1",
                "Rua 2",
                "Rua 3",
                "Rua 4",
                "Rua 5",
                "Percurso fixo",
            ],
            # 5 ruas em um único quarteirão
            [
                "cachoeira do vale",
                1,
                "Rua Guanabara",
                "Rua Paraná",
                "Rua Bahia",
                "Rua Goiás",
                "Rua Ceará",
                "não",
            ],
            # Quarteirão com rua sem saída (percurso fixo) e "—" nos vazios
            [
                "Cachoeira do Vale",
                2,
                "Rua Beco A",
                "Rua Guanabara",
                "—",
                "",
                None,
                "sim",
            ],
            # Bairro novo (não existe ainda no banco)
            ["Bairro Novo Teste", 1, "Av. Brasil", "Rua Sul", "—", "—", "—", ""],
            # Linha inválida: sem ruas válidas (só travessão)
            ["Cachoeira do Vale", 3, "—", "", None, "—", "", ""],
            # Linha inválida: quarteirão vazio
            ["Cachoeira do Vale", "", "Rua X", "", "", "", "", ""],
        ],
    )

    prev = quarteirao_service.ler_planilha_quarteiroes(xlsx)
    assert prev["quarteiroes_novos"] == 3
    assert prev["quarteiroes_atualizados"] == 0
    assert prev["bairros_novos"] == ["Bairro Novo Teste"]
    assert len(prev["linhas_problema"]) == 2

    # Sem confirmar criação de bairro novo: importa só os 2 quarteirões do bairro existente
    res1 = quarteirao_service.importar_quarteiroes(prev, criar_bairros_novos=False)
    assert res1["quarteiroes_salvos"] == 2
    assert res1["ignorados_sem_bairro"] == 1
    assert bairro_service.buscar_por_nome("Bairro Novo Teste") is None

    q1 = quarteirao_service.listar_ruas_do_quarteirao(b_cdv, "1")
    assert len(q1["ruas"]) == 5
    assert q1["percurso_fixo"] is False

    q2 = quarteirao_service.listar_ruas_do_quarteirao(b_cdv, "2")
    assert [r["rua"] for r in q2["ruas"]] == ["Rua Beco A", "Rua Guanabara"]
    assert q2["percurso_fixo"] is True

    # Reimportando com criar_bairros_novos=True: atualiza Q1/Q2 sem duplicar e cria bairro novo
    prev2 = quarteirao_service.ler_planilha_quarteiroes(xlsx)
    assert prev2["quarteiroes_atualizados"] == 2
    assert prev2["quarteiroes_novos"] == 1
    res2 = quarteirao_service.importar_quarteiroes(prev2, criar_bairros_novos=True)
    assert res2["quarteiroes_salvos"] == 3
    assert res2["bairros_criados"] == ["Bairro Novo Teste"]
    assert len(quarteirao_service.listar_ruas_do_quarteirao(b_cdv, "1")["ruas"]) == 5

    # Busca por rua (sem acento/caixa)
    achados = quarteirao_service.buscar_por_rua("guanabara")
    assert [(a["bairro_nome"], a["quarteirao"]) for a in achados] == [
        ("Cachoeira do Vale", "1"),
        ("Cachoeira do Vale", "2"),
    ]

    # Edição manual de uma rua sem reimportar planilha
    q1_atual = quarteirao_service.listar_ruas_do_quarteirao(b_cdv, "1")
    id_rua = q1_atual["ruas"][0]["id"]
    quarteirao_service.atualizar_rua(id_rua, "Av. Guanabara")
    assert any(
        r["rua"] == "Av. Guanabara"
        for r in quarteirao_service.listar_ruas_do_quarteirao(b_cdv, "1")["ruas"]
    )


def test_cadastro_guiado_com_base_de_ruas_percurso_fixo_correcao_manual_e_backup(
    temp_db: Path, tmp_path: Path
) -> None:
    page, _ = _mock_page()
    tr1 = tr_service.listar_trs(2026)[0]
    b_id = bairro_service.criar("Cachoeira do Vale")
    bairro = bairro_service.buscar_por_id(b_id)
    assert bairro is not None

    # Quarteirão 4 com percurso fixo
    quarteirao_service.adicionar_rua(
        b_id, "4", "Rua Início", percurso_fixo=True, ordem=1
    )
    quarteirao_service.adicionar_rua(
        b_id, "4", "Rua Fim", percurso_fixo=True, ordem=2
    )

    # Fluxo manual começa na etapa 1 (bairro)
    ctrl = abrir_cadastro_recuperacao(page, tr_id=tr1.id)
    assert ctrl.etapa == 1

    # Etapa 1 -> 2 (bairro)
    ctrl.escolher_bairro(bairro)
    assert ctrl.etapa == 2

    # Etapa 2 -> 3 (quarteirão 4)
    ctrl.escolher_quarteirao_lado("4", "Lado 1", avancar=True)
    assert ctrl.etapa == 3

    # Etapa 3 -> 4 (escolhe 2ª rua do percurso fixo -> lado vira Lado 2)
    assert ctrl.escolher_rua("Rua Fim", lado_override="Lado 2") is True
    assert ctrl.etapa == 4
    assert ctrl.lado == "Lado 2"

    # Salvar e adicionar outro: mantém bairro/quarteirão/lado/rua e limpa número/obs
    ctrl.campo_numero.value = "130A"
    ctrl.campo_obs.value = "Portão azul"
    assert ctrl.salvar_atual() is True
    assert ctrl.campo_numero.value == ""
    assert ctrl.campo_obs.value == ""
    assert ctrl.rua == "Rua Fim"
    assert ctrl.quarteirao == "4"

    # Correção manual: rua fora da base + salvar_na_base=True grava em quarteirao_rua
    assert ctrl.escolher_rua("rua nova manual", salvar_na_base=True) is True
    ctrl.campo_numero.value = "22/1"
    ctrl.concluir(salvar_se_preenchido=True)

    recs = recuperacao_service.listar_por_tr(tr1.id, bairro_id=b_id)
    assert len(recs) == 2
    assert {r["rua"] for r in recs} == {"Rua Fim", "Rua Nova Manual"}
    assert any(
        r["rua"] == "Rua Nova Manual"
        for r in quarteirao_service.listar_ruas_do_quarteirao(b_id, "4")["ruas"]
    )

    # Backup ZIP inclui e restaura quarteirao_rua
    arq_zip = tmp_path / "backup_quarteiroes.zip"
    backup_service.exportar_para_arquivo(arq_zip)
    backup_service.importar_de_arquivo(arq_zip, substituir=True)
    assert len(quarteirao_service.listar_ruas_do_quarteirao(b_id, "4")["ruas"]) == 3


def test_carregar_dados_iniciais_ruas_json_e_idempotente(temp_db: Path) -> None:
    res1 = quarteirao_service.carregar_dados_iniciais()
    assert res1["quarteiroes_carregados"] == 55
    assert res1["quarteiroes_novos"] == 55
    assert res1["alterado"] is True
    assert "Cachoeira do Vale" in res1["bairros_criados"]

    bairro = bairro_service.buscar_por_nome("Cachoeira do Vale")
    assert bairro is not None
    qs_1 = quarteirao_service.listar_quarteiroes_do_bairro(bairro["id"])
    assert len(qs_1) == 55
    q9 = quarteirao_service.listar_ruas_do_quarteirao(bairro["id"], "9")
    assert len(q9["ruas"]) == 5
    q36 = quarteirao_service.listar_ruas_do_quarteirao(bairro["id"], "36")
    assert len(q36["ruas"]) == 7
    q49 = quarteirao_service.listar_ruas_do_quarteirao(bairro["id"], "49")
    assert len(q49["ruas"]) >= 6
    total_ruas_1 = sum(len(q["ruas"]) for q in qs_1)

    # Carregar uma segunda vez atualiza sem duplicar quarteirões nem ruas
    res2 = quarteirao_service.carregar_dados_iniciais()
    assert res2["quarteiroes_carregados"] == 55
    assert res2["quarteiroes_novos"] == 0
    assert res2["ruas_novas"] == 0
    assert res2["alterado"] is False
    assert res2["total_quarteiroes_base"] == 55
    assert res2["total_ruas_base"] == total_ruas_1
    assert res2["bairros_criados"] == []

    qs_2 = quarteirao_service.listar_quarteiroes_do_bairro(bairro["id"])
    assert len(qs_2) == 55
    assert sum(len(q["ruas"]) for q in qs_2) == total_ruas_1


def test_ruas_iniciais_embutidas_batem_com_json_e_funcionam_sem_arquivo_no_apk(
    tmp_path: Path, temp_db: Path, monkeypatch: pytest.MonkeyPatch
):
    import json
    from types import SimpleNamespace
    from app.services.ruas_iniciais_dados import RUAS_INICIAIS
    from app.utils import files as files_utils

    # Fonte única JSON (app/assets/ruas_iniciais.json) idêntica à estrutura embutida
    json_ref = quarteirao_service.caminho_ruas_iniciais()
    assert json_ref.is_file()
    assert json.loads(json_ref.read_text(encoding="utf-8")) == list(RUAS_INICIAIS)
    assert not (Path(__file__).resolve().parent.parent / "data" / "ruas_iniciais.json").exists()

    # Simula APK sem arquivo solto: carregar_dados_iniciais() ainda funciona 100%
    monkeypatch.setattr(
        quarteirao_service,
        "caminho_ruas_iniciais",
        lambda: tmp_path / "inexistente.json",
    )
    res = quarteirao_service.carregar_dados_iniciais()
    assert res["quarteiroes_carregados"] == 55
    assert res["ruas_salvas"] > 0

    bairro = bairro_service.buscar_por_nome("Cachoeira do Vale")
    assert bairro is not None
    q36 = quarteirao_service.listar_ruas_do_quarteirao(bairro["id"], "36")
    assert len(q36["ruas"]) == 7
    assert "Av. Belo Horizonte" in [r["rua"] for r in q36["ruas"]]
    q9 = quarteirao_service.listar_ruas_do_quarteirao(bairro["id"], "9")
    assert len(q9["ruas"]) == 5

    # Importação .xlsx via materializar_arquivo_picker com bytes (cenário Android)
    import openpyxl

    monkeypatch.setattr(files_utils, "default_db_dir", lambda: tmp_path)
    xlsx_orig = tmp_path / "cdv_teste.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Bairro", "Quarteirão", "Rua 1", "Rua 2", "Rua 3"])
    ws.append(["Cachoeira do Vale", 99, "Rua Nova A", "Rua Nova B", ""])
    ws.append(["", 100, "Rua Sem Bairro", "", ""])
    wb.save(xlsx_orig)
    arq_picker = SimpleNamespace(
        name="cdv_teste.xlsx",
        path=r"\data\user\0\com.appveyor.flet\cache\file_picker\123\cdv_teste.xlsx",
        bytes=xlsx_orig.read_bytes(),
    )
    copia = files_utils.materializar_arquivo_picker(arq_picker)
    preview = quarteirao_service.ler_planilha_quarteiroes(copia)
    assert preview["quarteiroes_novos"] == 1
    assert len(preview["linhas_problema"]) == 1
    assert preview["linhas_problema"][0] == (3, "Bairro vazio")

    # Arquivo inválido gera erro claro em português
    arq_ruim = tmp_path / "corrompido.xlsx"
    arq_ruim.write_bytes(b"nao e excel")
    with pytest.raises(quarteirao_service.QuarteiraoImportErro, match="Excel"):
        quarteirao_service.ler_planilha_quarteiroes(arq_ruim)


def test_cadastro_recuperacao_oferece_todos_quarteiroes_e_lados_ate_8_e_q20_fora_da_base(
    temp_db: Path,
):
    from app.components.cadastro_recuperacao import (
        _opcoes_lados,
        _proximo_lado_sugerido,
    )

    quarteirao_service.carregar_dados_iniciais()
    bairro = bairro_service.buscar_por_nome("Cachoeira do Vale")
    assert bairro is not None

    # Lados sem teto de 4: mínimo 8 lados, e se a base tiver mais, acompanha
    assert _opcoes_lados(5) == [f"Lado {i}" for i in range(1, 9)]
    assert _opcoes_lados(10) == [f"Lado {i}" for i in range(1, 11)]
    assert _proximo_lado_sugerido("Lado 4", total_lados=5) == "Lado 5"
    assert _proximo_lado_sugerido("Lado 5", total_lados=5) == "Lado 1"

    trs = tr_service.listar_trs(2026)
    page, _ = _mock_page()

    # CDV Q9 com Lado 5 e uma das 5 ruas da base
    cad = abrir_cadastro_recuperacao(
        page,
        tr_id=trs[0].id,
        bairro_id=bairro["id"],
        bairro_nome=bairro["nome"],
    )
    cad.escolher_quarteirao_lado("9", lado="Lado 5", avancar=True)
    assert cad.etapa == 3
    q9 = quarteirao_service.listar_ruas_do_quarteirao(bairro["id"], "9")
    assert len(q9["ruas"]) == 5
    cad.escolher_rua(q9["ruas"][4]["rua"])  # Av. Minas Gerais
    assert cad.etapa == 4
    cad.campo_numero.value = "120"
    cad.campo_obs.value = "Portão trancado"
    assert cad.salvar_atual() is True

    # Quarteirão fora da base (20) com Lado 7 e rua digitada manualmente
    cad2 = abrir_cadastro_recuperacao(
        page,
        tr_id=trs[0].id,
        bairro_id=bairro["id"],
        bairro_nome=bairro["nome"],
    )
    cad2.escolher_quarteirao_lado("20", lado="Lado 7", avancar=True)
    assert cad2.etapa == 3
    cad2.escolher_rua("Rua Nova do Q20")
    cad2.campo_numero.value = "45B"
    cad2.campo_obs.value = ""
    assert cad2.salvar_atual() is True

    salvos = recuperacao_service.listar_por_tr(trs[0].id)
    chaves = {(s["quarteirao"], s["lado"], s["rua"], s["numero"]) for s in salvos}
    assert ("9", "Lado 5", "Av. Minas Gerais", "120") in chaves
    assert ("20", "Lado 7", "Rua Nova do Q20", "45B") in chaves


def test_troca_rapida_de_lado_na_etapa_4_mantem_contador_e_troca_rua_sem_voltar(
    temp_db: Path,
):
    quarteirao_service.carregar_dados_iniciais()
    bairro = bairro_service.buscar_por_nome("Cachoeira do Vale")
    assert bairro is not None
    trs = tr_service.listar_trs(2026)
    page, _ = _mock_page()

    # Cadastro em sequência vindo da produção (total_previsto=3) em CDV Q2
    cad = abrir_cadastro_recuperacao(
        page,
        tr_id=trs[0].id,
        bairro_id=bairro["id"],
        bairro_nome=bairro["nome"],
        total_previsto=3,
    )
    q2 = quarteirao_service.listar_ruas_do_quarteirao(bairro["id"], "2")["ruas"]
    assert len(q2) == 3
    rua_lado1 = q2[0]["rua"]
    rua_lado2 = q2[1]["rua"]

    # Entra na etapa 4 em Q2 / Lado 1
    cad.escolher_quarteirao_lado("2", lado="Lado 1", avancar=True)
    cad.escolher_rua(rua_lado1)
    assert cad.etapa == 4
    cad.campo_numero.value = "10"
    cad.campo_obs.value = "Casa fechada 1"
    assert cad.salvar_atual() is True
    assert cad.cadastrados == 1
    assert cad.etapa == 4
    # "Salvar e outro" continua no mesmo lado e rua
    assert cad.lado == "Lado 1"
    assert cad.rua == rua_lado1

    # Toca no chip do Lado 2 sem sair da etapa 4
    cad.campo_numero.value = "99"
    cad.campo_obs.value = "rascunho"
    cad.trocar_lado_na_etapa_4("Lado 2", rua_lado2)
    assert cad.etapa == 4
    assert cad.lado == "Lado 2"
    assert cad.rua == rua_lado2
    assert cad.campo_numero.value == ""
    assert cad.campo_obs.value == ""
    assert cad.cadastrados == 1  # contador preservado
    assert "Q2/Lado 2" in cad.resumo_escolhas()
    assert rua_lado2 in cad.resumo_escolhas()

    # Salva segundo endereço no Lado 2 sem voltar nenhuma tela
    cad.campo_numero.value = "25"
    assert cad.salvar_atual() is True
    assert cad.cadastrados == 2

    salvos = recuperacao_service.listar_por_tr(trs[0].id)
    chaves = {(s["quarteirao"], s["lado"], s["rua"], s["numero"]) for s in salvos}
    assert ("2", "Lado 1", rua_lado1, "10") in chaves
    assert ("2", "Lado 2", rua_lado2, "25") in chaves
