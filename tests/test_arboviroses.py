from datetime import date, datetime, timedelta, timezone
import io
import json
from pathlib import Path
import urllib.error
import urllib.request
import pytest

import app.database as database
from app.services import arboviroses_service


class _FakeHttpResponse(io.BytesIO):
    def __init__(self, body: bytes) -> None:
        super().__init__(body)

    def __enter__(self) -> "_FakeHttpResponse":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()


@pytest.fixture()
def temp_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    db_file = tmp_path / "test_arboviroses.db"
    monkeypatch.setattr(database, "DB_PATH", db_file)
    monkeypatch.setattr(database, "default_db_dir", lambda: tmp_path)
    database.init_db()
    return db_file


def _epoch_ms_utc(d: date) -> int:
    dt = datetime(d.year, d.month, d.day, 0, 0, 0, tzinfo=timezone.utc)
    return int(dt.timestamp() * 1000)


def _registro(
    se: int,
    data_ini: date,
    casos: int,
    casos_est: float = 0.0,
    casos_est_min: int = 0,
    casos_est_max: int = 0,
    nivel: int = 1,
    versao_modelo: str = "2026-12-21",
) -> dict:
    return {
        "SE": se,
        "data_iniSE": _epoch_ms_utc(data_ini),
        "casos": casos,
        "casos_est": casos_est,
        "casos_est_min": casos_est_min,
        "casos_est_max": casos_est_max,
        "nivel": nivel,
        "casconf": None,
        "notif_accum_year": 999999,  # valor falso para garantir que não é usado
        "versao_modelo": versao_modelo,
    }


def _payload_dengue_exemplo() -> list[dict]:
    # Ordem decrescente de semana (como a API real do InfoDengue)
    return [
        _registro(202650, date(2026, 12, 13), 1, 24.4, 6, 87, nivel=2, versao_modelo="2026-12-21"),
        _registro(202649, date(2026, 12, 6), 13, 15.0, 10, 20, nivel=2, versao_modelo="2026-12-21"),
        _registro(202601, date(2026, 1, 4), 420, 420.0, 420, 420, nivel=1, versao_modelo="2026-12-21"),
        _registro(202552, date(2025, 12, 21), 10, 10.0, 10, 10, nivel=1, versao_modelo="2026-12-21"),
        _registro(202551, date(2025, 12, 14), 9, 9.0, 9, 9, nivel=1, versao_modelo="2026-12-21"),
        _registro(202550, date(2025, 12, 7), 3, 3.0, 3, 3, nivel=1, versao_modelo="2026-12-21"),
        _registro(202501, date(2024, 12, 29), 168, 168.0, 168, 168, nivel=1, versao_modelo="2026-12-21"),
    ]


def _payload_chikungunya_exemplo() -> list[dict]:
    return [
        _registro(202650, date(2026, 12, 13), 0, 5.2, 0, 17, nivel=2, versao_modelo="2026-12-22"),
        _registro(202610, date(2026, 3, 8), 117, 117.0, 117, 117, nivel=1, versao_modelo="2026-12-22"),
        _registro(202552, date(2025, 12, 21), 50, 50.0, 50, 50, nivel=1, versao_modelo="2026-12-22"),
        _registro(202550, date(2025, 12, 7), 4, 4.0, 4, 4, nivel=1, versao_modelo="2026-12-22"),
        _registro(202502, date(2025, 1, 5), 103, 103.0, 103, 103, nivel=1, versao_modelo="2026-12-22"),
    ]


