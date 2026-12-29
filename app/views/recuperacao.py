from datetime import date
import flet as ft

from app.components.tema import (
    ALTURA_TOQUE_MIN,
    FONT_CORPO,
    FONT_LEGENDA,
    RAIO_BOTAO,
    SP_MD,
    SP_SM,
    plural,
    tokens,
)
from app.components.ui import (
    botao_icone,
    botao_primario,
    botao_secundario,
    card,
    chip_status,
    confirmar_exclusao,
    container_tela,
    par_suave_do_tom,
    snack,
    subtitulo_tela,
    texto_legenda,
    titulo_secao,
)
from app.services import pdf_service, recuperacao_service, tr_service
from app.utils.datas import para_br
from app.utils.share import compartilhar_ou_salvar_pdf, salvar_pdf_com_picker

TOM_STATUS: dict[str, str] = {
    "fechado": "danger",
    "atendida": "success",
    "abandonada": "neutro",
    "recusado": "warning",
}

LABEL_STATUS: dict[str, str] = {
    "fechado": "Fechado",
    "atendida": "Atendida",
    "abandonada": "Abandonada",
    "recusado": "Recusado",
}

LADOS = [f"Lado {i}" for i in range(1, 9)]
QUARTEIROES = [str(i) for i in range(1, 61)]

PEQUENAS_PREPOSICOES = {
    "de",
    "da",
    "do",
    "das",
    "dos",
    "e",
    "a",
    "o",
    "as",
    "os",
    "na",
    "no",
}


def capitalizar_rua(s: str) -> str:
    """Capitaliza cada palavra, exceto preposições curtas no meio."""
    palavras = s.strip().split()
    if not palavras:
        return ""
    resultado = []
    for i, p in enumerate(palavras):
        if i == 0:
            resultado.append(p.capitalize())
        elif p.lower() in PEQUENAS_PREPOSICOES:
            resultado.append(p.lower())
        else:
            resultado.append(p.capitalize())
    return " ".join(resultado)


