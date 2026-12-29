from datetime import date
from typing import Callable
import flet as ft

from app.components.tema import (
    ALTURA_TOQUE_MIN,
    FONT_CORPO,
    FONT_KPI,
    FONT_LEGENDA,
    FONT_SECAO,
    PADDING_TELA,
    RAIO_BOTAO,
    RAIO_CARD,
    RAIO_CHIP,
    SP_LG,
    SP_MD,
    SP_SM,
    SP_XS,
    fmt_num,
    resolver_theme_mode,
    tema_escuro_ativo,
    tokens,
)
from app.utils.datas import escolher_data, para_br

TIPOS_EVENTO: list[tuple[str, str]] = [
    ("feriado", "Feriado"),
    ("ferias", "Férias"),
    ("atestado", "Atestado"),
    ("reuniao", "Reunião"),
    ("capacitacao", "Capacitação"),
    ("folga", "Folga"),
    ("chuva", "Chuva"),
    ("deslocamento", "Deslocamento"),
    ("mudanca_atividade", "Mudança de Atividade"),
    ("compensacao", "Compensação de Hora-Extra"),
    ("resgate_vacinacao", "Resgate de Vacinação Antirrábica"),
    ("outro", "Outro"),
]

LABEL_TIPO_EVENTO: dict[str, str] = dict(TIPOS_EVENTO)

# Mapeamento semântico de eventos para os 4 tons da paleta (sem arco-íris)
TOM_TIPO_EVENTO: dict[str, str] = {
    "feriado": "danger",
    "atestado": "danger",
    "chuva": "warning",
    "deslocamento": "warning",
    "mudanca_atividade": "warning",
    "ferias": "primary",
    "folga": "primary",
    "compensacao": "primary",
    "reuniao": "neutro",
    "capacitacao": "neutro",
    "resgate_vacinacao": "primary",
    "outro": "neutro",
}

ICONES_TIPO_EVENTO: dict[str, str] = {
    "feriado": ft.Icons.EVENT,
    "ferias": ft.Icons.BEACH_ACCESS,
    "atestado": ft.Icons.SICK,
    "reuniao": ft.Icons.GROUPS,
    "capacitacao": ft.Icons.SCHOOL,
    "folga": ft.Icons.WEEKEND,
    "chuva": ft.Icons.CLOUD,
    "deslocamento": ft.Icons.DIRECTIONS_CAR,
    "mudanca_atividade": ft.Icons.SWAP_HORIZ,
    "compensacao": ft.Icons.SCHEDULE,
    "resgate_vacinacao": ft.Icons.VACCINES,
    "outro": ft.Icons.MORE_HORIZ,
}


def cor_do_tom(page: ft.Page, tom: str) -> str:
    """Resolve um tom semântico ('primary', 'success', 'warning', 'danger', 'neutro')."""
    t = tokens(page)
    mapa = {
        "primary": t.primary,
        "success": t.success,
        "warning": t.warning,
        "danger": t.danger,
        "neutro": t.text_muted,
    }
    return mapa.get(tom, t.primary)


def par_suave_do_tom(page: ft.Page, tom: str) -> tuple[str, str]:
    """Retorna (fundo_suave, texto_alto_contraste) para chips e badges."""
    t = tokens(page)
    mapa = {
        "primary": (t.primary_soft, t.primary_on_soft),
        "success": (t.success_soft, t.success_on_soft),
        "warning": (t.warning_soft, t.warning_on_soft),
        "danger": (t.danger_soft, t.danger_on_soft),
        "neutro": (t.neutral_soft, t.neutral_on_soft),
    }
    return mapa.get(tom, (t.neutral_soft, t.neutral_on_soft))


def cor_fundo_card(page: ft.Page, nivel: str = "principal") -> str:
    """Cor de fundo adaptada ao tema atual ('principal' ou 'item')."""
    t = tokens(page)
    return t.surface if nivel == "principal" else t.surface_alt


def cor_fundo_item(page: ft.Page) -> str:
    """Cor de fundo para itens internos de listas, adaptada ao tema."""
    return tokens(page).surface_alt


def container_tela(
    page: ft.Page,
    controls: list[ft.Control],
    spacing: int = SP_MD,
) -> ft.Column:
    """Container rolável padrão de tela com padding 16 e fundo do tema."""
    return ft.Column(
        scroll=ft.ScrollMode.AUTO,
        expand=True,
        spacing=0,
        controls=[
            ft.Container(
                padding=PADDING_TELA,
                content=ft.Column(controls=controls, spacing=spacing),
            )
        ],
    )


