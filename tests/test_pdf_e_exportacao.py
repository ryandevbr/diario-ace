import asyncio
import base64
from datetime import date, timedelta
from pathlib import Path
import re
import zlib

import pytest

import app.database as database
from app.models import Evento, Producao, TR
from app.services import (
    bairro_service,
    evento_service,
    pdf_service,
    producao_service,
    relatorio_service,
    tr_service,
)
from app.utils import share


@pytest.fixture()
def temp_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    db_file = tmp_path / "test_pdf_ace.db"
    monkeypatch.setattr(database, "DB_PATH", db_file)
    monkeypatch.setattr(database, "default_db_dir", lambda: tmp_path)
    database.init_db()
    return db_file


def _extrair_texto_pdf(caminho: Path) -> str:
    """Extrai strings literais dos streams (ASCII85+FlateDecode) de um PDF ReportLab."""
    raw = caminho.read_bytes()
    textos: list[str] = []
    for match in re.finditer(rb"stream\r?\n(.*?)endstream", raw, re.DOTALL):
        bloco = match.group(1).strip()
        dec = bloco
        if bloco.endswith(b"~>"):
            try:
                dec = base64.a85decode(bloco[:-2], adobe=False)
            except Exception:
                dec = bloco
        try:
            dec = zlib.decompress(dec)
        except zlib.error:
            pass
        for s in re.findall(rb"\(([^()]*)\)", dec):
            try:
                textos.append(s.decode("latin-1"))
            except Exception:
                pass
    return " ".join(textos)


def _contar_paginas_pdf(caminho: Path) -> int:
    raw = caminho.read_bytes()
    return len(re.findall(rb"/Type\s*/Page\b", raw))


class _FakePage:
    def __init__(self, picker):
        self._file_picker = picker
        self.services = []
        self.overlay = []
        self.snacks: list[str] = []
        self.dialogs: list = []
        self.popped: int = 0
        self.theme_mode = None

    def show_dialog(self, dialog):
        self.dialogs.append(dialog)

    def pop_dialog(self):
        self.popped += 1

    def update(self):
        pass


def test_formatacao_brasileira_pdf():
    assert pdf_service.fmt_int(0) == "0"
    assert pdf_service.fmt_int(2286) == "2.286"
    assert pdf_service.fmt_dec(19.7) == "19,7"
    assert pdf_service.fmt_dec(1234.5) == "1.234,5"
    assert pdf_service.fmt_pct(47.6) == "47,6%"
    assert pdf_service.fmt_pct(100.0) == "100,0%"


def test_salvar_pdf_passa_src_bytes_android_e_desktop(tmp_path, monkeypatch):
    chamadas: list[dict] = []
    mensagens: list[str] = []

    monkeypatch.setattr(
        share,
        "snack",
        lambda page, msg, tom="ok": mensagens.append(f"{tom}:{msg}"),
    )
    monkeypatch.setattr(share, "obter_file_picker", lambda p: p._file_picker)

    class _PickerAndroid:
        async def save_file(self, **kwargs):
            chamadas.append(kwargs)
            return "content://com.android.externalstorage.documents/document/relatorio.pdf"

    page_android = _FakePage(_PickerAndroid())
    tr = TR(id=1, ano=2026, numero=1, data_inicio=date(2026, 1, 5), data_fim=date(2026, 1, 9), meta_min=100, meta_max=150)

    asyncio.run(
        share.salvar_pdf_com_picker(
            page_android,
            "teste_android.pdf",
            lambda caminho: pdf_service.exportar_historico_pdf(caminho, tr, [], [], {}),
        )
    )

    assert len(chamadas) == 1
    assert chamadas[0]["src_bytes"] is not None
    assert chamadas[0]["src_bytes"].startswith(b"%PDF")
    assert chamadas[0]["allowed_extensions"] == ["pdf"]
    assert len(page_android.dialogs) == 1
    labels = [getattr(a, "content", None) or getattr(a, "text", None) for a in page_android.dialogs[0].actions]
    assert labels == ["Fechar", "Compartilhar", "Abrir"]

    # Desktop: retorna caminho local e grava bytes no disco
    destino_desktop = tmp_path / "saida_desktop.pdf"

    class _PickerDesktop:
        async def save_file(self, **kwargs):
            chamadas.append(kwargs)
            return str(destino_desktop)

    page_desktop = _FakePage(_PickerDesktop())
    asyncio.run(
        share.salvar_pdf_com_picker(
            page_desktop,
            "teste_desktop.pdf",
            lambda caminho: pdf_service.exportar_historico_pdf(caminho, tr, [], [], {}),
        )
    )

    assert destino_desktop.exists()
    assert destino_desktop.read_bytes().startswith(b"%PDF")


