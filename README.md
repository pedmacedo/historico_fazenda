# Histórico da Fazenda Camponesa

A fazenda vista do espaço, de 1985 até hoje: imagens de satélite gratuitas contam a história da
Fazenda Camponesa (Piranhas, GO) e servem de boletim da saúde dos pastos.

**Site:** https://pedmacedo.github.io/historico_fazenda/ · **Álbum para imprimir:** `/album/` no próprio site.

A especificação completa está em [PROJETO.md](PROJETO.md); as convenções de trabalho, em [CLAUDE.md](CLAUDE.md).

## O que tem no site

1. **Capa**: imagem recente (Sentinel-2) com o contorno do CAR e a área (525,6 ha = 108,6 alqueires goianos).
2. **A fazenda de 1985 até hoje**: uma imagem Landsat por ano (junho a agosto), com play, barra e comparador "antes e depois".
3. **O ano da fazenda**: o vigor do pasto mês a mês (Sentinel-2) com seletor de ano e a chuva do mês.
4. **Boletim dos pastos**: vigor do mês × o normal do mesmo mês, série desde 2017, ranking (quando os pastos forem cadastrados).
5. **Onde alaga**: frequência de alagamento na baixada e linha do tempo das cheias (radar Sentinel-1).
6. **Relevo em 3D**: Copernicus DEM com a imagem por cima e exagero ajustável.
7. **Chuva e verde**: chuva mensal (CHIRPS v3) e vigor médio, alinhados mês a mês.
8. **Sobre os dados**: fontes, data da atualização e limitações.

## Estrutura

```
config.yaml                 parâmetros do pipeline (nome da fazenda, limiares, períodos)
dados/entrada/              perímetro (CAR), pastos (quando houver); privado/ nunca é versionado
dados/cache/                rasters intermediários (não versionado)
pipeline/                   pipeline em Python (python -m pipeline.executar)
notebooks/                  caderno do Colab para baixar o MapBiomas
site/                       site estático (Vite + TypeScript, MapLibre, Chart.js, three.js)
site/public/dados/          saídas leves do pipeline usadas pelo site
saidas/                     album.pdf e timelapse.mp4 (não versionados)
tests/                      testes (pytest) das partes puras
.github/workflows/          publicação do site e atualização sob demanda
```

## Como rodar o pipeline

Precisa de Python 3.12 ou 3.13 e acesso à internet (Microsoft Planetary Computer e CHIRPS; não precisa de chave).

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m pipeline.executar                 # todas as etapas
.venv\Scripts\python.exe -m pipeline.executar --etapa sentinel2 --etapa exportar_site
.venv\Scripts\python.exe -m pipeline.executar --etapa sentinel2 --desde 2026-01   # refaz a partir de um mês
.venv\Scripts\python.exe -m pytest -q tests
```

Etapas, na ordem: `perimetro`, `sentinel2`, `estatisticas_pastos`, `landsat_historico`, `relevo`, `alagamento`,
`mapbiomas`, `chuva`, `exportar_site`, `timelapse`. Cada uma guarda o que baixou em `dados/cache/` e só busca o que falta.
A primeira rodada completa leva cerca de 40 minutos; as seguintes, poucos minutos.

No Windows, se o caminho da pasta tiver acento, o pipeline copia sozinho o arquivo de certificados para um caminho sem
acento (o GDAL não consegue abri-lo). Use `rasterio==1.4.3` (versão fixada no `requirements.txt`).

## Como rodar o site localmente

```powershell
cd site
npm ci
npm run dev        # http://localhost:5173/historico_fazenda/
npm run build      # gera site/dist
npm run preview    # serve o site/dist em http://localhost:4173/historico_fazenda/
```

## Como atualizar

Os dados NÃO se atualizam sozinhos: o site fica como foi entregue (dados até novembro de 2026) até alguém pedir.

- **Pelo GitHub (sem instalar nada):** *Actions → Atualizar dados → Run workflow* (com "refazer a partir do mês", se quiser).
  Ele refaz o que falta, guarda `site/public/dados` e publica o site.
- **No computador:** rode o pipeline (até `exportar_site`), faça commit de `site/public/dados` e envie; o workflow
  **Publicar site** publica.

## Álbum (PDF A3) e vídeo

```powershell
cd site; npm run build; npm run album                                   # saidas/album.pdf (usa o Edge ou o Chrome instalados)
.venv\Scripts\python.exe -m pipeline.executar --etapa timelapse         # saidas/timelapse.mp4 (1080×1080, ~45 s, < 16 MB)
```

## Pendências

- **Divisão dos pastos:** desenhe os pastos no [geojson.io](https://geojson.io) ou no Google Earth (exporte em KML e converta),
  com a propriedade `nome` em cada polígono, e salve em `dados/entrada/pastos.geojson`. Os dados de cada pasto (capim,
  reformas, observações) vão em `dados/entrada/pastos.yaml`. Depois rode `estatisticas_pastos` e `exportar_site`.
- **MapBiomas:** a Coleção 11 só sai pelo Google Earth Engine (conta Google + cadastro gratuito não comercial). Abra
  `notebooks/mapbiomas_colab.ipynb` no Google Colab, rode tudo e salve o resultado em `dados/entrada/mapbiomas.json`;
  depois rode `mapbiomas` e `exportar_site`.
- **Cheias:** o mapa de alagamento é uma estimativa. Datas de cheias marcantes lembradas pela família permitem calibrar
  os parâmetros da seção `sentinel1` do `config.yaml`.

## Privacidade

O repositório é público. Nunca versionar o recibo do CAR, CPF, documentos ou dados de vizinhos: tudo isso fica em
`dados/entrada/privado/`, que está no `.gitignore`. O site não tem rastreadores nem analytics.

## Fontes

Sentinel-2 L2A, Sentinel-1 RTC e Copernicus DEM (ESA/Copernicus) e Landsat Coleção 2 (NASA/USGS), via Microsoft
Planetary Computer; CHIRPS v3 (Climate Hazards Center, UCSB); MapBiomas Coleção 11.
