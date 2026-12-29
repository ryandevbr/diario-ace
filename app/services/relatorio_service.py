from app.services import (
    bairro_service,
    evento_service,
    producao_service,
    tr_service,
)


def dados_do_ano(ano: int) -> dict:
    """Coleta todos os dados que o relatório anual precisa para um ano."""
    trs = tr_service.listar_trs(ano)
    bairros_por_id = {b["id"]: b["nome"] for b in bairro_service.listar_todos()}

    resultado_trs = []
    for tr in trs:
        producoes = producao_service.listar_producoes_do_tr(tr.id)
        eventos = evento_service.listar_eventos(tr.data_inicio, tr.data_fim)

        total_diario = sum(p["quantidade"] for p in producoes)
        inicial = getattr(tr, "producao_inicial", 0) or 0
        total = total_diario + inicial

        totais_por_data_tr: dict[str, int] = {}
        for p in producoes:
            dt = p["data"]
            totais_por_data_tr[dt] = totais_por_data_tr.get(dt, 0) + p["quantidade"]

        dias_trabalhados = sum(1 for q in totais_por_data_tr.values() if q > 0)
        dias_registrados = len(totais_por_data_tr)

        dias_pe = len(
            {
                p["data"]
                for p in producoes
                if (p.get("atividade") or "") == "P.E. (Ponto Estratégico)"
            }
        )

        observacoes = [
            {"data": p["data"], "texto": p["observacao"]}
            for p in producoes
            if p.get("observacao")
        ]

        producoes_enriquecidas = []
        for p in producoes:
            copia = dict(p)
            copia["bairro_nome"] = bairros_por_id.get(p.get("bairro_id"))
            producoes_enriquecidas.append(copia)

        resultado_trs.append(
            {
                "tr": tr,
                "total": total,
                "total_diario": total_diario,
                "inicial": inicial,
                "dias_trabalhados": dias_trabalhados,
                "dias_registrados": dias_registrados,
                "observacoes": observacoes,
                "eventos": eventos,
                "producoes": producoes_enriquecidas,
                "dias_pe": dias_pe,
            }
        )

    total_ano = sum(r["total"] for r in resultado_trs)
    meta_min_ano = sum(r["tr"].meta_min for r in resultado_trs)
    meta_max_ano = sum(r["tr"].meta_max for r in resultado_trs)
    dias_trabalhados_ano = sum(r["dias_trabalhados"] for r in resultado_trs)
    eventos_ano = sum(len(r["eventos"]) for r in resultado_trs)
    dias_pe_ano = sum(r["dias_pe"] for r in resultado_trs)

    trs_com_registro = sum(
        1 for r in resultado_trs if r["total"] > 0 or len(r["eventos"]) > 0
    )

    contagem_eventos: dict[str, int] = {}
    for r in resultado_trs:
        for ev in r["eventos"]:
            contagem_eventos[ev.tipo] = contagem_eventos.get(ev.tipo, 0) + 1

    totais_por_data_ano: dict[str, int] = {}
    for r in resultado_trs:
        for p in r["producoes"]:
            dt = p["data"]
            totais_por_data_ano[dt] = (
                totais_por_data_ano.get(dt, 0) + p["quantidade"]
            )

    dias_ano = [
        {"data": dt, "quantidade": q} for dt, q in totais_por_data_ano.items()
    ]
    dias_com_prod_ano = [d for d in dias_ano if d["quantidade"] > 0]
    dias_trabalhados_ano = len(dias_com_prod_ano)

    melhor_dia = max(
        dias_com_prod_ano or dias_ano,
        key=lambda x: x["quantidade"],
        default=None,
    )
    media_diaria = (
        sum(d["quantidade"] for d in dias_com_prod_ano) / len(dias_com_prod_ano)
        if dias_com_prod_ano
        else 0
    )

    return {
        "ano": ano,
        "trs": resultado_trs,
        "total_ano": total_ano,
        "meta_min_ano": meta_min_ano,
        "meta_max_ano": meta_max_ano,
        "dias_trabalhados_ano": dias_trabalhados_ano,
        "eventos_ano": eventos_ano,
        "trs_com_registro": trs_com_registro,
        "contagem_eventos": contagem_eventos,
        "melhor_dia": melhor_dia,
        "media_diaria": media_diaria,
        "dias_pe_ano": dias_pe_ano,
    }
