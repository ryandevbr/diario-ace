from datetime import date, datetime
import flet as ft

from app.components.tema import (
    ALTURA_TOQUE_MIN,
    FONT_CORPO,
    FONT_LEGENDA,
    FONT_SECAO,
    PADDING_TELA,
    SP_MD,
    SP_SM,
    tokens,
)
from app.components.ui import (
    botao_icone,
    botao_primario,
    card,
    chip_status,
    confirmar_exclusao,
    divisor,
    item_lista,
    snack,
    subtitulo_tela,
    texto_legenda,
    titulo_secao,
)
from app.services import bairro_service, boletim_service, config_service
from app.utils.datas import para_br

OPCOES_QUANTIDADE = [
    ft.dropdown.Option(key=str(i), text=str(i)) for i in range(0, 21)
]
OPCOES_GRAMAS = [
    ft.dropdown.Option(key=f"{i/2:.1f}", text=f"{i/2:.1f}".replace(".", ","))
    for i in range(0, 101)
]
TIPOS_IMOVEL = [
    ft.dropdown.Option(key="R", text="Residencial"),
    ft.dropdown.Option(key="C", text="Comércio"),
    ft.dropdown.Option(key="TB", text="Terreno Baldio"),
    ft.dropdown.Option(key="O", text="Outro"),
]
VISITA = [
    ft.dropdown.Option(key="N", text="Normal"),
    ft.dropdown.Option(key="R", text="Recuperado"),
]
PENDENCIA = [
    ft.dropdown.Option(key="", text="Nenhuma"),
    ft.dropdown.Option(key="F", text="Fechado"),
    ft.dropdown.Option(key="R", text="Recusado"),
]
SIM_NAO = [
    ft.dropdown.Option(key="S", text="Sim"),
    ft.dropdown.Option(key="N", text="Não"),
]
LARVICIDAS = [
    ft.dropdown.Option(key=t, text=t) for t in ["A", "B", "C", "D", "Outro"]
]


