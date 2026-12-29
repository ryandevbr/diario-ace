from datetime import date, datetime, timedelta, timezone
import json
import logging
import urllib.error
import urllib.parse
import urllib.request

from app.services import config_service
from app.services.update_service import _criar_ssl_context

logger = logging.getLogger(__name__)

INFODENGUE_URL = "https://info.dengue.mat.br/api/alertcity"
GEOCODE_TIMOTEO = 3168705
MUNICIPIO_PADRAO = "Timóteo"
DOENCAS_PADRAO: tuple[str, ...] = ("dengue", "chikungunya")

CACHE_TTL_HORAS = 24
TIMEOUT_SEGUNDOS = 10

NOMES_DOENCAS: dict[str, str] = {
    "dengue": "Dengue",
    "chikungunya": "Chikungunya",
    "zika": "Zika",
}

NIVEIS_ALERTA: dict[int, str] = {
    1: "verde",
    2: "amarelo",
    3: "laranja",
    4: "vermelho",
}

MESES_ABREV: dict[int, str] = {
    1: "jan",
    2: "fev",
    3: "mar",
    4: "abr",
    5: "mai",
    6: "jun",
    7: "jul",
    8: "ago",
    9: "set",
    10: "out",
    11: "nov",
    12: "dez",
}


def converter_data_ini_se(epoch_ms: int | float | str | None) -> date | None:
    """Converte data_iniSE (epoch em milissegundos UTC) para date em UTC."""
    if epoch_ms is None:
        return None
    try:
        ms = float(epoch_ms)
        return datetime.fromtimestamp(ms / 1000.0, tz=timezone.utc).date()
    except (TypeError, ValueError, OSError, OverflowError):
        return None


def formatar_periodo_semana(data_inicio: date | None) -> str:
    """Formata o intervalo de domingo a sábado da semana epidemiológica."""
    if data_inicio is None:
        return ""
    data_fim = data_inicio + timedelta(days=6)
    if data_inicio.month == data_fim.month:
        return f"{data_inicio.day}–{data_fim.day} {MESES_ABREV[data_fim.month]}"
    return (
        f"{data_inicio.day} {MESES_ABREV[data_inicio.month]}"
        f"–{data_fim.day} {MESES_ABREV[data_fim.month]}"
    )


def _para_int(valor: object, padrao: int | None = None) -> int | None:
    if valor is None:
        return padrao
    try:
        return int(valor)
    except (TypeError, ValueError):
        return padrao


def _para_int_arredondado(valor: object) -> int | None:
    if valor is None:
        return None
    try:
        return int(round(float(valor)))
    except (TypeError, ValueError):
        return None


def _chave_cache(geocode: int | str, doenca: str) -> str:
    return f"arboviroses_cache_{geocode}_{doenca.lower().strip()}"


def _ler_cache(chave: str) -> tuple[dict, datetime] | None:
    bruto = config_service.obter(chave)
    if not bruto:
        return None
    try:
        pacote = json.loads(bruto)
        if not isinstance(pacote, dict):
            return None
        dados = pacote.get("dados")
        obtido_em_str = pacote.get("obtido_em")
        if not isinstance(dados, dict) or not isinstance(obtido_em_str, str):
            return None
        obtido_em = datetime.fromisoformat(obtido_em_str)
        return dados, obtido_em
    except (ValueError, TypeError):
        return None


def _salvar_cache(chave: str, dados: dict, obtido_em: datetime) -> None:
    pacote = {
        "obtido_em": obtido_em.isoformat(),
        "dados": dados,
    }
    try:
        config_service.definir(chave, json.dumps(pacote, ensure_ascii=False))
    except Exception as ex:
        logger.warning("Não foi possível salvar cache de arboviroses: %s", ex)