def subtitulo_tela(page: ft.Page, texto: str) -> ft.Text:
    """Linha de contexto no topo da tela (o título fica na AppBar)."""
    return ft.Text(
        texto,
        size=FONT_CORPO,
        color=tokens(page).text_muted,
    )


def titulo_secao(page: ft.Page, texto: str) -> ft.Text:
    """Título de seção padronizado (16 semibold)."""
    return ft.Text(
        texto,
        size=FONT_SECAO,
        weight=ft.FontWeight.W_600,
        color=tokens(page).text,
    )


def texto_legenda(page: ft.Page, texto: str) -> ft.Text:
    """Texto secundário/legenda (12) com contraste >= 4.5:1."""
    return ft.Text(
        texto,
        size=FONT_LEGENDA,
        color=tokens(page).text_muted,
    )


def divisor(page: ft.Page) -> ft.Divider:
    return ft.Divider(height=1, thickness=1, color=tokens(page).border)


def card(
    page: ft.Page,
    conteudo: ft.Control,
    cor_fundo: str | None = None,
    padding: int = SP_LG,
    expand: bool = False,
) -> ft.Container:
    """Card padrão: superfície limpa, raio 12, borda sutil de 1px sem sombra pesada."""
    t = tokens(page)
    return ft.Container(
        content=conteudo,
        padding=padding,
        bgcolor=cor_fundo or t.surface,
        border_radius=RAIO_CARD,
        border=ft.Border.all(1, t.border),
        expand=expand,
    )


