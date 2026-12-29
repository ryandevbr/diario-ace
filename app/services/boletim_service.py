from datetime import datetime, date
from app.database import db_session

def obter_ou_criar_boletim(data_atividade: date, bairro_id: int, ciclo: str, concluido: str) -> int:
    """Retorna o ID do boletim do dia/bairro, ou cria um novo se não existir."""
    with db_session(commit=True) as conn:
        row = conn.execute(
            "SELECT id FROM boletim WHERE data=? AND bairro_id=?",
            (data_atividade.isoformat(), bairro_id)
        ).fetchone()
        
        if row:
            return row["id"]
        
        cur = conn.execute(
            "INSERT INTO boletim (data, bairro_id, ciclo, quarteirao_concluido, criado_em) "
            "VALUES (?, ?, ?, ?, ?)",
            (data_atividade.isoformat(), bairro_id, ciclo, concluido, datetime.now().isoformat())
        )
        return cur.lastrowid

def listar_imoveis(boletim_id: int) -> list[dict]:
    """Retorna todos os imóveis de um boletim."""
    with db_session() as conn:
        rows = conn.execute(
            "SELECT * FROM boletim_imoveis WHERE boletim_id=? ORDER BY id ASC",
            (boletim_id,)
        ).fetchall()
    return [dict(r) for r in rows]

def adicionar_imovel(boletim_id: int, dados: dict) -> None:
    """Insere um novo imóvel no boletim."""
    with db_session(commit=True) as conn:
        conn.execute(
            """INSERT INTO boletim_imoveis (
                boletim_id, quarteirao, lado, rua, numero, sequencia, complemento,
                tipo_imovel, hora_entrada, tipo_visita, pendencia,
                dep_a1, dep_a2, dep_b, dep_c, dep_d1, dep_d2, dep_e,
                amostra_inicio, amostra_fim, amostra_tubitos,
                dep_eliminados, imovel_tratado, larvicida_tipo,
                larvicida_gramas, larvicida_dep_tratados, observacoes, criado_em
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                boletim_id, dados.get("quarteirao"), dados.get("lado"), dados.get("rua"),
                dados.get("numero"), dados.get("sequencia"), dados.get("complemento"),
                dados.get("tipo_imovel"), dados.get("hora_entrada"), dados.get("tipo_visita"),
                dados.get("pendencia"),
                dados.get("dep_a1", 0), dados.get("dep_a2", 0), dados.get("dep_b", 0),
                dados.get("dep_c", 0), dados.get("dep_d1", 0), dados.get("dep_d2", 0),
                dados.get("dep_e", 0),
                dados.get("amostra_inicio"), dados.get("amostra_fim"), dados.get("amostra_tubitos", 0),
                dados.get("dep_eliminados", 0), dados.get("imovel_tratado"), dados.get("larvicida_tipo"),
                dados.get("larvicida_gramas", 0.0), dados.get("larvicida_dep_tratados", 0),
                dados.get("observacoes"), datetime.now().isoformat()
            )
        )

def remover_imovel(imovel_id: int) -> None:
    with db_session(commit=True) as conn:
        conn.execute("DELETE FROM boletim_imoveis WHERE id=?", (imovel_id,))