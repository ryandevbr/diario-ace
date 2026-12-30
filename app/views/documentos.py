from datetime import date
import io
import logging
from pathlib import Path
from typing import Callable
from PIL import Image
import flet as ft

from app.components.tema import (
    ALTURA_TOQUE_MIN,
    FONT_CORPO,
    FONT_LEGENDA,
    FONT_SECAO,
    RAIO_BOTAO,
    RAIO_CARD,
    RAIO_CHIP,
    SP_MD,
    SP_SM,
    SP_XS,
    plural,
    tokens,
)
from app.components.ui import (
    LABEL_TIPO_EVENTO,
    botao_icone,
    botao_primario,
    botao_secundario,
    campo_data_picker,
    card,
    chip_status,
    confirmar_exclusao,
    container_tela,
    snack,
    subtitulo_tela,
    titulo_secao,
)
from app.services import documento_service, evento_service
from app.services.documento_service import TIPOS_DOCUMENTO
from app.utils.datas import de_br, para_br
from app.utils.files import materializar_arquivo_picker, obter_file_picker
from app.utils.share import compartilhar_arquivo, salvar_arquivo_com_picker

logger = logging.getLogger(__name__)

TOM_TIPO_DOC: dict[str, str] = {
    "Ocorrência": "warning",
    "Atestado": "danger",
    "Folga": "primary",
    "Ponto": "neutro",
    "Outro": "neutro",
}


def _rotulo_evento(ev) -> str:
    tipo_lbl = LABEL_TIPO_EVENTO.get(ev.tipo, ev.tipo.capitalize())
    obs_parte = f" — {ev.observacao}" if ev.observacao else ""
    return f"{para_br(ev.data)} · {tipo_lbl}{obs_parte}"


def _ler_bytes_imagem(caminho: str | Path | None) -> bytes | None:
    if not caminho:
        return None
    try:
        arq = Path(caminho)
        if arq.is_file() and arq.stat().st_size > 0:
            return arq.read_bytes()
    except OSError:
        return None
    return None


def _calcular_dimensoes_imagem(
    dados_foto: bytes,
    largura_maxima: int,
    altura_maxima: int = 380,
) -> tuple[int, int]:
    """Calcula (largura, altura) preservando a proporção real dentro dos limites."""
    try:
        with Image.open(io.BytesIO(dados_foto)) as img:
            largura, altura = img.size
        if largura > 0 and altura > 0:
            escala = min(
                largura_maxima / float(largura),
                altura_maxima / float(altura),
            )
            larg_final = max(80, int(round(largura * escala)))
            alt_final = max(80, int(round(altura * escala)))
            return larg_final, alt_final
    except Exception:
        pass
    return largura_maxima, min(largura_maxima, altura_maxima)


