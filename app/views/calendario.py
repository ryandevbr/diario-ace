from datetime import date
import flet as ft

from app.components.tema import (
    ALTURA_TOQUE_MIN,
    FONT_CORPO,
    FONT_LEGENDA,
    SP_MD,
    SP_SM,
    fmt_duracao,
    tokens,
)
from app.components.ui import (
    LABEL_TIPO_EVENTO,
    TIPOS_EVENTO,
    TOM_TIPO_EVENTO,
    botao_icone,
    botao_primario,
    campo_data_picker,
    card,
    chip_tipo_evento,
    confirmar_exclusao,
    container_tela,
    cor_do_tom,
    item_lista,
    snack,
    subtitulo_tela,
    titulo_secao,
)
from app.services import banco_horas_service, evento_service, tr_service
from app.utils.datas import de_br, para_br
from app.views.documentos import abrir_formulario_documento

TIPOS_EVENTO_COM_DOC: dict[str, str] = {
    "atestado": "Atestado",
    "folga": "Folga",
    "falta": "Ocorrência",
}

FRACOES = [
    ("1.0", "Dia todo"),
    ("0.5", "Meio período"),
    ("0.25", "Um quarto do dia"),
]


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

    campo_data, linha_data = campo_data_picker(page, hoje)

    dropdown_tipo = ft.Dropdown(
        label="Tipo",
        options=[ft.dropdown.Option(key=k, text=v) for k, v in TIPOS_EVENTO],
        value="reuniao",
    )
    dropdown_fracao = ft.Dropdown(
        label="Duração",
        options=[ft.dropdown.Option(key=k, text=v) for k, v in FRACOES],
        value="0.5",
    )
    campo_obs = ft.TextField(label="Observação (opcional)")
    lista_eventos = ft.Column(spacing=SP_SM)

    def carregar_eventos() -> None:
        pal = tokens(page)
        lista_eventos.controls.clear()
        eventos = evento_service.listar_eventos_do_tr(tr)
        if not eventos:
            lista_eventos.controls.append(
                ft.Text(
                    "Nenhum evento cadastrado neste TR.",
                    size=FONT_CORPO,
                    color=pal.text_muted,
                )
            )
            return

        for ev in eventos:
            tom = TOM_TIPO_EVENTO.get(ev.tipo, "neutro")
            cor_borda = cor_do_tom(page, tom)
            data_br = para_br(ev.data)
            duracao_txt = fmt_duracao(ev.fracao)
            tipo_lbl = LABEL_TIPO_EVENTO.get(ev.tipo, ev.tipo.capitalize())

            def pedir_remocao(e, ev_id=ev.id, dt=data_br, lbl=tipo_lbl):
                def _remover() -> None:
                    evento_service.remover_evento(ev_id)
                    snack(page, "Evento removido.", tom="warning")
                    carregar_eventos()
                    page.update()

                confirmar_exclusao(
                    page,
                    "Excluir evento?",
                    f"{dt} — {lbl}.",
                    _remover,
                )

            detalhes: list[ft.Control] = [
                ft.Row(
                    [
                        ft.Text(
                            data_br,
                            weight=ft.FontWeight.W_600,
                            size=FONT_CORPO,
                            color=pal.text,
                        ),
                        chip_tipo_evento(ev.tipo, page=page),
                    ],
                    spacing=SP_SM,
                    wrap=True,
                ),
                ft.Text(
                    duracao_txt,
                    size=FONT_LEGENDA,
                    color=pal.text_muted,
                ),
            ]
            if ev.observacao:
                detalhes.append(
                    ft.Text(
                        ev.observacao,
                        size=FONT_LEGENDA,
                        color=pal.text_muted,
                    )
                )

            lista_eventos.controls.append(
                item_lista(
                    page,
                    conteudo=ft.Column(detalhes, spacing=2),
                    cor_borda_esq=cor_borda,
                    acoes=[
                        botao_icone(
                            page,
                            ft.Icons.DELETE_OUTLINE,
                            pedir_remocao,
                            tooltip="Excluir evento",
                            tom="danger",
                        )
                    ],
                )
            )

    def salvar(e) -> None:
        try:
            d = de_br(campo_data.value)
        except ValueError:
            snack(
                page,
                "Data inválida. Use o formato DD/MM/AAAA.",
                tom="danger",
            )
            return

        try:
            fracao = float(dropdown_fracao.value)
        except (TypeError, ValueError):
            fracao = 1.0

        obs = (campo_obs.value or "").strip() or None
        tipo_ev = dropdown_tipo.value
        evento_id = evento_service.adicionar_evento(d, tipo_ev, fracao, obs)

        if tipo_ev == "compensacao":
            _sugerir_lancamento_bh(page, d, fracao, obs)
            campo_obs.value = ""
            carregar_eventos()
            page.update()
            return

        snack(page, f"Evento salvo em {para_br(d)}.")
        campo_obs.value = ""
        carregar_eventos()
        if tipo_ev in TIPOS_EVENTO_COM_DOC:
            _sugerir_anexar_documento(
                page,
                evento_id=evento_id,
                data_ev=d,
                tipo_doc=TIPOS_EVENTO_COM_DOC[tipo_ev],
            )
        page.update()

    carregar_eventos()

    return container_tela(
        page,
        [
            subtitulo_tela(
                page,
                f"TR {tr.numero} · {para_br(tr.data_inicio)} a {para_br(tr.data_fim)}",
            ),
            card(
                page,
                ft.Column(
                    [
                        titulo_secao(page, "Novo evento"),
                        linha_data,
                        dropdown_tipo,
                        dropdown_fracao,
                        campo_obs,
                        ft.Row(
                            [
                                botao_primario(
                                    page,
                                    "Adicionar evento",
                                    on_click=salvar,
                                    icone=ft.Icons.EVENT_AVAILABLE,
                                    expand=True,
                                ),
                            ]
                        ),
                    ],
                    spacing=SP_MD,
                ),
            ),
            card(
                page,
                ft.Column(
                    [
                        titulo_secao(page, "Eventos do TR"),
                        lista_eventos,
                    ],
                    spacing=SP_MD,
                ),
            ),
        ],
    )