def build(page: ft.Page) -> ft.Control:
    t = tokens(page)
    hoje = date.today()
    tr = tr_service.tr_por_data(hoje)
    if tr is None:
        return container_tela(
            page,
            [
                ft.Text(
                    "Sem TR ativo para hoje.",
                    size=FONT_CORPO,
                    color=t.text_muted,
                )
            ],
        )

    filtro_atual: dict[str, str | None] = {"status": None, "quarteirao": None}

    filtros_btns = ft.Row(spacing=SP_SM, wrap=True)
    lista = ft.Column(spacing=SP_SM, controls=[])
    resumo = texto_legenda(page, "")

    filtro_quarteirao_dd = ft.Dropdown(
        label="Filtrar por quarteirão",
        options=[ft.dropdown.Option(key="", text="Todos")],
        value="",
    )

    def on_quarteirao_change(e) -> None:
        v = filtro_quarteirao_dd.value or ""
        filtro_atual["quarteirao"] = v or None
        recarregar()

    filtro_quarteirao_dd.on_select = on_quarteirao_change

    def _filtrar_itens(todos: list[dict]) -> list[dict]:
        itens = todos
        if filtro_atual["status"]:
            itens = [
                it for it in itens if it["status"] == filtro_atual["status"]
            ]
        if filtro_atual["quarteirao"]:
            itens = [
                it
                for it in itens
                if it.get("quarteirao") == filtro_atual["quarteirao"]
            ]
        return itens

    def montar_filtros(todos: list[dict], contagem: dict[str, int]) -> None:
        pal = tokens(page)
        filtros_btns.controls.clear()
        opcoes = [
            (None, "Todas", "primary"),
            ("fechado", f"Fechadas ({contagem.get('fechado', 0)})", "danger"),
            ("atendida", f"Atendidas ({contagem.get('atendida', 0)})", "success"),
            ("abandonada", f"Abandonadas ({contagem.get('abandonada', 0)})", "neutro"),
            ("recusado", f"Recusados ({contagem.get('recusado', 0)})", "warning"),
        ]
        for valor, label, tom in opcoes:
            ativo = filtro_atual["status"] == valor
            fundo_suave, cor_texto_suave = par_suave_do_tom(page, tom)
            filtros_btns.controls.append(
                ft.TextButton(
                    label,
                    height=ALTURA_TOQUE_MIN,
                    on_click=lambda e, v=valor: definir_filtro(v),
                    style=ft.ButtonStyle(
                        bgcolor=fundo_suave if ativo else pal.surface,
                        color=cor_texto_suave if ativo else pal.text_muted,
                        side=ft.BorderSide(
                            1, cor_texto_suave if ativo else pal.border
                        ),
                        shape=ft.RoundedRectangleBorder(radius=RAIO_BOTAO),
                        padding=ft.Padding.symmetric(
                            horizontal=SP_MD, vertical=SP_SM
                        ),
                        text_style=ft.TextStyle(
                            size=FONT_LEGENDA,
                            weight=ft.FontWeight.W_600 if ativo else ft.FontWeight.W_500,
                        ),
                    ),
                )
            )

        quarteiroes = sorted(
            {it.get("quarteirao") for it in todos if it.get("quarteirao")},
            key=lambda q: int(q) if str(q).isdigit() else 0,
        )
        filtro_quarteirao_dd.options = [
            ft.dropdown.Option(key="", text="Todos"),
            *[ft.dropdown.Option(key=q, text=f"Quadra {q}") for q in quarteiroes],
        ]
        if filtro_atual["quarteirao"] in quarteiroes:
            filtro_quarteirao_dd.value = filtro_atual["quarteirao"]
        else:
            filtro_atual["quarteirao"] = None
            filtro_quarteirao_dd.value = ""

    def definir_filtro(valor: str | None) -> None:
        filtro_atual["status"] = valor
        recarregar()

    def montar_resumo(contagem: dict[str, int]) -> None:
        total = sum(contagem.values())
        fech = contagem.get("fechado", 0)
        atend = contagem.get("atendida", 0)
        aband = contagem.get("abandonada", 0)
        resumo.value = (
            f"Total no TR: {plural(total, 'endereço', 'endereços')} — "
            f"{plural(fech, 'fechado', 'fechados')}, "
            f"{plural(atend, 'atendido', 'atendidos')}, "
            f"{plural(aband, 'abandonado', 'abandonados')}."
        )

    def montar_lista(itens_filtrados: list[dict]) -> None:
        pal = tokens(page)
        lista.controls.clear()
        if not itens_filtrados:
            lista.controls.append(
                ft.Text(
                    "Nenhum endereço cadastrado nesta categoria.",
                    size=FONT_CORPO,
                    color=pal.text_muted,
                )
            )
            return
        for item in itens_filtrados:
            lista.controls.append(_item_recuperacao(page, item, recarregar))

    def _itens_e_nome_pdf() -> tuple[list[dict], str]:
        todos = recuperacao_service.listar_por_tr(tr.id, None)
        itens = _filtrar_itens(todos)
        partes = []
        if filtro_atual["status"]:
            partes.append(filtro_atual["status"])
        if filtro_atual["quarteirao"]:
            partes.append(f"q{filtro_atual['quarteirao']}")
        sufixo = f"_{'_'.join(partes)}" if partes else ""
        nome = f"recuperacao_TR{tr.numero}{sufixo}_{date.today().isoformat()}.pdf"
        return itens, nome

    async def exportar_pdf(e) -> None:
        try:
            itens, nome = _itens_e_nome_pdf()
            await salvar_pdf_com_picker(
                page,
                nome,
                lambda caminho: pdf_service.exportar_recuperacao_pdf(
                    caminho, tr, itens
                ),
            )
        except Exception as ex:
            snack(page, f"Erro ao gerar PDF: {ex}", tom="danger")

    async def compartilhar_pdf(e) -> None:
        try:
            itens, nome = _itens_e_nome_pdf()
            await compartilhar_ou_salvar_pdf(
                page,
                nome,
                f"Recuperação TR {tr.numero}",
                lambda caminho: pdf_service.exportar_recuperacao_pdf(
                    caminho, tr, itens
                ),
            )
        except Exception as ex:
            snack(page, f"Erro ao compartilhar: {ex}", tom="danger")

    def recarregar() -> None:
        todos = recuperacao_service.listar_por_tr(tr.id, None)
        contagem: dict[str, int] = {}
        for it in todos:
            st = it["status"]
            contagem[st] = contagem.get(st, 0) + 1

        montar_resumo(contagem)
        montar_filtros(todos, contagem)
        montar_lista(_filtrar_itens(todos))
        page.update()

    form_quarteirao_dd = ft.Dropdown(
        label="Quarteirão",
        options=[ft.dropdown.Option(key=q, text=q) for q in QUARTEIROES],
        value="1",
        expand=True,
    )
    form_lado_dd = ft.Dropdown(
        label="Lado",
        options=[ft.dropdown.Option(key=l, text=l) for l in LADOS],
        value="Lado 1",
        expand=True,
    )
    campo_rua = ft.TextField(label="Rua (ex.: Guanabara)")
    campo_numero = ft.TextField(label="Número (ex.: 130A, 130/1)")
    campo_obs = ft.TextField(label="Observação (opcional)")

    def salvar(e) -> None:
        rua = (campo_rua.value or "").strip()
        numero = (campo_numero.value or "").strip()
        if not rua or not numero:
            snack(page, "Rua e número são obrigatórios.", tom="danger")
            return
        rua = capitalizar_rua(rua)

        recuperacao_service.adicionar(
            tr.id,
            form_quarteirao_dd.value or "",
            form_lado_dd.value or "",
            rua,
            numero,
            (campo_obs.value or "").strip() or None,
        )
        campo_rua.value = ""
        campo_numero.value = ""
        campo_obs.value = ""
        snack(page, "Endereço adicionado à lista de recuperação.")
        recarregar()

    form = card(
        page,
        ft.Column(
            [
                titulo_secao(page, "Adicionar endereço"),
                ft.Row([form_quarteirao_dd, form_lado_dd], spacing=SP_SM),
                campo_rua,
                campo_numero,
                campo_obs,
                ft.Row(
                    [
                        botao_primario(
                            page,
                            "Adicionar à lista",
                            on_click=salvar,
                            icone=ft.Icons.ADD_LOCATION_ALT_OUTLINED,
                            expand=True,
                        ),
                    ]
                ),
            ],
            spacing=SP_MD,
        ),
    )

    recarregar()

    return container_tela(
        page,
        [
            subtitulo_tela(
                page,
                f"TR {tr.numero} · {para_br(tr.data_inicio)} a {para_br(tr.data_fim)}",
            ),
            resumo,
            ft.Row(
                [
                    botao_secundario(
                        page,
                        "Exportar PDF",
                        on_click=exportar_pdf,
                        icone=ft.Icons.PICTURE_AS_PDF_OUTLINED,
                        expand=True,
                    ),
                    botao_secundario(
                        page,
                        "Compartilhar",
                        on_click=compartilhar_pdf,
                        icone=ft.Icons.SHARE_OUTLINED,
                        expand=True,
                    ),
                ],
                spacing=SP_SM,
            ),
            form,
            card(
                page,
                ft.Column(
                    [
                        titulo_secao(page, "Filtrar endereços"),
                        filtros_btns,
                        filtro_quarteirao_dd,
                    ],
                    spacing=SP_MD,
                ),
            ),
            lista,
        ],
    )


