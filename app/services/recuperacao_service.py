from datetime import date, datetime
from app.database import db_session
from app.services import tr_service

STATUS_VALIDOS = ("fechado", "atendida", "abandonada", "recusado")


def listar_por_tr(
    tr_id: int,
    status: str | None = None,
    bairro_id: int | None = None,
) -> list[dict]:
    filtros = ["r.tr_id = ?"]
    params: list = [tr_id]
    if status and status in STATUS_VALIDOS:
        filtros.append("r.status = ?")
        params.append(status)
    if bairro_id is not None:
        filtros.append("r.bairro_id = ?")
        params.append(bairro_id)

    where = " AND ".join(filtros)
    with db_session() as conn:
        rows = conn.execute(
            "SELECT r.*, b.nome AS bairro_nome "
            "FROM recuperacao r "
            "LEFT JOIN bairro b ON b.id = r.bairro_id "
            f"WHERE {where} "
            "ORDER BY r.rua, r.quarteirao, r.numero",
            params,
        ).fetchall()
    return [dict(r) for r in rows]


def buscar_por_id(rec_id: int) -> dict | None:
    with db_session() as conn:
        row = conn.execute(
            "SELECT r.*, b.nome AS bairro_nome "
            "FROM recuperacao r "
            "LEFT JOIN bairro b ON b.id = r.bairro_id "
            "WHERE r.id = ?",
            (rec_id,),
        ).fetchone()
    return dict(row) if row else None


def contar_por_status(tr_id: int) -> dict[str, int]:
    with db_session() as conn:
        rows = conn.execute(
            "SELECT status, COUNT(*) AS total FROM recuperacao "
            "WHERE tr_id=? GROUP BY status",
            (tr_id,),
        ).fetchall()
    return {r["status"]: r["total"] for r in rows}


def contar_por_producao(producao_id: int) -> int:
    with db_session() as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS total FROM recuperacao WHERE producao_id=?",
            (producao_id,),
        ).fetchone()
    return int(row["total"]) if row else 0


def listar_ruas_do_bairro(bairro_id: int | None) -> list[str]:
    """Retorna ruas já cadastradas no bairro para autocomplete."""
    with db_session() as conn:
        if bairro_id is not None:
            rows = conn.execute(
                "SELECT DISTINCT rua FROM recuperacao "
                "WHERE bairro_id=? AND TRIM(rua) != '' "
                "ORDER BY rua COLLATE NOCASE",
                (bairro_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT DISTINCT rua FROM recuperacao "
                "WHERE TRIM(rua) != '' "
                "ORDER BY rua COLLATE NOCASE"
            ).fetchall()
    return [str(r["rua"]) for r in rows]


def adicionar(
    tr_id: int,
    quarteirao: str,
    lado: str,
    rua: str,
    numero: str,
    observacao: str | None = None,
    bairro_id: int | None = None,
    data_origem: date | str | None = None,
    producao_id: int | None = None,
) -> int:
    agora = datetime.now().isoformat()
    data_origem_iso = (
        data_origem.isoformat()
        if isinstance(data_origem, date)
        else (str(data_origem).strip() or None if data_origem else None)
    )
    with db_session(commit=True) as conn:
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO recuperacao (tr_id, bairro_id, data_origem, producao_id, "
            "quarteirao, lado, rua, numero, status, observacao, criado_em, atualizado_em) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'fechado', ?, ?, ?)",
            (
                tr_id,
                bairro_id,
                data_origem_iso,
                producao_id,
                quarteirao,
                lado,
                rua,
                numero,
                observacao,
                agora,
                agora,
            ),
        )
        return int(cur.lastrowid)


def atualizar_status(rec_id: int, status: str) -> None:
    if status not in STATUS_VALIDOS:
        raise ValueError(f"Status inválido: {status}")
    with db_session(commit=True) as conn:
        conn.execute(
            "UPDATE recuperacao SET status=?, atualizado_em=? WHERE id=?",
            (status, datetime.now().isoformat(), rec_id),
        )


def marcar_atendida_e_resgatar(
    rec_id: int,
    contar_resgate: bool,
    data_resgate: date | None = None,
) -> dict:
    """Marca endereço como atendido e, se solicitado, soma 1 em resgatados do dia uma única vez."""
    agora = datetime.now().isoformat()
    dia = data_resgate or date.today()

    with db_session(commit=True) as conn:
        cur = conn.cursor()
        rec = cur.execute(
            "SELECT * FROM recuperacao WHERE id=?", (rec_id,)
        ).fetchone()
        if rec is None:
            raise ValueError("Endereço de recuperação não encontrado.")

        ja_contado = bool(rec["resgate_contado"])
        cur.execute(
            "UPDATE recuperacao SET status='atendida', atualizado_em=? WHERE id=?",
            (agora, rec_id),
        )

        if not contar_resgate:
            return {
                "status": "atendida",
                "resgate_somado": False,
                "ja_contado": ja_contado,
                "data_resgate": rec["data_resgate"],
            }

        if ja_contado:
            return {
                "status": "atendida",
                "resgate_somado": False,
                "ja_contado": True,
                "data_resgate": rec["data_resgate"],
            }

        # Determina atividade do lançamento original, se houver; senão Tratamento
        atividade = "Tratamento"
        if rec["producao_id"] is not None:
            prod_orig = cur.execute(
                "SELECT atividade FROM producao WHERE id=?",
                (rec["producao_id"],),
            ).fetchone()
            if prod_orig and (prod_orig["atividade"] or "").strip():
                atividade = str(prod_orig["atividade"]).strip()

        bairro_id = rec["bairro_id"]
        bairro_chave = bairro_id if bairro_id is not None else -1
        tr_hoje = tr_service.tr_por_data(dia)
        tr_destino_id = tr_hoje.id if tr_hoje is not None else rec["tr_id"]

        prod_hoje = cur.execute(
            "SELECT id, resgatados FROM producao "
            "WHERE data=? AND COALESCE(bairro_id, -1)=? AND COALESCE(atividade, '')=?",
            (dia.isoformat(), bairro_chave, atividade),
        ).fetchone()

        if prod_hoje:
            novo_resgatados = int(prod_hoje["resgatados"] or 0) + 1
            cur.execute(
                "UPDATE producao SET resgatados=?, atualizado_em=? WHERE id=?",
                (novo_resgatados, agora, prod_hoje["id"]),
            )
        else:
            cur.execute(
                "INSERT INTO producao (data, tr_id, bairro_id, atividade, quantidade, "
                "fechados, resgatados, recusados, criado_em, atualizado_em) "
                "VALUES (?, ?, ?, ?, 0, 0, 1, 0, ?, ?)",
                (
                    dia.isoformat(),
                    tr_destino_id,
                    bairro_id,
                    atividade,
                    agora,
                    agora,
                ),
            )

        cur.execute(
            "UPDATE recuperacao SET resgate_contado=1, data_resgate=?, atualizado_em=? "
            "WHERE id=?",
            (dia.isoformat(), agora, rec_id),
        )

    return {
        "status": "atendida",
        "resgate_somado": True,
        "ja_contado": False,
        "data_resgate": dia.isoformat(),
        "atividade": atividade,
    }


def remover(rec_id: int) -> None:
    with db_session(commit=True) as conn:
        conn.execute("DELETE FROM recuperacao WHERE id=?", (rec_id,))