def test_salvar_arquivo_erro_exibe_mensagem_amigavel_em_portugues(monkeypatch):
    mensagens: list[str] = []
    monkeypatch.setattr(
        share,
        "snack",
        lambda page, msg, tom="ok": mensagens.append(f"{tom}:{msg}"),
    )
    monkeypatch.setattr(share, "obter_file_picker", lambda p: p._file_picker)

    class _PickerFalha:
        async def save_file(self, **kwargs):
            raise RuntimeError('"src_bytes" is required when saving a file in web mode')

    page = _FakePage(_PickerFalha())
    ok = asyncio.run(
        share.salvar_arquivo_com_picker(
            page,
            "relatorio.pdf",
            b"%PDF-1.4 fake",
            ["pdf"],
        )
    )

    assert ok is False
    assert len(mensagens) == 1
    assert mensagens[0].startswith("danger:")
    assert "src_bytes" not in mensagens[0]
    assert "web mode" not in mensagens[0]


def test_compartilhar_ou_salvar_pdf_mantem_share_e_faz_fallback_com_src_bytes(monkeypatch):
    mensagens: list[str] = []
    chamadas_save: list[dict] = []
    share_chamado = {"ok": False}

    monkeypatch.setattr(
        share,
        "snack",
        lambda page, msg, tom="ok": mensagens.append(f"{tom}:{msg}"),
    )
    monkeypatch.setattr(share, "obter_file_picker", lambda p: p._file_picker)

    class _Picker:
        async def save_file(self, **kwargs):
            chamadas_save.append(kwargs)
            return "content://doc/fallback.pdf"

    page = _FakePage(_Picker())

    # Caso 1: compartilhamento funciona -> não precisa chamar save_file
    async def _share_ok(p, caminho, mime_type="application/pdf", texto="", **kwargs):
        share_chamado["ok"] = Path(caminho).read_bytes().startswith(b"%PDF")
        return True

    monkeypatch.setattr(share, "compartilhar_arquivo", _share_ok)
    tr = TR(id=1, ano=2026, numero=1, data_inicio=date(2026, 1, 5), data_fim=date(2026, 1, 9), meta_min=100, meta_max=150)

    asyncio.run(
        share.compartilhar_ou_salvar_pdf(
            page,
            "share_ok.pdf",
            "Relatório",
            lambda caminho: pdf_service.exportar_historico_pdf(caminho, tr, [], [], {}),
        )
    )
    assert share_chamado["ok"] is True
    assert len(chamadas_save) == 0

    # Caso 2: compartilhamento indisponível -> fallback usa save_file com src_bytes
    async def _share_falha(p, caminho, mime_type="application/pdf", texto="", **kwargs):
        return False

    monkeypatch.setattr(share, "compartilhar_arquivo", _share_falha)
    asyncio.run(
        share.compartilhar_ou_salvar_pdf(
            page,
            "share_fallback.pdf",
            "Relatório",
            lambda caminho: pdf_service.exportar_historico_pdf(caminho, tr, [], [], {}),
        )
    )
    assert len(chamadas_save) == 1
    assert chamadas_save[0]["src_bytes"].startswith(b"%PDF")
    assert len(page.dialogs) == 1


