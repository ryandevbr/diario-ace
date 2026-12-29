from datetime import date, time, timedelta
import io
import json
from pathlib import Path
import urllib.error
import urllib.request
import zipfile
import pytest

import app.database as database
from app.services import (
    atividade_service,
    backup_service,
    bairro_service,
    banco_horas_service,
    config_service,
    evento_service,
    import_service,
    pdf_service,
    producao_service,
    recuperacao_service,
    relatorio_service,
    tr_service,
    update_service,
)


@pytest.fixture()
def temp_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    db_file = tmp_path / "test_controle_ace.db"
    monkeypatch.setattr(database, "DB_PATH", db_file)
    monkeypatch.setattr(database, "default_db_dir", lambda: tmp_path)
    monkeypatch.setattr(bairro_service, "default_db_dir", lambda: tmp_path)
    monkeypatch.setattr(backup_service, "default_db_dir", lambda: tmp_path)
    database.init_db()
    tr_service.seed_trs_do_ano(2026)
    return db_file


def test_backup_zip_preserva_tabelas_colunas_e_croquis(
    temp_db: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pasta_pub_croquis = tmp_path / "public_backup" / "croquis"
    pasta_pub_croquis.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(
        bairro_service,
        "obter_diretorio_croquis_publico",
        lambda: pasta_pub_croquis,
    )

    trs = tr_service.listar_trs(2026)
    tr1 = trs[0]
    tr_service.atualizar_tr(
        tr1.id, tr1.data_inicio, tr1.data_fim, 850, 1050, producao_inicial=120
    )

    bairro_id = bairro_service.criar("Bairro Teste Backup")
    bairro_service.alternar_ativo(bairro_id, False)

    # Anexa um PDF de croqui ao bairro
    pdf_origem = tmp_path / "meu_mapa.pdf"
    pdf_origem.write_bytes(b"%PDF-1.4 fake croqui content")
    caminho_croqui = bairro_service.salvar_croqui(bairro_id, str(pdf_origem))
    assert Path(caminho_croqui).exists()
    assert (pasta_pub_croquis / f"croqui_{bairro_id}.pdf").exists()

    producao_service.registrar_producao(
        date(2026, 1, 15),
        tr1.id,
        quantidade=25,
        bairro_id=bairro_id,
        atividade="Tratamento",
        fechados=3,
        resgatados=1,
        recusados=2,
        pendencia="Pendência X",
        obs="Casa 1 & 2 <teste>",
    )
    evento_service.adicionar_evento(
        date(2026, 1, 16), "reuniao", 0.5, "Reunião mensal"
    )
    banco_horas_service.adicionar(
        date(2026, 1, 17), 4.5, "trabalhada", "Mutirão sábado"
    )
    recuperacao_service.adicionar(
        tr1.id, "10", "Lado 2", "Rua das Flores", "100A", "Portão fechado"
    )
    config_service.definir("tema", "dark")

    arquivo_backup = tmp_path / "backup_completo.zip"
    backup_service.exportar_para_arquivo(arquivo_backup)
    assert zipfile.is_zipfile(arquivo_backup)

    with zipfile.ZipFile(arquivo_backup, "r") as zf:
        nomes_zip = set(zf.namelist())
        assert "dados.json" in nomes_zip
        assert f"croquis/croqui_{bairro_id}.pdf" in nomes_zip

    # Remove o croqui antes de restaurar para garantir que a restauração o recria
    bairro_service.remover_croqui(bairro_id)
    assert not Path(caminho_croqui).exists()
    assert not (pasta_pub_croquis / f"croqui_{bairro_id}.pdf").exists()

    resumo = backup_service.importar_de_arquivo(arquivo_backup, substituir=True)
    assert resumo["tr"] == 6
    assert resumo["producao"] == 1
    assert resumo["recuperacao"] == 1
    assert resumo["banco_horas"] == 1
    assert resumo["croquis"] == 1

    # Croqui foi extraído fisicamente e vinculado no banco
    assert Path(caminho_croqui).exists()
    assert Path(caminho_croqui).read_bytes() == b"%PDF-1.4 fake croqui content"
    b_info = bairro_service.buscar_por_id(bairro_id)
    assert b_info is not None
    assert b_info["croqui_path"] == str(caminho_croqui)

    tr_restaurado = tr_service.listar_trs(2026)[0]
    assert tr_restaurado.producao_inicial == 120
    assert tr_restaurado.meta_min == 850

    prod = producao_service.producao_completa_do_dia(date(2026, 1, 15))
    assert prod is not None
    assert prod["quantidade"] == 25
    assert prod["bairro_id"] == bairro_id
    assert prod["atividade"] == "Tratamento"
    assert prod["fechados"] == 3
    assert prod["resgatados"] == 1
    assert prod["recusados"] == 2
    assert prod["pendencia"] == "Pendência X"
    assert prod["observacao"] == "Casa 1 & 2 <teste>"

    assert banco_horas_service.saldo_atual() == 4.5
    assert len(recuperacao_service.listar_por_tr(tr1.id)) == 1
    assert config_service.obter("tema") == "dark"


def test_backup_automatico_zip_e_pasta_publica(
    temp_db: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pasta_pub = tmp_path / "Documents" / "BackupACE"
    pasta_pub.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(backup_service, "_pasta_backup_publica", lambda: pasta_pub)

    b_id = bairro_service.criar("Bairro Auto")
    pdf_origem = tmp_path / "auto.pdf"
    pdf_origem.write_bytes(b"%PDF-1.4 auto")
    bairro_service.salvar_croqui(b_id, str(pdf_origem))

    caminho_auto = backup_service.fazer_backup_automatico()
    assert caminho_auto is not None
    assert caminho_auto.suffix == ".zip"
    assert zipfile.is_zipfile(caminho_auto)
    assert (pasta_pub / caminho_auto.name).exists()
    assert (pasta_pub / "croquis" / f"croqui_{b_id}.pdf").exists()


def test_backup_zip_inclui_e_restaura_croqui_imagem_jpg(
    temp_db: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pasta_pub = tmp_path / "Documents" / "BackupACE"
    pasta_pub.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(backup_service, "_pasta_backup_publica", lambda: pasta_pub)
    monkeypatch.setattr(
        bairro_service,
        "obter_diretorio_croquis_publico",
        lambda: pasta_pub / "croquis",
    )

    b_jpg = bairro_service.criar("Bairro Imagem JPG")
    b_fantasma = bairro_service.criar("Bairro Sem Arquivo")

    img_origem = tmp_path / "mapa.jpg"
    conteudo_jpg = b"\xff\xd8\xff\xe0fake-jpeg-croqui"
    img_origem.write_bytes(conteudo_jpg)
    caminho_salvo = bairro_service.salvar_croqui(b_jpg, str(img_origem))
    assert Path(caminho_salvo).name == f"croqui_{b_jpg}.jpg"

    # Backup automático também sincroniza o JPG na pasta pública
    caminho_auto = backup_service.fazer_backup_automatico()
    assert caminho_auto is not None
    assert (pasta_pub / "croquis" / f"croqui_{b_jpg}.jpg").exists()

    # Exporta backup manual e confere o JPG no ZIP
    arq_zip = tmp_path / "backup_img.zip"
    backup_service.exportar_para_arquivo(arq_zip)
    with zipfile.ZipFile(arq_zip, "r") as zf:
        assert f"croquis/croqui_{b_jpg}.jpg" in zf.namelist()

    # Simula backup com croqui_path apontando para arquivo inexistente em outro bairro
    with zipfile.ZipFile(arq_zip, "r") as zf:
        dados = json.loads(zf.read("dados.json").decode("utf-8"))
    for b in dados["bairro"]:
        if b["id"] == b_fantasma:
            b["croqui_path"] = "/caminho/que/nao/existe.jpg"
    arq_zip_2 = tmp_path / "backup_img_com_fantasma.zip"
    with zipfile.ZipFile(arq_zip_2, "w") as zf:
        zf.writestr("dados.json", json.dumps(dados))
        zf.writestr(f"croquis/croqui_{b_jpg}.jpg", conteudo_jpg)

    # Apaga o croqui antes de restaurar
    bairro_service.remover_croqui(b_jpg)
    assert not Path(caminho_salvo).exists()

    resumo = backup_service.importar_de_arquivo(arq_zip_2, substituir=True)
    assert resumo["croquis"] == 1
    assert Path(caminho_salvo).exists()
    assert Path(caminho_salvo).read_bytes() == conteudo_jpg

    info_jpg = bairro_service.buscar_por_id(b_jpg)
    assert info_jpg is not None
    assert info_jpg["croqui_path"] == str(caminho_salvo)

    # Bairro cujo arquivo não existe não deve receber croqui_path quebrado
    info_fantasma = bairro_service.buscar_por_id(b_fantasma)
    assert info_fantasma is not None
    assert info_fantasma["croqui_path"] is None


def test_backup_corrompido_nao_altera_banco_nem_croquis_e_config_preserva_cache(
    temp_db: Path, tmp_path: Path
) -> None:
    tr1 = tr_service.listar_trs(2026)[0]
    b_id = bairro_service.criar("Bairro Preservado")
    img = tmp_path / "original.jpg"
    img.write_bytes(b"ORIGINAL-JPG-BYTES")
    caminho_croqui = Path(bairro_service.salvar_croqui(b_id, str(img)))
    producao_service.registrar_producao(date(2026, 1, 10), tr1.id, 19, bairro_id=b_id)
    config_service.definir("chave_antiga", "valor_antigo")
    config_service.definir("arboviroses_cache_3168705_dengue", '{"ok": true}')

    # Backup válido exportado para depois corromper
    arq_valido = tmp_path / "valido.zip"
    backup_service.exportar_para_arquivo(arq_valido)

    # Cria backup corrompido: registro de produção sem campo obrigatório 'quantidade'
    # e croqui com bytes sobrescritos no ZIP
    dados_corrompidos = backup_service.exportar_para_dict()
    dados_corrompidos["producao"] = [{"id": 99, "data": "2026-01-11", "tr_id": tr1.id}]
    arq_corrompido = tmp_path / "corrompido.zip"
    with zipfile.ZipFile(arq_corrompido, "w") as zf:
        zf.writestr("dados.json", json.dumps(dados_corrompidos))
        zf.writestr(f"croquis/croqui_{b_id}.jpg", b"SOBRESCRITO-INDEVIDAMENTE")

    with pytest.raises(ValueError, match="Campo obrigatório"):
        backup_service.importar_de_arquivo(arq_corrompido, substituir=True)

    # Banco e croqui em disco permanecem intactos
    assert producao_service.producao_do_dia(date(2026, 1, 10)) == 19
    assert caminho_croqui.read_bytes() == b"ORIGINAL-JPG-BYTES"

    # Agora testa substituição de config preservando cache local de arboviroses
    config_service.definir("chave_so_local", "deve_sumir")
    backup_service.importar_de_arquivo(arq_valido, substituir=True)
    assert config_service.obter("chave_so_local") is None
    assert config_service.obter("chave_antiga") == "valor_antigo"
    assert config_service.obter("arboviroses_cache_3168705_dengue") == '{"ok": true}'


def test_backup_compatibilidade_v1_antigo(
    temp_db: Path, tmp_path: Path
) -> None:
    """Garante que backups .json antigos importam sem erro."""
    dados_antigos = {
        "versao": 1,
        "exportado_em": "2026-01-10T10:00:00",
        "tr": [
            {
                "id": 1,
                "ano": 2026,
                "numero": 1,
                "data_inicio": "2026-01-01",
                "data_fim": "2026-02-28",
                "meta_min": 800,
                "meta_max": 1000,
            }
        ],
        "producao": [
            {
                "id": 1,
                "data": "2026-01-05",
                "tr_id": 1,
                "quantidade": 30,
                "motivo_id": None,
                "observacao": "Dia normal",
                "criado_em": "2026-01-05T12:00:00",
                "atualizado_em": "2026-01-05T12:00:00",
            }
        ],
        "evento": [],
        "motivo": [{"id": 1, "nome": "Chuva", "ativo": 1}],
    }
    arq = tmp_path / "backup_legado.json"
    arq.write_text(json.dumps(dados_antigos), encoding="utf-8")

    resumo = backup_service.importar_de_arquivo(arq, substituir=True)
    assert resumo["tr"] == 1
    assert producao_service.producao_do_dia(date(2026, 1, 5)) == 30


def test_bairros_iniciam_vazios_e_carregar_timoteo_e_opcional(
    temp_db: Path,
) -> None:
    assert bairro_service.listar_ativos() == []
    inseridos = bairro_service.carregar_bairros_timoteo()
    assert inseridos == 17
    assert len(bairro_service.listar_ativos()) == 17
    # Chamar novamente não duplica
    assert bairro_service.carregar_bairros_timoteo() == 0


def test_banco_horas_parse_e_validacao(temp_db: Path) -> None:
    assert banco_horas_service.parse_horas("08:30") == 8.5
    assert banco_horas_service.parse_horas("27:00:00") == 27.0
    assert banco_horas_service.parse_horas(time(4, 15)) == 4.25
    assert banco_horas_service.parse_horas(timedelta(hours=12, minutes=30)) == 12.5

    banco_horas_service.adicionar(date(2026, 2, 1), 8.0, "trabalhada")
    movs = banco_horas_service.listar_todos()
    assert len(movs) == 1

    with pytest.raises(banco_horas_service.BancoHorasErro):
        banco_horas_service.atualizar(
            movs[0]["id"], date(2026, 2, 1), 0, "trabalhada"
        )
    with pytest.raises(banco_horas_service.BancoHorasErro):
        banco_horas_service.atualizar(
            movs[0]["id"], date(2026, 2, 1), -2.0, "trabalhada"
        )


def test_importacao_csv_producao(temp_db: Path, tmp_path: Path) -> None:
    csv_path = tmp_path / "planilha.csv"
    csv_path.write_text(
        "Data;Total T;Bairro;Atividade;Fechados;Resgates;Recusas;Observações\n"
        "10/03/2026;28;Bairro Novo CSV;pe;4;2;1;Teste CSV\n",
        encoding="utf-8",
    )
    linhas = import_service.ler_planilha(csv_path)
    assert len(linhas) == 1
    assert linhas[0]["atividade"] == "P.E. (Ponto Estratégico)"

    res = import_service.importar_linhas(linhas)
    assert res["inseridos"] == 1
    assert "Bairro Novo CSV" in res["bairros_criados"]

    prod = producao_service.producao_completa_do_dia(date(2026, 3, 10))
    assert prod is not None
    assert prod["quantidade"] == 28
    assert prod["fechados"] == 4


def test_importacao_csv_multi_bairro_mesmo_dia(
    temp_db: Path, tmp_path: Path
) -> None:
    csv_path = tmp_path / "planilha_multi.csv"
    csv_path.write_text(
        "Data;Total T;Bairro;Atividade;Fechados;Resgates;Recusas;Observações\n"
        "12/03/2026;18;Bairro Alfa;Tratamento;2;1;0;Manhã\n"
        "12/03/2026;14;Bairro Beta;Tratamento;1;0;1;Tarde\n",
        encoding="utf-8",
    )
    linhas = import_service.ler_planilha(csv_path)
    res = import_service.importar_linhas(linhas)
    assert res["inseridos"] == 2
    assert res["atualizados"] == 0

    registros = producao_service.listar_producoes_do_dia(date(2026, 3, 12))
    assert len(registros) == 2
    assert sum(r["quantidade"] for r in registros) == 32


def test_producao_chave_data_bairro_atividade_permite_duas_atividades_e_atualiza_sem_duplicar(
    temp_db: Path,
) -> None:
    tr1 = tr_service.listar_trs(2026)[0]
    b_id = bairro_service.criar("Bairro Duas Atividades")
    dia = date(2026, 1, 22)

    producao_service.registrar_producao(
        dia, tr1.id, quantidade=20, bairro_id=b_id, atividade="Tratamento"
    )
    producao_service.registrar_producao(
        dia, tr1.id, quantidade=12, bairro_id=b_id, atividade="LIRAa"
    )
    regs = producao_service.listar_producoes_do_dia(dia)
    assert len(regs) == 2
    assert {r["atividade"]: r["quantidade"] for r in regs} == {
        "Tratamento": 20,
        "LIRAa": 12,
    }

    # Relançar a mesma combinação atualiza em vez de duplicar
    producao_service.registrar_producao(
        dia, tr1.id, quantidade=25, bairro_id=b_id, atividade="Tratamento"
    )
    regs_apos = producao_service.listar_producoes_do_dia(dia)
    assert len(regs_apos) == 2
    assert {r["atividade"]: r["quantidade"] for r in regs_apos} == {
        "Tratamento": 25,
        "LIRAa": 12,
    }


def test_funcoes_do_dia_somam_multiplos_bairros(temp_db: Path) -> None:
    tr1 = tr_service.listar_trs(2026)[0]
    b1 = bairro_service.criar("Bairro Um")
    b2 = bairro_service.criar("Bairro Dois")
    b3 = bairro_service.criar("Bairro Tres")
    dia = date(2026, 1, 25)

    producao_service.registrar_producao(
        dia, tr1.id, 10, bairro_id=b1, fechados=2, resgatados=1, recusados=0
    )
    producao_service.registrar_producao(
        dia, tr1.id, 15, bairro_id=b2, fechados=3, resgatados=2, recusados=1
    )
    producao_service.registrar_producao(
        dia, tr1.id, 5, bairro_id=b3, fechados=1, resgatados=0, recusados=2
    )

    assert producao_service.producao_do_dia(dia) == 30
    totais = producao_service.totais_do_dia(dia)
    assert totais == {
        "quantidade": 30,
        "fechados": 6,
        "resgatados": 3,
        "recusados": 3,
    }
    comp = producao_service.producao_completa_do_dia(dia)
    assert comp is not None
    assert comp["quantidade"] == 30
    assert comp["fechados"] == 6
    assert comp["resgatados"] == 3
    assert comp["recusados"] == 3


def test_pdf_escapa_caracteres_especiais_e_relatorio_inclui_bairros_inativos(
    temp_db: Path, tmp_path: Path
) -> None:
    tr1 = tr_service.listar_trs(2026)[0]
    b_id = bairro_service.criar("Bairro <Especial> & Cia")
    bairro_service.alternar_ativo(b_id, False)

    producao_service.registrar_producao(
        date(2026, 1, 20),
        tr1.id,
        quantidade=22,
        bairro_id=b_id,
        atividade=atividade_service.normalizar("Tratamento"),
        obs="Obs com <tags> & comerciais",
    )
    recuperacao_service.adicionar(
        tr1.id, "1", "Lado 1", "Rua A & B <C>", "10", "Obs <1> & 2"
    )

    dados_ano = relatorio_service.dados_do_ano(2026)
    prods_tr1 = dados_ano["trs"][0]["producoes"]
    assert prods_tr1[0]["bairro_nome"] == "Bairro <Especial> & Cia"

    pdf_hist = tmp_path / "hist.pdf"
    pdf_rec = tmp_path / "rec.pdf"
    pdf_anual = tmp_path / "anual.pdf"

    bairros_map = {b["id"]: b for b in bairro_service.listar_todos()}
    pdf_service.exportar_historico_pdf(
        pdf_hist,
        tr1,
        producao_service.listar_producoes_do_tr(tr1.id),
        [],
        bairros_map,
    )
    pdf_service.exportar_recuperacao_pdf(
        pdf_rec, tr1, recuperacao_service.listar_por_tr(tr1.id)
    )
    pdf_service.exportar_relatorio_anual_pdf(pdf_anual, dados_ano)

    assert pdf_hist.exists() and pdf_hist.stat().st_size > 0
    assert pdf_rec.exists() and pdf_rec.stat().st_size > 0
    assert pdf_anual.exists() and pdf_anual.stat().st_size > 0


def test_relatorio_agrupa_multiplos_registros_por_data(temp_db: Path) -> None:
    tr1 = tr_service.listar_trs(2026)[0]
    b1 = bairro_service.criar("Bairro Rel A")
    b2 = bairro_service.criar("Bairro Rel B")
    b3 = bairro_service.criar("Bairro Rel C")
    dia = date(2026, 1, 26)

    producao_service.registrar_producao(
        dia, tr1.id, 10, bairro_id=b1, atividade="P.E. (Ponto Estratégico)"
    )
    producao_service.registrar_producao(
        dia, tr1.id, 12, bairro_id=b2, atividade="P.E. (Ponto Estratégico)"
    )
    producao_service.registrar_producao(
        dia, tr1.id, 8, bairro_id=b3, atividade="Tratamento"
    )

    dados = relatorio_service.dados_do_ano(2026)
    tr_info = dados["trs"][0]
    assert tr_info["dias_trabalhados"] == 1
    assert tr_info["dias_registrados"] == 1
    assert tr_info["dias_pe"] == 1
    assert dados["dias_trabalhados_ano"] == 1
    assert dados["dias_pe_ano"] == 1
    assert dados["melhor_dia"] == {"data": dia.isoformat(), "quantidade": 30}
    assert dados["media_diaria"] == 30.0


class _FakeHttpResponse(io.BytesIO):
    def __init__(self, body: bytes, headers: dict[str, str] | None = None) -> None:
        super().__init__(body)
        self.headers = headers or {}

    def __enter__(self) -> "_FakeHttpResponse":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()


def test_update_service_verificar_atualizacao(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload = json.dumps(
        {
            "latest_version": 11,
            "apk_url": "https://example.com/app-release.apk",
            "changelog": "Correções e melhorias",
        }
    ).encode("utf-8")

    monkeypatch.setattr(
        urllib.request,
        "urlopen",
        lambda req, timeout=10, context=None: _FakeHttpResponse(payload),
    )

    dados = update_service.verificar_atualizacao(build_atual=10)
    assert dados is not None
    assert dados["latest_version"] == 11
    assert dados["apk_url"] == "https://example.com/app-release.apk"
    assert dados["changelog"] == "Correções e melhorias"

    # Mesma versão ou superior não retorna atualização
    assert update_service.verificar_atualizacao(build_atual=11) is None
    assert update_service.verificar_atualizacao(build_atual=12) is None

    # Falha de rede retorna None sem levantar exceção
    def _falhar(*args, **kwargs):
        raise urllib.error.URLError("sem internet")

    monkeypatch.setattr(urllib.request, "urlopen", _falhar)
    assert update_service.verificar_atualizacao(build_atual=10) is None


def test_update_service_baixar_apk_em_chunks_e_destino_android(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FLET_PLATFORM", "android")
    monkeypatch.setenv("EXTERNAL_STORAGE", str(tmp_path))

    destino = update_service.obter_destino_apk()
    assert destino == tmp_path / "Documents" / "DiarioACE" / "update.apk"

    conteudo_apk = b"PK\x03\x04" + (b"x" * 100)
    monkeypatch.setattr(
        urllib.request,
        "urlopen",
        lambda req, timeout=60, context=None: _FakeHttpResponse(
            conteudo_apk, headers={"Content-Length": str(len(conteudo_apk))}
        ),
    )

    progresso_chamadas: list[tuple[int, int]] = []
    caminho_final = update_service.baixar_apk(
        "https://example.com/app-release.apk",
        str(destino),
        chunk_size=16,
        on_progress=lambda b, t: progresso_chamadas.append((b, t)),
    )

    assert caminho_final == str(destino)
    assert Path(caminho_final).read_bytes() == conteudo_apk
    assert len(progresso_chamadas) > 1
    assert progresso_chamadas[-1] == (len(conteudo_apk), len(conteudo_apk))


def test_update_service_rejeita_html_e_apaga_arquivo_invalido(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    destino = tmp_path / "update.apk"
    html_fake = b"<!DOCTYPE html><html><body>Release v1.1</body></html>"
    monkeypatch.setattr(
        urllib.request,
        "urlopen",
        lambda req, timeout=60, context=None: _FakeHttpResponse(
            html_fake, headers={"Content-Length": str(len(html_fake))}
        ),
    )

    with pytest.raises(ValueError, match="APK válido"):
        update_service.baixar_apk(
            "https://github.com/ryandevbr/diario-ace/releases/tag/v1.1",
            str(destino),
        )

    assert not destino.exists()


def test_dependencias_unificadas_e_fixadas() -> None:
    import tomllib

    raiz = Path(__file__).resolve().parent.parent
    pyproject = tomllib.loads(
        (raiz / "app" / "pyproject.toml").read_text(encoding="utf-8")
    )
    deps_toml = pyproject["project"]["dependencies"]
    deps_req = [
        linha.strip()
        for linha in (raiz / "requirements.txt")
        .read_text(encoding="utf-8")
        .splitlines()
        if linha.strip() and not linha.strip().startswith("#")
    ]

    assert deps_toml == deps_req
    assert any(d.startswith("certifi==") for d in deps_toml)
    assert any(d.startswith("flet==") for d in deps_toml)
    for dep in deps_toml:
        assert "==" in dep
        assert '"' not in dep and "," not in dep


def test_hoje_avisa_antes_de_descartar_ao_trocar_bairro_atualiza_croqui_e_salva_obs(
    temp_db: Path, tmp_path: Path
) -> None:
    from unittest.mock import MagicMock
    import flet as ft
    from app.views import hoje as hoje_view

    b1 = bairro_service.criar("Bairro Sem Croqui")
    b2 = bairro_service.criar("Bairro Com Croqui")
    img = tmp_path / "croqui_b2.jpg"
    img.write_bytes(b"\xff\xd8\xff\xe0img")
    bairro_service.salvar_croqui(b2, str(img))
    config_service.definir("ultimo_bairro_hoje", str(b1))

    dialogos_abertos: list[ft.AlertDialog] = []
    page = MagicMock()
    page.services = []
    page.theme_mode = ft.ThemeMode.LIGHT
    page.platform_brightness = ft.Brightness.LIGHT
    page.show_dialog = lambda d: dialogos_abertos.append(d)

    hoje_view.build(page)
    campos = page._hoje_campos
    btn_croqui = campos["bairro_ui"].controls[1]
    assert btn_croqui.visible is False

    # Edita quantidade e observação sem salvar
    campos["qtd"].value = "12"
    campos["obs"].value = "Observação de teste"
    assert page._hoje_tem_alteracao_fn() is True

    # Tenta trocar para b2 -> deve abrir diálogo de confirmação antes de descartar
    campos["bairro"].value = str(b2)
    campos["bairro"].on_select(None)
    assert len(dialogos_abertos) == 1
    assert campos["bairro"].value == str(b1)  # revertido até confirmar

    # Clica em "Descartar" -> troca para b2 e botão do croqui fica visível
    btn_descartar = dialogos_abertos[0].actions[1]
    btn_descartar.on_click(None)
    assert campos["bairro"].value == str(b2)
    assert btn_croqui.visible is True

    # Salva produção com observação em b2 e confirma persistência no banco
    campos["qtd"].value = "18"
    campos["obs"].value = "Rua principal concluída"
    page._hoje_salvar_fn()
    regs = producao_service.listar_producoes_do_dia(date.today())
    reg_b2 = next(r for r in regs if r["bairro_id"] == b2)
    assert reg_b2["quantidade"] == 18
    assert reg_b2["observacao"] == "Rua principal concluída"


def test_formulario_sem_teto_40_permite_registrar_e_reeditar_55_imoveis(
    temp_db: Path,
) -> None:
    from unittest.mock import MagicMock
    import flet as ft
    from app.components.formularios import (
        criar_campos_producao,
        extrair_valores_producao,
    )

    tr1 = tr_service.listar_trs(2026)[0]
    b_id = bairro_service.criar("Bairro Dia Forte")
    dia = date(2026, 2, 3)

    page = MagicMock()
    page.theme_mode = ft.ThemeMode.LIGHT
    page.platform_brightness = ft.Brightness.LIGHT
    bairros = bairro_service.listar_ativos()
    atividades = atividade_service.listar()

    campos = criar_campos_producao(
        page,
        bairros,
        atividades,
        valores_iniciais={"bairro_id": b_id, "quantidade": 55, "fechados": 35},
    )
    assert campos["qtd"].value == "55"
    assert campos["fechados"].value == "35"

    dados = extrair_valores_producao(campos)
    assert dados["quantidade"] == 55
    assert dados["fechados"] == 35

    producao_service.registrar_producao(
        dia,
        tr1.id,
        dados["quantidade"],
        bairro_id=b_id,
        atividade=dados["atividade"],
        fechados=dados["fechados"],
    )
    salvo = producao_service.listar_producoes_do_dia(dia)[0]
    assert salvo["quantidade"] == 55
    assert salvo["fechados"] == 35

    # Reedita para 56 usando o botão '+' do stepper
    campos_edicao = criar_campos_producao(
        page, bairros, atividades, valores_iniciais=salvo
    )
    btn_mais = campos_edicao["qtd_ui"].controls[2]
    btn_mais.on_click(None)
    assert campos_edicao["qtd"].value == "56"


def test_calculadora_larvicida_virgula_negativos_e_faixas() -> None:
    from app.services import calculadora_service

    # Vírgula e ponto aceitos
    assert calculadora_service.parse_medida_cm("100,5", "Comprimento") == 100.5
    assert calculadora_service.parse_medida_cm("100.5", "Comprimento") == 100.5
    vol = calculadora_service.calcular_volume_retangular(
        calculadora_service.parse_medida_cm("100,5"),
        calculadora_service.parse_medida_cm("100"),
        calculadora_service.parse_medida_cm("100"),
    )
    assert round(vol, 1) == 1005.0

    # Medidas <= 0 rejeitadas (inclusive dois negativos que multiplicados dariam positivo)
    with pytest.raises(ValueError):
        calculadora_service.parse_medida_cm("-10", "Altura")
    with pytest.raises(ValueError):
        calculadora_service.parse_medida_cm("0", "Altura")
    with pytest.raises(ValueError):
        calculadora_service.calcular_volume_retangular(-10, -10, 10)
    with pytest.raises(ValueError):
        calculadora_service.calcular_volume_cilindrico(-50, 100)
    with pytest.raises(ValueError):
        calculadora_service.calcular_volume_triangular(10, -20, -30)

    # Faixas da tabela de dosagem
    assert calculadora_service.obter_dosagem(0) == "0 colheres"
    assert "½ colher" in calculadora_service.obter_dosagem(50)
    assert "1 colher" in calculadora_service.obter_dosagem(100)
    assert "1,5 colheres" in calculadora_service.obter_dosagem(200)
    assert "2 colheres" in calculadora_service.obter_dosagem(250)
    assert "2,5 colheres" in calculadora_service.obter_dosagem(300)
    assert "4 colheres" in calculadora_service.obter_dosagem(500)
    assert "8 colheres" in calculadora_service.obter_dosagem(1000)
    assert "12 colheres" in calculadora_service.obter_dosagem(1500)
    assert calculadora_service.FONTE_TABELA_DOSAGEM
    assert calculadora_service.DATA_REFERENCIA_TABELA


def test_validacoes_servico_rejeitam_quantidade_negativa_e_tr_sobreposto(
    temp_db: Path, tmp_path: Path
) -> None:
    trs = tr_service.listar_trs(2026)
    tr1, tr2 = trs[0], trs[1]

    # Quantidade ou contador negativo rejeitado em registrar_producao
    with pytest.raises(ValueError, match="negativa"):
        producao_service.registrar_producao(date(2026, 1, 10), tr1.id, -5)
    with pytest.raises(ValueError, match="negativa"):
        producao_service.registrar_producao(
            date(2026, 1, 10), tr1.id, 10, fechados=-1
        )

    # Quantidade negativa rejeitada na importação CSV e em lote
    csv_neg = tmp_path / "negativo.csv"
    csv_neg.write_text("Data;Total T\n10/01/2026;-3\n", encoding="utf-8")
    with pytest.raises(import_service.ImportacaoErro, match="negativo"):
        import_service.ler_planilha(csv_neg)
    with pytest.raises(import_service.ImportacaoErro, match="negativos"):
        import_service.importar_linhas(
            [{"data": date(2026, 1, 10), "quantidade": -2, "observacao": None}]
        )

    # Sobreposição de datas entre TR 1 e TR 2 rejeitada
    with pytest.raises(ValueError, match="sobrepõe"):
        tr_service.atualizar_tr(
            tr1.id,
            tr1.data_inicio,
            tr2.data_inicio,
            tr1.meta_min,
            tr1.meta_max,
        )
    with pytest.raises(ValueError, match="sobrepõe"):
        tr_service.atualizar_datas(tr2.id, tr1.data_fim, tr2.data_fim)