def test_parse_duas_doencas_dois_anos_e_acumulados(
    temp_db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def _fake_urlopen(req, timeout=10, context=None):
        url = req.full_url
        assert "geocode=3168705" in url
        assert "ew_start=1" in url and "ew_end=53" in url
        if "disease=dengue" in url:
            body = json.dumps(_payload_dengue_exemplo()).encode("utf-8")
        elif "disease=chikungunya" in url:
            body = json.dumps(_payload_chikungunya_exemplo()).encode("utf-8")
        else:
            raise AssertionError(f"Doença inesperada: {url}")
        return _FakeHttpResponse(body)

    monkeypatch.setattr(urllib.request, "urlopen", _fake_urlopen)

    resumo = arboviroses_service.obter_resumo_arboviroses(
        ano=2026, agora=datetime(2026, 12, 29, 14, 0, 0)
    )
    assert resumo["municipio"] == "Timóteo"
    assert resumo["falhas"] == []
    assert len(resumo["itens"]) == 2
    # Deve usar a data mais antiga entre as duas doenças (2026-12-21 vs 2026-12-22)
    assert resumo["versao_modelo"] == "2026-12-21"

    dengue = resumo["itens"][0]
    assert dengue["doenca"] == "dengue"
    assert dengue["semana"] == 50
    assert dengue["ano"] == 2026
    assert dengue["periodo"] == "13–19 dez"
    assert dengue["casos"] == 1
    assert dengue["casos_est"] == 24
    assert dengue["casos_est_min"] == 6
    assert dengue["casos_est_max"] == 87
    assert dengue["nivel"] == 2
    assert dengue["nivel_nome"] == "amarelo"
    assert dengue["casos_ano_anterior"] == 3
    assert dengue["acumulado_atual"] == 434  # 1 + 13 + 420 (ignora notif_accum_year)
    assert dengue["acumulado_anterior"] == 171  # 3 + 168 (exclui SE 51 e 52 de 2025)

    chik = resumo["itens"][1]
    assert chik["doenca"] == "chikungunya"
    assert chik["semana"] == 50
    assert chik["casos"] == 0
    assert chik["casos_est"] == 5
    assert chik["casos_est_min"] == 0
    assert chik["casos_est_max"] == 17
    assert chik["casos_ano_anterior"] == 4
    assert chik["acumulado_atual"] == 117
    assert chik["acumulado_anterior"] == 107  # 4 + 103 (exclui SE 52 de 2025)


def test_atraso_api_semana_53_e_virada_de_ano() -> None:
    # Atraso da API: ano corrente 2026 só tem até SE 48 (semana 52 ausente)
    registros_atraso = [
        _registro(202648, date(2026, 11, 29), 5),
        _registro(202647, date(2026, 11, 22), 7),
        _registro(202548, date(2025, 11, 23), 2),
    ]
    res = arboviroses_service.processar_registros(
        registros_atraso, "dengue", ano_referencia=2026
    )
    assert res is not None
    assert res["semana"] == 48
    assert res["ano"] == 2026
    assert res["acumulado_atual"] == 12
    assert res["casos_ano_anterior"] == 2

    # SE 53 no ano atual e ano anterior só tem até SE 52 -> compara com SE 52
    registros_se53 = [
        _registro(202653, date(2026, 12, 27), 8),
        _registro(202552, date(2025, 12, 21), 6),
        _registro(202501, date(2024, 12, 29), 40),
    ]
    res53 = arboviroses_service.processar_registros(
        registros_se53, "dengue", ano_referencia=2026
    )
    assert res53 is not None
    assert res53["semana"] == 53
    assert res53["semana_comparacao"] == 52
    assert res53["casos_ano_anterior"] == 6
    assert res53["acumulado_anterior"] == 46

    # Virada de ano (janeiro de 2027 sem nenhuma semana de 2027 ainda)
    registros_virada = [
        _registro(202652, date(2026, 12, 27), 9),
        _registro(202601, date(2026, 1, 4), 100),
    ]
    res_virada = arboviroses_service.processar_registros(
        registros_virada, "dengue", ano_referencia=2027
    )
    assert res_virada is not None
    assert res_virada["ano"] == 2026
    assert res_virada["semana"] == 52
    assert res_virada["acumulado_atual"] == 109
    assert res_virada["casos_ano_anterior"] is None
    assert res_virada["acumulado_anterior"] is None


def test_uma_doenca_falha_e_outra_responde(
    temp_db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def _fake_urlopen(req, timeout=10, context=None):
        if "disease=dengue" in req.full_url:
            return _FakeHttpResponse(
                json.dumps(_payload_dengue_exemplo()).encode("utf-8")
            )
        raise urllib.error.URLError("timeout na chikungunya")

    monkeypatch.setattr(urllib.request, "urlopen", _fake_urlopen)

    resumo = arboviroses_service.obter_resumo_arboviroses(
        ano=2026, agora=datetime(2026, 12, 29, 14, 0, 0)
    )
    assert len(resumo["itens"]) == 1
    assert resumo["itens"][0]["doenca"] == "dengue"
    assert resumo["falhas"] == ["Chikungunya"]


def test_cache_24h_e_fallback_offline(
    temp_db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    chamadas = {"count": 0}

    def _fake_ok(req, timeout=10, context=None):
        chamadas["count"] += 1
        return _FakeHttpResponse(
            json.dumps(_payload_dengue_exemplo()).encode("utf-8")
        )

    monkeypatch.setattr(urllib.request, "urlopen", _fake_ok)
    t0 = datetime(2026, 12, 29, 10, 0, 0)
    r1 = arboviroses_service.obter_dados_doenca("dengue", ano=2026, agora=t0)
    assert r1 is not None
    assert r1["do_cache"] is False
    assert r1["offline"] is False
    assert chamadas["count"] == 1

    # Menos de 24h depois: usa cache sem consultar a rede
    t1 = t0 + timedelta(hours=12)
    r2 = arboviroses_service.obter_dados_doenca("dengue", ano=2026, agora=t1)
    assert r2 is not None
    assert r2["do_cache"] is True
    assert r2["offline"] is False
    assert chamadas["count"] == 1

    # Mais de 24h depois e sem internet: retorna cache marcado como offline
    def _fake_erro(req, timeout=10, context=None):
        raise urllib.error.URLError("sem conexão")

    monkeypatch.setattr(urllib.request, "urlopen", _fake_erro)
    t2 = t0 + timedelta(hours=30)
    r3 = arboviroses_service.obter_dados_doenca("dengue", ano=2026, agora=t2)
    assert r3 is not None
    assert r3["do_cache"] is True
    assert r3["offline"] is True
    assert r3["obtido_em"] == t0.isoformat()

    # Sem cache e sem internet (chikungunya nunca foi buscada): retorna None sem exceção
    r_sem_cache = arboviroses_service.obter_dados_doenca(
        "chikungunya", ano=2026, agora=t2
    )
    assert r_sem_cache is None


def test_resposta_malformada_ou_vazia_retorna_none(
    temp_db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for corpo in (b"", b"not-json", b"{}", b"[]", b'[{"sem_se": 1}]'):
        monkeypatch.setattr(
            urllib.request,
            "urlopen",
            lambda req, timeout=10, context=None, b=corpo: _FakeHttpResponse(b),
        )
        res = arboviroses_service.obter_dados_doenca(
            "dengue", ano=2026, agora=datetime(2026, 12, 29, 10, 0, 0)
        )
        assert res is None


def test_data_ini_se_convertida_em_utc_resulta_no_domingo_correto() -> None:
    # 2026-12-13 00:00:00 UTC é domingo; em UTC-3 sem timezone UTC viraria sábado 12/12
    epoch_ms = 1797120000000
    d = arboviroses_service.converter_data_ini_se(epoch_ms)
    assert d == date(2026, 12, 13)
    assert d.weekday() == 6  # Domingo
    assert arboviroses_service.formatar_periodo_semana(d) == "13–19 dez"

    # Semana que cruza virada de mês/ano
    d_virada = date(2026, 12, 27)
    assert (
        arboviroses_service.formatar_periodo_semana(d_virada)
        == "27 dez–2 jan"
    )
