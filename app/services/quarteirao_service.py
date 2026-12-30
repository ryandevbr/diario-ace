from datetime import datetime
import json
import os
from pathlib import Path
import re
import unicodedata

from app.database import db_session
from app.services import bairro_service
from app.services.ruas_iniciais_dados import RUAS_INICIAIS
from app.utils.files import normalizar_caminho_picker

VALORES_VAZIOS = {"", "-", "—", "–", "n/a", "none", "null"}
VALORES_VERDADEIROS = {"sim", "s", "1", "true", "yes", "x", "fixo"}


class QuarteiraoImportErro(Exception):
    """Erro controlado na leitura/importação da planilha de quarteirões."""


def normalizar_texto(texto: str | None) -> str:
    """Remove acentos, espaços extras e converte para minúsculas."""
    if not texto:
        return ""
    s = unicodedata.normalize("NFKD", str(texto).strip())
    sem_acento = "".join(ch for ch in s if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", sem_acento).strip().lower()


def _limpar_celula(valor: object) -> str:
    if valor is None:
        return ""
    if isinstance(valor, float) and valor.is_integer():
        return str(int(valor))
    return str(valor).strip()


def _quarteirao_sort_key(q: str) -> tuple[int, int, str]:
    s = str(q).strip()
    if s.isdigit():
        return (0, int(s), s)
    m = re.match(r"^(\d+)", s)
    if m:
        return (0, int(m.group(1)), s.lower())
    return (1, 0, s.lower())


def listar_ruas_do_quarteirao(
    bairro_id: int, quarteirao: str
) -> dict:
    """Retorna as ruas cadastradas de um quarteirão e se tem percurso fixo."""
    q_limpo = str(quarteirao).strip()
    with db_session() as conn:
        rows = conn.execute(
            "SELECT id, rua, ordem, percurso_fixo "
            "FROM quarteirao_rua "
            "WHERE bairro_id=? AND quarteirao=? "
            "ORDER BY ordem ASC, rua COLLATE NOCASE",
            (bairro_id, q_limpo),
        ).fetchall()
    if not rows:
        return {"ruas": [], "percurso_fixo": False}
    percurso_fixo = any(bool(r["percurso_fixo"]) for r in rows)
    return {
        "ruas": [dict(r) for r in rows],
        "percurso_fixo": percurso_fixo,
    }


def listar_quarteiroes_do_bairro(bairro_id: int) -> list[dict]:
    """Lista todos os quarteirões cadastrados de um bairro com suas ruas."""
    with db_session() as conn:
        rows = conn.execute(
            "SELECT id, quarteirao, rua, ordem, percurso_fixo "
            "FROM quarteirao_rua WHERE bairro_id=? "
            "ORDER BY ordem ASC, rua COLLATE NOCASE",
            (bairro_id,),
        ).fetchall()

    agrupado: dict[str, dict] = {}
    for r in rows:
        q = str(r["quarteirao"])
        if q not in agrupado:
            agrupado[q] = {
                "quarteirao": q,
                "percurso_fixo": bool(r["percurso_fixo"]),
                "ruas": [],
            }
        if r["percurso_fixo"]:
            agrupado[q]["percurso_fixo"] = True
        agrupado[q]["ruas"].append(
            {
                "id": r["id"],
                "rua": r["rua"],
                "ordem": r["ordem"],
            }
        )

    return [
        agrupado[k] for k in sorted(agrupado.keys(), key=_quarteirao_sort_key)
    ]


def buscar_por_rua(
    termo: str, bairro_id: int | None = None
) -> list[dict]:
    """Busca quarteirões por nome de rua (sem acento/caixa): 'em quais quarteirões passa a Guanabara?'"""
    termo_norm = normalizar_texto(termo)
    if not termo_norm:
        return []

    filtros = ["qr.rua_norm LIKE ?"]
    params: list = [f"%{termo_norm}%"]
    if bairro_id is not None:
        filtros.append("qr.bairro_id = ?")
        params.append(bairro_id)

    where = " AND ".join(filtros)
    with db_session() as conn:
        rows = conn.execute(
            "SELECT qr.id, qr.bairro_id, b.nome AS bairro_nome, "
            "qr.quarteirao, qr.rua, qr.ordem, qr.percurso_fixo "
            "FROM quarteirao_rua qr "
            "JOIN bairro b ON b.id = qr.bairro_id "
            f"WHERE {where} "
            "ORDER BY b.nome COLLATE NOCASE, qr.quarteirao",
            params,
        ).fetchall()

    resultado = [dict(r) for r in rows]
    resultado.sort(
        key=lambda x: (
            (x["bairro_nome"] or "").lower(),
            _quarteirao_sort_key(x["quarteirao"]),
        )
    )
    return resultado


def adicionar_rua(
    bairro_id: int,
    quarteirao: str,
    rua: str,
    percurso_fixo: bool = False,
    ordem: int | None = None,
) -> int:
    """Adiciona (ou atualiza se já existir) uma rua em um quarteirão."""
    q_limpo = str(quarteirao).strip()
    rua_limpa = str(rua).strip()
    if not q_limpo or not rua_limpa:
        raise ValueError("Quarteirão e rua são obrigatórios.")
    rua_norm = normalizar_texto(rua_limpa)
    agora = datetime.now().isoformat()

    with db_session(commit=True) as conn:
        cur = conn.cursor()
        existente = cur.execute(
            "SELECT id FROM quarteirao_rua "
            "WHERE bairro_id=? AND quarteirao=? AND rua_norm=?",
            (bairro_id, q_limpo, rua_norm),
        ).fetchone()
        if existente:
            cur.execute(
                "UPDATE quarteirao_rua SET rua=?, percurso_fixo=?, atualizado_em=? "
                "WHERE id=?",
                (rua_limpa, 1 if percurso_fixo else 0, agora, existente["id"]),
            )
            return int(existente["id"])

        if ordem is None:
            row_max = cur.execute(
                "SELECT COALESCE(MAX(ordem), 0) FROM quarteirao_rua "
                "WHERE bairro_id=? AND quarteirao=?",
                (bairro_id, q_limpo),
            ).fetchone()
            ordem = int(row_max[0]) + 1

        cur.execute(
            "INSERT INTO quarteirao_rua "
            "(bairro_id, quarteirao, rua, rua_norm, ordem, percurso_fixo, criado_em, atualizado_em) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                bairro_id,
                q_limpo,
                rua_limpa,
                rua_norm,
                ordem,
                1 if percurso_fixo else 0,
                agora,
                agora,
            ),
        )
        return int(cur.lastrowid)


