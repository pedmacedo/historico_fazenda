# Convenções do projeto

A especificação é o [PROJETO.md](PROJETO.md). Isto aqui é o que vale em toda sessão.

- **Língua:** tudo em português do Brasil: conversa, commits, nomes de arquivos, funções e variáveis, textos do site.
- **Linguagem do site:** simples, sem jargão ("vigor do pasto", não "NDVI"; termos técnicos só em "Saiba mais").
  Meses por nome ("de maio a setembro"), nunca estações. Áreas em hectares **e** alqueires goianos (1 = 4,84 ha).
- **Não inventar dados:** mês sem imagem válida fica "sem dados" e aparece no `manifesto.json`. Nada de interpolar em silêncio.
- **Privacidade:** repositório público. `dados/entrada/privado/` (recibo do CAR com nome e CPF) nunca é commitado nem lido
  sem necessidade. Nenhum dado pessoal em arquivo ou no site. Não versionar rasters grandes (`dados/cache/`, `saidas/`).
- **Perguntar antes de:** apagar dados, mudar a visibilidade do repositório, domínio próprio, commitar algo de `privado/`,
  serviços pagos.
- **Pipeline:** `python -m pipeline.executar [--etapa NOME] [--desde AAAA-MM]`; parâmetros em `config.yaml`; cada etapa
  idempotente com cache em `dados/cache/`. Cálculos em SIRGAS 2000 / UTM 22S (EPSG:31982); imagens do site em EPSG:3857,
  todas com a mesma caixa (cantos no `manifesto.json`).
- **Ambiente Windows:** venv em `.venv`; rode com `PYTHONIOENCODING=utf-8`. O caminho tem acento: `pipeline/comum.py`
  ajusta o `CURL_CA_BUNDLE`; mantenha `rasterio==1.4.3`. O ffmpeg vem do `imageio-ffmpeg`.
- **Site:** `site/` (Vite + TypeScript, MapLibre, Chart.js, three.js), `base` = `/historico_fazenda/`. Cada seção é carregada
  só quando chega perto da tela. Tema escuro, fontes grandes, alvos de toque grandes, sem rastreadores.
  Gráficos: nunca dois eixos y no mesmo gráfico; paleta do vigor palha → verde escuro com luminosidade decrescente.
- **Commits:** pequenos, um por etapa lógica. Ao fim de cada fase, gerar prévias, olhar para elas e listar o que o Pedro deve conferir.
- **Testes:** `python -m pytest -q tests` (partes puras: áreas, máscaras, harmonização, NDVI, limiar de água etc.).
