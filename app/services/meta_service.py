from datetime import date, timedelta
import math
from app.models import Evento, TR


def peso_dia(d: date, eventos: list[Evento]) -> float:
    """Retorna o peso útil do dia (0.0 em fins de semana, descontando eventos)."""
    if d.weekday() >= 5:
        return 0.0
    soma = sum(e.fracao for e in eventos if e.data == d)
    return max(0.0, 1.0 - soma)


def capacidade_restante(tr: TR, eventos: list[Evento], hoje: date) -> float:
    """Soma dos pesos dos dias do TR a partir de hoje (inclusive)."""
    inicio = max(hoje, tr.data_inicio)
    if inicio > tr.data_fim:
        return 0.0
    total = 0.0
    d = inicio
    while d <= tr.data_fim:
        total += peso_dia(d, eventos)
        d += timedelta(days=1)
    return total


def calcular_metas(
    tr: TR,
    realizado: int,
    eventos: list[Evento],
    hoje: date,
) -> dict:
    falta_min = max(0, tr.meta_min - realizado)
    falta_max = max(0, tr.meta_max - realizado)
    cap = capacidade_restante(tr, eventos, hoje)
    if cap <= 0:
        return {
            "falta_min": falta_min,
            "falta_max": falta_max,
            "capacidade": 0.0,
            "meta_diaria_min": None,
            "meta_diaria_max": None,
        }
    return {
        "falta_min": falta_min,
        "falta_max": falta_max,
        "capacidade": cap,
        "meta_diaria_min": falta_min / cap,
        "meta_diaria_max": falta_max / cap,
    }


def meta_do_dia(
    tr: TR,
    realizado: int,
    eventos: list[Evento],
    hoje: date,
    produzido_hoje: int = 0,
) -> dict:
    """Calcula a meta fixa do dia usando o realizado até ontem, sem encolher ao produzir hoje."""
    realizado_ate_ontem = max(0, realizado - max(0, produzido_hoje))
    info_dia = calcular_metas(tr, realizado_ate_ontem, eventos, hoje)
    falta_min_atual = max(0, tr.meta_min - realizado)
    falta_max_atual = max(0, tr.meta_max - realizado)
    peso = peso_dia(hoje, eventos)

    if info_dia["meta_diaria_min"] is None:
        return {
            **info_dia,
            "falta_min": falta_min_atual,
            "falta_max": falta_max_atual,
            "peso_hoje": peso,
            "meta_hoje_min": None,
            "meta_hoje_max": None,
            "faltam_hoje_min": 0,
            "faltam_hoje_max": 0,
        }

    meta_hoje_min = math.ceil(info_dia["meta_diaria_min"] * peso)
    meta_hoje_max = math.ceil(info_dia["meta_diaria_max"] * peso)
    return {
        **info_dia,
        "falta_min": falta_min_atual,
        "falta_max": falta_max_atual,
        "peso_hoje": peso,
        "meta_hoje_min": meta_hoje_min,
        "meta_hoje_max": meta_hoje_max,
        "faltam_hoje_min": max(0, meta_hoje_min - max(0, produzido_hoje)),
        "faltam_hoje_max": max(0, meta_hoje_max - max(0, produzido_hoje)),
    }
