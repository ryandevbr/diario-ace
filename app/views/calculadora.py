import flet as ft

from app.components.tema import (
    FONT_KPI,
    FONT_LEGENDA,
    FONT_SECAO,
    SP_MD,
    SP_SM,
    fmt_num,
    tokens,
)
from app.components.ui import (
    botao_primario,
    card,
    container_tela,
    divisor,
    snack,
    subtitulo_tela,
    texto_legenda,
    titulo_secao,
)
from app.services import calculadora_service


def build(page: ft.Page) -> ft.Control:
    t = tokens(page)

    campo_comp = ft.TextField(
        label="Comprimento (cm)", keyboard_type=ft.KeyboardType.NUMBER
    )
    campo_larg = ft.TextField(
        label="Largura (cm)", keyboard_type=ft.KeyboardType.NUMBER
    )
    campo_alt = ft.TextField(
        label="Altura (cm)", keyboard_type=ft.KeyboardType.NUMBER
    )
    campo_diam = ft.TextField(
        label="Diâmetro (cm)", keyboard_type=ft.KeyboardType.NUMBER
    )
    campo_base = ft.TextField(
        label="Base (cm)", keyboard_type=ft.KeyboardType.NUMBER
    )

    container_campos = ft.Column(spacing=SP_MD)

    texto_volume = ft.Text(
        "0 L",
        size=FONT_KPI,
        weight=ft.FontWeight.W_600,
        color=t.primary,
    )
    texto_dose = ft.Text(
        "—",
        size=FONT_SECAO,
        weight=ft.FontWeight.W_600,
        color=t.warning,
    )
    resultado_container = ft.Container(
        visible=False,
        content=card(
            page,
            ft.Column(
                [
                    texto_legenda(page, "Volume do depósito"),
                    texto_volume,
                    divisor(page),
                    texto_legenda(page, "Dose recomendada"),
                    texto_dose,
                    texto_legenda(
                        page, calculadora_service.FONTE_TABELA_DOSAGEM
                    ),
                ],
                spacing=SP_SM,
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            ),
        ),
    )

    def atualizar_campos(e=None) -> None:
        container_campos.controls.clear()
        tipo = dropdown_tipo.value

        if tipo == "retangular":
            container_campos.controls.extend([campo_comp, campo_larg, campo_alt])
        elif tipo == "cilindrico":
            container_campos.controls.extend([campo_diam, campo_alt])
        elif tipo == "triangular":
            container_campos.controls.extend([campo_base, campo_larg, campo_alt])

        resultado_container.visible = False
        page.update()

    dropdown_tipo = ft.Dropdown(
        label="Tipo de depósito",
        options=[
            ft.dropdown.Option(key="retangular", text="Caixa retangular (tanque)"),
            ft.dropdown.Option(key="cilindrico", text="Caixa cilíndrica (tambor)"),
            ft.dropdown.Option(key="triangular", text="Depósito triangular"),
        ],
        value="retangular",
        on_select=atualizar_campos,
    )

    def calcular(e) -> None:
        try:
            tipo = dropdown_tipo.value
            if tipo == "retangular":
                c = calculadora_service.parse_medida_cm(
                    campo_comp.value, "Comprimento"
                )
                l = calculadora_service.parse_medida_cm(
                    campo_larg.value, "Largura"
                )
                h = calculadora_service.parse_medida_cm(
                    campo_alt.value, "Altura"
                )
                volume = calculadora_service.calcular_volume_retangular(c, l, h)
            elif tipo == "cilindrico":
                d = calculadora_service.parse_medida_cm(
                    campo_diam.value, "Diâmetro"
                )
                h = calculadora_service.parse_medida_cm(
                    campo_alt.value, "Altura"
                )
                volume = calculadora_service.calcular_volume_cilindrico(d, h)
            elif tipo == "triangular":
                b = calculadora_service.parse_medida_cm(
                    campo_base.value, "Base"
                )
                l = calculadora_service.parse_medida_cm(
                    campo_larg.value, "Largura"
                )
                h = calculadora_service.parse_medida_cm(
                    campo_alt.value, "Altura"
                )
                volume = calculadora_service.calcular_volume_triangular(b, l, h)
            else:
                snack(page, "Tipo de depósito inválido.", tom="danger")
                return

            texto_volume.value = f"{fmt_num(volume, casas=1)} L"
            texto_dose.value = calculadora_service.obter_dosagem(volume)
            resultado_container.visible = True
            page.update()
        except ValueError as ex:
            snack(page, str(ex), tom="danger")

    atualizar_campos()

    return container_tela(
        page,
        [
            subtitulo_tela(
                page, "Calcule o volume do depósito para obter a dosagem."
            ),
            card(
                page,
                ft.Column(
                    [
                        titulo_secao(page, "Medidas do depósito"),
                        dropdown_tipo,
                        container_campos,
                        ft.Row(
                            [
                                botao_primario(
                                    page,
                                    "Calcular volume",
                                    on_click=calcular,
                                    icone=ft.Icons.CALCULATE_OUTLINED,
                                    expand=True,
                                ),
                            ]
                        ),
                    ],
                    spacing=SP_MD,
                ),
            ),
            resultado_container,
        ],
    )