def test_dialogo_pdf_salvo_acoes_abrir_compartilhar_fechar_e_cancelar(monkeypatch):
    mensagens: list[str] = []
    monkeypatch.setattr(
        share,
        "snack",
        lambda page, msg, tom="ok": mensagens.append(f"{tom}:{msg}"),
    )
    monkeypatch.setattr(share, "obter_file_picker", lambda p: p._file_picker)

    tr = TR(id=1, ano=2026, numero=1, data_inicio=date(2026, 1, 5), data_fim=date(2026, 1, 9), meta_min=100, meta_max=150)
    uri_android = "content://com.android.externalstorage.documents/document/relatorio_tr.pdf"

    class _PickerAndroid:
        async def save_file(self, **kwargs):
            return uri_android

    # 1) Abrir com sucesso via UrlLauncher
    launched: list[tuple] = []

    class _LauncherOk:
        async def can_launch_url(self, url):
            return True

        async def launch_url(self, url, **kwargs):
            launched.append((url, kwargs))

    page = _FakePage(_PickerAndroid())
    page._url_launcher = _LauncherOk()
    asyncio.run(
        share.salvar_pdf_com_picker(
            page,
            "relatorio_abrir.pdf",
            lambda caminho: pdf_service.exportar_historico_pdf(caminho, tr, [], [], {}),
        )
    )
    assert len(page.dialogs) == 1
    btn_fechar, btn_compartilhar, btn_abrir = page.dialogs[0].actions
    asyncio.run(btn_abrir.on_click(None))
    assert page.popped == 1
    assert len(launched) == 1
    assert launched[0][0] == uri_android

    # 2) Abrir bloqueado no Android -> cai silenciosamente para compartilhamento
    shared_calls: list[tuple] = []

    class _LauncherBloqueado:
        async def can_launch_url(self, url):
            return True

        async def launch_url(self, url, **kwargs):
            raise RuntimeError("ActivityNotFoundException: content:// blocked")

    async def _fake_share(p, caminho, mime_type="application/pdf", texto="", **kwargs):
        shared_calls.append((caminho, mime_type, texto))
        return True

    monkeypatch.setattr(share, "compartilhar_arquivo", _fake_share)
    page2 = _FakePage(_PickerAndroid())
    page2._url_launcher = _LauncherBloqueado()
    asyncio.run(
        share.salvar_pdf_com_picker(
            page2,
            "relatorio_fallback.pdf",
            lambda caminho: pdf_service.exportar_historico_pdf(caminho, tr, [], [], {}),
        )
    )
    _, btn_comp2, btn_abrir2 = page2.dialogs[0].actions
    asyncio.run(btn_abrir2.on_click(None))
    assert len(shared_calls) == 1
    assert shared_calls[0][1] == "application/pdf"
    assert not any("ActivityNotFoundException" in m for m in mensagens)
    assert not any(m.startswith("danger:") for m in mensagens)

    # 3) Botão Compartilhar usa compartilhamento existente
    asyncio.run(btn_comp2.on_click(None))
    assert len(shared_calls) == 2

    # 4) Botão Fechar fecha sem abrir/compartilhar
    page3 = _FakePage(_PickerAndroid())
    asyncio.run(
        share.salvar_pdf_com_picker(
            page3,
            "relatorio_fechar.pdf",
            lambda caminho: pdf_service.exportar_historico_pdf(caminho, tr, [], [], {}),
        )
    )
    btn_fechar3 = page3.dialogs[0].actions[0]
    btn_fechar3.on_click(None)
    assert page3.popped == 1
    assert len(shared_calls) == 2

    # 5) Cancelar seletor NÃO mostra diálogo de confirmação
    class _PickerCancelado:
        async def save_file(self, **kwargs):
            return None

    page_cancel = _FakePage(_PickerCancelado())
    asyncio.run(
        share.salvar_pdf_com_picker(
            page_cancel,
            "relatorio_cancelado.pdf",
            lambda caminho: pdf_service.exportar_historico_pdf(caminho, tr, [], [], {}),
        )
    )
    assert len(page_cancel.dialogs) == 0


def test_diretorio_temporario_ignora_caminho_windows_em_dispositivo_nao_windows(
    tmp_path, monkeypatch
):
    # Valida detecção de caminho Windows quando rodando em POSIX/Android
    with monkeypatch.context() as mp:
        mp.setattr(share.os, "name", "posix")
        assert share._eh_caminho_windows_invalido(
            r"C:\CODE\Diario ACE\app\.flet\storage\temp"
        )
        assert not share._eh_caminho_windows_invalido("/data/user/0/app/cache")

    # Valida fallback de FLET_APP_STORAGE_TEMP inválido para FLET_APP_STORAGE_DATA/temp
    pasta_data = tmp_path / "android_data"
    monkeypatch.setenv(
        "FLET_APP_STORAGE_TEMP",
        r"C:\CODE\Diario ACE\app\.flet\storage\temp",
    )
    monkeypatch.setenv("FLET_APP_STORAGE_DATA", str(pasta_data))
    monkeypatch.setattr(
        share,
        "_eh_caminho_windows_invalido",
        lambda c: c.startswith(r"C:\CODE"),
    )

    pasta_resolvida = share.obter_diretorio_temporario()
    assert pasta_resolvida == pasta_data / "temp"
    assert pasta_resolvida.is_dir()