def atualizar_rua(reg_id: int, nova_rua: str) -> None:
    rua_limpa = str(nova_rua).strip()
    if not rua_limpa:
        raise ValueError("Nome da rua não pode ser vazio.")
    rua_norm = normalizar_texto(rua_limpa)
    with db_session(commit=True) as conn:
        conn.execute(
            "UPDATE quarteirao_rua SET rua=?, rua_norm=?, atualizado_em=? WHERE id=?",
            (rua_limpa, rua_norm, datetime.now().isoformat(), reg_id),
        )


def remover_rua(reg_id: int) -> None:
    with db_session(commit=True) as conn:
        conn.execute("DELETE FROM quarteirao_rua WHERE id=?", (reg_id,))


def ler_planilha_quarteiroes(caminho: str | Path) -> dict:
    """Lê planilha .xlsx (Bairro | Quarteirão | Rua 1..N | Percurso fixo opcional)
    e retorna prévia detalhada antes de gravar no banco.
    """
    import openpyxl

    caminho_norm = normalizar_caminho_picker(str(caminho))
    if not caminho_norm or not Path(caminho_norm).is_file():
        raise QuarteiraoImportErro(
            "Arquivo da planilha não encontrado. Selecione o arquivo novamente."
        )

    caminho = Path(caminho_norm)
    try:
        wb = openpyxl.load_workbook(caminho, read_only=True, data_only=True)
    except Exception as ex:
        raise QuarteiraoImportErro(
            "Não foi possível abrir o arquivo Excel. Verifique se é um .xlsx válido."
        ) from ex

    try:
        ws = wb.active
        linhas_iter = ws.iter_rows(values_only=True)
        try:
            cabecalho_bruto = next(linhas_iter)
        except StopIteration as ex:
            raise QuarteiraoImportErro("Planilha vazia.") from ex

        headers_norm = [normalizar_texto(_limpar_celula(h)) for h in cabecalho_bruto]

        col_bairro = None
        col_quarteirao = None
        col_percurso = None
        cols_rua: list[tuple[int, int]] = []  # (numero_rua, indice_coluna)

        for idx, h in enumerate(headers_norm):
            if h in ("bairro", "localidade") and col_bairro is None:
                col_bairro = idx
            elif h in ("quarteirao", "quadra", "q") and col_quarteirao is None:
                col_quarteirao = idx
            elif h in ("percurso fixo", "percurso_fixo", "rua sem saida", "sem saida"):
                col_percurso = idx
            else:
                m = re.match(r"^rua\s*(\d+)$", h)
                if m:
                    cols_rua.append((int(m.group(1)), idx))

        cols_rua.sort(key=lambda x: x[0])

        if col_bairro is None:
            raise QuarteiraoImportErro(
                "A planilha precisa ter a coluna 'Bairro'."
            )
        if col_quarteirao is None:
            raise QuarteiraoImportErro(
                "A planilha precisa ter a coluna 'Quarteirão'."
            )
        if not cols_rua:
            raise QuarteiraoImportErro(
                "A planilha precisa ter colunas de rua ('Rua 1', 'Rua 2', ...)."
            )

        # Carrega bairros e quarteirões já existentes para montar a prévia
        bairros_existentes = {
            normalizar_texto(b["nome"]): b for b in bairro_service.listar_todos()
        }
        quarteiroes_existentes: set[tuple[int, str]] = set()
        with db_session() as conn:
            for r in conn.execute(
                "SELECT DISTINCT bairro_id, quarteirao FROM quarteirao_rua"
            ).fetchall():
                quarteiroes_existentes.add((int(r["bairro_id"]), str(r["quarteirao"])))

        registros: list[dict] = []
        linhas_problema: list[tuple[int, str]] = []
        bairros_novos: dict[str, str] = {}
        novos = 0
        atualizados = 0

        for num_linha, row in enumerate(linhas_iter, start=2):
            if row is None or all(_limpar_celula(v) == "" for v in row):
                continue

            bairro_nome = (
                _limpar_celula(row[col_bairro])
                if col_bairro < len(row)
                else ""
            )
            quarteirao = (
                _limpar_celula(row[col_quarteirao])
                if col_quarteirao < len(row)
                else ""
            )

            if not bairro_nome:
                linhas_problema.append((num_linha, "Bairro vazio"))
                continue
            if not quarteirao:
                linhas_problema.append((num_linha, "Quarteirão vazio"))
                continue

            ruas_linha: list[str] = []
            ruas_vistas: set[str] = set()
            for _, c_idx in cols_rua:
                if c_idx >= len(row):
                    continue
                val_rua = _limpar_celula(row[c_idx])
                if normalizar_texto(val_rua) in VALORES_VAZIOS:
                    continue
                norm = normalizar_texto(val_rua)
                if norm not in ruas_vistas:
                    ruas_vistas.add(norm)
                    ruas_linha.append(val_rua)

            if not ruas_linha:
                linhas_problema.append(
                    (num_linha, f"Quarteirão {quarteirao} sem nenhuma rua válida")
                )
                continue

            percurso_fixo = False
            if col_percurso is not None and col_percurso < len(row):
                percurso_fixo = (
                    normalizar_texto(_limpar_celula(row[col_percurso]))
                    in VALORES_VERDADEIROS
                )

            b_norm = normalizar_texto(bairro_nome)
            b_existente = bairros_existentes.get(b_norm)
            if b_existente is not None:
                b_id = int(b_existente["id"])
                if (b_id, quarteirao) in quarteiroes_existentes:
                    atualizados += 1
                else:
                    novos += 1
            else:
                b_id = None
                bairros_novos.setdefault(b_norm, bairro_nome)
                novos += 1

            registros.append(
                {
                    "linha": num_linha,
                    "bairro_nome": bairro_nome,
                    "bairro_norm": b_norm,
                    "bairro_id": b_id,
                    "quarteirao": quarteirao,
                    "ruas": ruas_linha,
                    "percurso_fixo": percurso_fixo,
                }
            )
    finally:
        wb.close()

    return {
        "registros": registros,
        "quarteiroes_novos": novos,
        "quarteiroes_atualizados": atualizados,
        "bairros_novos": sorted(bairros_novos.values(), key=str.lower),
        "linhas_problema": linhas_problema,
    }