def montar_url_consulta(
    doenca: str,
    geocode: int | str = GEOCODE_TIMOTEO,
    ano: int | None = None,
) -> str:
    """Monta a URL de consulta ao endpoint alertcity do InfoDengue."""
    ano_fim = ano if ano is not None else date.today().year
    params = urllib.parse.urlencode(
        {
            "geocode": str(geocode),
            "disease": doenca.lower().strip(),
            "format": "json",
            "ew_start": 1,
            "ew_end": 53,
            "ey_start": ano_fim - 1,
            "ey_end": ano_fim,
        }
    )
    return f"{INFODENGUE_URL}?{params}"


def buscar_registros_api(
    doenca: str,
    geocode: int | str = GEOCODE_TIMOTEO,
    ano: int | None = None,
    timeout: int = TIMEOUT_SEGUNDOS,
) -> list[dict] | None:
    """Consulta a API pública do InfoDengue e retorna a lista de registros JSON."""
    url = montar_url_consulta(doenca=doenca, geocode=geocode, ano=ano)
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "DiarioACE/1.0",
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(
            req, timeout=timeout, context=_criar_ssl_context()
        ) as resp:
            conteudo = resp.read().decode("utf-8")
        dados = json.loads(conteudo)
    except (
        urllib.error.URLError,
        TimeoutError,
        ValueError,
        OSError,
    ) as ex:
        logger.warning("Falha ao consultar InfoDengue (%s): %s", doenca, ex)
        return None

    if not isinstance(dados, list):
        return None
    return dados


def processar_registros(
    registros: list[dict],
    doenca: str,
    ano_referencia: int | None = None,
) -> dict | None:
    """Extrai a semana mais recente, comparação com ano anterior e acumulados."""
    if not isinstance(registros, list) or not registros:
        return None

    mapa: dict[tuple[int, int], dict] = {}
    for reg in registros:
        if not isinstance(reg, dict):
            continue
        se = _para_int(reg.get("SE"))
        if se is None:
            continue
        ano = se // 100
        semana = se % 100
        if ano < 1900 or not (1 <= semana <= 53):
            continue
        mapa.setdefault((ano, semana), reg)

    if not mapa:
        return None

    ano_ref = ano_referencia if ano_referencia is not None else date.today().year
    semanas_ano_ref = [s for (a, s) in mapa if a == ano_ref]
    if semanas_ano_ref:
        ano_atual = ano_ref
        semana_atual = max(semanas_ano_ref)
    else:
        # Virada de ano ou resposta só com anos anteriores: usa a maior SE disponível
        ano_atual, semana_atual = max(mapa.keys())

    reg_atual = mapa[(ano_atual, semana_atual)]
    ano_anterior = ano_atual - 1
    semana_comp = semana_atual
    if semana_atual == 53 and (ano_anterior, 53) not in mapa:
        semana_comp = 52

    reg_anterior = mapa.get((ano_anterior, semana_comp))
    casos_ano_anterior = (
        _para_int(reg_anterior.get("casos"), 0)
        if reg_anterior is not None
        else None
    )

    acumulado_atual = sum(
        _para_int(r.get("casos"), 0) or 0
        for (a, s), r in mapa.items()
        if a == ano_atual and s <= semana_atual
    )

    tem_ano_anterior = any(a == ano_anterior for (a, _) in mapa)
    acumulado_anterior = (
        sum(
            _para_int(r.get("casos"), 0) or 0
            for (a, s), r in mapa.items()
            if a == ano_anterior and s <= semana_comp
        )
        if tem_ano_anterior
        else None
    )

    data_inicio = converter_data_ini_se(reg_atual.get("data_iniSE"))
    data_fim = (
        data_inicio + timedelta(days=6) if data_inicio is not None else None
    )

    nivel = _para_int(reg_atual.get("nivel"), 1) or 1
    if nivel not in NIVEIS_ALERTA:
        nivel = 1

    versao_modelo = str(reg_atual.get("versao_modelo") or "").strip() or None
    doenca_norm = doenca.lower().strip()

    return {
        "doenca": doenca_norm,
        "nome": NOMES_DOENCAS.get(doenca_norm, doenca_norm.capitalize()),
        "se": ano_atual * 100 + semana_atual,
        "ano": ano_atual,
        "semana": semana_atual,
        "data_inicio": data_inicio.isoformat() if data_inicio else None,
        "data_fim": data_fim.isoformat() if data_fim else None,
        "periodo": formatar_periodo_semana(data_inicio),
        "casos": _para_int(reg_atual.get("casos"), 0) or 0,
        "casos_est": _para_int_arredondado(reg_atual.get("casos_est")),
        "casos_est_min": _para_int_arredondado(reg_atual.get("casos_est_min")),
        "casos_est_max": _para_int_arredondado(reg_atual.get("casos_est_max")),
        "nivel": nivel,
        "nivel_nome": NIVEIS_ALERTA[nivel],
        "versao_modelo": versao_modelo,
        "ano_anterior": ano_anterior,
        "semana_comparacao": semana_comp,
        "casos_ano_anterior": casos_ano_anterior,
        "acumulado_atual": acumulado_atual,
        "acumulado_anterior": acumulado_anterior,
    }