def kpi(
    page: ft.Page,
    titulo: str,
    valor: str,
    subtitulo: str = "",
    cor: str | None = None,
    icone: str | None = None,
    tom: str = "primary",
    expand: bool = True,
) -> ft.Container:
    """Card de indicador com número em 32 semibold, ocupando largura disponível."""
    t = tokens(page)
    cor_destaque = cor if cor is not None else cor_do_tom(page, tom)

    linha_topo: list[ft.Control] = [
        ft.Text(
            titulo,
            size=FONT_LEGENDA,
            color=t.text_muted,
            weight=ft.FontWeight.W_500,
        ),
    ]
    if icone:
        linha_topo.append(ft.Icon(icone, size=18, color=cor_destaque))

    conteudo: list[ft.Control] = [
        ft.Row(linha_topo, alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
        ft.Text(
            valor,
            size=FONT_KPI,
            weight=ft.FontWeight.W_600,
            color=cor_destaque,
        ),
    ]
    if subtitulo:
        conteudo.append(
            ft.Text(subtitulo, size=FONT_LEGENDA, color=t.text_muted)
        )

    return card(
        page,
        ft.Column(conteudo, spacing=SP_XS),
        padding=SP_MD,
        expand=expand,
    )


def botao_primario(
    page: ft.Page,
    texto: str,
    on_click,
    icone: str | None = None,
    expand: bool = False,
) -> ft.Button:
    """Botão de ação principal: cor primária preenchida e alvo >= 48dp."""
    t = tokens(page)
    return ft.Button(
        texto,
        icon=icone,
        on_click=on_click,
        height=ALTURA_TOQUE_MIN,
        expand=expand,
        style=ft.ButtonStyle(
            bgcolor=t.primary,
            color=t.on_primary,
            shape=ft.RoundedRectangleBorder(radius=RAIO_BOTAO),
            padding=ft.Padding.symmetric(horizontal=SP_LG, vertical=SP_MD),
            text_style=ft.TextStyle(
                size=FONT_CORPO, weight=ft.FontWeight.W_600
            ),
        ),
    )


def botao_secundario(
    page: ft.Page,
    texto: str,
    on_click,
    icone: str | None = None,
    perigo: bool = False,
    expand: bool = False,
) -> ft.OutlinedButton:
    """Botão secundário: contorno neutro (ou perigo) e alvo >= 48dp."""
    t = tokens(page)
    cor_texto = t.danger if perigo else t.text
    cor_borda = t.danger if perigo else t.border
    return ft.OutlinedButton(
        texto,
        icon=icone,
        on_click=on_click,
        height=ALTURA_TOQUE_MIN,
        expand=expand,
        style=ft.ButtonStyle(
            color=cor_texto,
            bgcolor=t.surface,
            side=ft.BorderSide(1, cor_borda),
            shape=ft.RoundedRectangleBorder(radius=RAIO_BOTAO),
            padding=ft.Padding.symmetric(horizontal=SP_LG, vertical=SP_MD),
            text_style=ft.TextStyle(
                size=FONT_CORPO, weight=ft.FontWeight.W_500
            ),
        ),
    )


def botao_icone(
    page: ft.Page,
    icone: str,
    on_click,
    tooltip: str = "",
    tom: str = "neutro",
) -> ft.IconButton:
    """Botão de ícone com área de toque mínima de 48x48dp."""
    t = tokens(page)
    cor = t.danger if tom == "danger" else (
        t.primary if tom == "primary" else t.text_muted
    )
    return ft.IconButton(
        icon=icone,
        icon_color=cor,
        icon_size=22,
        tooltip=tooltip or None,
        on_click=on_click,
        width=ALTURA_TOQUE_MIN,
        height=ALTURA_TOQUE_MIN,
    )


def chip_status(
    page: ft.Page,
    texto: str,
    tom: str = "neutro",
    icone: str | None = None,
) -> ft.Container:
    """Chip de status com fundo suave e texto de alto contraste."""
    fundo, cor_txt = par_suave_do_tom(page, tom)
    controles: list[ft.Control] = []
    if icone:
        controles.append(ft.Icon(icone, size=14, color=cor_txt))
    controles.append(
        ft.Text(
            texto,
            size=FONT_LEGENDA,
            color=cor_txt,
            weight=ft.FontWeight.W_600,
        )
    )
    return ft.Container(
        content=ft.Row(controles, spacing=SP_XS, tight=True),
        padding=ft.Padding.symmetric(horizontal=10, vertical=SP_XS),
        bgcolor=fundo,
        border_radius=RAIO_CHIP,
    )


def chip_tipo_evento(tipo: str, page: ft.Page | None = None) -> ft.Control:
    """Chip de evento usando fundo suave e alto contraste."""
    icone = ICONES_TIPO_EVENTO.get(tipo, ft.Icons.CIRCLE)
    label = LABEL_TIPO_EVENTO.get(tipo, tipo.capitalize())
    tom = TOM_TIPO_EVENTO.get(tipo, "neutro")
    if page is not None:
        return chip_status(page, label, tom=tom, icone=icone)
    # Fallback sem page (modo claro padrão)
    from app.components.tema import PALETA_CLARA

    mapa = {
        "primary": (PALETA_CLARA.primary_soft, PALETA_CLARA.primary_on_soft),
        "warning": (PALETA_CLARA.warning_soft, PALETA_CLARA.warning_on_soft),
        "danger": (PALETA_CLARA.danger_soft, PALETA_CLARA.danger_on_soft),
        "neutro": (PALETA_CLARA.neutral_soft, PALETA_CLARA.neutral_on_soft),
    }
    fundo, cor_txt = mapa.get(tom, (PALETA_CLARA.neutral_soft, PALETA_CLARA.neutral_on_soft))
    return ft.Container(
        content=ft.Row(
            [
                ft.Icon(icone, size=14, color=cor_txt),
                ft.Text(label, size=FONT_LEGENDA, color=cor_txt, weight=ft.FontWeight.W_600),
            ],
            spacing=SP_XS,
            tight=True,
        ),
        padding=ft.Padding.symmetric(horizontal=10, vertical=SP_XS),
        bgcolor=fundo,
        border_radius=RAIO_CHIP,
    )


def barra_progresso(
    percentual: float,
    page: ft.Page | None = None,
    titulo: str | None = None,
    tom: str = "primary",
) -> ft.Control:
    """Barra de progresso com trilho claro, preenchimento primário e % ao lado do título."""
    pct = max(0.0, min(1.0, percentual / 100))
    pct_txt = f"{fmt_num(percentual, casas=1)}%"
    if page is not None:
        t = tokens(page)
        cor_barra = cor_do_tom(page, tom)
        cor_trilho = t.track
        cor_titulo = t.text
    else:
        from app.components.tema import PALETA_CLARA

        cor_barra = PALETA_CLARA.primary
        cor_trilho = PALETA_CLARA.track
        cor_titulo = PALETA_CLARA.text

    controles: list[ft.Control] = []
    if titulo is not None:
        controles.append(
            ft.Row(
                [
                    ft.Text(
                        titulo,
                        size=FONT_CORPO,
                        weight=ft.FontWeight.W_600,
                        color=cor_titulo,
                    ),
                    ft.Text(
                        pct_txt,
                        size=FONT_CORPO,
                        weight=ft.FontWeight.W_600,
                        color=cor_barra,
                    ),
                ],
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            )
        )
    else:
        controles.append(
            ft.Row(
                [
                    ft.Text(
                        pct_txt,
                        size=FONT_CORPO,
                        weight=ft.FontWeight.W_600,
                        color=cor_barra,
                    )
                ],
                alignment=ft.MainAxisAlignment.END,
            )
        )

    controles.append(
        ft.ProgressBar(
            value=pct,
            color=cor_barra,
            bgcolor=cor_trilho,
            height=8,
            border_radius=4,
        )
    )
    return ft.Column(controles, spacing=SP_SM)


def item_lista(
    page: ft.Page,
    conteudo: ft.Control,
    acoes: list[ft.Control] | None = None,
    cor_borda_esq: str | None = None,
    on_click=None,
) -> ft.Container:
    """Item padronizado de lista com borda sutil de 1px e área de ações."""
    t = tokens(page)
    elementos: list[ft.Control] = []
    if cor_borda_esq:
        elementos.append(
            ft.Container(
                width=4,
                height=44,
                bgcolor=cor_borda_esq,
                border_radius=2,
            )
        )
    elementos.append(ft.Container(content=conteudo, expand=True))
    if acoes:
        elementos.append(ft.Row(acoes, spacing=0))

    return ft.Container(
        on_click=on_click,
        padding=ft.Padding.symmetric(horizontal=SP_MD, vertical=SP_SM),
        bgcolor=t.surface_alt,
        border_radius=RAIO_BOTAO,
        border=ft.Border.all(1, t.border),
        content=ft.Row(
            controls=elementos,
            spacing=SP_SM,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
    )


def confirmar_exclusao(
    page: ft.Page,
    titulo: str,
    mensagem: str,
    ao_confirmar: Callable[[], None],
    label_confirmar: str = "Excluir",
) -> None:
    """Diálogo padronizado de confirmação antes de ações destrutivas."""
    t = tokens(page)

    def _confirmar(ev) -> None:
        page.pop_dialog()
        ao_confirmar()

    dialog = ft.AlertDialog(
        title=ft.Text(titulo, size=FONT_SECAO, weight=ft.FontWeight.W_600),
        content=ft.Text(mensagem, size=FONT_CORPO, color=t.text_muted),
        actions=[
            ft.TextButton(
                "Cancelar",
                height=ALTURA_TOQUE_MIN,
                on_click=lambda ev: page.pop_dialog(),
            ),
            ft.Button(
                label_confirmar,
                height=ALTURA_TOQUE_MIN,
                on_click=_confirmar,
                style=ft.ButtonStyle(
                    bgcolor=t.danger,
                    color="#FFFFFF",
                    shape=ft.RoundedRectangleBorder(radius=RAIO_BOTAO),
                ),
            ),
        ],
    )
    page.show_dialog(dialog)


def snack(
    page: ft.Page,
    mensagem: str,
    cor: str | None = None,
    tom: str | None = None,
) -> None:
    """Mostra um SnackBar padronizado respeitando a paleta de contraste."""
    t = tokens(page)
    if tom is not None:
        bgcolor = cor_do_tom(page, tom)
    elif cor is not None:
        cor_str = str(cor).lower()
        if "red" in cor_str:
            bgcolor = t.danger
        elif "orange" in cor_str or "amber" in cor_str:
            bgcolor = t.warning
        else:
            bgcolor = t.primary
    else:
        bgcolor = t.primary

    cor_texto = t.on_primary if bgcolor == t.primary else "#FFFFFF"
    page.show_dialog(
        ft.SnackBar(
            content=ft.Text(mensagem, color=cor_texto, size=FONT_CORPO),
            bgcolor=bgcolor,
            duration=2500,
        )
    )


def campo_data_picker(
    page: ft.Page,
    valor_inicial: date,
    label: str = "Data (DD/MM/AAAA)",
    tooltip: str = "Escolher data",
) -> tuple[ft.TextField, ft.Row]:
    """Cria um TextField de data somente-leitura com botão de calendário >= 48dp."""
    campo = ft.TextField(
        label=label,
        value=para_br(valor_inicial),
        read_only=True,
        expand=True,
    )

    def abrir(e):
        def ao_escolher(d: date):
            campo.value = para_br(d)
            page.update()

        escolher_data(page, ao_escolher)

    linha = ft.Row(
        [
            campo,
            botao_icone(
                page,
                ft.Icons.CALENDAR_MONTH,
                abrir,
                tooltip=tooltip,
                tom="primary",
            ),
        ],
        spacing=SP_XS,
    )
    return campo, linha