def abrir_formulario_documento(
    page: ft.Page,
    doc_existente: dict | None = None,
    tipo_inicial: str | None = None,
    data_inicial: date | None = None,
    evento_inicial_id: int | None = None,
    on_salvo: Callable[[], None] | None = None,
) -> None:
    """Abre o formulário guiado para adicionar ou editar um documento."""
    pal = tokens(page)
    eh_edicao = doc_existente is not None

    tipo_padrao = (
        doc_existente["tipo"]
        if eh_edicao
        else (tipo_inicial if tipo_inicial in TIPOS_DOCUMENTO else TIPOS_DOCUMENTO[0])
    )
    data_padrao = (
        doc_existente["data"]
        if eh_edicao
        else (data_inicial or date.today())
    )
    evento_padrao = (
        doc_existente.get("evento_id")
        if eh_edicao
        else evento_inicial_id
    )

    estado: dict = {
        "tipo": tipo_padrao,
        "foto_staging": None,  # Path copiado imediatamente na seleção
        "foto_nome": "",
    }

    def _limpar_staging() -> None:
        antigo = estado.get("foto_staging")
        if antigo:
            try:
                p = Path(antigo)
                if p.is_file():
                    p.unlink()
            except OSError:
                pass
            estado["foto_staging"] = None

    # --- Foto (apenas ao adicionar novo documento) ---
    status_foto = ft.Text(
        "Nenhuma foto selecionada.",
        size=FONT_LEGENDA,
        color=pal.text_muted,
    )
    preview_box = ft.Container(visible=False)

    async def escolher_foto(e) -> None:
        picker = obter_file_picker(page)
        try:
            arquivos = await picker.pick_files(
                dialog_title="Escolher foto do documento",
                allow_multiple=False,
                file_type=ft.FilePickerFileType.IMAGE,
                with_data=True,
            )
        except Exception as ex:
            logger.exception("Erro ao abrir seletor de imagem: %s", ex)
            snack(
                page,
                "Não foi possível abrir a galeria. Tente novamente.",
                tom="danger",
            )
            return

        if not arquivos:
            return

        arq = arquivos[0]
        try:
            copia_local = materializar_arquivo_picker(
                arq, prefixo="doc_staging_"
            )
        except FileNotFoundError:
            snack(
                page,
                "A foto selecionada não está mais disponível. Selecione novamente.",
                tom="warning",
            )
            return
        except Exception as ex:
            logger.exception("Erro ao preparar foto selecionada: %s", ex)
            snack(
                page,
                "Não foi possível ler a foto escolhida. Selecione novamente.",
                tom="danger",
            )
            return

        _limpar_staging()
        estado["foto_staging"] = copia_local
        estado["foto_nome"] = getattr(arq, "name", None) or copia_local.name
        dados_prev = _ler_bytes_imagem(copia_local)
        if dados_prev:
            preview_box.content = ft.Image(
                src=dados_prev,
                width=120,
                height=120,
                fit=ft.BoxFit.COVER,
                border_radius=RAIO_BOTAO,
            )
            preview_box.visible = True
        else:
            preview_box.visible = False

        status_foto.value = f"Foto selecionada: {estado['foto_nome']}"
        status_foto.color = pal.primary
        page.update()

    # --- Tipo em chips tocáveis ---
    linha_chips = ft.Row(wrap=True, spacing=SP_SM, run_spacing=SP_SM)

    def render_chips_tipo() -> None:
        p = tokens(page)
        linha_chips.controls.clear()
        for t_doc in TIPOS_DOCUMENTO:
            selecionado = estado["tipo"] == t_doc

            def selecionar(ev, valor=t_doc):
                estado["tipo"] = valor
                render_chips_tipo()
                page.update()

            linha_chips.controls.append(
                ft.Container(
                    content=ft.Text(
                        t_doc,
                        size=FONT_CORPO,
                        weight=(
                            ft.FontWeight.W_600
                            if selecionado
                            else ft.FontWeight.W_500
                        ),
                        color=p.on_primary if selecionado else p.text,
                    ),
                    bgcolor=p.primary if selecionado else p.surface_alt,
                    border=ft.Border.all(
                        1, p.primary if selecionado else p.border
                    ),
                    border_radius=RAIO_CHIP,
                    padding=ft.Padding.symmetric(horizontal=14, vertical=10),
                    ink=True,
                    on_click=selecionar,
                )
            )

    render_chips_tipo()

    # --- Data, Observação e Vínculo com Evento ---
    campo_data, linha_data = campo_data_picker(page, data_padrao)
    campo_obs = ft.TextField(
        label="Observação (opcional)",
        value=(doc_existente.get("observacao") or "") if eh_edicao else "",
        multiline=True,
        min_lines=2,
        max_lines=4,
    )

    eventos_recentes = evento_service.listar_eventos_recentes(limite=20)
    opcoes_eventos = [ft.dropdown.Option(key="", text="Nenhum evento vinculado")]
    ids_presentes = set()
    for ev in eventos_recentes:
        opcoes_eventos.append(
            ft.dropdown.Option(key=str(ev.id), text=_rotulo_evento(ev))
        )
        ids_presentes.add(ev.id)
    if evento_padrao and evento_padrao not in ids_presentes:
        ev_extra = evento_service.buscar_por_id(evento_padrao)
        if ev_extra:
            opcoes_eventos.append(
                ft.dropdown.Option(
                    key=str(ev_extra.id), text=_rotulo_evento(ev_extra)
                )
            )

    dropdown_evento = ft.Dropdown(
        label="Evento vinculado (opcional)",
        options=opcoes_eventos,
        value=str(evento_padrao) if evento_padrao else "",
    )

    def salvar(e) -> None:
        try:
            d_doc = de_br(campo_data.value)
        except ValueError:
            snack(
                page,
                "Data inválida. Use o formato DD/MM/AAAA.",
                tom="danger",
            )
            return

        if not eh_edicao:
            foto_staging = estado.get("foto_staging")
            if foto_staging is None or not Path(foto_staging).is_file():
                snack(
                    page,
                    "A foto selecionada não está disponível. Selecione a imagem novamente.",
                    tom="warning",
                )
                return

        ev_id = int(dropdown_evento.value) if dropdown_evento.value else None
        obs = (campo_obs.value or "").strip() or None

        try:
            if eh_edicao:
                documento_service.atualizar_documento(
                    doc_id=doc_existente["id"],
                    tipo=estado["tipo"],
                    data_doc=d_doc,
                    observacao=obs,
                    evento_id=ev_id,
                )
                msg_ok = "Documento atualizado."
            else:
                documento_service.adicionar_documento(
                    tipo=estado["tipo"],
                    data_doc=d_doc,
                    origem_foto=estado["foto_staging"],
                    observacao=obs,
                    evento_id=ev_id,
                )
                _limpar_staging()
                msg_ok = "Documento salvo com sucesso."
        except FileNotFoundError:
            snack(
                page,
                "A foto selecionada não foi encontrada. Selecione a imagem novamente.",
                tom="warning",
            )
            return
        except Exception as ex:
            logger.exception("Erro ao salvar documento: %s", ex)
            snack(
                page,
                "Não foi possível salvar o documento. Tente novamente.",
                tom="danger",
            )
            return

        page.pop_dialog()
        snack(page, msg_ok)
        if callable(on_salvo):
            on_salvo()
        page.update()

    controles_form: list[ft.Control] = []
    if not eh_edicao:
        controles_form.extend(
            [
                ft.Row(
                    [
                        botao_primario(
                            page,
                            "Escolher foto da galeria",
                            on_click=escolher_foto,
                            icone=ft.Icons.PHOTO_LIBRARY_OUTLINED,
                            expand=True,
                        )
                    ]
                ),
                status_foto,
                preview_box,
                ft.Text(
                    "A foto é otimizada automaticamente para economizar espaço.",
                    size=FONT_LEGENDA,
                    color=pal.text_muted,
                ),
            ]
        )

    controles_form.extend(
        [
            ft.Text(
                "Tipo de documento",
                size=FONT_CORPO,
                weight=ft.FontWeight.W_600,
                color=pal.text,
            ),
            linha_chips,
            linha_data,
            campo_obs,
            dropdown_evento,
        ]
    )

    dialog = ft.AlertDialog(
        title=ft.Text("Editar documento" if eh_edicao else "Novo documento"),
        content=ft.Container(
            width=360,
            content=ft.Column(
                controles_form,
                tight=True,
                spacing=SP_MD,
                scroll=ft.ScrollMode.AUTO,
            ),
        ),
        actions=[
            ft.TextButton(
                "Cancelar",
                height=ALTURA_TOQUE_MIN,
                on_click=lambda ev: (_limpar_staging(), page.pop_dialog()),
            ),
            botao_primario(page, "Salvar", on_click=salvar),
        ],
    )
    page.show_dialog(dialog)


