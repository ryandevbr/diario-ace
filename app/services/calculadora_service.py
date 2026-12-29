"""Cálculo de volume de depósitos e dosagem de larvicida.

Referência da tabela de dosagem:
Ministério da Saúde — Diretrizes Nacionais para Prevenção e Controle de
Epidemias de Dengue / Manual de Normas Técnicas para Controle de Vetores
(PNCD — referência de campo revisada em 2026-12).
"""

FONTE_TABELA_DOSAGEM = (
    "Referência: Ministério da Saúde (Manual Técnico PNCD — revisado em 12/2026)"
)
DATA_REFERENCIA_TABELA = "2026-12"


def parse_medida_cm(valor: str | int | float | None, nome: str = "Medida") -> float:
    """Converte medida em cm aceitando vírgula ou ponto e exigindo valor > 0."""
    if valor is None:
        raise ValueError(f"{nome} é obrigatória.")
    if isinstance(valor, str):
        texto = valor.strip().replace(",", ".")
        if not texto:
            raise ValueError(f"{nome} é obrigatória.")
        try:
            numero = float(texto)
        except ValueError as ex:
            raise ValueError(f"{nome} inválida: {valor!r}.") from ex
    else:
        try:
            numero = float(valor)
        except (TypeError, ValueError) as ex:
            raise ValueError(f"{nome} inválida: {valor!r}.") from ex

    if numero <= 0:
        raise ValueError(f"{nome} deve ser maior que zero.")
    return numero


def _validar_medidas_positivas(**medidas: float) -> None:
    for nome, val in medidas.items():
        if val <= 0:
            raise ValueError(f"{nome.capitalize()} deve ser maior que zero.")


def calcular_volume_retangular(
    comprimento_cm: float, largura_cm: float, altura_cm: float
) -> float:
    _validar_medidas_positivas(
        comprimento=comprimento_cm, largura=largura_cm, altura=altura_cm
    )
    # Converter cm para dm (dividir por 10), pois 1 dm³ = 1 litro
    c = comprimento_cm / 10
    l = largura_cm / 10
    h = altura_cm / 10
    return c * l * h


def calcular_volume_cilindrico(diametro_cm: float, altura_cm: float) -> float:
    _validar_medidas_positivas(diametro=diametro_cm, altura=altura_cm)
    d = diametro_cm / 10
    h = altura_cm / 10
    # Fórmula do manual: V = 0,8 * (D * D) * H
    return 0.8 * (d * d) * h


def calcular_volume_triangular(
    base_cm: float, largura_cm: float, altura_cm: float
) -> float:
    _validar_medidas_positivas(
        base=base_cm, largura=largura_cm, altura=altura_cm
    )
    b = base_cm / 10
    l = largura_cm / 10
    h = altura_cm / 10
    # Fórmula do manual: V = (Base * Largura * Altura) / 2
    return (b * l * h) / 2


def obter_dosagem(volume_litros: float) -> str:
    """Retorna a dosagem recomendada em colheres baseada na tabela do Ministério da Saúde."""
    if volume_litros <= 0:
        return "0 colheres"
    if volume_litros <= 50:
        return "Aproximadamente ½ colher"
    if volume_litros <= 100:
        return "Aproximadamente 1 colher"
    if volume_litros <= 200:
        return "Aproximadamente 1,5 colheres"
    if volume_litros <= 250:
        return "Aproximadamente 2 colheres"
    if volume_litros <= 300:
        return "Aproximadamente 2,5 colheres"
    if volume_litros <= 500:
        return "Aproximadamente 4 colheres"
    if volume_litros <= 1000:
        return "Aproximadamente 8 colheres"

    # Para volumes maiores que 1000L, a regra geral é 8 colheres a cada 1000L
    colheres = (volume_litros / 1000) * 8
    colheres_fmt = f"{colheres:.1f}".rstrip("0").rstrip(".").replace(".", ",")
    return f"Aproximadamente {colheres_fmt} colheres (volume > 1000L)"