def obter_dados_doenca(
    doenca: str,
    geocode: int | str = GEOCODE_TIMOTEO,
    ano: int | None = None,
    agora: datetime | None = None,
    forcar_atualizacao: bool = False,
    timeout: int = TIMEOUT_SEGUNDOS,
) -> dict | None:
    """Obtém dados de uma doença com cache de 24h e fallback offline."""
    instante = agora if agora is not None else datetime.now()
    chave = _chave_cache(geocode, doenca)
    cache = _ler_cache(chave)

    if cache is not None and not forcar_atualizacao:
        dados_cache, obtido_em = cache
        idade_seg = (instante - obtido_em).total_seconds()
        if 0 <= idade_seg < CACHE_TTL_HORAS * 3600:
            return {
                **dados_cache,
                "obtido_em": obtido_em.isoformat(),
                "do_cache": True,
                "offline": False,
            }

    registros = buscar_registros_api(
        doenca=doenca, geocode=geocode, ano=ano, timeout=timeout
    )
    if registros is not None:
        processado = processar_registros(
            registros, doenca=doenca, ano_referencia=ano
        )
        if processado is not None:
            _salvar_cache(chave, processado, instante)
            return {
                **processado,
                "obtido_em": instante.isoformat(),
                "do_cache": False,
                "offline": False,
            }

    if cache is not None:
        dados_cache, obtido_em = cache
        return {
            **dados_cache,
            "obtido_em": obtido_em.isoformat(),
            "do_cache": True,
            "offline": True,
        }

    return None


def obter_resumo_arboviroses(
    doencas: tuple[str, ...] | list[str] = DOENCAS_PADRAO,
    geocode: int | str = GEOCODE_TIMOTEO,
    ano: int | None = None,
    agora: datetime | None = None,
    forcar_atualizacao: bool = False,
) -> dict:
    """Agrega os dados de todas as doenças configuradas sem falhar em rede instável."""
    itens: list[dict] = []
    falhas: list[str] = []

    for doenca in doencas:
        resultado = obter_dados_doenca(
            doenca=doenca,
            geocode=geocode,
            ano=ano,
            agora=agora,
            forcar_atualizacao=forcar_atualizacao,
        )
        if resultado is not None:
            itens.append(resultado)
        else:
            doenca_norm = doenca.lower().strip()
            falhas.append(NOMES_DOENCAS.get(doenca_norm, doenca_norm.capitalize()))

    versoes = [
        item["versao_modelo"]
        for item in itens
        if item.get("versao_modelo")
    ]
    versao_ref = min(versoes) if versoes else None

    datas_offline = [
        item["obtido_em"]
        for item in itens
        if item.get("offline") and item.get("obtido_em")
    ]
    data_offline_ref = min(datas_offline) if datas_offline else None

    municipio = (
        MUNICIPIO_PADRAO
        if str(geocode) == str(GEOCODE_TIMOTEO)
        else str(geocode)
    )

    return {
        "municipio": municipio,
        "geocode": geocode,
        "itens": itens,
        "falhas": falhas,
        "versao_modelo": versao_ref,
        "data_offline": data_offline_ref,
    }