def _item_recuperacao(page: ft.Page, item: dict, recarregar) -> ft.Control:
    t = tokens(page)
    status = item["status"]
    tom = TOM_STATUS.get(status, "neutro")

    partes_rua = [item["rua"], item["numero"]]
    endereco = ", ".join(p for p in partes_rua if p)

    local = []
    if item.get("quarteirao"):
        local.append(f"Quarteirão {item['quarteirao']}")
    if item.get("lado"):
        local.append(item["lado"])
    local_txt = " · ".join(local)

    def mudar_status(novo: str) -> None:
        recuperacao_service.atualizar_status(item["id"], novo)
        snack(page, f"Marcado como {LABEL_STATUS[novo].lower()}.")
        recarregar()

    def excluir(e) -> None:
        def _remover() -> None:
            recuperacao_service.remover(item["id"])
            snack(page, "Endereço removido.", tom="warning")
            recarregar()

        confirmar_exclusao(
            page,
            "Excluir endereço?",
            endereco,
            _remover,
        )

    def botao_status(valor: str, label: str, icone: str) -> ft.TextButton:
        ativo = valor == status
        tom_btn = TOM_STATUS.get(valor, "neutro")
        fundo_suave, cor_txt_suave = par_suave_do_tom(page, tom_btn)
        return ft.TextButton(
            label,
            icon=icone,
            height=ALTURA_TOQUE_MIN,
            on_click=lambda e, v=valor: mudar_status(v),
            style=ft.ButtonStyle(
                bgcolor=fundo_suave if ativo else t.surface_alt,
                color=cor_txt_suave if ativo else t.text_muted,
                side=ft.BorderSide(
                    1, cor_txt_suave if ativo else t.border
                ),
                shape=ft.RoundedRectangleBorder(radius=RAIO_BOTAO),
                padding=ft.Padding.symmetric(horizontal=SP_MD, vertical=SP_SM),
                text_style=ft.TextStyle(
                    size=FONT_LEGENDA,
                    weight=ft.FontWeight.W_600 if ativo else ft.FontWeight.W_500,
                ),
            ),
        )

    detalhes: list[ft.Control] = [
        ft.Text(
            endereco,
            weight=ft.FontWeight.W_600,
            size=FONT_CORPO,
            color=t.text,
        )
    ]
    if local_txt:
        detalhes.append(
            ft.Text(local_txt, size=FONT_LEGENDA, color=t.text_muted)
        )
    if item.get("observacao"):
        detalhes.append(
            ft.Text(
                item["observacao"], size=FONT_LEGENDA, color=t.text_muted
            )
        )

    return card(
        page,
        ft.Column(
            [
                ft.Row(
                    [
                        ft.Column(detalhes, spacing=2, expand=True),
                        chip_status(page, LABEL_STATUS[status], tom=tom),
                        botao_icone(
                            page,
                            ft.Icons.DELETE_OUTLINE,
                            excluir,
                            tooltip="Excluir endereço",
                            tom="danger",
                        ),
                    ],
                    spacing=SP_SM,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                ft.Row(
                    [
                        botao_status("fechado", "Fechada", ft.Icons.LOCK_OUTLINE),
                        botao_status(
                            "atendida",
                            "Atendida",
                            ft.Icons.CHECK_CIRCLE_OUTLINE,
                        ),
                        botao_status("abandonada", "Abandonada", ft.Icons.BLOCK),
                        botao_status(
                            "recusado", "Recusado", ft.Icons.DO_NOT_DISTURB
                        ),
                    ],
                    spacing=SP_SM,
                    wrap=True,
                ),
            ],
            spacing=SP_SM,
        ),
        padding=SP_MD,
    )
