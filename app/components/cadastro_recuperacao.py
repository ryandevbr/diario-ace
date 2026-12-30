from datetime import date
import logging
import sys
import traceback
from typing import Callable
import flet as ft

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
    snack,
)
from app.services import (
    bairro_service,
    producao_service,
    quarteirao_service,
    recuperacao_service,
)
from app.utils.datas import para_br

logger = logging.getLogger(__name__)

LADOS = [f"Lado {i}" for i in range(1, 9)]
LADOS_MIN_CHIPS = 8
QUARTEIROES = [str(i) for i in range(1, 61)]
ALTURA_ITEM_LISTA = 56

TITULOS_ETAPA = {
    1: "Escolher bairro",
    2: "Quarteirão e lado",
    3: "Escolher rua",
    4: "Número e observação",
}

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


def _ordenar_bairros_por_uso(
    bairros: list[dict], recentes: list[int]
) -> list[dict]:
    ordem_rec = {b_id: idx for idx, b_id in enumerate(recentes)}
    return sorted(
        bairros,
        key=lambda b: (
            0 if b["id"] in ordem_rec else 1,
            ordem_rec.get(b["id"], 0),
            (b.get("nome") or "").lower(),
        ),
    )


def _extrair_numero_lado(lado: str) -> int:
    partes = (lado or "").strip().split()
    for p in reversed(partes):
        if p.isdigit():
            return max(1, int(p))
    return 1


def _opcoes_lados(total_ruas_base: int = 0, lado_atual: str = "Lado 1") -> list[str]:
    """Retorna opções de lado de 1 até pelo menos 8 (ou mais, se a base/atual exigir)."""
    atual_num = _extrair_numero_lado(lado_atual)
    max_lado = max(LADOS_MIN_CHIPS, int(total_ruas_base or 0), atual_num)
    return [f"Lado {i}" for i in range(1, max_lado + 1)]


def _proximo_lado_sugerido(lado_atual: str, total_lados: int = 4) -> str:
    limite = max(4, int(total_lados or 0))
    atual = _extrair_numero_lado(lado_atual)
    proximo = (atual % limite) + 1
    return f"Lado {proximo}"