def _sugerir_lancamento_bh(
    page: ft.Page,
    d: date,
    fracao: float,
    obs: str | None,
) -> None:
    """Depois de registrar um evento de compensação, sugere lançar no BH."""
    horas = fracao * 8.0

    def confirmar(ev):
        page.pop_dialog()
        try:
            banco_horas_service.adicionar(
                d,
                horas,
                "compensacao",
                obs or "Folga referente ao banco de horas",
            )
            atualizar_hdr = getattr(page, "_atualizar_header_bh", None)
            if callable(atualizar_hdr):
                atualizar_hdr()
            snack(
                page,
                f"Lançado no BH: −{banco_horas_service.formatar_horas(horas)}.",
            )
            page.update()
        except Exception as ex:
            snack(page, f"Erro ao lançar no BH: {ex}", tom="danger")

    dialog = ft.AlertDialog(
        title=ft.Text("Lançar no banco de horas?"),
        content=ft.Text(
            f"Esse evento representa −{banco_horas_service.formatar_horas(horas)} "
            f"({fmt_duracao(fracao).lower()}) de compensação. "
            "Deseja lançar também no banco de horas?",
            size=FONT_CORPO,
        ),
        actions=[
            ft.TextButton(
                "Não",
                height=ALTURA_TOQUE_MIN,
                on_click=lambda ev: page.pop_dialog(),
            ),
            botao_primario(page, "Sim, lançar", on_click=confirmar),
        ],
    )
    page.show_dialog(dialog)


def _sugerir_anexar_documento(
    page: ft.Page,
    evento_id: int,
    data_ev: date,
    tipo_doc: str,
) -> None:
    """Após salvar folga/atestado/falta, oferece anexar foto de documento vinculada ao evento."""

    def abrir_anexo(ev):
        page.pop_dialog()
        abrir_formulario_documento(
            page,
            tipo_inicial=tipo_doc,
            data_inicial=data_ev,
            evento_inicial_id=evento_id,
        )

    dialog = ft.AlertDialog(
        title=ft.Text("Anexar documento?"),
        content=ft.Text(
            "Evento salvo! Deseja anexar a foto do comprovante "
            f"({tipo_doc.lower()}) vinculada a este evento?",
            size=FONT_CORPO,
        ),
        actions=[
            ft.TextButton(
                "Agora não",
                height=ALTURA_TOQUE_MIN,
                on_click=lambda ev: page.pop_dialog(),
            ),
            botao_primario(page, "Anexar foto", on_click=abrir_anexo),
        ],
    )
    page.show_dialog(dialog)