def importar_quarteiroes(
    preview: dict, criar_bairros_novos: bool = False
) -> dict:
    """Grava no banco os quarteirões lidos na prévia (atualizando sem duplicar)."""
    registros: list[dict] = preview.get("registros") or []
    bairros_map = {
        normalizar_texto(b["nome"]): int(b["id"])
        for b in bairro_service.listar_todos()
    }

    bairros_criados: list[str] = []
    quarteiroes_salvos = 0
    ruas_salvas = 0
    ignorados_sem_bairro = 0
    agora = datetime.now().isoformat()

    with db_session(commit=True) as conn:
        cur = conn.cursor()
        for reg in registros:
            b_norm = reg["bairro_norm"]
            b_id = bairros_map.get(b_norm)
            if b_id is None:
                if not criar_bairros_novos:
                    ignorados_sem_bairro += 1
                    continue
                cur.execute(
                    "INSERT INTO bairro (nome, ativo, criado_em) VALUES (?, 1, ?)",
                    (reg["bairro_nome"], agora),
                )
                b_id = int(cur.lastrowid)
                bairros_map[b_norm] = b_id
                bairros_criados.append(reg["bairro_nome"])

            q = str(reg["quarteirao"]).strip()
            percurso = 1 if reg.get("percurso_fixo") else 0

            # Substitui o conjunto de ruas do quarteirão mantendo unicidade e ordem
            cur.execute(
                "DELETE FROM quarteirao_rua WHERE bairro_id=? AND quarteirao=?",
                (b_id, q),
            )
            for idx_ordem, rua in enumerate(reg["ruas"], start=1):
                cur.execute(
                    "INSERT INTO quarteirao_rua "
                    "(bairro_id, quarteirao, rua, rua_norm, ordem, percurso_fixo, criado_em, atualizado_em) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        b_id,
                        q,
                        rua,
                        normalizar_texto(rua),
                        idx_ordem,
                        percurso,
                        agora,
                        agora,
                    ),
                )
                ruas_salvas += 1
            quarteiroes_salvos += 1

    return {
        "quarteiroes_salvos": quarteiroes_salvos,
        "ruas_salvas": ruas_salvas,
        "bairros_criados": sorted(bairros_criados, key=str.lower),
        "ignorados_sem_bairro": ignorados_sem_bairro,
    }


