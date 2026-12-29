from datetime import date, datetime, timedelta
from app.database import db_session


def _validar_nao_negativos(
    quantidade: int,
    fechados: int = 0,
    resgatados: int = 0,
    recusados: int = 0,
) -> None:
    for nome, val in (
        ("Quantidade", quantidade),
        ("Fechados", fechados),
        ("Resgatados", resgatados),
        ("Recusados", recusados),
    ):
        if val < 0:
            raise ValueError(f"{nome} não pode ser negativa.")


def registrar_producao(
    d: date,
    tr_id: int,
    quantidade: int,
    bairro_id: int | None = None,
    atividade: str | None = None,
    fechados: int = 0,
    resgatados: int = 0,
    recusados: int = 0,
    pendencia: str | None = None,
    motivo_id: int | None = None,
    obs: str | None = None,
) -> None:
    _validar_nao_negativos(quantidade, fechados, resgatados, recusados)
    agora = datetime.now().isoformat()
    bairro_chave = bairro_id if bairro_id is not None else -1
    atividade_chave = (atividade or "").strip()
    with db_session(commit=True) as conn:
        # Busca especificamente por data + bairro + atividade
        existente = conn.execute(
            "SELECT * FROM producao "
            "WHERE data=? AND COALESCE(bairro_id, -1)=? AND COALESCE(atividade, '')=?",
            (d.isoformat(), bairro_chave, atividade_chave),
        ).fetchone()

        if existente:
            obs_final = obs if obs is not None else existente["observacao"]
            pend_final = pendencia if pendencia is not None else existente["pendencia"]
            motivo_final = motivo_id if motivo_id is not None else existente["motivo_id"]
            conn.execute(
                "UPDATE producao SET quantidade=?, tr_id=?, atividade=?, "
                "fechados=?, resgatados=?, recusados=?, pendencia=?, "
                "motivo_id=?, observacao=?, atualizado_em=? WHERE id=?",
                (
                    quantidade, tr_id, atividade,
                    fechados, resgatados, recusados,
                    pend_final, motivo_final, obs_final,
                    agora, existente["id"],
                ),
            )
        else:
            conn.execute(
                "INSERT INTO producao (data, tr_id, bairro_id, atividade, quantidade, "
                "fechados, resgatados, recusados, pendencia, motivo_id, observacao, "
                "criado_em, atualizado_em) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    d.isoformat(), tr_id, bairro_id, atividade, quantidade,
                    fechados, resgatados, recusados, pendencia, motivo_id, obs,
                    agora, agora,
                ),
            )


def atualizar_producao_completa(
    producao_id: int,
    quantidade: int,
    bairro_id: int | None = None,
    atividade: str | None = None,
    fechados: int = 0,
    resgatados: int = 0,
    recusados: int = 0,
    observacao: str | None = None,
) -> None:
    _validar_nao_negativos(quantidade, fechados, resgatados, recusados)
    with db_session(commit=True) as conn:
        conn.execute(
            "UPDATE producao SET quantidade=?, bairro_id=?, atividade=?, "
            "fechados=?, resgatados=?, recusados=?, "
            "observacao=?, atualizado_em=? WHERE id=?",
            (
                quantidade,
                bairro_id,
                atividade,
                fechados,
                resgatados,
                recusados,
                observacao,
                datetime.now().isoformat(),
                producao_id,
            ),
        )


def total_realizado(tr_id: int) -> int:
    with db_session() as conn:
        row = conn.execute(
            "SELECT COALESCE(SUM(quantidade), 0) AS total FROM producao WHERE tr_id=?",
            (tr_id,),
        ).fetchone()
        tr_row = conn.execute(
            "SELECT producao_inicial FROM tr WHERE id=?", (tr_id,)
        ).fetchone()
    total_diario = int(row["total"])
    inicial = int(tr_row["producao_inicial"]) if tr_row else 0
    return total_diario + inicial


