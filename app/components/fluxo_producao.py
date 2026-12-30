import calendar
from datetime import date, timedelta
import logging
import os
import sys
import traceback
from typing import Any, Callable
import flet as ft

from app.components.cadastro_recuperacao import (
    perguntar_cadastro_recuperacao,
)
from app.components.tema import (
    ALTURA_TOQUE_MIN,
    FONT_CORPO,
    FONT_LEGENDA,
    FONT_SECAO,
    FONT_TITULO,
    PADDING_TELA,
    RAIO_BOTAO,
    RAIO_CARD,
    SP_LG,
    SP_MD,
    SP_SM,
    SP_XS,
    plural,
    tokens,
)
from app.components.ui import (
    botao_icone,
    botao_primario,
    botao_secundario,
    card,
    chip_status,
    divisor,
    snack,
)
from app.services import (
    atividade_service,
    bairro_service,
    config_service,
    producao_service,
    recuperacao_service,
    tr_service,
)
from app.utils.datas import para_br
from app.utils.share import compartilhar_arquivo

logger = logging.getLogger(__name__)

MESES_NOME = (
    "",
    "Janeiro",
    "Fevereiro",
    "Março",
    "Abril",
    "Maio",
    "Junho",
    "Julho",
    "Agosto",
    "Setembro",
    "Outubro",
    "Novembro",
    "Dezembro",
)
CABECALHO_SEMANA = ("D", "S", "T", "Q", "Q", "S", "S")
TITULOS_ETAPA = {
    1: "Escolher data",
    2: "Escolher bairro",
    3: "Escolher atividade",
    4: "Informar números",
}
ALTURA_ITEM_LISTA = 56


def normalizar_entrada_numerica(texto: str) -> str:
    """Remove zeros à esquerda durante a digitação (ex.: '05' -> '5', '00' -> '0')."""
    if texto.isdigit() and len(texto) > 1:
        return texto.lstrip("0") or "0"
    return texto


def ordenar_bairros_por_uso(
    bairros: list[dict], recentes: list[int]
) -> list[dict]:
    """Ordena bairros: usados mais recentemente primeiro, depois alfabético."""
    ordem_rec = {b_id: idx for idx, b_id in enumerate(recentes)}
    return sorted(
        bairros,
        key=lambda b: (
            0 if b["id"] in ordem_rec else 1,
            ordem_rec.get(b["id"], 0),
            (b.get("nome") or "").lower(),
        ),
    )


def ordenar_atividades_por_uso(
    atividades: list[str], recentes: list[str]
) -> list[str]:
    """Ordena atividades: mais usada recentemente primeiro, mantendo a ordem padrão nas demais."""
    ordem_rec = {a.lower(): idx for idx, a in enumerate(recentes)}
    ordem_padrao = {a.lower(): idx for idx, a in enumerate(atividades)}
    return sorted(
        atividades,
        key=lambda a: (
            0 if a.lower() in ordem_rec else 1,
            ordem_rec.get(a.lower(), 0),
            ordem_padrao.get(a.lower(), 999),
        ),
    )


async def _abrir_croqui_modal(
    page: ft.Page, bairro_nome: str, croqui_path: str
) -> None:
    """Abre o croqui (PDF ou imagem com zoom) sem sair do fluxo guiado."""
    try:
        if croqui_path.lower().endswith(".pdf"):
            if sys.platform == "win32":
                os.startfile(croqui_path)
            else:
                await compartilhar_arquivo(
                    page, croqui_path, "application/pdf", "Abrir Croqui"
                )
            return

        def fechar_img(e) -> None:
            page.pop_dialog()
            page.update()

        imagem_zoom = ft.InteractiveViewer(
            content=ft.Image(src=croqui_path, fit=ft.BoxFit.CONTAIN),
            boundary_margin=ft.Margin.all(20),
            min_scale=0.5,
            max_scale=5.0,
            expand=True,
        )
        dialog_img = ft.AlertDialog(
            content_padding=0,
            title_padding=0,
            actions_padding=0,
            inset_padding=0,
            content=ft.Container(
                bgcolor="#000000",
                expand=True,
                padding=SP_SM,
                content=ft.Column(
                    [
                        ft.Row(
                            [
                                ft.IconButton(
                                    icon=ft.Icons.CLOSE,
                                    icon_color="#FFFFFF",
                                    width=ALTURA_TOQUE_MIN,
                                    height=ALTURA_TOQUE_MIN,
                                    on_click=fechar_img,
                                ),
                                ft.Text(
                                    f"Croqui — {bairro_nome}",
                                    size=FONT_SECAO,
                                    weight=ft.FontWeight.W_600,
                                    color="#FFFFFF",
                                ),
                            ],
                            spacing=SP_SM,
                        ),
                        imagem_zoom,
                    ],
                    expand=True,
                ),
            ),
        )
        page.show_dialog(dialog_img)
        page.update()
    except Exception as ex:
        tb = traceback.format_exc()
        print(tb, file=sys.stderr, flush=True)
        logger.exception("Erro ao abrir croqui: %s", ex)
        snack(page, f"Erro ao abrir croqui: {ex}", tom="danger")