def caminho_ruas_iniciais() -> Path:
    """Retorna o caminho da fonte JSON legível de referência no repositório."""
    return Path(__file__).resolve().parent.parent / "assets" / "ruas_iniciais.json"


def carregar_dados_iniciais(caminho: str | Path | None = None) -> dict:
    """Insere/atualiza os quarteirões iniciais sem duplicar.

    Se `caminho` for informado, lê o JSON indicado. Caso contrário, lê
    `app/assets/ruas_iniciais.json` se existir em disco (ex.: desenvolvimento)
    e faz fallback para a estrutura Python embutida (`RUAS_INICIAIS`, usada no APK).
    """
    if caminho is not None:
        caminho_norm = normalizar_caminho_picker(str(caminho))
        arq = Path(caminho_norm) if caminho_norm else Path(caminho)
        if not arq.is_file():
            raise QuarteiraoImportErro(
                "Arquivo de dados iniciais não encontrado."
            )
        dados = json.loads(arq.read_text(encoding="utf-8"))
        if not isinstance(dados, list):
            raise QuarteiraoImportErro("Formato inválido no arquivo de ruas iniciais.")
    else:
        arq_ref = caminho_ruas_iniciais()
        if arq_ref.is_file():
            dados = json.loads(arq_ref.read_text(encoding="utf-8"))
            if not isinstance(dados, list):
                dados = list(RUAS_INICIAIS)
        else:
            dados = list(RUAS_INICIAIS)

    registros: list[dict] = []
    bairros_alvo: set[str] = set()
    for idx, item in enumerate(dados, start=1):
        if not isinstance(item, dict):
            continue
        bairro_nome = str(item.get("bairro") or "").strip()
        quarteirao = _limpar_celula(item.get("quarteirao"))
        ruas_brutas = item.get("ruas")
        if not bairro_nome or not quarteirao or not isinstance(ruas_brutas, list):
            continue

        bairros_alvo.add(normalizar_texto(bairro_nome))
        ruas_unicas: list[str] = []
        vistas: set[str] = set()
        for r in ruas_brutas:
            limpa = _limpar_celula(r)
            norm = normalizar_texto(limpa)
            if norm in VALORES_VAZIOS or norm in vistas:
                continue
            vistas.add(norm)
            ruas_unicas.append(limpa)

        if not ruas_unicas:
            continue

        registros.append(
            {
                "linha": idx,
                "bairro_nome": bairro_nome,
                "bairro_norm": normalizar_texto(bairro_nome),
                "quarteirao": quarteirao,
                "ruas": ruas_unicas,
                "percurso_fixo": bool(item.get("percurso_fixo", False)),
            }
        )

    def _contar_base_bairros() -> tuple[int, int]:
        ids = [
            int(b["id"])
            for b in bairro_service.listar_todos()
            if normalizar_texto(b["nome"]) in bairros_alvo
        ]
        if not ids:
            return 0, 0
        placeholders = ",".join("?" for _ in ids)
        with db_session() as conn:
            q_cnt = conn.execute(
                f"SELECT COUNT(DISTINCT bairro_id || ':' || quarteirao) "
                f"FROM quarteirao_rua WHERE bairro_id IN ({placeholders})",
                ids,
            ).fetchone()[0]
            r_cnt = conn.execute(
                f"SELECT COUNT(*) FROM quarteirao_rua "
                f"WHERE bairro_id IN ({placeholders})",
                ids,
            ).fetchone()[0]
        return int(q_cnt), int(r_cnt)

    q_antes, r_antes = _contar_base_bairros()
    res = importar_quarteiroes({"registros": registros}, criar_bairros_novos=True)
    q_depois, r_depois = _contar_base_bairros()

    q_novos = max(0, q_depois - q_antes)
    r_novas = max(0, r_depois - r_antes)
    return {
        "quarteiroes_carregados": res["quarteiroes_salvos"],
        "ruas_salvas": res["ruas_salvas"],
        "bairros_criados": res["bairros_criados"],
        "quarteiroes_novos": q_novos,
        "ruas_novas": r_novas,
        "total_quarteiroes_base": q_depois,
        "total_ruas_base": r_depois,
        "alterado": q_novos > 0 or r_novas > 0,
    }
