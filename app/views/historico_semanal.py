from datetime import date
import flet as ft

from app.components.fluxo_producao import abrir_fluxo_producao
from app.components.formularios import resumo_contadores_texto
from app.components.tema import (
    FONT_CORPO,
    FONT_LEGENDA,
    SP_XS,
    fmt_num,
    plural,
    tokens,
)
from app.components.ui import (
    botao_icone,
    confirmar_exclusao,
    item_lista,
    snack,
)
from app.services import producao_service
from app.utils.datas import para_br


def criar_item_producao(
    page: ft.Page,
    p: dict,
    bairros_map: dict[int, str],
    recarregar,
) -> ft.Control:
    """Cria o item de um lançamento diário no Histórico."""
    t = tokens(page)
    bairro_nome = (
        bairros_map.get(p["bairro_id"]) if p.get("bairro_id") else None
    )
    atividade = p.get("atividade")
    data_br = para_br(date.fromisoformat(p["data"]))

    def abrir_edicao(e) -> None:
        abrir_fluxo_producao(
            page,
            registro_edicao=p,
            on_saved=lambda: (recarregar(), page.update()),
        )

    def abrir_confirmacao(e) -> None:
        def _excluir() -> None:
            producao_service.remover_producao(p["id"])
            snack(page, f"Lançamento de {data_br} removido.", tom="warning")
            recarregar()
            page.update()

        confirmar_exclusao(
            page,
            "Excluir lançamento?",
            f"Produção de {data_br} — {plural(p['quantidade'], 'imóvel', 'imóveis')}.",
            _excluir,
        )

    obs_txt = (p.get("observacao") or "").strip()
    detalhes: list[ft.Control] = [
        ft.Text(
            f"{data_br} · {plural(p['quantidade'], 'imóvel', 'imóveis')}",
            size=FONT_CORPO,
            weight=ft.FontWeight.W_600,
            color=t.text,
        ),
        ft.Text(
            f"{bairro_nome or '—'} · {atividade or '—'}",
            size=FONT_LEGENDA,
            color=t.text_muted,
        ),
    ]
    contadores = resumo_contadores_texto(
        p, producao_service.eficiencia_simples, page=page
    )
    if isinstance(contadores, ft.Text):
        detalhes.append(contadores)
    if obs_txt:
        detalhes.append(ft.Text(obs_txt, size=FONT_LEGENDA, color=t.text_muted))

    return item_lista(
        page,
        conteudo=ft.Column(detalhes, spacing=2),
        acoes=[
            botao_icone(
                page,
                ft.Icons.EDIT_OUTLINED,
                abrir_edicao,
                tooltip="Editar lançamento",
                tom="neutro",
            ),
            botao_icone(
                page,
                ft.Icons.DELETE_OUTLINE,
                abrir_confirmacao,
                tooltip="Excluir lançamento",
                tom="danger",
            ),
        ],
    )


def _iso_semana(d_str: str) -> tuple[int, int]:
    """Retorna (ano_iso, numero_semana)."""
    d = date.fromisoformat(d_str)
    iso = d.isocalendar()
    return iso[0], iso[1]


def montar_visao_semanal(
    page: ft.Page,
    producoes: list[dict],
    bairros_map: dict[int, str],
    lista_widget: ft.Column,
) -> None:
    """Agrupa produções por semana ISO e adiciona cards semanais em lista_widget."""
    t = tokens(page)
    semanas: dict[tuple[int, int], list[dict]] = {}
    for p in producoes:
        chave = _iso_semana(p["data"])
        semanas.setdefault(chave, []).append(p)

    for chave in sorted(semanas.keys(), reverse=True):
        itens = sorted(semanas[chave], key=lambda x: x["data"])
        total = sum(i["quantidade"] for i in itens)
        fechados = sum(i.get("fechados", 0) or 0 for i in itens)
        resgatados = sum(i.get("resgatados", 0) or 0 for i in itens)
        recusados = sum(i.get("recusados", 0) or 0 for i in itens)
        dias_uteis = sum(1 for i in itens if i["quantidade"] > 0)

        efic = producao_service.eficiencia_simples(total, fechados, recusados)

        bairros_da_semana = sorted(
            {
                bairros_map.get(i.get("bairro_id"), "—")
                for i in itens
                if i.get("bairro_id")
            }
        )
        atividades_da_semana = sorted(
            {i.get("atividade") for i in itens if i.get("atividade")}
        )

        primeira = min(i["data"] for i in itens)
        ultima = max(i["data"] for i in itens)
        ano, num = chave
        titulo = (
            f"Semana {num:02d}/{ano} · "
            f"{para_br(date.fromisoformat(primeira))} a "
            f"{para_br(date.fromisoformat(ultima))}"
        )

        linhas_extras: list[ft.Control] = []
        if bairros_da_semana:
            linhas_extras.append(
                ft.Text(
                    "Bairros: " + ", ".join(bairros_da_semana),
                    size=FONT_LEGENDA,
                    color=t.text_muted,
                )
            )
        if atividades_da_semana:
            linhas_extras.append(
                ft.Text(
                    "Atividades: " + ", ".join(atividades_da_semana),
                    size=FONT_LEGENDA,
                    color=t.text_muted,
                )
            )
        if fechados or resgatados or recusados:
            linhas_extras.append(
                ft.Text(
                    f"Fechados: {fechados} · Resgatados: {resgatados} · "
                    f"Recusados: {recusados} · Eficiência: {fmt_num(efic, casas=0)}%",
                    size=FONT_LEGENDA,
                    color=t.text_muted,
                )
            )

        lista_widget.controls.append(
            item_lista(
                page,
                conteudo=ft.Column(
                    [
                        ft.Text(
                            titulo,
                            weight=ft.FontWeight.W_600,
                            size=FONT_CORPO,
                            color=t.text,
                        ),
                        ft.Text(
                            f"{plural(total, 'imóvel', 'imóveis')} em {plural(dias_uteis, 'dia', 'dias')} de produção",
                            size=FONT_CORPO,
                            color=t.text,
                        ),
                        *linhas_extras,
                    ],
                    spacing=SP_XS,
                ),
            )
        )