class CadastroRecuperacaoSequencial:
    """Fluxo guiado em tela cheia (4 etapas) para cadastro de endereços de recuperação.

    Usado tanto a partir de fechados na Produção (com bairro/data pré-preenchidos
    e progresso) quanto no cadastro manual da tela Recuperação.
    """

    def __init__(
        self,
        page: ft.Page,
        tr_id: int,
        bairro_id: int | None = None,
        bairro_nome: str = "",
        data_origem: date | None = None,
        producao_id: int | None = None,
        total_previsto: int | None = None,
        on_finish: Callable[[int], None] | None = None,
    ) -> None:
        self.page = page
        self.tr_id = tr_id
        self.bairro_id = bairro_id
        self.bairro_nome = bairro_nome or ""
        if self.bairro_id is not None and not self.bairro_nome:
            b_info = bairro_service.buscar_por_id(self.bairro_id)
            self.bairro_nome = b_info["nome"] if b_info else ""
        self.data_origem = data_origem or date.today()
        self.producao_id = producao_id
        self.total_previsto = (
            max(1, total_previsto) if total_previsto is not None else None
        )
        self.on_finish = on_finish

        self.veio_da_producao = bairro_id is not None and total_previsto is not None
        self.etapa_inicial = 2 if bairro_id is not None else 1
        self.etapa = self.etapa_inicial

        self.cadastrados = 0
        self.quarteirao = "1"
        self.lado = "Lado 1"
        self.rua = ""
        self.numero = ""
        self.observacao = ""
        self.percurso_fixo_atual = False
        self.filtro_bairro = ""
        self.erro_etapa4 = ""

        # Controles mantidos para acesso direto e testes
        self.campo_rua = ft.TextField(label="Rua", hint_text="Ex.: Guanabara")
        self.campo_numero = ft.TextField(
            label="Número",
            hint_text="Ex.: 130A, 130/1",
            autofocus=True,
            text_size=FONT_TITULO,
        )
        self.campo_obs = ft.TextField(
            label="Observação (opcional)",
            multiline=True,
            min_lines=2,
            max_lines=4,
        )
        self.lbl_progresso = ft.Text("", size=FONT_LEGENDA)
        self.lbl_erro = ft.Text("", size=FONT_LEGENDA)

        self._raiz_container = ft.Container(expand=True)
        self.dialog: ft.AlertDialog | None = None

    def _atualizar_progresso(self) -> None:
        t = tokens(self.page)
        if self.total_previsto is None:
            if self.cadastrados > 0:
                self.lbl_progresso.value = plural(
                    self.cadastrados,
                    "endereço salvo",
                    "endereços salvos",
                )
                self.lbl_progresso.color = t.success
            else:
                self.lbl_progresso.value = ""
            return

        atual = min(self.cadastrados + 1, self.total_previsto)
        if self.cadastrados >= self.total_previsto:
            self.lbl_progresso.value = (
                f"{plural(self.cadastrados, 'endereço cadastrado', 'endereços cadastrados')} "
                f"(meta {self.total_previsto} concluída)"
            )
            self.lbl_progresso.color = t.success
        else:
            self.lbl_progresso.value = (
                f"{atual} de {plural(self.total_previsto, 'endereço', 'endereços')}"
            )
            self.lbl_progresso.color = t.primary

    def resumo_escolhas(self) -> str:
        partes: list[str] = []
        if self.bairro_nome:
            partes.append(self.bairro_nome)
        if self.etapa >= 3 and self.quarteirao:
            ql = f"Q{self.quarteirao}"
            if self.lado:
                ql += f"/{self.lado}"
            partes.append(ql)
        if self.etapa >= 4 and self.rua:
            partes.append(self.rua)
        return " · ".join(partes)

    def tem_alteracao_pendente(self) -> bool:
        if self.etapa > self.etapa_inicial:
            return True
        if (self.campo_numero.value or "").strip():
            return True
        if (self.campo_obs.value or "").strip():
            return True
        return False

    def escolher_bairro(self, bairro: dict) -> None:
        self.bairro_id = int(bairro["id"])
        self.bairro_nome = str(bairro["nome"])
        self.etapa = 2
        self._renderizar()

    def escolher_quarteirao_lado(
        self, quarteirao: str, lado: str | None = None, avancar: bool = True
    ) -> None:
        self.quarteirao = str(quarteirao).strip() or "1"
        if lado is not None:
            self.lado = lado
        if avancar:
            self.etapa = 3
        self._renderizar()

    def escolher_rua(
        self,
        rua: str,
        lado_override: str | None = None,
        salvar_na_base: bool = False,
    ) -> bool:
        rua_limpa = capitalizar_rua(rua)
        if not rua_limpa:
            snack(self.page, "Informe o nome da rua.", tom="danger")
            return False

        self.rua = rua_limpa
        self.campo_rua.value = rua_limpa
        if lado_override:
            self.lado = lado_override

        if salvar_na_base and self.bairro_id is not None and self.quarteirao:
            try:
                quarteirao_service.adicionar_rua(
                    self.bairro_id, self.quarteirao, rua_limpa
                )
            except Exception as ex:
                logger.warning("Erro ao salvar rua na base: %s", ex)

        self.erro_etapa4 = ""
        self.etapa = 4
        self._renderizar()
        return True

    def trocar_lado_na_etapa_4(
        self, novo_lado: str, nova_rua: str | None = None
    ) -> None:
        """Troca lado (e rua, quando da base) sem sair da etapa 4, preservando progresso."""
        self.lado = novo_lado
        if nova_rua is not None and nova_rua.strip():
            rua_limpa = capitalizar_rua(nova_rua)
            self.rua = rua_limpa
            self.campo_rua.value = rua_limpa
        self.campo_numero.value = ""
        self.campo_obs.value = ""
        self.erro_etapa4 = ""
        self._renderizar()
        if hasattr(self.page, "run_task"):
            try:
                self.page.run_task(self.campo_numero.focus)
            except Exception:
                pass

    def voltar(self) -> None:
        if self.etapa <= 1:
            self.pedir_fechar()
            return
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
            self.page.pop_dialog()
            self._fechar_agora()

        dialog_conf = ft.AlertDialog(
            title=ft.Text(
                "Cancelar cadastro?",
                size=FONT_SECAO,
                weight=ft.FontWeight.W_600,
            ),
            content=ft.Text(
                "O endereço em preenchimento ainda não foi salvo. Deseja sair?",
                size=FONT_CORPO,
                color=t.text_muted,
            ),
            actions=[
                ft.TextButton(
                    "Continuar",
                    height=ALTURA_TOQUE_MIN,
                    on_click=lambda ev: self.page.pop_dialog(),
                ),
                ft.Button(
                    "Sair",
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

    def salvar_atual(self) -> bool:
        t = tokens(self.page)
        rua_txt = (self.rua or self.campo_rua.value or "").strip()
        num_txt = (self.campo_numero.value or "").strip()
        if not rua_txt or not num_txt:
            self.erro_etapa4 = "Rua e número são obrigatórios."
            self.lbl_erro.value = self.erro_etapa4
            self.lbl_erro.color = t.danger
            self._renderizar()
            return False

        rua_cap = capitalizar_rua(rua_txt)
        obs = (self.campo_obs.value or "").strip() or None

        recuperacao_service.adicionar(
            tr_id=self.tr_id,
            quarteirao=self.quarteirao,
            lado=self.lado,
            rua=rua_cap,
            numero=num_txt,
            observacao=obs,
            bairro_id=self.bairro_id,
            data_origem=self.data_origem,
            producao_id=self.producao_id,
        )
        self.cadastrados += 1
        self.rua = rua_cap
        self.campo_rua.value = rua_cap
        # Mantém bairro, quarteirão, lado e rua; limpa só número e observação
        self.campo_numero.value = ""
        self.campo_obs.value = ""
        self.erro_etapa4 = ""
        self.lbl_erro.value = ""
        self._atualizar_progresso()
        if self.dialog is not None:
            self._renderizar()
        return True

    def concluir(self, salvar_se_preenchido: bool = False) -> None:
        if salvar_se_preenchido:
            rua_txt = (self.rua or self.campo_rua.value or "").strip()
            num_txt = (self.campo_numero.value or "").strip()
            if rua_txt and num_txt:
                self.salvar_atual()

        self._fechar_agora()
        if self.cadastrados > 0:
            snack(
                self.page,
                f"{plural(self.cadastrados, 'endereço cadastrado', 'endereços cadastrados')} para recuperação.",
            )
        if callable(self.on_finish):
            self.on_finish(self.cadastrados)

    # ---------------- Renderização das etapas ----------------

    def _construir_header(self) -> ft.Control:
        t = tokens(self.page)
        self._atualizar_progresso()
        titulo = TITULOS_ETAPA.get(self.etapa, "Cadastrar endereço")

        btn_voltar = botao_icone(
            self.page,
            ft.Icons.CLOSE if self.etapa == 1 else ft.Icons.ARROW_BACK,
            lambda e: self.voltar(),
            tooltip="Voltar" if self.etapa > 1 else "Fechar",
            tom="neutro",
        )
        btn_fechar = botao_icone(
            self.page,
            ft.Icons.CLOSE,
            lambda e: self.pedir_fechar(),
            tooltip="Cancelar",
            tom="neutro",
        )

        linhas: list[ft.Control] = [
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
                    chip_status(self.page, f"{self.etapa}/4", tom="primary"),
                    btn_fechar,
                ],
                spacing=SP_XS,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            )
        ]

        resumo = self.resumo_escolhas()
        itens_sub: list[ft.Control] = []
        if resumo:
            itens_sub.append(
                ft.Container(
                    on_click=lambda e: self._ir_para_etapa(1),
                    content=ft.Text(
                        f"{resumo} (toque para trocar bairro)"
                        if self.etapa == 2 and self.bairro_nome
                        else resumo,
                        size=FONT_LEGENDA,
                        color=t.text_muted,
                    ),
                )
            )
        if self.lbl_progresso.value:
            itens_sub.append(self.lbl_progresso)

        if itens_sub:
            linhas.append(
                ft.Container(
                    padding=ft.Padding.only(
                        left=SP_MD, right=SP_MD, bottom=SP_SM
                    ),
                    content=ft.Row(
                        itens_sub,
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
            content=ft.Column(linhas, spacing=SP_XS),
        )

    def _ir_para_etapa(self, destino: int) -> None:
        self.etapa = destino
        self._renderizar()

    def _construir_etapa_1_bairro(self) -> ft.Control:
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
                                ft.Text(
                                    "Nenhum bairro ativo cadastrado",
                                    size=FONT_SECAO,
                                    weight=ft.FontWeight.W_600,
                                    color=t.text,
                                ),
                                ft.Text(
                                    "Cadastre seus bairros em Configurações ou importe a planilha de quarteirões.",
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
        ordenados = _ordenar_bairros_por_uso(ativos, recentes)
        lista_col = ft.Column(spacing=SP_SM)

        def preencher(termo: str) -> None:
            lista_col.controls.clear()
            busca = termo.strip().lower()
            filtrados = [
                b for b in ordenados if not busca or busca in b["nome"].lower()
            ]
            for b in filtrados:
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
                        on_click=lambda e, br=b: self.escolher_bairro(br),
                        content=ft.Row(
                            [
                                ft.Text(
                                    b["nome"],
                                    size=FONT_CORPO,
                                    weight=ft.FontWeight.W_600,
                                    color=t.text,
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

        preencher(self.filtro_bairro)
        controles: list[ft.Control] = []
        if len(ordenados) > 6:
            def ao_buscar(e) -> None:
                self.filtro_bairro = e.control.value or ""
                preencher(self.filtro_bairro)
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

    def _construir_etapa_2_quarteirao_lado(self) -> ft.Control:
        t = tokens(self.page)

        # Lista de quarteirões da base (ou 1..20 como grade rápida)
        quarteiroes_base = (
            [
                q["quarteirao"]
                for q in quarteirao_service.listar_quarteiroes_do_bairro(
                    self.bairro_id
                )
            ]
            if self.bairro_id is not None
            else []
        )
        opcoes_q = quarteiroes_base if quarteiroes_base else [str(i) for i in range(1, 21)]

        campo_q = ft.TextField(
            label="Quarteirão",
            value=self.quarteirao,
            keyboard_type=ft.KeyboardType.NUMBER,
            text_align=ft.TextAlign.CENTER,
            expand=True,
            on_change=lambda e: setattr(
                self, "quarteirao", (e.control.value or "").strip() or "1"
            ),
        )

        def ajustar_q(delta: int) -> None:
            try:
                atual = int((campo_q.value or "1").strip())
            except ValueError:
                atual = 1
            novo = max(1, atual + delta)
            self.quarteirao = str(novo)
            campo_q.value = self.quarteirao
            self._renderizar()

        chips_q: list[ft.Control] = []
        for q_val in opcoes_q:
            ativo = str(q_val) == str(self.quarteirao)
            chips_q.append(
                ft.Container(
                    width=56,
                    height=48,
                    alignment=ft.Alignment.CENTER,
                    border_radius=RAIO_BOTAO,
                    bgcolor=t.primary if ativo else t.surface,
                    border=ft.Border.all(1, t.primary if ativo else t.border),
                    on_click=lambda e, q=q_val: self.escolher_quarteirao_lado(
                        q, avancar=False
                    ),
                    content=ft.Text(
                        str(q_val),
                        size=FONT_CORPO,
                        weight=ft.FontWeight.W_600,
                        color=t.on_primary if ativo else t.text,
                    ),
                )
            )

        # Se o quarteirão tem percurso fixo, o lado sai automaticamente da rua
        info_q = (
            quarteirao_service.listar_ruas_do_quarteirao(
                self.bairro_id, self.quarteirao
            )
            if self.bairro_id is not None and self.quarteirao
            else {"ruas": [], "percurso_fixo": False}
        )
        ruas_base_q = info_q["ruas"]
        qtd_ruas_q = len(ruas_base_q)
        self.percurso_fixo_atual = bool(info_q["percurso_fixo"])

        opcoes_l = _opcoes_lados(qtd_ruas_q, self.lado)
        chips_lado: list[ft.Control] = []
        for idx_l, ld in enumerate(opcoes_l, start=1):
            ativo = ld == self.lado
            sugerido = qtd_ruas_q > 0 and idx_l <= qtd_ruas_q
            chips_lado.append(
                ft.Container(
                    height=48,
                    padding=ft.Padding.symmetric(horizontal=SP_MD),
                    alignment=ft.Alignment.CENTER,
                    border_radius=RAIO_BOTAO,
                    bgcolor=(
                        t.primary
                        if ativo
                        else (t.primary_soft if sugerido else t.surface)
                    ),
                    border=ft.Border.all(
                        1,
                        t.primary if (ativo or sugerido) else t.border,
                    ),
                    on_click=lambda e, l=ld: self.escolher_quarteirao_lado(
                        self.quarteirao, lado=l, avancar=True
                    ),
                    content=ft.Text(
                        ld,
                        size=FONT_CORPO,
                        weight=ft.FontWeight.W_600,
                        color=(
                            t.on_primary
                            if ativo
                            else (t.primary_on_soft if sugerido else t.text)
                        ),
                    ),
                )
            )

        controles_lado: list[ft.Control] = [
            ft.Text(
                "Lado do percurso de hoje (toque para avançar)",
                size=FONT_SECAO,
                weight=ft.FontWeight.W_600,
                color=t.text,
            ),
        ]
        if qtd_ruas_q > 0 and not self.percurso_fixo_atual:
            controles_lado.append(
                ft.Text(
                    f"Quarteirão {self.quarteirao}: {qtd_ruas_q} ruas na base "
                    f"(Lado 1 a {qtd_ruas_q} sugeridos; você pode escolher até {len(opcoes_l)}).",
                    size=FONT_LEGENDA,
                    color=t.text_muted,
                )
            )
        if self.percurso_fixo_atual:
            controles_lado.append(
                chip_status(
                    self.page,
                    "Quarteirão com percurso fixo: o lado será definido pela rua escolhida",
                    tom="warning",
                )
            )
        controles_lado.append(ft.Row(chips_lado, spacing=SP_SM, wrap=True))

        return ft.Column(
            scroll=ft.ScrollMode.AUTO,
            spacing=SP_MD,
            controls=[
                card(
                    self.page,
                    ft.Column(
                        [
                            ft.Text(
                                "Quarteirão",
                                size=FONT_SECAO,
                                weight=ft.FontWeight.W_600,
                                color=t.text,
                            ),
                            ft.Row(
                                [
                                    botao_icone(
                                        self.page,
                                        ft.Icons.REMOVE_CIRCLE_OUTLINE,
                                        lambda e: ajustar_q(-1),
                                        tooltip="Quarteirão anterior",
                                        tom="neutro",
                                    ),
                                    campo_q,
                                    botao_icone(
                                        self.page,
                                        ft.Icons.ADD_CIRCLE_OUTLINE,
                                        lambda e: ajustar_q(1),
                                        tooltip="Próximo quarteirão",
                                        tom="primary",
                                    ),
                                ],
                                spacing=SP_XS,
                                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                            ),
                            ft.Row(chips_q, spacing=SP_SM, wrap=True),
                        ],
                        spacing=SP_SM,
                    ),
                    padding=SP_MD,
                ),
                card(
                    self.page,
                    ft.Column(controles_lado, spacing=SP_SM),
                    padding=SP_MD,
                ),
                ft.Row(
                    [
                        botao_primario(
                            self.page,
                            "Avançar para rua",
                            icone=ft.Icons.ARROW_FORWARD,
                            on_click=lambda e: self.escolher_quarteirao_lado(
                                self.quarteirao, self.lado, avancar=True
                            ),
                            expand=True,
                        )
                    ]
                ),
            ],
        )

    def _construir_etapa_3_rua(self) -> ft.Control:
        t = tokens(self.page)
        info_q = (
            quarteirao_service.listar_ruas_do_quarteirao(
                self.bairro_id, self.quarteirao
            )
            if self.bairro_id is not None and self.quarteirao
            else {"ruas": [], "percurso_fixo": False}
        )
        ruas_base = info_q["ruas"]
        percurso_fixo = bool(info_q["percurso_fixo"])
        ruas_historico = recuperacao_service.listar_ruas_do_bairro(
            self.bairro_id
        )

        controles: list[ft.Control] = []

        if ruas_base:
            cab = [
                ft.Text(
                    f"Ruas do quarteirão {self.quarteirao}",
                    size=FONT_SECAO,
                    weight=ft.FontWeight.W_600,
                    color=t.text,
                )
            ]
            if percurso_fixo:
                cab.append(
                    chip_status(
                        self.page,
                        "Percurso fixo (início → fim)",
                        tom="warning",
                    )
                )

            itens_base: list[ft.Control] = []
            for idx, r_item in enumerate(ruas_base, start=1):
                nome_r = r_item["rua"]
                lado_fixo = f"Lado {idx}" if percurso_fixo else None
                sub_txt = (
                    f"{lado_fixo} · início do percurso"
                    if percurso_fixo and idx == 1
                    else (
                        f"{lado_fixo} · fim do percurso"
                        if percurso_fixo and idx == len(ruas_base)
                        else (lado_fixo or "")
                    )
                )
                txt_col = [
                    ft.Text(
                        nome_r,
                        size=FONT_CORPO,
                        weight=ft.FontWeight.W_600,
                        color=t.text,
                    )
                ]
                if sub_txt:
                    txt_col.append(
                        ft.Text(sub_txt, size=FONT_LEGENDA, color=t.primary)
                    )

                itens_base.append(
                    ft.Container(
                        height=ALTURA_ITEM_LISTA,
                        padding=ft.Padding.symmetric(horizontal=SP_MD),
                        bgcolor=t.surface,
                        border_radius=RAIO_CARD,
                        border=ft.Border.all(1, t.border),
                        on_click=lambda e, rn=nome_r, lf=lado_fixo: self.escolher_rua(
                            rn, lado_override=lf
                        ),
                        content=ft.Row(
                            [
                                ft.Column(
                                    txt_col,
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

            controles.append(
                card(
                    self.page,
                    ft.Column([*cab, *itens_base], spacing=SP_SM),
                    padding=SP_MD,
                )
            )

        # Campo livre + autocomplete do bairro + opção "Salvar na base"
        self.campo_rua.value = self.rua
        sugestoes_col = ft.Column(spacing=SP_XS)
        chk_salvar_base = ft.Checkbox(
            label=f"Salvar esta rua na base do quarteirão {self.quarteirao}",
            value=bool(self.bairro_id is not None),
            visible=self.bairro_id is not None,
        )

        def preencher_sugestoes(termo: str) -> None:
            sugestoes_col.controls.clear()
            busca = quarteirao_service.normalizar_texto(termo)
            nomes_base_norm = {
                quarteirao_service.normalizar_texto(r["rua"]) for r in ruas_base
            }
            candidatas = [
                r
                for r in ruas_historico
                if quarteirao_service.normalizar_texto(r) not in nomes_base_norm
                and (not busca or busca in quarteirao_service.normalizar_texto(r))
            ][:6]
            for sug in candidatas:
                sugestoes_col.controls.append(
                    ft.Container(
                        height=ALTURA_TOQUE_MIN,
                        padding=ft.Padding.symmetric(horizontal=SP_MD),
                        bgcolor=t.surface_alt,
                        border_radius=RAIO_BOTAO,
                        border=ft.Border.all(1, t.border),
                        on_click=lambda e, rn=sug: self.escolher_rua(rn),
                        content=ft.Row(
                            [
                                ft.Text(sug, size=FONT_CORPO, color=t.text, expand=True),
                                ft.Icon(
                                    ft.Icons.CHEVRON_RIGHT,
                                    size=18,
                                    color=t.text_muted,
                                ),
                            ],
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        ),
                    )
                )

        def ao_digitar_rua(e) -> None:
            preencher_sugestoes(e.control.value or "")
            self.page.update()

        self.campo_rua.on_change = ao_digitar_rua
        preencher_sugestoes(self.campo_rua.value or "")

        controles.append(
            card(
                self.page,
                ft.Column(
                    [
                        ft.Text(
                            "Outra rua / digitar nome"
                            if ruas_base
                            else "Nome da rua",
                            size=FONT_SECAO,
                            weight=ft.FontWeight.W_600,
                            color=t.text,
                        ),
                        self.campo_rua,
                        sugestoes_col,
                        chk_salvar_base,
                        ft.Row(
                            [
                                botao_primario(
                                    self.page,
                                    "Usar esta rua",
                                    icone=ft.Icons.ARROW_FORWARD,
                                    on_click=lambda e: self.escolher_rua(
                                        self.campo_rua.value or "",
                                        salvar_na_base=bool(chk_salvar_base.value),
                                    ),
                                    expand=True,
                                )
                            ]
                        ),
                    ],
                    spacing=SP_SM,
                ),
                padding=SP_MD,
            )
        )

        return ft.Column(
            scroll=ft.ScrollMode.AUTO,
            spacing=SP_MD,
            controls=controles,
        )

    def _construir_etapa_4_numero_obs(self) -> ft.Control:
        t = tokens(self.page)
        val_num = self.campo_numero.value or ""

        def ao_focar_num(e) -> None:
            atual = self.campo_numero.value or ""
            self.campo_numero.selection = ft.TextSelection(
                base_offset=0, extent_offset=len(atual)
            )
            self.page.update()

        self.campo_numero.autofocus = True
        self.campo_numero.on_focus = ao_focar_num
        self.campo_numero.selection = ft.TextSelection(
            base_offset=0, extent_offset=len(val_num)
        )

        controles: list[ft.Control] = [
            card(
                self.page,
                ft.Column(
                    [
                        self.campo_numero,
                        self.campo_obs,
                    ],
                    spacing=SP_MD,
                ),
            )
        ]

        # Troca rápida de lado/rua sem sair da etapa 4
        info_q = (
            quarteirao_service.listar_ruas_do_quarteirao(
                self.bairro_id, self.quarteirao
            )
            if self.bairro_id is not None and self.quarteirao
            else {"ruas": [], "percurso_fixo": False}
        )
        ruas_base = info_q["ruas"]

        if ruas_base:
            chips_rapidos: list[ft.Control] = []
            for idx_r, r_item in enumerate(ruas_base, start=1):
                ld_txt = f"Lado {idx_r}"
                nome_r = r_item["rua"]
                ativo = (
                    ld_txt == self.lado
                    and quarteirao_service.normalizar_texto(nome_r)
                    == quarteirao_service.normalizar_texto(self.rua)
                ) or (
                    ld_txt == self.lado
                    and not any(
                        quarteirao_service.normalizar_texto(x["rua"])
                        == quarteirao_service.normalizar_texto(self.rua)
                        for x in ruas_base
                    )
                )
                chips_rapidos.append(
                    ft.Container(
                        height=ALTURA_TOQUE_MIN,
                        padding=ft.Padding.symmetric(horizontal=SP_MD),
                        alignment=ft.Alignment.CENTER,
                        border_radius=RAIO_BOTAO,
                        bgcolor=t.primary if ativo else t.surface,
                        border=ft.Border.all(
                            1, t.primary if ativo else t.border
                        ),
                        ink=True,
                        on_click=lambda e, l=ld_txt, rn=nome_r: self.trocar_lado_na_etapa_4(
                            l, rn
                        ),
                        content=ft.Text(
                            f"{ld_txt} · {nome_r}",
                            size=FONT_CORPO,
                            weight=ft.FontWeight.W_600 if ativo else ft.FontWeight.W_500,
                            color=t.on_primary if ativo else t.text,
                        ),
                    )
                )

            controles.append(
                card(
                    self.page,
                    ft.Column(
                        [
                            ft.Text(
                                f"Lados do quarteirão {self.quarteirao}",
                                size=FONT_SECAO,
                                weight=ft.FontWeight.W_600,
                                color=t.text,
                            ),
                            ft.Text(
                                "Toque para trocar de lado e rua sem voltar.",
                                size=FONT_LEGENDA,
                                color=t.text_muted,
                            ),
                            ft.Row(
                                chips_rapidos,
                                spacing=SP_SM,
                                run_spacing=SP_SM,
                                wrap=True,
                            ),
                        ],
                        spacing=SP_SM,
                    ),
                    padding=SP_MD,
                )
            )
        else:
            opcoes_l = _opcoes_lados(0, self.lado)
            chips_lados_sem_base: list[ft.Control] = []
            for ld_txt in opcoes_l:
                ativo = ld_txt == self.lado
                chips_lados_sem_base.append(
                    ft.Container(
                        height=ALTURA_TOQUE_MIN,
                        padding=ft.Padding.symmetric(horizontal=SP_MD),
                        alignment=ft.Alignment.CENTER,
                        border_radius=RAIO_BOTAO,
                        bgcolor=t.primary if ativo else t.surface,
                        border=ft.Border.all(
                            1, t.primary if ativo else t.border
                        ),
                        ink=True,
                        on_click=lambda e, l=ld_txt: self.trocar_lado_na_etapa_4(
                            l
                        ),
                        content=ft.Text(
                            ld_txt,
                            size=FONT_CORPO,
                            weight=ft.FontWeight.W_600 if ativo else ft.FontWeight.W_500,
                            color=t.on_primary if ativo else t.text,
                        ),
                    )
                )

            def ao_editar_rua_etapa4(e) -> None:
                novo_nome = (e.control.value or "").strip()
                if novo_nome:
                    self.rua = capitalizar_rua(novo_nome)
                    self.campo_rua.value = self.rua

            campo_rua_rapida = ft.TextField(
                label="Rua",
                value=self.rua,
                on_change=ao_editar_rua_etapa4,
            )

            controles.append(
                card(
                    self.page,
                    ft.Column(
                        [
                            ft.Text(
                                f"Trocar lado do quarteirão {self.quarteirao}",
                                size=FONT_SECAO,
                                weight=ft.FontWeight.W_600,
                                color=t.text,
                            ),
                            ft.Row(
                                chips_lados_sem_base,
                                spacing=SP_SM,
                                run_spacing=SP_SM,
                                wrap=True,
                            ),
                            campo_rua_rapida,
                        ],
                        spacing=SP_SM,
                    ),
                    padding=SP_MD,
                )
            )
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
                corpo = self._construir_etapa_1_bairro()
            elif self.etapa == 2:
                corpo = self._construir_etapa_2_quarteirao_lado()
            elif self.etapa == 3:
                corpo = self._construir_etapa_3_rua()
            else:
                corpo = self._construir_etapa_4_numero_obs()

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
                                botao_secundario(
                                    self.page,
                                    "Concluir",
                                    on_click=lambda e: self.concluir(
                                        salvar_se_preenchido=True
                                    ),
                                    expand=True,
                                ),
                                botao_primario(
                                    self.page,
                                    "Salvar e outro",
                                    icone=ft.Icons.ADD,
                                    on_click=lambda e: self.salvar_atual(),
                                    expand=True,
                                ),
                            ],
                            spacing=SP_SM,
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
            logger.exception("Erro ao renderizar cadastro de recuperação: %s", ex)
            self._raiz_container.bgcolor = t.bg
            self._raiz_container.content = ft.Container(
                padding=PADDING_TELA,
                content=ft.Text(
                    f"Erro ao carregar etapa: {ex}",
                    size=FONT_CORPO,
                    color=t.danger,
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


# Alias explícito para uso semântico no cadastro guiado
CadastroRecuperacaoGuiado = CadastroRecuperacaoSequencial


def abrir_cadastro_recuperacao(
    page: ft.Page,
    tr_id: int,
    bairro_id: int | None = None,
    bairro_nome: str = "",
    data_origem: date | None = None,
    producao_id: int | None = None,
    total_previsto: int | None = None,
    on_finish: Callable[[int], None] | None = None,
) -> CadastroRecuperacaoSequencial:
    """Abre o cadastro guiado de endereço de recuperação em tela cheia."""
    ctrl = CadastroRecuperacaoSequencial(
        page=page,
        tr_id=tr_id,
        bairro_id=bairro_id,
        bairro_nome=bairro_nome,
        data_origem=data_origem,
        producao_id=producao_id,
        total_previsto=total_previsto,
        on_finish=on_finish,
    )
    ctrl.abrir()
    return ctrl


def perguntar_cadastro_recuperacao(
    page: ft.Page,
    tr_id: int,
    bairro_id: int | None,
    bairro_nome: str,
    data_origem: date,
    producao_id: int | None,
    qtd_fechados_novos: int,
    eh_aumento_edicao: bool = False,
) -> ft.AlertDialog:
    """Pergunta ao usuário após salvar a produção se deseja cadastrar os fechados."""
    t = tokens(page)
    local_txt = f" em {bairro_nome}" if bairro_nome else ""
    if eh_aumento_edicao:
        msg = (
            f"Você adicionou mais {plural(qtd_fechados_novos, 'imóvel fechado', 'imóveis fechados')}"
            f"{local_txt}. Quer cadastrar os endereços para recuperação?"
        )
    else:
        msg = (
            f"Você registrou {plural(qtd_fechados_novos, 'imóvel fechado', 'imóveis fechados')}"
            f"{local_txt}. Quer cadastrar os endereços para recuperação?"
        )

    def ao_cadastrar_agora(ev) -> None:
        page.pop_dialog()
        abrir_cadastro_recuperacao(
            page=page,
            tr_id=tr_id,
            bairro_id=bairro_id,
            bairro_nome=bairro_nome,
            data_origem=data_origem,
            producao_id=producao_id,
            total_previsto=qtd_fechados_novos,
        )

    dialog = ft.AlertDialog(
        title=ft.Text(
            "Cadastrar na recuperação?",
            size=FONT_SECAO,
            weight=ft.FontWeight.W_600,
            color=t.text,
        ),
        content=ft.Text(msg, size=FONT_CORPO, color=t.text_muted),
        actions=[
            ft.TextButton(
                "Agora não",
                height=ALTURA_TOQUE_MIN,
                on_click=lambda ev: page.pop_dialog(),
            ),
            botao_primario(
                page,
                "Cadastrar agora",
                on_click=ao_cadastrar_agora,
            ),
        ],
    )
    page.show_dialog(dialog)
    page.update()
    return dialog
