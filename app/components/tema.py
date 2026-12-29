from dataclasses import dataclass
import flet as ft


@dataclass(frozen=True)
class Paleta:
    """Tokens semânticos de cor com contraste mínimo >= 4.5:1."""

    bg: str
    surface: str
    surface_alt: str
    border: str
    text: str
    text_muted: str
    primary: str
    on_primary: str
    primary_soft: str
    primary_on_soft: str
    success: str
    success_soft: str
    success_on_soft: str
    warning: str
    warning_soft: str
    warning_on_soft: str
    danger: str
    danger_soft: str
    danger_on_soft: str
    neutral_soft: str
    neutral_on_soft: str
    track: str


PALETA_CLARA = Paleta(
    bg="#F7F8F7",
    surface="#FFFFFF",
    surface_alt="#EEF1EF",
    border="#D5DCD8",
    text="#1A1D1B",
    text_muted="#4F5753",
    primary="#0B6E5D",
    on_primary="#FFFFFF",
    primary_soft="#E3F2EE",
    primary_on_soft="#085447",
    success="#1B7A43",
    success_soft="#E4F4EA",
    success_on_soft="#135A31",
    warning="#9A5B00",
    warning_soft="#FEF3DC",
    warning_on_soft="#7A4700",
    danger="#C62828",
    danger_soft="#FDEAEA",
    danger_on_soft="#9E1C1C",
    neutral_soft="#E8ECEA",
    neutral_on_soft="#3B423F",
    track="#DFE5E2",
)

PALETA_ESCURA = Paleta(
    bg="#121614",
    surface="#1C211E",
    surface_alt="#252C28",
    border="#323B36",
    text="#F1F4F2",
    text_muted="#A8B3AD",
    primary="#26A690",
    on_primary="#081C18",
    primary_soft="#1A3530",
    primary_on_soft="#7CE0CE",
    success="#4CAF72",
    success_soft="#193324",
    success_on_soft="#8CE0AC",
    warning="#F0A830",
    warning_soft="#382A12",
    warning_on_soft="#F8CE78",
    danger="#EF6C6C",
    danger_soft="#3B1D1D",
    danger_on_soft="#F8B4B4",
    neutral_soft="#2A322E",
    neutral_on_soft="#CBD4CF",
    track="#2D3631",
)

# Escala tipográfica fixa
FONT_TITULO = 22
FONT_SECAO = 16
FONT_CORPO = 14
FONT_LEGENDA = 12
FONT_KPI = 32

# Espaçamento em múltiplos de 4/8
SP_XS = 4
SP_SM = 8
SP_MD = 12
SP_LG = 16
SP_XL = 24

PADDING_TELA = 16
RAIO_CARD = 12
RAIO_BOTAO = 10
RAIO_CHIP = 16
ALTURA_TOQUE_MIN = 48

TEMA_PADRAO = "light"

MAPA_THEME_MODE: dict[str, ft.ThemeMode] = {
    "light": ft.ThemeMode.LIGHT,
    "dark": ft.ThemeMode.DARK,
    "system": ft.ThemeMode.SYSTEM,
}


def resolver_theme_mode(modo: str | None) -> ft.ThemeMode:
    """Converte string ('light', 'dark', 'system') para ft.ThemeMode. Padrão: claro."""
    return MAPA_THEME_MODE.get(modo or TEMA_PADRAO, ft.ThemeMode.LIGHT)


def tema_escuro_ativo(page: ft.Page) -> bool:
    """Indica se o tema efetivo atual da página é escuro."""
    if page.theme_mode == ft.ThemeMode.DARK:
        return True
    if page.theme_mode == ft.ThemeMode.LIGHT:
        return False
    brilho = getattr(page, "platform_brightness", None)
    return brilho == ft.Brightness.DARK


def tokens(page: ft.Page) -> Paleta:
    """Retorna a paleta ativa para o tema atual da página."""
    return PALETA_ESCURA if tema_escuro_ativo(page) else PALETA_CLARA


def construir_tema_flet(paleta: Paleta) -> ft.Theme:
    """Constrói ft.Theme do Flet alinhado aos tokens da paleta."""
    return ft.Theme(
        color_scheme_seed=paleta.primary,
        scaffold_bgcolor=paleta.bg,
        color_scheme=ft.ColorScheme(
            primary=paleta.primary,
            on_primary=paleta.on_primary,
            surface=paleta.surface,
            on_surface=paleta.text,
            on_surface_variant=paleta.text_muted,
            outline=paleta.border,
            error=paleta.danger,
        ),
        visual_density=ft.VisualDensity.COMFORTABLE,
    )


def aplicar_tema_pagina(page: ft.Page, modo: str | None = None) -> Paleta:
    """Configura theme, dark_theme, theme_mode e bgcolor na página."""
    if modo is not None:
        page.theme_mode = resolver_theme_mode(modo)
    page.theme = construir_tema_flet(PALETA_CLARA)
    page.dark_theme = construir_tema_flet(PALETA_ESCURA)
    p = tokens(page)
    page.bgcolor = p.bg
    return p


# --- Helpers de formatação humana ---


def fmt_num(valor: int | float | None, casas: int = 1) -> str:
    """Formata número removendo '.0' desnecessário e usando vírgula decimal."""
    if valor is None:
        return "—"
    if isinstance(valor, int):
        return str(valor)
    if float(valor).is_integer():
        return str(int(round(valor)))
    texto = f"{float(valor):.{casas}f}".rstrip("0").rstrip(".")
    return texto.replace(".", ",")


def fmt_duracao(fracao: float | str | None) -> str:
    """Converte fração de dia (1.0, 0.5, 0.25) em rótulo humano."""
    try:
        val = float(fracao)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return "Dia todo"
    if abs(val - 1.0) < 1e-6:
        return "Dia todo"
    if abs(val - 0.5) < 1e-6:
        return "Meio período"
    if abs(val - 0.25) < 1e-6:
        return "Um quarto do dia"
    return f"{fmt_num(val, casas=2)} dia"


def plural(n: int, singular: str, plural_forma: str) -> str:
    """Retorna contagem com concordância singular/plural (ex.: '1 endereço')."""
    return f"{n} {singular if abs(n) == 1 else plural_forma}"
