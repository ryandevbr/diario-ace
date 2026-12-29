from datetime import date
from typing import Callable
import flet as ft

from app.components.tema import (
    ALTURA_TOQUE_MIN,
    FONT_CORPO,
    FONT_LEGENDA,
    FONT_SECAO,
    RAIO_BOTAO,
    SP_MD,
    SP_SM,
    SP_XS,
    plural,
    tokens,
)
from app.components.ui import botao_primario, botao_secundario, chip_status, snack
from app.services import recuperacao_service
from app.utils.datas import para_br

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


class CadastroRecuperacaoSequencial:
    """Cadastro sequencial de endereços fechados a partir de um lançamento de produção."""

    def __init__(
        self,
        page: ft.Page,
        tr_id: int,
        bairro_id: int | None,
        bairro_nome: str,
        data_origem: date,
        producao_id: int | None,
        total_previsto: int,
        on_finish: Callable[[int], None] | None = None,
    ) -> None:
        self.page = page
        self.tr_id = tr_id
        self.bairro_id = bairro_id
        self.bairro_nome = bairro_nome or "Sem bairro"
        self.data_origem = data_origem
        self.producao_id = producao_id
        self.total_previsto = max(1, total_previsto)
        self.on_finish = on_finish

        self.cadastrados = 0
        self.ruas_existentes = recuperacao_service.listar_ruas_do_bairro(
            bairro_id
        )

        self.dd_quarteirao = ft.Dropdown(
            label="Quarteirão",
            options=[ft.dropdown.Option(key=q, text=q) for q in QUARTEIROES],
            value="1",
            expand=True,
        )
        self.dd_lado = ft.Dropdown(
            label="Lado",
            options=[ft.dropdown.Option(key=l, text=l) for l in LADOS],
            value="Lado 1",
            expand=True,
        )
        self.campo_rua = ft.TextField(
            label="Rua",
            hint_text="Ex.: Guanabara",
            on_change=self._atualizar_sugestoes,
        )
        self.campo_numero = ft.TextField(
            label="Número",
            hint_text="Ex.: 130A",
        )
        self.campo_obs = ft.TextField(label="Observação (opcional)")
        self.sugestoes_row = ft.Row(spacing=SP_XS, wrap=True)
        self.lbl_progresso = ft.Text("", size=FONT_LEGENDA)
        self.lbl_erro = ft.Text("", size=FONT_LEGENDA)
        self.dialog: ft.AlertDialog | None = None

    def _atualizar_progresso(self) -> None:
        t = tokens(self.page)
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

    def _atualizar_sugestoes(self, e=None) -> None:
        t = tokens(self.page)
        termo = (self.campo_rua.value or "").strip().lower()
        self.sugestoes_row.controls.clear()

        if termo:
            combinacoes = [
                r
                for r in self.ruas_existentes
                if termo in r.lower() and r.lower() != termo
            ][:5]
        else:
            combinacoes = self.ruas_existentes[:5]

        for rua_sug in combinacoes:
            def _escolher(ev, nome=rua_sug) -> None:
                self.campo_rua.value = nome
                self._atualizar_sugestoes()
                self.page.update()

            self.sugestoes_row.controls.append(
                ft.TextButton(
                    rua_sug,
                    on_click=_escolher,
                    style=ft.ButtonStyle(
                        bgcolor=t.surface_alt,
                        color=t.text,
                        side=ft.BorderSide(1, t.border),
                        shape=ft.RoundedRectangleBorder(radius=RAIO_BOTAO),
                        padding=ft.Padding.symmetric(
                            horizontal=SP_SM, vertical=SP_XS
                        ),
                        text_style=ft.TextStyle(size=FONT_LEGENDA),
                    ),
                )
            )
        if e is not None:
            self.page.update()

    def salvar_atual(self) -> bool:
        t = tokens(self.page)
        rua = (self.campo_rua.value or "").strip()
        numero = (self.campo_numero.value or "").strip()
        if not rua or not numero:
            self.lbl_erro.value = "Rua e número são obrigatórios."
            self.lbl_erro.color = t.danger
            self.page.update()
            return False

        rua_cap = capitalizar_rua(rua)
        obs = (self.campo_obs.value or "").strip() or None

        recuperacao_service.adicionar(
            tr_id=self.tr_id,
            quarteirao=self.dd_quarteirao.value or "",
            lado=self.dd_lado.value or "",
            rua=rua_cap,
            numero=numero,
            observacao=obs,
            bairro_id=self.bairro_id,
            data_origem=self.data_origem,
            producao_id=self.producao_id,
        )
        self.cadastrados += 1
        if rua_cap not in self.ruas_existentes:
            self.ruas_existentes.append(rua_cap)
            self.ruas_existentes.sort(key=str.lower)

        # Mantém quarteirão, lado e rua para agilizar cadastro na mesma quadra
        self.campo_rua.value = rua_cap
        self.campo_numero.value = ""
        self.campo_obs.value = ""
        self.lbl_erro.value = ""
        self._atualizar_progresso()
        self._atualizar_sugestoes()
        self.page.update()
        return True

    def concluir(self, salvar_se_preenchido: bool = False) -> None:
        if salvar_se_preenchido:
            rua = (self.campo_rua.value or "").strip()
            numero = (self.campo_numero.value or "").strip()
            if rua and numero:
                self.salvar_atual()

        try:
            self.page.pop_dialog()
            self.page.update()
        except Exception:
            pass

        if self.cadastrados > 0:
            snack(
                self.page,
                f"{plural(self.cadastrados, 'endereço cadastrado', 'endereços cadastrados')} para recuperação.",
            )
        if callable(self.on_finish):
            self.on_finish(self.cadastrados)

    def abrir(self) -> ft.AlertDialog:
        t = tokens(self.page)
        self._atualizar_progresso()
        self._atualizar_sugestoes()

        def ao_salvar_e_outro(e) -> None:
            self.salvar_atual()

        def ao_concluir(e) -> None:
            self.concluir(salvar_se_preenchido=True)

        self.dialog = ft.AlertDialog(
            modal=True,
            title=ft.Column(
                [
                    ft.Text(
                        "Cadastrar recuperação",
                        size=FONT_SECAO,
                        weight=ft.FontWeight.W_600,
                        color=t.text,
                    ),
                    ft.Row(
                        [
                            chip_status(
                                self.page,
                                f"{self.bairro_nome} · {para_br(self.data_origem)}",
                                tom="primary",
                            ),
                            self.lbl_progresso,
                        ],
                        spacing=SP_SM,
                        wrap=True,
                    ),
                ],
                spacing=SP_XS,
                tight=True,
            ),
            content=ft.Column(
                [
                    ft.Row([self.dd_quarteirao, self.dd_lado], spacing=SP_SM),
                    self.campo_rua,
                    self.sugestoes_row,
                    self.campo_numero,
                    self.campo_obs,
                    self.lbl_erro,
                ],
                tight=True,
                spacing=SP_SM,
                width=380,
                scroll=ft.ScrollMode.AUTO,
            ),
            actions=[
                botao_secundario(
                    self.page, "Concluir", on_click=ao_concluir
                ),
                botao_primario(
                    self.page,
                    "Salvar e adicionar outro",
                    on_click=ao_salvar_e_outro,
                ),
            ],
        )
        self.page.show_dialog(self.dialog)
        self.page.update()
        return self.dialog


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
        cadastro = CadastroRecuperacaoSequencial(
            page=page,
            tr_id=tr_id,
            bairro_id=bairro_id,
            bairro_nome=bairro_nome,
            data_origem=data_origem,
            producao_id=producao_id,
            total_previsto=qtd_fechados_novos,
        )
        cadastro.abrir()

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
