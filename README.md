# Diário ACE

Aplicativo mobile para agentes de combate a endemias registrarem produção
diária, controlarem metas por ciclo (TR), organizarem listas de recuperação
de imóveis fechados e gerarem relatórios em PDF.

Desenvolvido em Python com [Flet](https://flet.dev) 1.0, roda offline no
Android e foi projetado para uso real em campo: alto contraste sob sol,
alvos de toque amplos e lançamento rápido.

---

## Screenshots

| Hoje | Meu TR |
|---|---|
| ![Tela Hoje](docs/screenshot_hoje.jpg) | ![Meu TR](docs/screenshot_meu_tr.jpg) |

**Relatório em PDF gerado pelo app:**

![Relatório de TR](docs/screenshot_relatorio.jpg)

---

## Funcionalidades

- **Produção diária (multi-bairro e multi-atividade)** — registro de imóveis
  trabalhados, fechados, resgatados, recusados e observações por
  `data + bairro + atividade`, com stepper numérico sem teto artificial.
- **Card de arboviroses (InfoDengue)** — consulta assíncrona à API pública
  do InfoDengue (dengue e chikungunya em Timóteo/MG), com cache local de 24h
  e fallback offline.
- **Metas por TR** — 6 ciclos bimestrais por ano com meta mínima e máxima
  configuráveis. Cálculo automático da meta diária sobre o realizado até
  ontem, descontando fins de semana e eventos (feriados, férias, reuniões,
  chuva, etc. registrados no **Calendário**).
- **Croquis por bairro** — anexo de mapas em imagem (`.jpg`, `.jpeg`, `.png`)
  ou `.pdf` por bairro, com visualizador com zoom diretamente no formulário
  de produção.
- **Calendário de eventos** — registro de feriados, férias, atestados,
  reuniões, capacitações, folgas, chuvas, deslocamentos e compensações de
  banco de horas.
- **Histórico** — consulta por ano e TR, visão diária ou semanal, edição e
  exclusão com confirmação, importação de planilhas `.xlsx`/`.csv` e
  exportação/compartilhamento de PDFs.
- **Lista de recuperação** — cadastro de imóveis fechados com quarteirão,
  lado, rua e número, filtros por status/quarteirão e exportação em PDF.
- **Calculadora de larvicida** — cálculo de volume (retangular, cilíndrico e
  triangular) e dosagem recomendada segundo o Manual Técnico do Ministério da
  Saúde (PNCD).
- **Banco de horas** — controle de horas extras trabalhadas e compensações,
  com saldo no menu lateral, chip na tela Hoje e importação de extrato.
- **Backup em ZIP (com croquis)** — backup manual e automático (a cada 24h)
  em `.zip` contendo `dados.json` e a pasta `croquis/` (PDFs e imagens), com
  validação completa antes da restauração e cópia pública no Android em
  `Documents/BackupACE/`. Compatível com backups `.json` legados.
- **Atualização via app** — checagem automática de nova versão no Android via
  `version.json`, download em blocos com validação de assinatura ZIP/APK e
  abertura do instalador nativo.
- **Tema claro (padrão sob sol), escuro ou sistema**, e cadastro rápido de
  bairros (com opção de carregar os bairros de Timóteo/MG em Configurações).

---

## Tecnologias

| Camada | Tecnologia |
|---|---|
| Interface | [Flet](https://flet.dev) `1.0.4` (Flutter) |
| Banco de dados | SQLite |
| Geração de PDF | ReportLab |
| Planilhas | openpyxl |
| Certificados SSL | certifi |
| Empacotamento | `flet build apk` |

---

## Como rodar localmente

Requer **Python 3.11+**.

```bash
git clone https://github.com/ryandevbr/diario-ace.git
cd diario-ace
python -m venv .venv
.venv\Scripts\activate     # Windows
# source .venv/bin/activate  # Linux/macOS
pip install -r requirements.txt
cd app
flet run main.py
```

Para rodar a suíte de testes:

```bash
pytest -v
```

---

## Processo de release e geração do APK

Requer **Flutter SDK**, **JDK 17+** e **Android SDK** instalados.

A fonte de verdade da versão e dependências é `app/pyproject.toml` (mantido
sincronizado com `requirements.txt`):

1. Incremente `version` e `build_number` em `app/pyproject.toml` (nunca
   altere `org` nem `app_id`, pois isso quebra atualizações e dados locais).
2. Gere o APK:
   ```bash
   python -X utf8 -m flet.cli build apk app --build-number <NOVO_BUILD> --no-rich-output --yes
   ```
   O arquivo gerado fica em `app/build/apk/diario_ace.apk`.
3. Crie a Release no GitHub e faça upload do asset `diario_ace.apk`.
4. **Por último**, atualize `version.json` na branch `main` com o novo
   `latest_version`, a URL direta do asset (`.../releases/download/vX.Y.Z/diario_ace.apk`)
   e o `changelog`.

---

## Estrutura do projeto

```
diario-ace/
├── .github/workflows/ci.yml  # CI com pytest
├── app/
│   ├── main.py               # Ponto de entrada, AppBar, Drawer e updater
│   ├── database.py           # Schema e migrações do SQLite
│   ├── models.py             # Dataclasses
│   ├── pyproject.toml        # Metadados, versão, splash, permissões e deps
│   ├── components/           # Sistema de design (tema.py, ui.py, formularios.py)
│   ├── services/             # Regras de negócio (produção, metas, backup, arboviroses, ...)
│   ├── utils/                # Helpers (datas, arquivos, planilha, compartilhamento)
│   ├── views/                # Telas (Hoje, Boletim, Meu TR, Calendário, Histórico, ...)
│   └── assets/               # Ícone e splash
├── tests/                    # Testes automatizados (pytest)
├── version.json              # Metadados da última versão publicada
├── requirements.txt          # Dependências fixadas (espelho do pyproject.toml)
└── README.md
```

---

## Banco de dados e backups

O banco fica em `data/controle_ace.db` (desktop) ou no diretório privado do
app (Android). Use **Exportar backup** em Configurações para gerar um `.zip`
com todos os dados e croquis. O backup automático roda a cada 24 horas em
`data/backups/` e, no Android, também copia para `Documents/BackupACE/`.

---

## Licença

[MIT](LICENSE)