def build(page: ft.Page) -> ft.Control:
    conteudo = ft.Column(scroll=ft.ScrollMode.AUTO, expand=True, spacing=0, controls=[])
    hoje = date.today()

    estado: dict = {
        "boletim_id": None,
        "bairro_nome": "",
        "ciclo": f"05/{hoje.year}",
        "imoveis": [],
    }

    def montar() -> None:
        bairros = bairro_service.listar_ativos()
        bairro_salvo_str = config_service.obter("ultimo_bairro_boletim")
        bairro_salvo_id = (
            int(bairro_salvo_str)
            if bairro_salvo_str
            else (bairros[0]["id"] if bairros else None)
        )

        if estado["boletim_id"] is None:
            _renderizar_cabecalho(bairros, bairro_salvo_id)
        else:
            _renderizar_lista()

    def _renderizar_cabecalho(bairros: list[dict], bairro_padrao: int | None) -> None:
        campo_bairro = ft.Dropdown(
            label="Localidade (Bairro)",
            options=[
                ft.dropdown.Option(key=str(b["id"]), text=b["nome"])
                for b in bairros
            ],
            value=str(bairro_padrao) if bairro_padrao else None,
        )
        campo_ciclo = ft.TextField(
            label="Ciclo/Ano",
            value=estado["ciclo"],
            hint_text=f"Ex.: 05/{hoje.year}",
        )
        dropdown_concluido = ft.Dropdown(
            label="Houve quarteirão concluído?",
            options=SIM_NAO,
            value="N",
        )

        def iniciar_dia(e) -> None:
            if not campo_bairro.value:
                snack(page, "Selecione um bairro.", tom="danger")
                return

            b_id = int(campo_bairro.value)
            config_service.definir("ultimo_bairro_boletim", str(b_id))

            estado["ciclo"] = (campo_ciclo.value or f"05/{hoje.year}").strip()
            estado["boletim_id"] = boletim_service.obter_ou_criar_boletim(
                hoje, b_id, estado["ciclo"], dropdown_concluido.value
            )
            estado["bairro_nome"] = next(
                (b["nome"] for b in bairros if b["id"] == b_id), ""
            )
            estado["imoveis"] = boletim_service.listar_imoveis(
                estado["boletim_id"]
            )
            montar()
            page.update()

        conteudo.controls = [
            ft.Container(
                padding=PADDING_TELA,
                content=ft.Column(
                    [
                        subtitulo_tela(page, f"Data: {para_br(hoje)}"),
                        card(
                            page,
                            ft.Column(
                                [
                                    titulo_secao(page, "Iniciar boletim do dia"),
                                    campo_bairro,
                                    campo_ciclo,
                                    dropdown_concluido,
                                    ft.Row(
                                        [
                                            botao_primario(
                                                page,
                                                "Iniciar boletim",
                                                on_click=iniciar_dia,
                                                icone=ft.Icons.PLAY_ARROW,
                                                expand=True,
                                            ),
                                        ]
                                    ),
                                ],
                                spacing=SP_MD,
                            ),
                        ),
                    ],
                    spacing=SP_MD,
                ),
            )
        ]

    def _renderizar_lista() -> None:
        t = tokens(page)
        imoveis = estado["imoveis"]
        total_imoveis = len(imoveis)
        folha_atual = (total_imoveis // 17) + 1
        posicao_folha = (total_imoveis % 17) + 1

        header_card = card(
            page,
            ft.Row(
                [
                    ft.Column(
                        [
                            ft.Text(
                                estado["bairro_nome"],
                                size=FONT_SECAO,
                                weight=ft.FontWeight.W_600,
                                color=t.text,
                            ),
                            texto_legenda(
                                page,
                                f"{para_br(hoje)} · Ciclo {estado['ciclo']}",
                            ),
                        ],
                        spacing=2,
                        expand=True,
                    ),
                    chip_status(
                        page,
                        f"Folha {folha_atual} · {posicao_folha}/17",
                        tom="warning",
                    ),
                ],
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            padding=SP_MD,
        )

        lista_imoveis = ft.Column(spacing=SP_SM)
        for idx, imv in enumerate(imoveis):
            rotulo = f"{idx + 1}. {imv['rua']}, {imv['numero']} ({imv['tipo_imovel']})"

            def pedir_exclusao(e, i_id=imv["id"], desc=rotulo) -> None:
                def _excluir() -> None:
                    boletim_service.remover_imovel(i_id)
                    estado["imoveis"] = boletim_service.listar_imoveis(
                        estado["boletim_id"]
                    )
                    snack(page, "Imóvel removido do boletim.", tom="warning")
                    montar()
                    page.update()

                confirmar_exclusao(
                    page,
                    "Excluir imóvel?",
                    desc,
                    _excluir,
                )

            lista_imoveis.controls.append(
                item_lista(
                    page,
                    conteudo=ft.Text(rotulo, size=FONT_CORPO, color=t.text),
                    acoes=[
                        botao_icone(
                            page,
                            ft.Icons.DELETE_OUTLINE,
                            pedir_exclusao,
                            tooltip="Excluir imóvel",
                            tom="danger",
                        )
                    ],
                )
            )

        if not imoveis:
            lista_imoveis.controls.append(
                ft.Text(
                    "Nenhum imóvel registrado ainda.",
                    size=FONT_CORPO,
                    color=t.text_muted,
                )
            )

        conteudo.controls = [
            ft.Container(
                padding=PADDING_TELA,
                content=ft.Column(
                    [
                        ft.Row(
                            [
                                botao_icone(
                                    page,
                                    ft.Icons.ARROW_BACK,
                                    lambda e: _voltar_menu(),
                                    tooltip="Trocar localidade",
                                    tom="neutro",
                                ),
                                titulo_secao(page, "Boletim em andamento"),
                            ],
                            spacing=SP_SM,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        ),
                        header_card,
                        ft.Row(
                            [
                                botao_primario(
                                    page,
                                    "Registrar novo imóvel",
                                    icone=ft.Icons.ADD_LOCATION_ALT_OUTLINED,
                                    on_click=lambda e: _abrir_formulario(
                                        imoveis[-1] if imoveis else None
                                    ),
                                    expand=True,
                                ),
                            ]
                        ),
                        card(page, lista_imoveis),
                    ],
                    spacing=SP_MD,
                ),
            )
        ]

    def _voltar_menu() -> None:
        estado["boletim_id"] = None
        montar()
        page.update()

    def _abrir_formulario(ultimo_imovel=None) -> None:
        t = tokens(page)
        q_padrao = ultimo_imovel["quarteirao"] if ultimo_imovel else ""
        l_padrao = ultimo_imovel["lado"] if ultimo_imovel else ""
        r_padrao = ultimo_imovel["rua"] if ultimo_imovel else ""

        c_quarteirao = ft.TextField(label="Quarteirão", value=q_padrao, width=100)
        c_lado = ft.TextField(label="Lado", value=l_padrao, width=80)
        c_rua = ft.TextField(label="Logradouro", value=r_padrao, expand=True)
        c_numero = ft.TextField(label="Número", width=100)
        c_seq = ft.TextField(label="Seq", width=80)
        c_comp = ft.TextField(label="Complemento", expand=True)
        dd_tipo = ft.Dropdown(label="Tipo", options=TIPOS_IMOVEL, value="R", width=150)

        c_hora = ft.TextField(
            label="Hora", value=datetime.now().strftime("%H:%M"), width=100
        )
        dd_visita = ft.Dropdown(
            label="Visita", options=VISITA, value="N", width=130
        )
        dd_pend = ft.Dropdown(
            label="Pendência", options=PENDENCIA, value="", width=130
        )

        dd_a1 = ft.Dropdown(label="A1", options=OPCOES_QUANTIDADE, value="0", width=72)
        dd_a2 = ft.Dropdown(label="A2", options=OPCOES_QUANTIDADE, value="0", width=72)
        dd_b = ft.Dropdown(label="B", options=OPCOES_QUANTIDADE, value="0", width=72)
        dd_c = ft.Dropdown(label="C", options=OPCOES_QUANTIDADE, value="0", width=72)
        dd_d1 = ft.Dropdown(label="D1", options=OPCOES_QUANTIDADE, value="0", width=72)
        dd_d2 = ft.Dropdown(label="D2", options=OPCOES_QUANTIDADE, value="0", width=72)
        dd_e = ft.Dropdown(label="E", options=OPCOES_QUANTIDADE, value="0", width=72)

        c_am_ini = ft.TextField(label="Amostra ini", width=110)
        c_am_fim = ft.TextField(label="Amostra fim", width=110)
        c_tubitos = ft.Dropdown(
            label="Tubitos", options=OPCOES_QUANTIDADE, value="0", width=100
        )
        c_dep_elim = ft.Dropdown(
            label="Dep. eliminados",
            options=OPCOES_QUANTIDADE,
            value="0",
            width=130,
        )
        dd_imovel_trat = ft.Dropdown(
            label="Imóvel tratado?", options=SIM_NAO, value="N", width=130
        )

        dd_larv_tipo = ft.Dropdown(
            label="Larvicida", options=LARVICIDAS, value="B", width=120
        )
        dd_larv_gramas = ft.Dropdown(
            label="Gramas", options=OPCOES_GRAMAS, value="0.0", width=100
        )
        dd_larv_deps = ft.Dropdown(
            label="Deps tratados",
            options=OPCOES_QUANTIDADE,
            value="0",
            width=130,
        )

        c_obs = ft.TextField(label="Observações", multiline=True)

        def salvar_imovel(ev) -> None:
            dados = {
                "quarteirao": c_quarteirao.value,
                "lado": c_lado.value,
                "rua": c_rua.value,
                "numero": c_numero.value,
                "sequencia": c_seq.value,
                "complemento": c_comp.value,
                "tipo_imovel": dd_tipo.value,
                "hora_entrada": c_hora.value,
                "tipo_visita": dd_visita.value,
                "pendencia": dd_pend.value,
                "dep_a1": int(dd_a1.value),
                "dep_a2": int(dd_a2.value),
                "dep_b": int(dd_b.value),
                "dep_c": int(dd_c.value),
                "dep_d1": int(dd_d1.value),
                "dep_d2": int(dd_d2.value),
                "dep_e": int(dd_e.value),
                "amostra_inicio": c_am_ini.value,
                "amostra_fim": c_am_fim.value,
                "amostra_tubitos": int(c_tubitos.value),
                "dep_eliminados": int(c_dep_elim.value),
                "imovel_tratado": dd_imovel_trat.value,
                "larvicida_tipo": dd_larv_tipo.value,
                "larvicida_gramas": float(dd_larv_gramas.value),
                "larvicida_dep_tratados": int(dd_larv_deps.value),
                "observacoes": c_obs.value,
            }
            boletim_service.adicionar_imovel(estado["boletim_id"], dados)
            estado["imoveis"] = boletim_service.listar_imoveis(
                estado["boletim_id"]
            )
            page.pop_dialog()
            snack(page, "Imóvel registrado com sucesso.")
            montar()
            page.update()

        form_content = ft.Column(
            [
                ft.Text(
                    "Endereço",
                    size=FONT_CORPO,
                    weight=ft.FontWeight.W_600,
                    color=t.primary,
                ),
                ft.Row([c_quarteirao, c_lado, c_numero, c_seq], wrap=True, spacing=SP_SM),
                ft.Row([c_rua, c_comp], spacing=SP_SM),
                ft.Row([dd_tipo, c_hora, dd_visita, dd_pend], wrap=True, spacing=SP_SM),
                divisor(page),
                ft.Text(
                    "Depósitos inspecionados",
                    size=FONT_CORPO,
                    weight=ft.FontWeight.W_600,
                    color=t.primary,
                ),
                ft.Row(
                    [dd_a1, dd_a2, dd_b, dd_c, dd_d1, dd_d2, dd_e],
                    wrap=True,
                    spacing=SP_SM,
                ),
                divisor(page),
                ft.Text(
                    "Coleta e tratamento",
                    size=FONT_CORPO,
                    weight=ft.FontWeight.W_600,
                    color=t.primary,
                ),
                ft.Row(
                    [c_am_ini, c_am_fim, c_tubitos, c_dep_elim, dd_imovel_trat],
                    wrap=True,
                    spacing=SP_SM,
                ),
                ft.Row(
                    [dd_larv_tipo, dd_larv_gramas, dd_larv_deps],
                    wrap=True,
                    spacing=SP_SM,
                ),
                divisor(page),
                c_obs,
            ],
            spacing=SP_MD,
            scroll=ft.ScrollMode.AUTO,
        )

        dialog = ft.AlertDialog(
            title=ft.Text(
                f"Registrar imóvel (Folha {(len(estado['imoveis']) // 17) + 1})"
            ),
            content=ft.Container(content=form_content, width=560, height=480),
            actions=[
                ft.TextButton(
                    "Cancelar",
                    height=ALTURA_TOQUE_MIN,
                    on_click=lambda ev: page.pop_dialog(),
                ),
                botao_primario(page, "Salvar", on_click=salvar_imovel),
            ],
        )
        page.show_dialog(dialog)

    montar()
    return conteudo