def producao_do_dia(d: date) -> int | None:
    """Retorna a soma de imóveis produzidos no dia, ou None se não houver registro."""
    with db_session() as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS qtd_reg, COALESCE(SUM(quantidade), 0) AS total "
            "FROM producao WHERE data=?",
            (d.isoformat(),),
        ).fetchone()
    if not row or row["qtd_reg"] == 0:
        return None
    return int(row["total"])


def listar_producoes_do_tr(tr_id: int) -> list[dict]:
    """Retorna lista de dicts ordenada por data desc."""
    with db_session() as conn:
        rows = conn.execute(
            "SELECT * FROM producao WHERE tr_id=? ORDER BY data DESC",
            (tr_id,),
        ).fetchall()
    return [dict(r) for r in rows]


def atualizar_producao(
    producao_id: int,
    quantidade: int,
    obs: str | None = None,
) -> None:
    _validar_nao_negativos(quantidade)
    with db_session(commit=True) as conn:
        conn.execute(
            "UPDATE producao SET quantidade=?, observacao=?, atualizado_em=? WHERE id=?",
            (quantidade, obs, datetime.now().isoformat(), producao_id),
        )


def remover_producao(producao_id: int) -> None:
    with db_session(commit=True) as conn:
        conn.execute("DELETE FROM producao WHERE id=?", (producao_id,))


def listar_motivos() -> list[tuple[int, str]]:
    with db_session() as conn:
        rows = conn.execute(
            "SELECT id, nome FROM motivo WHERE ativo=1 ORDER BY nome"
        ).fetchall()
    return [(r["id"], r["nome"]) for r in rows]


def producao_completa_do_dia(d: date) -> dict | None:
    """Retorna resumo agregado da produção do dia (somando todos os registros)."""
    registros = listar_producoes_do_dia(d)
    if not registros:
        return None
    if len(registros) == 1:
        return registros[0]

    base = dict(registros[0])
    base["quantidade"] = sum(int(r.get("quantidade", 0) or 0) for r in registros)
    base["fechados"] = sum(int(r.get("fechados", 0) or 0) for r in registros)
    base["resgatados"] = sum(int(r.get("resgatados", 0) or 0) for r in registros)
    base["recusados"] = sum(int(r.get("recusados", 0) or 0) for r in registros)
    base["registros"] = registros
    return base


def dias_sem_producao(ano: int, hoje: date | None = None) -> list[dict]:
    """Retorna dias úteis (seg-sex) do ano, anteriores a hoje, que estejam dentro
    de algum TR do ano e não tenham produção registrada.
    """
    from app.services import evento_service, tr_service

    hoje = hoje or date.today()
    trs = tr_service.listar_trs(ano)
    if not trs:
        return []

    inicio = min(t.data_inicio for t in trs)
    fim = hoje - timedelta(days=1)
    if fim < inicio:
        return []

    with db_session() as conn:
        rows = conn.execute(
            "SELECT data FROM producao WHERE data BETWEEN ? AND ?",
            (inicio.isoformat(), fim.isoformat()),
        ).fetchall()
    com_producao = {r["data"] for r in rows}

    eventos = evento_service.listar_eventos(inicio, fim)
    ev_por_data: dict[str, list] = {}
    for ev in eventos:
        ev_por_data.setdefault(ev.data.isoformat(), []).append(ev)

    faltantes: list[dict] = []
    d = inicio
    while d <= fim:
        if d.weekday() < 5:
            dentro_de_tr = any(t.data_inicio <= d <= t.data_fim for t in trs)
            if dentro_de_tr and d.isoformat() not in com_producao:
                faltantes.append(
                    {
                        "data": d,
                        "eventos": ev_por_data.get(d.isoformat(), []),
                    }
                )
        d += timedelta(days=1)

    return faltantes


def eficiencia_simples(quantidade: int, fechados: int, recusados: int) -> float:
    """trabalhados / (trabalhados + fechados + recusados) * 100."""
    denominador = (quantidade or 0) + (fechados or 0) + (recusados or 0)
    if denominador == 0:
        return 0.0
    return (quantidade or 0) / denominador * 100