def test_gerar_bytes_temporario_valida_existencia_e_tamanho_nao_zero(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(share, "obter_diretorio_temporario", lambda: tmp_path)

    # Gerador que não cria arquivo
    with pytest.raises(FileNotFoundError):
        share.gerar_bytes_temporario("ausente.pdf", lambda caminho: None)

    # Gerador que cria arquivo vazio (0 bytes)
    with pytest.raises(FileNotFoundError):
        share.gerar_bytes_temporario(
            "vazio.pdf", lambda caminho: Path(caminho).write_bytes(b"")
        )


def test_compartilhar_arquivo_usa_bytes_e_nao_chama_share_com_arquivo_inexistente(
    tmp_path,
):
    chamadas_share: list = []

    class _FakeShareService:
        async def share_files(self, files, text=""):
            chamadas_share.append((files, text))

    page = _FakePage(None)
    page._share_service = _FakeShareService()

    # Arquivo inexistente -> retorna False sem chamar share_files
    ok_inexistente = asyncio.run(
        share.compartilhar_arquivo(page, str(tmp_path / "nao_existe.pdf"))
    )
    assert ok_inexistente is False
    assert len(chamadas_share) == 0

    # Arquivo válido -> envia ShareFile.from_bytes (sem path de outra máquina)
    arq_ok = tmp_path / "relatorio.pdf"
    arq_ok.write_bytes(b"%PDF-1.4 ok")
    ok = asyncio.run(
        share.compartilhar_arquivo(page, str(arq_ok), texto="Relatório")
    )
    assert ok is True
    assert len(chamadas_share) == 1
    share_file = chamadas_share[0][0][0]
    assert share_file.path is None
    assert share_file.data == b"%PDF-1.4 ok"
    assert share_file.name == "relatorio.pdf"
    assert share_file.mime_type == "application/pdf"


def test_relatorio_tr_pdf_cabecalho_honesto_quatro_numeros_e_nao_informado(tmp_path):
    tr = TR(
        id=1,
        ano=2026,
        numero=2,
        data_inicio=date(2026, 3, 2),
        data_fim=date(2026, 3, 6),
        meta_min=800,
        meta_max=1000,
    )
    producoes = [
        {
            "id": 1,
            "data": date(2026, 3, 2),
            "quantidade": 30,
            "fechados": 4,
            "resgatados": 2,
            "recusados": 1,
            "bairro_id": 10,
            "atividade": "Tratamento",
            "observacao": "Dia normal",
            "motivo_nome": None,
        },
        # Registro antigo sem bairro e sem atividade
        {
            "id": 2,
            "data": date(2026, 3, 3),
            "quantidade": 20,
            "fechados": 1,
            "resgatados": 0,
            "recusados": 0,
            "bairro_id": None,
            "atividade": "",
            "observacao": "",
            "motivo_nome": None,
        },
        # Dia zerado (ex.: feriado)
        {
            "id": 3,
            "data": date(2026, 3, 4),
            "quantidade": 0,
            "fechados": 0,
            "resgatados": 0,
            "recusados": 0,
            "bairro_id": None,
            "atividade": "",
            "observacao": "",
            "motivo_nome": None,
        },
    ]
    eventos = [
        Evento(id=1, data=date(2026, 3, 4), tipo="feriado", fracao=1.0, observacao="Feriado municipal"),
    ]
    bairros = {10: "Cachoeira do Vale"}

    destino = tmp_path / "relatorio_tr.pdf"
    pdf_service.exportar_historico_pdf(str(destino), tr, producoes, eventos, bairros)

    assert destino.exists()
    assert destino.read_bytes().startswith(b"%PDF")
    texto = _extrair_texto_pdf(destino)

    # 4 colunas numéricas e renomeação de T para Trab.
    assert "Trab." in texto
    assert "Fech." in texto
    assert "Resg." in texto
    assert "Rec." in texto
    # Média honesta apenas nos 2 dias com produção: (30+20)/2 = 25,0
    assert "25,0" in texto
    assert "Dias c/ produ" in texto
    assert "Dias zerados/evento" in texto
    # Percentual da meta: 50 / 800 = 6,2%
    assert "800" in texto
    assert "6,2%" in texto
    # Registro antigo sem bairro/atividade mostra "não informado"
    assert "informado" in texto
    # Consolidados presentes
    assert "Consolidado por bairro" in texto
    assert "Consolidado por atividade" in texto
    # Fórmula de eficiência documentada
    assert "Trabalhados + Fechados + Recusados" in texto
    # Rodapé com paginação e data/hora
    assert "Gerado em" in texto
    assert "1 de 1" in texto


def test_relatorio_anual_enxuto_exclui_eventos_futuros_e_usa_formatacao_br(
    tmp_path, temp_db
):
    b1 = bairro_service.criar("Cachoeira do Vale")
    b2 = bairro_service.criar("Centro")

    tr_service.seed_trs_do_ano(2026)
    trs = tr_service.listar_trs(2026)
    tr1, tr2 = trs[0], trs[1]

    # Produção no TR 1 (ultrapassa 1.000 para testar separador de milhar)
    producao_service.registrar_producao(
        tr1.data_inicio,
        tr1.id,
        600,
        bairro_id=b1,
        atividade="Tratamento",
        obs="Obs dia 1",
        fechados=15,
        resgatados=5,
        recusados=2,
    )
    producao_service.registrar_producao(
        tr1.data_inicio + timedelta(days=1),
        tr1.id,
        550,
        bairro_id=b2,
        atividade="LIRAa",
        obs="Obs dia 2",
        fechados=10,
        resgatados=3,
        recusados=1,
    )
    # Produção no TR 2 (em andamento)
    producao_service.registrar_producao(
        tr2.data_inicio,
        tr2.id,
        200,
        bairro_id=b1,
        atividade="Tratamento",
        fechados=4,
        resgatados=2,
        recusados=0,
    )

    # Evento ocorrido (no passado) e evento futuro (programado)
    evento_service.adicionar_evento(
        tr1.data_inicio + timedelta(days=5), "feriado", 1.0, "Feriado passado"
    )
    evento_service.adicionar_evento(
        date(2026, 11, 15), "ferias", 1.0, "Férias programadas"
    )

    dados = relatorio_service.dados_do_ano(2026)
    destino = tmp_path / "relatorio_anual_2026.pdf"

    # Referência no meio do TR 2: TR 1 concluído, TR 2 em andamento, TR 3..6 futuros
    pdf_service.exportar_relatorio_anual_pdf(
        str(destino), dados, hoje_ref=tr2.data_inicio + timedelta(days=5)
    )

    assert destino.exists()
    assert destino.read_bytes().startswith(b"%PDF")
    paginas = _contar_paginas_pdf(destino)
    assert 1 <= paginas <= 4

    texto = _extrair_texto_pdf(destino)
    # Total anual = 1.350 com ponto de milhar
    assert "1.350" in texto
    # Fechados / Resgatados / Recusados presentes no resumo anual
    assert "Fechados: 29" in texto
    assert "Resgatados: 10" in texto
    assert "Recusados: 3" in texto
    # Contexto dos TRs (não apenas % seco; 2 de 6 com produção, ignorando TR com evento futuro)
    assert "Conclu" in texto
    assert "Em andamento" in texto
    assert "2 de 6 TRs com produ" in texto
    # Eventos ocorridos vs programados separados
    assert "Eventos ocorridos" in texto
    assert "datas futuras" in texto
    assert "Total programado" in texto
    assert "Feriado passado" not in texto  # anual agrupa por tipo, sem tabela dia a dia
    # Consolidados presentes
    assert "Consolidado por bairro" in texto
    assert "Consolidado por atividade" in texto
    # Rodapé
    assert "Gerado em" in texto
    assert f"1 de {paginas}" in texto