def _abrir_visualizador_documento(
    page: ft.Page,
    doc: dict,
    on_alterado: Callable[[], None],
) -> None:
    """Abre a foto em tela cheia com zoom e ações (compartilhar, salvar, editar, excluir)."""
    pal = tokens(page)
    arq_path = doc.get("arquivo_path") or ""
    arq_existe = bool(arq_path) and Path(arq_path).is_file()
    data_br = para_br(doc["data"])
    nome_export = f"documento_{doc['tipo'].lower()}_{doc['data'].isoformat()}.jpg"

    async def acao_compartilhar(e) -> None:
        if not arq_existe:
            snack(page, "Arquivo da foto não encontrado.", tom="warning")
            return
        ok = await compartilhar_arquivo(
            page,
            arq_path,
            mime_type="image/jpeg",
            texto=f"{doc['tipo']} — {data_br}",
            nome_arquivo=nome_export,
        )
        if not ok:
            snack(
                page,
                "Compartilhamento indisponível neste aparelho.",
                tom="warning",
            )

    async def acao_exportar(e) -> None:
        if not arq_existe:
            snack(page, "Arquivo da foto não encontrado.", tom="warning")
            return
        try:
            dados = Path(arq_path).read_bytes()
        except Exception as ex:
            logger.exception("Erro ao ler foto para exportação: %s", ex)
            snack(page, "Não foi possível ler a foto.", tom="danger")
            return
        await salvar_arquivo_com_picker(
            page=page,
            nome_arquivo=nome_export,
            dados_bytes=dados,
            allowed_extensions=["jpg", "jpeg"],
            titulo_dialogo="Exportar foto do documento",
            msg_sucesso="Foto exportada com sucesso.",
        )

    def acao_editar(e) -> None:
        page.pop_dialog()
        abrir_formulario_documento(
            page,
            doc_existente=doc,
            on_salvo=on_alterado,
        )

    def acao_excluir(e) -> None:
        def _confirmar() -> None:
            documento_service.remover_documento(doc["id"])
            snack(page, "Documento excluído.", tom="warning")
            on_alterado()
            page.update()

        page.pop_dialog()
        confirmar_exclusao(
            page,
            "Excluir documento?",
            f"{doc['tipo']} de {data_br}. A foto salva no app será removida.",
            _confirmar,
        )

    largura_tela = getattr(page, "width", None) or 360
    altura_tela = getattr(page, "height", None) or 720
    # Desconta inset_padding (16*2) + content_padding (16*2) = 64
    largura_dialog = max(240, min(int(largura_tela) - 64, 380))
    altura_max_img = max(180, min(int(altura_tela * 0.42), 340))

    dados_foto = _ler_bytes_imagem(arq_path)
    if dados_foto:
        larg_img, alt_img = _calcular_dimensoes_imagem(
            dados_foto,
            largura_maxima=largura_dialog,
            altura_maxima=altura_max_img,
        )
        area_imagem: ft.Control = ft.Row(
            [
                ft.Container(
                    width=larg_img,
                    height=alt_img,
                    bgcolor=None,
                    border_radius=RAIO_CARD,
                    clip_behavior=ft.ClipBehavior.HARD_EDGE,
                    content=ft.InteractiveViewer(
                        width=larg_img,
                        height=alt_img,
                        min_scale=1.0,
                        max_scale=5.0,
                        clip_behavior=ft.ClipBehavior.HARD_EDGE,
                        content=ft.Image(
                            src=dados_foto,
                            width=larg_img,
                            height=alt_img,
                            fit=ft.BoxFit.CONTAIN,
                        ),
                    ),
                )
            ],
            alignment=ft.MainAxisAlignment.CENTER,
        )
    else:
        area_imagem = ft.Container(
            padding=SP_MD,
            bgcolor=None,
            border_radius=RAIO_CARD,
            alignment=ft.Alignment(0, 0),
            content=ft.Text(
                "Foto não encontrada neste aparelho.",
                size=FONT_CORPO,
                color=pal.text_muted,
            ),
        )

    meta_controles: list[ft.Control] = [
        area_imagem,
        ft.Text(
            "Use pinça ou rolagem para dar zoom na imagem.",
            size=FONT_LEGENDA,
            color=pal.text_muted,
        ),
    ]
    if doc.get("observacao"):
        meta_controles.append(
            ft.Text(doc["observacao"], size=FONT_CORPO, color=pal.text)
        )
    if doc.get("evento_id") and doc.get("evento_data"):
        ev_tipo_lbl = LABEL_TIPO_EVENTO.get(
            doc["evento_tipo"], str(doc["evento_tipo"] or "").capitalize()
        )
        meta_controles.append(
            ft.Text(
                f"Evento vinculado: {para_br(doc['evento_data'])} · {ev_tipo_lbl}",
                size=FONT_LEGENDA,
                color=pal.primary,
            )
        )

    # Grade 2x2 com Row normal (evita Wrap dentro de AlertDialog, que falha no Flutter)
    barra_acoes = ft.Column(
        [
            ft.Row(
                [
                    botao_secundario(
                        page,
                        "Compartilhar",
                        on_click=acao_compartilhar,
                        icone=ft.Icons.SHARE_OUTLINED,
                        expand=True,
                    ),
                    botao_secundario(
                        page,
                        "Salvar",
                        on_click=acao_exportar,
                        icone=ft.Icons.DOWNLOAD_OUTLINED,
                        expand=True,
                    ),
                ],
                spacing=SP_SM,
            ),
            ft.Row(
                [
                    botao_secundario(
                        page,
                        "Editar",
                        on_click=acao_editar,
                        icone=ft.Icons.EDIT_OUTLINED,
                        expand=True,
                    ),
                    botao_secundario(
                        page,
                        "Excluir",
                        on_click=acao_excluir,
                        icone=ft.Icons.DELETE_OUTLINE,
                        perigo=True,
                        expand=True,
                    ),
                ],
                spacing=SP_SM,
            ),
        ],
        spacing=SP_SM,
        tight=True,
    )
    meta_controles.append(barra_acoes)

    dialog = ft.AlertDialog(
        scrollable=True,
        bgcolor=pal.surface,
        inset_padding=ft.Padding.symmetric(horizontal=16, vertical=24),
        title_padding=ft.Padding.only(left=16, right=8, top=12, bottom=4),
        content_padding=ft.Padding.only(left=16, right=16, top=4, bottom=16),
        title=ft.Row(
            [
                chip_status(
                    page,
                    doc["tipo"],
                    tom=TOM_TIPO_DOC.get(doc["tipo"], "neutro"),
                ),
                ft.Text(
                    data_br,
                    size=FONT_SECAO,
                    weight=ft.FontWeight.W_600,
                    color=pal.text,
                    expand=True,
                ),
                botao_icone(
                    page,
                    ft.Icons.CLOSE,
                    lambda ev: page.pop_dialog(),
                    tooltip="Fechar",
                ),
            ],
            spacing=SP_SM,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        content=ft.Container(
            width=largura_dialog,
            content=ft.Column(
                meta_controles,
                tight=True,
                spacing=SP_SM,
            ),
        ),
    )
    page.show_dialog(dialog)


def build(page: ft.Page) -> ft.Control:
    estado = {"tipo": "Todos", "busca": ""}

    resumo_topo = subtitulo_tela(page, "")
    lista_docs = ft.Column(spacing=SP_SM)
    linha_filtros = ft.Row(wrap=True, spacing=SP_SM, run_spacing=SP_SM)

    def carregar_lista() -> None:
        pal = tokens(page)
        docs = documento_service.listar_documentos(
            tipo=estado["tipo"],
            busca=estado["busca"],
        )
        resumo_topo.value = plural(len(docs), "documento", "documentos")
        lista_docs.controls.clear()

        if not docs:
            lista_docs.controls.append(
                card(
                    page,
                    ft.Column(
                        [
                            ft.Text(
                                "Nenhum documento encontrado.",
                                size=FONT_CORPO,
                                weight=ft.FontWeight.W_600,
                                color=pal.text,
                            ),
                            ft.Text(
                                "Toque em 'Adicionar documento' para guardar fotos de ocorrências, atestados, folgas ou ponto.",
                                size=FONT_LEGENDA,
                                color=pal.text_muted,
                            ),
                        ],
                        spacing=SP_XS,
                    ),
                )
            )
            return

        for doc in docs:
            arq_path = doc.get("arquivo_path") or ""
            dados_thumb = _ler_bytes_imagem(arq_path)
            if dados_thumb:
                miniatura: ft.Control = ft.Image(
                    src=dados_thumb,
                    width=64,
                    height=64,
                    fit=ft.BoxFit.COVER,
                    border_radius=RAIO_BOTAO,
                )
            else:
                miniatura = ft.Container(
                    width=64,
                    height=64,
                    bgcolor=pal.surface_alt,
                    border_radius=RAIO_BOTAO,
                    alignment=ft.Alignment(0, 0),
                    content=ft.Icon(
                        ft.Icons.IMAGE_NOT_SUPPORTED_OUTLINED,
                        color=pal.text_muted,
                    ),
                )

            col_info: list[ft.Control] = [
                ft.Row(
                    [
                        chip_status(
                            page,
                            doc["tipo"],
                            tom=TOM_TIPO_DOC.get(doc["tipo"], "neutro"),
                        ),
                        ft.Text(
                            para_br(doc["data"]),
                            size=FONT_CORPO,
                            weight=ft.FontWeight.W_600,
                            color=pal.text,
                        ),
                    ],
                    spacing=SP_SM,
                    wrap=True,
                ),
            ]
            if doc.get("observacao"):
                col_info.append(
                    ft.Text(
                        doc["observacao"],
                        size=FONT_LEGENDA,
                        color=pal.text,
                        max_lines=2,
                        overflow=ft.TextOverflow.ELLIPSIS,
                    )
                )
            if doc.get("evento_id") and doc.get("evento_data"):
                ev_lbl = LABEL_TIPO_EVENTO.get(
                    doc["evento_tipo"],
                    str(doc["evento_tipo"] or "").capitalize(),
                )
                col_info.append(
                    ft.Text(
                        f"Evento: {para_br(doc['evento_data'])} · {ev_lbl}",
                        size=FONT_LEGENDA,
                        color=pal.primary,
                    )
                )

            def abrir_detalhe(e, d=doc):
                _abrir_visualizador_documento(
                    page,
                    d,
                    on_alterado=lambda: (carregar_lista(), page.update()),
                )

            lista_docs.controls.append(
                ft.Container(
                    bgcolor=pal.surface,
                    border=ft.Border.all(1, pal.border),
                    border_radius=RAIO_CARD,
                    padding=SP_MD,
                    ink=True,
                    on_click=abrir_detalhe,
                    content=ft.Row(
                        [
                            miniatura,
                            ft.Column(col_info, spacing=SP_XS, expand=True),
                            ft.Icon(
                                ft.Icons.CHEVRON_RIGHT,
                                color=pal.text_muted,
                            ),
                        ],
                        spacing=SP_MD,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                )
            )

    def render_filtros() -> None:
        pal = tokens(page)
        linha_filtros.controls.clear()
        for opcao in ("Todos", *TIPOS_DOCUMENTO):
            ativo = estado["tipo"] == opcao

            def escolher_filtro(e, valor=opcao):
                estado["tipo"] = valor
                render_filtros()
                carregar_lista()
                page.update()

            linha_filtros.controls.append(
                ft.Container(
                    content=ft.Text(
                        opcao,
                        size=FONT_LEGENDA,
                        weight=(
                            ft.FontWeight.W_600
                            if ativo
                            else ft.FontWeight.W_500
                        ),
                        color=pal.on_primary if ativo else pal.text,
                    ),
                    bgcolor=pal.primary if ativo else pal.surface_alt,
                    border=ft.Border.all(
                        1, pal.primary if ativo else pal.border
                    ),
                    border_radius=RAIO_CHIP,
                    padding=ft.Padding.symmetric(horizontal=12, vertical=8),
                    ink=True,
                    on_click=escolher_filtro,
                )
            )

    def ao_buscar(e) -> None:
        estado["busca"] = e.control.value or ""
        carregar_lista()
        page.update()

    campo_busca = ft.TextField(
        label="Buscar na observação",
        prefix_icon=ft.Icons.SEARCH,
        on_change=ao_buscar,
    )

    def novo_documento(e) -> None:
        abrir_formulario_documento(
            page,
            on_salvo=lambda: (carregar_lista(), page.update()),
        )

    render_filtros()
    carregar_lista()

    return container_tela(
        page,
        [
            resumo_topo,
            ft.Row(
                [
                    botao_primario(
                        page,
                        "Adicionar documento",
                        on_click=novo_documento,
                        icone=ft.Icons.ADD_A_PHOTO_OUTLINED,
                        expand=True,
                    )
                ]
            ),
            card(
                page,
                ft.Column(
                    [
                        titulo_secao(page, "Filtrar"),
                        campo_busca,
                        linha_filtros,
                    ],
                    spacing=SP_SM,
                ),
            ),
            lista_docs,
        ],
    )