def totais_do_dia(d: date) -> dict[str, int]:
    """Resumo somado do dia (quantidade, fechados, resgatados, recusados)."""
    registros = listar_producoes_do_dia(d)
    return {
        "quantidade": sum(int(r.get("quantidade", 0) or 0) for r in registros),
        "fechados": sum(int(r.get("fechados", 0) or 0) for r in registros),
        "resgatados": sum(int(r.get("resgatados", 0) or 0) for r in registros),
        "recusados": sum(int(r.get("recusados", 0) or 0) for r in registros),
    }

def listar_producoes_do_dia(d: date) -> list[dict]:
    """Retorna todos os registros de produção de um dia específico."""
    with db_session() as conn:
        rows = conn.execute(
            "SELECT * FROM producao WHERE data=?", (d.isoformat(),)
        ).fetchall()
    return [dict(r) for r in rows]


def buscar_por_chave(
    d: date,
    bairro_id: int | None,
    atividade: str | None,
) -> dict | None:
    """Busca registro exato pela chave (data, bairro_id, atividade)."""
    bairro_chave = bairro_id if bairro_id is not None else -1
    atividade_chave = (atividade or "").strip()
    with db_session() as conn:
        row = conn.execute(
            "SELECT * FROM producao "
            "WHERE data=? AND COALESCE(bairro_id, -1)=? AND COALESCE(atividade, '')=?",
            (d.isoformat(), bairro_chave, atividade_chave),
        ).fetchone()
    return dict(row) if row else None


def datas_com_producao_no_mes(ano: int, mes: int) -> set[date]:
    """Retorna o conjunto de datas do mês que já possuem algum lançamento."""
    prefixo = f"{ano:04d}-{mes:02d}-%"
    with db_session() as conn:
        rows = conn.execute(
            "SELECT DISTINCT data FROM producao WHERE data LIKE ?",
            (prefixo,),
        ).fetchall()
    resultado: set[date] = set()
    for r in rows:
        try:
            resultado.add(date.fromisoformat(r["data"]))
        except ValueError:
            pass
    return resultado


def bairros_recentes() -> list[int]:
    """Retorna IDs de bairros ordenados pelo uso mais recente."""
    with db_session() as conn:
        rows = conn.execute(
            "SELECT bairro_id, MAX(atualizado_em) AS ult "
            "FROM producao WHERE bairro_id IS NOT NULL "
            "GROUP BY bairro_id ORDER BY ult DESC"
        ).fetchall()
    return [int(r["bairro_id"]) for r in rows]


def atividades_recentes() -> list[str]:
    """Retorna nomes de atividades ordenados pelo uso mais recente."""
    with db_session() as conn:
        rows = conn.execute(
            "SELECT atividade, MAX(atualizado_em) AS ult "
            "FROM producao WHERE atividade IS NOT NULL AND TRIM(atividade) != '' "
            "GROUP BY atividade ORDER BY ult DESC"
        ).fetchall()
    return [str(r["atividade"]) for r in rows]


def desfazer_lancamento(
    snapshot_anterior: dict | None,
    d: date,
    bairro_id: int | None,
    atividade: str | None,
) -> None:
    """Desfaz o último salvamento: remove se era novo ou restaura valores anteriores."""
    if snapshot_anterior is None:
        atual = buscar_por_chave(d, bairro_id, atividade)
        if atual is not None:
            remover_producao(atual["id"])
        return

    registrar_producao(
        d,
        snapshot_anterior["tr_id"],
        int(snapshot_anterior.get("quantidade", 0) or 0),
        bairro_id=snapshot_anterior.get("bairro_id"),
        atividade=snapshot_anterior.get("atividade"),
        fechados=int(snapshot_anterior.get("fechados", 0) or 0),
        resgatados=int(snapshot_anterior.get("resgatados", 0) or 0),
        recusados=int(snapshot_anterior.get("recusados", 0) or 0),
        pendencia=snapshot_anterior.get("pendencia"),
        motivo_id=snapshot_anterior.get("motivo_id"),
        obs=snapshot_anterior.get("observacao"),
    )