class FluxoProducaoController:
    """Controla estado, navegação, validações e renderização do fluxo em 4 etapas."""

    def __init__(
        self,
        page: ft.Page,
        on_saved: Callable[[], None] | None = None,
        data_inicial: date | None = None,
        registro_edicao: dict[str, Any] | None = None,
        hoje_ref: date | None = None,
    ) -> None:
        self.page = page
        self.on_saved = on_saved
        self.hoje = hoje_ref or date.today()
        self.registro_edicao = registro_edicao
        self.somente_edicao = registro_edicao is not None

        if registro_edicao is not None:
            dt = date.fromisoformat(registro_edicao["data"])
            b_id = registro_edicao.get("bairro_id")
            b_info = bairro_service.buscar_por_id(b_id) if b_id else None
            self.data_selecionada: date | None = dt
            self.bairro_id: int | None = b_id
            self.bairro_nome: str = b_info["nome"] if b_info else "Sem bairro"
            self.atividade: str | None = (
                registro_edicao.get("atividade") or "Tratamento"
            )
            self.etapa_inicial = 4
            self.etapa = 4
            self.existente: dict[str, Any] | None = dict(registro_edicao)
            self.numeros = {
                "quantidade": str(int(registro_edicao.get("quantidade", 0) or 0)),
                "fechados": str(int(registro_edicao.get("fechados", 0) or 0)),
                "resgatados": str(int(registro_edicao.get("resgatados", 0) or 0)),
                "recusados": str(int(registro_edicao.get("recusados", 0) or 0)),
                "observacao": registro_edicao.get("observacao") or "",
            }
            self._snapshot_inicial = dict(self.numeros)
        elif data_inicial is not None:
            self.data_selecionada = data_inicial
            self.bairro_id = None
            self.bairro_nome = ""
            self.atividade = None
            self.etapa_inicial = 2
            self.etapa = 2
            self.existente = None
            self.numeros = self._numeros_vazios()
            self._snapshot_inicial = dict(self.numeros)
        else:
            self.data_selecionada = None
            self.bairro_id = None
            self.bairro_nome = ""
            self.atividade = None
            self.etapa_inicial = 1
            self.etapa = 1
            self.existente = None
            self.numeros = self._numeros_vazios()
            self._snapshot_inicial = dict(self.numeros)

        ref_mes = self.data_selecionada or self.hoje
        self.mes_visivel_ano = ref_mes.year
        self.mes_visivel_mes = ref_mes.month
        self.filtro_bairro = ""
        self.erro_etapa4 = ""

        self._campos_etapa4: dict[str, ft.TextField] = {}
        self._raiz_container = ft.Container(expand=True)
        self.dialog: ft.AlertDialog | None = None

    @staticmethod
    def _numeros_vazios() -> dict[str, str]:
        return {
            "quantidade": "0",
            "fechados": "0",
            "resgatados": "0",
            "recusados": "0",
            "observacao": "",
        }

    def _sincronizar_campos_etapa4(self) -> None:
        for chave, campo in self._campos_etapa4.items():
            self.numeros[chave] = campo.value or ""

    def tem_alteracao_pendente(self) -> bool:
        self._sincronizar_campos_etapa4()
        if self.somente_edicao:
            return self.numeros != self._snapshot_inicial
        if self.etapa > self.etapa_inicial:
            return True
        if self.etapa == 4 and self.numeros != self._snapshot_inicial:
            return True
        return False

    def resumo_escolhas(self) -> str:
        partes: list[str] = []
        if self.data_selecionada is not None:
            partes.append(para_br(self.data_selecionada))
        if self.bairro_nome:
            partes.append(self.bairro_nome)
        if self.atividade:
            partes.append(self.atividade)
        return " · ".join(partes)

    def escolher_data(self, d: date) -> bool:
        if d > self.hoje:
            snack(
                self.page,
                "Não é possível lançar produção em data futura.",
                tom="warning",
            )
            return False
        tr = tr_service.tr_por_data(d)
        if tr is None:
            snack(
                self.page,
                f"Nenhum TR cadastrado para {para_br(d)}.",
                tom="danger",
            )
            return False
        self.data_selecionada = d
        self.mes_visivel_ano = d.year
        self.mes_visivel_mes = d.month
        self.etapa = 2
        self._renderizar()
        return True

    def escolher_bairro(self, bairro: dict) -> None:
        self.bairro_id = int(bairro["id"])
        self.bairro_nome = str(bairro["nome"])
        self.etapa = 3
        self._renderizar()

    def escolher_atividade(self, ativ: str) -> None:
        self.atividade = ativ
        self.erro_etapa4 = ""
        if self.data_selecionada is not None:
            self.existente = producao_service.buscar_por_chave(
                self.data_selecionada, self.bairro_id, self.atividade
            )
        else:
            self.existente = None

        if self.existente is not None:
            self.numeros = {
                "quantidade": str(int(self.existente.get("quantidade", 0) or 0)),
                "fechados": str(int(self.existente.get("fechados", 0) or 0)),
                "resgatados": str(int(self.existente.get("resgatados", 0) or 0)),
                "recusados": str(int(self.existente.get("recusados", 0) or 0)),
                "observacao": self.existente.get("observacao") or "",
            }
        else:
            self.numeros = self._numeros_vazios()
        self._snapshot_inicial = dict(self.numeros)
        self.etapa = 4
        self._renderizar()

    def voltar(self) -> None:
        if self.somente_edicao or self.etapa <= 1:
            self.pedir_fechar()
            return
        if self.etapa == 4:
            self._sincronizar_campos_etapa4()
            self.erro_etapa4 = ""
        self.etapa -= 1
        self._renderizar()

    def _fechar_agora(self) -> None:
        try:
            self.page.pop_dialog()
            self.page.update()
        except Exception:
            pass

    def pedir_fechar(self) -> None:
        if not self.tem_alteracao_pendente():
            self._fechar_agora()
            return

        t = tokens(self.page)

        def confirmar_descarte(ev) -> None:
            self.page.pop_dialog()  # fecha confirmação
            self._fechar_agora()  # fecha fluxo

        dialog_conf = ft.AlertDialog(
            title=ft.Text(
                "Descartar lançamento?",
                size=FONT_SECAO,
                weight=ft.FontWeight.W_600,
            ),
            content=ft.Text(
                "As escolhas e números preenchidos ainda não foram salvos. "
                "Deseja sair mesmo assim?",
                size=FONT_CORPO,
                color=t.text_muted,
            ),
            actions=[
                ft.TextButton(
                    "Continuar editando",
                    height=ALTURA_TOQUE_MIN,
                    on_click=lambda ev: self.page.pop_dialog(),
                ),
                ft.Button(
                    "Descartar",
                    height=ALTURA_TOQUE_MIN,
                    on_click=confirmar_descarte,
                    style=ft.ButtonStyle(
                        bgcolor=t.danger,
                        color="#FFFFFF",
                        shape=ft.RoundedRectangleBorder(radius=RAIO_BOTAO),
                    ),
                ),
            ],
        )
        self.page.show_dialog(dialog_conf)

    def _ler_int_campo(self, chave: str, label: str) -> int:
        bruto = (self.numeros.get(chave) or "").strip()
        if bruto == "":
            return 0
        try:
            val = int(bruto)
        except ValueError as ex:
            raise ValueError(f"{label}: digite apenas números inteiros.") from ex
        if val < 0:
            raise ValueError(f"{label} não pode ser negativo.")
        return val

    def salvar(self) -> bool:
        self._sincronizar_campos_etapa4()
        self.erro_etapa4 = ""

        if self.data_selecionada is None:
            self.erro_etapa4 = "Selecione uma data."
            self._renderizar()
            return False

        tr = tr_service.tr_por_data(self.data_selecionada)
        if tr is None:
            self.erro_etapa4 = (
                f"Nenhum TR cadastrado para {para_br(self.data_selecionada)}."
            )
            self._renderizar()
            return False

        try:
            qtd = self._ler_int_campo("quantidade", "Imóveis trabalhados")
            fechados = self._ler_int_campo("fechados", "Fechados")
            resgatados = self._ler_int_campo("resgatados", "Resgatados")
            recusados = self._ler_int_campo("recusados", "Recusados")
            obs = (self.numeros.get("observacao") or "").strip() or None

            snapshot_anterior = (
                dict(self.existente) if self.existente is not None else None
            )

            if self.somente_edicao and self.registro_edicao is not None:
                producao_service.atualizar_producao_completa(
                    self.registro_edicao["id"],
                    qtd,
                    bairro_id=self.bairro_id,
                    atividade=self.atividade,
                    fechados=fechados,
                    resgatados=resgatados,
                    recusados=recusados,
                    observacao=obs,
                )
            else:
                producao_service.registrar_producao(
                    self.data_selecionada,
                    tr.id,
                    qtd,
                    bairro_id=self.bairro_id,
                    atividade=self.atividade,
                    fechados=fechados,
                    resgatados=resgatados,
                    recusados=recusados,
                    obs=obs,
                )
        except ValueError as ex:
            self.erro_etapa4 = str(ex)
            self._renderizar()
            return False
        except Exception as ex:
            tb = traceback.format_exc()
            print(tb, file=sys.stderr, flush=True)
            logger.exception("Erro ao salvar produção: %s", ex)
            self.erro_etapa4 = f"Erro ao salvar: {ex}"
            self._renderizar()
            return False

        if self.bairro_id is not None:
            config_service.definir("ultimo_bairro_hoje", str(self.bairro_id))

        prod_salva = producao_service.buscar_por_chave(
            self.data_selecionada, self.bairro_id, self.atividade
        )
        producao_id_salva = (
            prod_salva["id"]
            if prod_salva is not None
            else (
                self.registro_edicao["id"]
                if self.registro_edicao is not None
                else None
            )
        )

        # Calcula quantos fechados novos perguntar (em edição, só a diferença positiva)
        fechados_anteriores = (
            int(snapshot_anterior.get("fechados", 0) or 0)
            if snapshot_anterior is not None
            else 0
        )
        eh_edicao_fechados = snapshot_anterior is not None
        fechados_novos = (
            fechados - fechados_anteriores
            if eh_edicao_fechados
            else fechados
        )

        aviso_divergencia = ""
        if (
            eh_edicao_fechados
            and fechados < fechados_anteriores
            and producao_id_salva is not None
        ):
            qtd_rec_vinc = recuperacao_service.contar_por_producao(
                producao_id_salva
            )
            if qtd_rec_vinc > fechados:
                aviso_divergencia = (
                    f" · {plural(qtd_rec_vinc, 'endereço mantido', 'endereços mantidos')} na recuperação"
                )

        self._fechar_agora()
        if callable(self.on_saved):
            self.on_saved()

        resumo_salvo = (
            f"Salvo: {plural(qtd, 'imóvel', 'imóveis')} · "
            f"{self.bairro_nome or 'Sem bairro'} ({para_br(self.data_selecionada)})"
            f"{aviso_divergencia}"
        )
        self._mostrar_snackbar_com_desfazer(
            resumo_salvo,
            snapshot_anterior,
            self.data_selecionada,
            self.bairro_id,
            self.atividade,
        )

        if fechados_novos > 0:
            perguntar_cadastro_recuperacao(
                page=self.page,
                tr_id=tr.id,
                bairro_id=self.bairro_id,
                bairro_nome=self.bairro_nome,
                data_origem=self.data_selecionada,
                producao_id=producao_id_salva,
                qtd_fechados_novos=fechados_novos,
                eh_aumento_edicao=eh_edicao_fechados,
            )
        return True

    def _mostrar_snackbar_com_desfazer(
        self,
        mensagem: str,
        snapshot_anterior: dict | None,
        d: date,
        bairro_id: int | None,
        atividade: str | None,
    ) -> None:
        t = tokens(self.page)

        def ao_desfazer(ev) -> None:
            try:
                producao_service.desfazer_lancamento(
                    snapshot_anterior, d, bairro_id, atividade
                )
                if callable(self.on_saved):
                    self.on_saved()
                snack(self.page, "Lançamento desfeito.", tom="warning")
                self.page.update()
            except Exception as ex:
                tb = traceback.format_exc()
                print(tb, file=sys.stderr, flush=True)
                snack(self.page, f"Erro ao desfazer: {ex}", tom="danger")

        sb = ft.SnackBar(
            content=ft.Text(mensagem, color=t.on_primary, size=FONT_CORPO),
            bgcolor=t.primary,
            action=ft.SnackBarAction(
                label="Desfazer",
                text_color=t.on_primary,
                on_click=ao_desfazer,
            ),
            duration=5000,
        )
        self.page.show_dialog(sb)
        self.page.update()

    # ---------------- Renderização das etapas ----------------

    def _construir_header(self) -> ft.Control:
        t = tokens(self.page)
        titulo = (
            "Editar lançamento"
            if self.somente_edicao
            else TITULOS_ETAPA.get(self.etapa, "Registrar produção")
        )
        indicador = (
            chip_status(self.page, "Edição", tom="warning")
            if self.somente_edicao
            else chip_status(self.page, f"{self.etapa}/4", tom="primary")
        )

        btn_voltar = botao_icone(
            self.page,
            ft.Icons.CLOSE if (self.somente_edicao or self.etapa == 1) else ft.Icons.ARROW_BACK,
            lambda e: self.voltar(),
            tooltip="Voltar" if self.etapa > 1 and not self.somente_edicao else "Fechar",
            tom="neutro",
        )
        btn_fechar = botao_icone(
            self.page,
            ft.Icons.CLOSE,
            lambda e: self.pedir_fechar(),
            tooltip="Cancelar",
            tom="neutro",
        )

        linhas_header: list[ft.Control] = [
            ft.Row(
                [
                    btn_voltar,
                    ft.Text(
                        titulo,
                        size=FONT_TITULO,
                        weight=ft.FontWeight.W_600,
                        color=t.text,
                        expand=True,
                    ),
                    indicador,
                    btn_fechar,
                ],
                spacing=SP_XS,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            )
        ]

        resumo = self.resumo_escolhas()
        if resumo:
            itens_resumo: list[ft.Control] = [
                ft.Text(
                    resumo,
                    size=FONT_LEGENDA,
                    color=t.text_muted,
                )
            ]
            if self.etapa == 4 and self.existente is not None:
                itens_resumo.append(
                    chip_status(
                        self.page,
                        "Editando lançamento existente",
                        tom="warning",
                    )
                )
            linhas_header.append(
                ft.Container(
                    padding=ft.Padding.only(
                        left=SP_MD, right=SP_MD, bottom=SP_SM
                    ),
                    content=ft.Row(
                        itens_resumo,
                        spacing=SP_SM,
                        wrap=True,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                )
            )

        return ft.Container(
            bgcolor=t.surface,
            padding=ft.Padding.only(
                left=SP_XS, right=SP_XS, top=SP_SM, bottom=SP_XS
            ),
            border=ft.Border.only(bottom=ft.BorderSide(1, t.border)),
            content=ft.Column(linhas_header, spacing=SP_XS),
        )

    def _construir_etapa_1_data(self) -> ft.Control:
        t = tokens(self.page)
        ontem = self.hoje - timedelta(days=1)

        def mudar_mes(delta: int) -> None:
            m = self.mes_visivel_mes + delta
            a = self.mes_visivel_ano
            if m < 1:
                m = 12
                a -= 1
            elif m > 12:
                m = 1
                a += 1
            self.mes_visivel_ano = a
            self.mes_visivel_mes = m
            self._renderizar()

        datas_lancadas = producao_service.datas_com_producao_no_mes(
            self.mes_visivel_ano, self.mes_visivel_mes
        )

        # Calendário começando no domingo (firstweekday=6)
        cal = calendar.Calendar(firstweekday=6)
        semanas = cal.monthdatescalendar(
            self.mes_visivel_ano, self.mes_visivel_mes
        )

        linhas_cal: list[ft.Control] = [
            ft.Row(
                [
                    ft.Container(
                        expand=True,
                        alignment=ft.Alignment.CENTER,
                        content=ft.Text(
                            dia_lbl,
                            size=FONT_LEGENDA,
                            weight=ft.FontWeight.W_600,
                            color=t.text_muted,
                        ),
                    )
                    for dia_lbl in CABECALHO_SEMANA
                ],
                spacing=2,
            )
        ]

        for semana in semanas:
            celulas: list[ft.Control] = []
            for d in semana:
                do_mes = d.month == self.mes_visivel_mes
                futuro = d > self.hoje
                eh_hoje = d == self.hoje
                selecionada = d == self.data_selecionada
                tem_prod = d in datas_lancadas

                if not do_mes:
                    celulas.append(ft.Container(expand=True, height=48))
                    continue

                if selecionada or eh_hoje:
                    bg_cel = t.primary if selecionada else t.primary_soft
                    cor_num = t.on_primary if selecionada else t.primary_on_soft
                    borda_cel = ft.Border.all(
                        1.5 if eh_hoje else 1, t.primary
                    )
                else:
                    bg_cel = t.surface
                    cor_num = t.text_muted if futuro else t.text
                    borda_cel = ft.Border.all(1, t.border) if not futuro else None

                ponto = ft.Container(
                    width=6,
                    height=6,
                    border_radius=3,
                    bgcolor=(
                        t.on_primary
                        if selecionada
                        else t.primary
                    ),
                    visible=tem_prod,
                )

                celulas.append(
                    ft.Container(
                        expand=True,
                        height=48,
                        border_radius=RAIO_BOTAO,
                        bgcolor=bg_cel,
                        border=borda_cel,
                        opacity=0.35 if futuro else 1.0,
                        alignment=ft.Alignment.CENTER,
                        on_click=(
                            None
                            if futuro
                            else (lambda e, dt=d: self.escolher_data(dt))
                        ),
                        content=ft.Column(
                            [
                                ft.Text(
                                    str(d.day),
                                    size=FONT_CORPO,
                                    weight=(
                                        ft.FontWeight.W_600
                                        if (eh_hoje or selecionada)
                                        else ft.FontWeight.W_500
                                    ),
                                    color=cor_num,
                                ),
                                ponto,
                            ],
                            spacing=2,
                            alignment=ft.MainAxisAlignment.CENTER,
                            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                        ),
                    )
                )
            linhas_cal.append(ft.Row(celulas, spacing=4))

        pode_avancar_mes = (
            self.mes_visivel_ano < self.hoje.year
            or (
                self.mes_visivel_ano == self.hoje.year
                and self.mes_visivel_mes < self.hoje.month
            )
        )

        return ft.Column(
            scroll=ft.ScrollMode.AUTO,
            spacing=SP_MD,
            controls=[
                ft.Row(
                    [
                        botao_primario(
                            self.page,
                            f"Hoje ({self.hoje.strftime('%d/%m')})",
                            on_click=lambda e: self.escolher_data(self.hoje),
                            icone=ft.Icons.TODAY,
                            expand=True,
                        ),
                        botao_secundario(
                            self.page,
                            f"Ontem ({ontem.strftime('%d/%m')})",
                            on_click=lambda e: self.escolher_data(ontem),
                            icone=ft.Icons.HISTORY,
                            expand=True,
                        ),
                    ],
                    spacing=SP_SM,
                ),
                card(
                    self.page,
                    ft.Column(
                        [
                            ft.Row(
                                [
                                    botao_icone(
                                        self.page,
                                        ft.Icons.CHEVRON_LEFT,
                                        lambda e: mudar_mes(-1),
                                        tooltip="Mês anterior",
                                        tom="neutro",
                                    ),
                                    ft.Text(
                                        f"{MESES_NOME[self.mes_visivel_mes]} {self.mes_visivel_ano}",
                                        size=FONT_SECAO,
                                        weight=ft.FontWeight.W_600,
                                        color=t.text,
                                        text_align=ft.TextAlign.CENTER,
                                        expand=True,
                                    ),
                                    botao_icone(
                                        self.page,
                                        ft.Icons.CHEVRON_RIGHT,
                                        (
                                            (lambda e: mudar_mes(1))
                                            if pode_avancar_mes
                                            else None
                                        ),
                                        tooltip="Próximo mês",
                                        tom="neutro",
                                    ),
                                ],
                                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                            ),
                            *linhas_cal,
                            ft.Text(
                                "Ponto indica dia com produção já lançada. Toque em um dia para avançar.",
                                size=FONT_LEGENDA,
                                color=t.text_muted,
                            ),
                        ],
                        spacing=SP_SM,
                    ),
                    padding=SP_MD,
                ),
            ],
        )

    def _construir_etapa_2_bairro(self) -> ft.Control:
        t = tokens(self.page)
        ativos = bairro_service.listar_ativos()
        if not ativos:
            def ir_config(e) -> None:
                self._fechar_agora()
                ir_fn = getattr(self.page, "_ir_para_aba", None)
                if callable(ir_fn):
                    ir_fn(8)

            return ft.Column(
                spacing=SP_MD,
                controls=[
                    card(
                        self.page,
                        ft.Column(
                            [
                                ft.Icon(
                                    ft.Icons.LOCATION_OFF_OUTLINED,
                                    size=36,
                                    color=t.warning,
                                ),
                                ft.Text(
                                    "Nenhum bairro ativo cadastrado",
                                    size=FONT_SECAO,
                                    weight=ft.FontWeight.W_600,
                                    color=t.text,
                                ),
                                ft.Text(
                                    "Cadastre seus bairros ou carregue a lista de Timóteo em Configurações para começar a lançar.",
                                    size=FONT_CORPO,
                                    color=t.text_muted,
                                ),
                                ft.Row(
                                    [
                                        botao_primario(
                                            self.page,
                                            "Ir para Configurações",
                                            icone=ft.Icons.SETTINGS_OUTLINED,
                                            on_click=ir_config,
                                            expand=True,
                                        )
                                    ]
                                ),
                            ],
                            spacing=SP_MD,
                        ),
                    )
                ],
            )

        recentes = producao_service.bairros_recentes()
        ordenados = ordenar_bairros_por_uso(ativos, recentes)
        recentes_set = set(recentes[:3])

        lista_col = ft.Column(spacing=SP_SM)

        def preencher_lista(termo: str) -> None:
            lista_col.controls.clear()
            busca = termo.strip().lower()
            filtrados = [
                b for b in ordenados if not busca or busca in b["nome"].lower()
            ]
            if not filtrados:
                lista_col.controls.append(
                    ft.Text(
                        "Nenhum bairro encontrado para essa busca.",
                        size=FONT_CORPO,
                        color=t.text_muted,
                    )
                )
                return

            for b in filtrados:
                croqui_path = b.get("croqui_path")
                tem_croqui = bool(croqui_path and os.path.exists(croqui_path))
                eh_recente = b["id"] in recentes_set

                acoes_dir: list[ft.Control] = []
                if tem_croqui:
                    async def _ver_croqui(
                        ev, nome=b["nome"], caminho=croqui_path
                    ) -> None:
                        await _abrir_croqui_modal(self.page, nome, caminho)

                    acoes_dir.append(
                        botao_icone(
                            self.page,
                            ft.Icons.MAP_OUTLINED,
                            _ver_croqui,
                            tooltip=f"Ver croqui de {b['nome']}",
                            tom="primary",
                        )
                    )
                acoes_dir.append(
                    ft.Icon(
                        ft.Icons.CHEVRON_RIGHT,
                        size=20,
                        color=t.text_muted,
                    )
                )

                rotulos: list[ft.Control] = [
                    ft.Text(
                        b["nome"],
                        size=FONT_CORPO,
                        weight=ft.FontWeight.W_600,
                        color=t.text,
                    )
                ]
                if eh_recente:
                    rotulos.append(
                        ft.Text(
                            "Usado recentemente",
                            size=FONT_LEGENDA,
                            color=t.primary,
                        )
                    )

                lista_col.controls.append(
                    ft.Container(
                        height=ALTURA_ITEM_LISTA,
                        padding=ft.Padding.symmetric(horizontal=SP_MD),
                        bgcolor=t.surface,
                        border_radius=RAIO_CARD,
                        border=ft.Border.all(
                            1.5 if b["id"] == self.bairro_id else 1,
                            t.primary if b["id"] == self.bairro_id else t.border,
                        ),
                        on_click=lambda e, bairro=b: self.escolher_bairro(bairro),
                        content=ft.Row(
                            [
                                ft.Column(
                                    rotulos,
                                    spacing=2,
                                    alignment=ft.MainAxisAlignment.CENTER,
                                    expand=True,
                                ),
                                ft.Row(acoes_dir, spacing=0),
                            ],
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        ),
                    )
                )

        preencher_lista(self.filtro_bairro)

        controles: list[ft.Control] = []
        if len(ordenados) > 6:
            def ao_buscar(e) -> None:
                self.filtro_bairro = e.control.value or ""
                preencher_lista(self.filtro_bairro)
                self.page.update()

            controles.append(
                ft.TextField(
                    label="Buscar bairro",
                    value=self.filtro_bairro,
                    prefix_icon=ft.Icons.SEARCH,
                    on_change=ao_buscar,
                )
            )

        controles.append(lista_col)
        return ft.Column(
            scroll=ft.ScrollMode.AUTO,
            spacing=SP_MD,
            controls=controles,
        )

    def _construir_etapa_3_atividade(self) -> ft.Control:
        t = tokens(self.page)
        recentes = producao_service.atividades_recentes()
        atividades = ordenar_atividades_por_uso(
            atividade_service.listar(), recentes
        )
        mais_recente = recentes[0].lower() if recentes else None

        itens: list[ft.Control] = []
        for ativ in atividades:
            eh_rec = mais_recente is not None and ativ.lower() == mais_recente
            ja_existe = (
                producao_service.buscar_por_chave(
                    self.data_selecionada, self.bairro_id, ativ
                )
                is not None
                if self.data_selecionada is not None
                else False
            )

            sub_partes: list[str] = []
            if eh_rec:
                sub_partes.append("Mais usada recentemente")
            if ja_existe:
                sub_partes.append("Já lançada nesta data (editar)")

            col_txt: list[ft.Control] = [
                ft.Text(
                    ativ,
                    size=FONT_CORPO,
                    weight=ft.FontWeight.W_600,
                    color=t.text,
                )
            ]
            if sub_partes:
                col_txt.append(
                    ft.Text(
                        " · ".join(sub_partes),
                        size=FONT_LEGENDA,
                        color=t.warning if ja_existe else t.primary,
                    )
                )

            itens.append(
                ft.Container(
                    height=ALTURA_ITEM_LISTA,
                    padding=ft.Padding.symmetric(horizontal=SP_MD),
                    bgcolor=t.surface,
                    border_radius=RAIO_CARD,
                    border=ft.Border.all(
                        1.5 if ativ == self.atividade else 1,
                        t.primary if ativ == self.atividade else t.border,
                    ),
                    on_click=lambda e, a=ativ: self.escolher_atividade(a),
                    content=ft.Row(
                        [
                            ft.Column(
                                col_txt,
                                spacing=2,
                                alignment=ft.MainAxisAlignment.CENTER,
                                expand=True,
                            ),
                            ft.Icon(
                                ft.Icons.CHEVRON_RIGHT,
                                size=20,
                                color=t.text_muted,
                            ),
                        ],
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                )
            )

        return ft.Column(
            scroll=ft.ScrollMode.AUTO,
            spacing=SP_SM,
            controls=itens,
        )

    def _criar_stepper_grande(
        self,
        chave: str,
        label: str,
        autofocus: bool = False,
    ) -> ft.Control:
        t = tokens(self.page)
        valor_inicial = self.numeros.get(chave, "0")

        def ao_focar(e) -> None:
            atual = campo.value or ""
            campo.selection = ft.TextSelection(
                base_offset=0, extent_offset=len(atual)
            )
            self.page.update()

        def ao_mudar(e) -> None:
            bruto = e.control.value or ""
            normalizado = normalizar_entrada_numerica(bruto)
            self.numeros[chave] = normalizado
            if normalizado != bruto:
                campo.value = normalizado
                campo.selection = ft.TextSelection(
                    base_offset=len(normalizado),
                    extent_offset=len(normalizado),
                )
                self.page.update()

        def ao_sair(e) -> None:
            if (campo.value or "").strip() == "":
                campo.value = "0"
                self.numeros[chave] = "0"
                self.page.update()

        campo = ft.TextField(
            label=label,
            value=valor_inicial,
            keyboard_type=ft.KeyboardType.NUMBER,
            text_align=ft.TextAlign.CENTER,
            autofocus=autofocus,
            selection=(
                ft.TextSelection(
                    base_offset=0, extent_offset=len(valor_inicial)
                )
                if autofocus
                else None
            ),
            text_size=FONT_TITULO,
            expand=True,
            on_focus=ao_focar,
            on_change=ao_mudar,
            on_blur=ao_sair,
        )
        self._campos_etapa4[chave] = campo

        def ajustar(delta: int) -> None:
            try:
                atual = int((campo.value or "0").strip())
            except ValueError:
                atual = 0
            novo = max(0, atual + delta)
            campo.value = str(novo)
            self.numeros[chave] = str(novo)
            self.page.update()

        return ft.Container(
            padding=ft.Padding.symmetric(horizontal=SP_SM, vertical=SP_XS),
            bgcolor=t.surface,
            border_radius=RAIO_CARD,
            border=ft.Border.all(1, t.border),
            content=ft.Row(
                [
                    botao_icone(
                        self.page,
                        ft.Icons.REMOVE_CIRCLE_OUTLINE,
                        lambda e: ajustar(-1),
                        tooltip=f"Diminuir {label.lower()}",
                        tom="neutro",
                    ),
                    campo,
                    botao_icone(
                        self.page,
                        ft.Icons.ADD_CIRCLE_OUTLINE,
                        lambda e: ajustar(1),
                        tooltip=f"Aumentar {label.lower()}",
                        tom="primary",
                    ),
                ],
                spacing=SP_SM,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
        )

    def _construir_etapa_4_numeros(self) -> ft.Control:
        t = tokens(self.page)
        self._campos_etapa4 = {}

        campo_obs = ft.TextField(
            label="Observações (opcional)",
            value=self.numeros.get("observacao", ""),
            multiline=True,
            min_lines=2,
            max_lines=4,
            on_change=lambda e: self.numeros.__setitem__(
                "observacao", e.control.value or ""
            ),
        )
        self._campos_etapa4["observacao"] = campo_obs

        controles: list[ft.Control] = [
            self._criar_stepper_grande(
                "quantidade", "Imóveis trabalhados", autofocus=True
            ),
            self._criar_stepper_grande("fechados", "Fechados"),
            self._criar_stepper_grande("resgatados", "Resgatados"),
            self._criar_stepper_grande("recusados", "Recusados"),
            campo_obs,
        ]
        if self.erro_etapa4:
            controles.insert(
                0,
                ft.Container(
                    padding=SP_SM,
                    border_radius=RAIO_BOTAO,
                    bgcolor=t.danger_soft,
                    content=ft.Text(
                        self.erro_etapa4,
                        size=FONT_CORPO,
                        color=t.danger_on_soft,
                        weight=ft.FontWeight.W_600,
                    ),
                ),
            )

        return ft.Column(
            scroll=ft.ScrollMode.AUTO,
            spacing=SP_MD,
            controls=controles,
        )

    def _renderizar(self) -> None:
        t = tokens(self.page)
        try:
            header = self._construir_header()
            if self.etapa == 1:
                corpo = self._construir_etapa_1_data()
            elif self.etapa == 2:
                corpo = self._construir_etapa_2_bairro()
            elif self.etapa == 3:
                corpo = self._construir_etapa_3_atividade()
            else:
                corpo = self._construir_etapa_4_numeros()

            blocos: list[ft.Control] = [
                header,
                ft.Container(
                    expand=True,
                    padding=PADDING_TELA,
                    content=corpo,
                ),
            ]

            if self.etapa == 4:
                blocos.append(
                    ft.Container(
                        bgcolor=t.surface,
                        padding=PADDING_TELA,
                        border=ft.Border.only(top=ft.BorderSide(1, t.border)),
                        content=ft.Row(
                            [
                                botao_primario(
                                    self.page,
                                    "Salvar",
                                    icone=ft.Icons.CHECK,
                                    on_click=lambda e: self.salvar(),
                                    expand=True,
                                )
                            ]
                        ),
                    )
                )

            self._raiz_container.bgcolor = t.bg
            self._raiz_container.content = ft.SafeArea(
                expand=True,
                content=ft.Column(blocos, spacing=0, expand=True),
            )
        except Exception as ex:
            tb = traceback.format_exc()
            print(tb, file=sys.stderr, flush=True)
            logger.exception("Erro ao renderizar etapa %s: %s", self.etapa, ex)
            self._raiz_container.bgcolor = t.bg
            self._raiz_container.content = ft.Container(
                padding=PADDING_TELA,
                content=ft.Column(
                    [
                        ft.Text(
                            "Erro ao carregar etapa do lançamento",
                            size=FONT_SECAO,
                            weight=ft.FontWeight.W_600,
                            color=t.danger,
                        ),
                        ft.Text(str(ex), size=FONT_CORPO, color=t.text),
                    ],
                    spacing=SP_SM,
                ),
            )

        if self.dialog is not None:
            try:
                self.page.update()
            except Exception:
                pass

    def abrir(self) -> ft.AlertDialog:
        self._renderizar()
        largura = getattr(self.page, "width", None) or 460
        altura = getattr(self.page, "height", None) or 760
        if not isinstance(largura, (int, float)) or largura <= 0:
            largura = 460
        if not isinstance(altura, (int, float)) or altura <= 0:
            altura = 760

        self._raiz_container.width = largura
        self._raiz_container.height = altura

        self.dialog = ft.AlertDialog(
            modal=True,
            inset_padding=0,
            title_padding=0,
            content_padding=0,
            actions_padding=0,
            shape=ft.RoundedRectangleBorder(radius=0),
            content=self._raiz_container,
        )
        self.page.show_dialog(self.dialog)
        self.page.update()
        return self.dialog


def abrir_fluxo_producao(
    page: ft.Page,
    on_saved: Callable[[], None] | None = None,
    data_inicial: date | None = None,
    registro_edicao: dict[str, Any] | None = None,
) -> FluxoProducaoController:
    """Abre o fluxo guiado em tela cheia (4 etapas) e retorna o controller."""
    ctrl = FluxoProducaoController(
        page,
        on_saved=on_saved,
        data_inicial=data_inicial,
        registro_edicao=registro_edicao,
    )
    ctrl.abrir()
    return ctrl
