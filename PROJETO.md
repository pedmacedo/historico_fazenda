# A fazenda vista do espaço

> Documento de partida do projeto. Leia inteiro antes de começar. Ele descreve o objetivo, os dados, a arquitetura, as fases e as regras de trabalho.
> Ao terminar a **Fase 0**, crie um `CLAUDE.md` curto com as convenções que valerem para todas as sessões e mantenha este arquivo como a especificação do projeto.

---

## 1. Objetivo

Criar um **site** (publicado no GitHub Pages) que conte a história de uma fazenda de gado em **Piranhas (GO)** a partir de imagens de satélite gratuitas, e que funcione também como **boletim da saúde de cada pasto**.

O público principal são o Pedro e os pais dele. A ideia é surpreendê-los: eles conhecem cada pedaço da fazenda, mas nunca a viram assim, ao longo de 40 anos e mês a mês. Por isso:

- Interface **100% em português do Brasil**, com linguagem simples e sem jargão técnico na tela principal. Diga "vigor do pasto", não "NDVI", e deixe os termos técnicos para um "saiba mais".
- Tem que funcionar bem no **celular** e na **TV** (fontes grandes, alto contraste, poucos botões).
- Use **nomes de meses** ("de maio a setembro"), nunca estações do ano ("no inverno").
- Mostre as áreas em **hectares e em alqueires goianos** (1 alqueire goiano = 4,84 ha = 48.400 m²).

Além do site, há dois entregáveis: um **álbum em PDF para imprimir** e um **vídeo curto (timelapse)** para mandar pelo WhatsApp.

---

## 2. O que o site mostra

1. **Capa.** Nome da fazenda, imagem de satélite recente em cor verdadeira com o contorno da propriedade e área total.
2. **A fazenda de 1985 até hoje.** Uma imagem por ano (Landsat, mosaico de junho a agosto, quando há menos nuvem), com controle deslizante, botão "play" e um comparador "antes × depois" (arrastar para revelar).
3. **O ano da fazenda.** Uma animação de 12 meses do vigor dos pastos (Sentinel-2), em que o verde vem e vai. Tem seletor de ano para comparar secas e mostra a chuva do mês ao lado.
4. **Boletim dos pastos.** Mapa com cada pasto colorido pelo vigor do mês ou do ano selecionado. Ao tocar num pasto abre um cartão com:
   - nome, capim, área (ha e alqueires);
   - vigor atual × média histórica do **mesmo mês** (para não comparar maio com janeiro);
   - posição no ranking da fazenda;
   - gráfico da série desde 2017;
   - classe de vigor do MapBiomas por ano, quando houver.
5. **Onde alaga.** Para a baixada: um mapa da frequência de alagamento ("alaga sempre / às vezes / nunca") a partir do radar Sentinel-1, mais uma linha do tempo dos eventos de cheia detectados.
6. **Relevo em 3D.** Modelo de elevação com a imagem de satélite por cima e exagero vertical ajustável, para a baixada ficar evidente.
7. **Chuva × verde.** Gráfico mensal de chuva (CHIRPS) sobreposto ao vigor médio da fazenda.
8. **Sobre os dados.** Fontes, data da última atualização e limitações, escritas em linguagem simples (ver seção 8).

---

## 3. Entradas (fornecidas pelo Pedro)

| Arquivo | Conteúdo | Situação |
|---|---|---|
| `dados/entrada/car/` | Perímetro do imóvel do CAR (shapefile, KML ou GeoJSON, possivelmente zipado) | Pedro vai enviar |
| `dados/entrada/pastos.geojson` | Polígonos dos pastos, com a propriedade `nome` | A criar (ver Fase 2) |
| `dados/entrada/pastos.yaml` | Dados de cada pasto: capim, reformas, observações | A preencher |
| `config.yaml` | Nome da fazenda, parâmetros do pipeline | Criar na Fase 0 |

**Cuidados com o arquivo do CAR**

- Ele pode conter **várias camadas** (perímetro do imóvel, APP, reserva legal, vegetação nativa, hidrografia etc.). Use a camada do **perímetro do imóvel** como área de interesse. As outras podem virar camadas opcionais no mapa.
- Se o arquivo for a base do **município inteiro** (com vários imóveis), filtre pelo código do imóvel que o Pedro informar, **confirme com ele** antes de seguir e **não versione os imóveis vizinhos**. Versione apenas o perímetro da fazenda, convertido para `dados/entrada/perimetro.geojson`.
- O **recibo do CAR em PDF** tem nome e CPF do proprietário. Ele **nunca** pode ser commitado. Se aparecer, mova-o para `dados/entrada/privado/`, que fica no `.gitignore`.
- Compare a área calculada com a área declarada no CAR e informe a diferença ao Pedro.

**Modelo**

```yaml
# dados/entrada/pastos.yaml  (exemplo)
- nome: "Pasto da Baixada"
  capim: "humidícola"
  observacoes: "Alaga com frequência; tem capim-capeta."
  reformas: []         # ex.: [{ano: 0000, o_que: "reforma com ..."}]
```

---

## 4. Fontes de dados (todas gratuitas)

Para buscar as imagens, use **STAC**. A fonte principal é o **Microsoft Planetary Computer** (`https://planetarycomputer.microsoft.com/api/stac/v1`), com as URLs assinadas pelo pacote `planetary-computer`. Para Sentinel-2 e relevo, a alternativa é o **Earth Search** (`https://earth-search.aws.element84.com/v1`).

| Dado | Coleção / origem | Uso | Observações técnicas |
|---|---|---|---|
| Sentinel-2 L2A (10 m) | `sentinel-2-l2a` | Vigor mensal, imagem atual em cor verdadeira | Máscara de nuvem pela banda **SCL**: manter 4, 5 e 6, avaliar 2 e 7, descartar o resto. **Offset de reflectância**: itens com `s2:processing_baseline` ≥ 04.00 (a partir de 25/01/2022) têm +1000 nos valores digitais. Harmonize, subtraindo 1000, **antes** de calcular índices, a menos que a coleção já venha harmonizada. Verifique nos metadados. |
| Landsat Collection 2 L2 (30 m) | `landsat-c2-l2` | Linha do tempo 1985 → hoje | Escala: `SR = DN × 0,0000275 − 0,2`. Nuvem pelo `qa_pixel` (bits 1, 2, 3 e 4). Use os nomes comuns dos assets (`red`, `green`, `blue`, `nir08`). Landsat 5 até 2011; Landsat 7 tem faixas falhadas desde 31/05/2003 (em 2012 só há L7, então use mediana de várias datas); Landsat 8/9 a partir de 2013. Mantenha o mesmo esticamento de cor em todos os anos para a comparação ser honesta. |
| Sentinel-1 (radar) | `sentinel-1-rtc` (ou `sentinel-1-grd` com correção própria) | Alagamento | Converter VV para dB. A água aberta fica escura: comece com um limiar de cerca de −18 dB e refine com Otsu. **Atenção**: capim saindo de uma lâmina d'água pode ficar **claro** (efeito *double bounce*), então valide com datas de cheia que o Pedro conheça. A frequência de passagens caiu entre 2022 e 2025, porque o Sentinel-1B parou em dez/2021. |
| Relevo | `cop-dem-glo-30` | 3D e baixada | É um modelo de **superfície** (inclui árvores), não do terreno nu. |
| MapBiomas | Coleção mais recente (downloads públicos ou Earth Engine) | Uso do solo anual desde 1985; vigor das pastagens por ano | Confira a coleção vigente e as URLs atuais na página de downloads do MapBiomas. Recorte pelo perímetro. |
| Chuva | CHIRPS mensal (~5 km); alternativa: NASA POWER | Chuva × verde | É uma resolução grosseira, então use **um** valor por mês para a fazenda toda. |

**Projeção.** Trabalhe em SIRGAS 2000 / UTM. Calcule a zona pelo centróide do perímetro (Piranhas-GO deve cair na zona 22S, EPSG:31982). As saídas para o site vão em EPSG:3857 (ver seção 6).

---

## 5. Pipeline de dados (Python)

**Bibliotecas sugeridas:** `pystac-client`, `planetary-computer`, `odc-stac` (ou `stackstac`), `xarray`, `rioxarray`, `rasterio`, `geopandas`, `shapely`, `numpy`, `pyyaml`, `matplotlib`, `pillow`; `ffmpeg` para o vídeo.

**Etapas** (cada uma idempotente, com cache em `dados/cache/`):

1. `perimetro`: lê o CAR, valida a geometria, reprojeta, calcula a área e gera a área de interesse com uma margem de 300 m (configurável).
2. `sentinel2`: mosaicos **mensais** (mediana dos pixels sem nuvem) de 2017 até o último mês completo. Calcula o NDVI por pixel e o **percentual de pixels válidos** de cada mês; meses com cobertura válida abaixo de um limiar configurável ficam marcados como "sem dados", **sem interpolar em silêncio**. Gera também um mosaico recente em cor verdadeira.
3. `estatisticas_pastos`: para cada pasto e cada mês, calcula média, p10, p90 e % válido do NDVI; a média histórica e o desvio por mês do ano; e o ranking. Sem `pastos.geojson`, usa a fazenda inteira como um único "pasto".
4. `landsat_historico`: um mosaico anual em cor verdadeira de junho a agosto, de 1985 até hoje.
5. `alagamento`: classificação água / não água por data (Sentinel-1); frequência por pixel; % da área alagada por pasto e por data.
6. `mapbiomas`: classes de uso do solo por ano (área por classe) e classe de vigor das pastagens por ano e por pasto.
7. `relevo`: recorte do modelo de elevação, sombreamento e mapa de altura para o 3D.
8. `chuva`: série mensal.
9. `exportar_site`: gera as saídas **leves** em `site/public/dados/` (ver seção 6) e um `manifesto.json` com datas, fontes e a data da última atualização.

**Execução**

- Ponto de entrada único: `python -m pipeline.executar [--etapa NOME] [--desde AAAA-MM]`.
- Parâmetros em `config.yaml` (margem, limiares de nuvem e de água, período, meses do mosaico anual).
- **Onde rodar.** Se o ambiente onde o Claude Code estiver rodando não conseguir acessar os servidores de dados (alguns ambientes na nuvem restringem a rede), **não tente contornar a restrição**. Nesse caso:
  1. crie um workflow do **GitHub Actions** (`.github/workflows/pipeline.yml`, disparo manual e depois mensal) que rode o pipeline e faça commit apenas das saídas leves; ou
  2. gere `notebooks/pipeline_colab.ipynb`, que o Pedro abre no Google Colab, executa com "Executar tudo" e de onde baixa um `.zip` com as saídas.
- Testes (`pytest`) para as partes puras: cálculo de área, máscara de nuvem, harmonização do Sentinel-2, NDVI com matrizes sintéticas, limiar de água.

---

## 6. Site

- **Estático**, sem backend nem rastreadores ou analytics.
- Stack sugerida: **Vite + TypeScript**, **MapLibre GL JS** para os mapas, **Observable Plot** ou **Chart.js** para os gráficos e **three.js** para o 3D. Evite frameworks pesados.
- **Mapa base.** Não dependa de mapa base de terceiros: use o próprio mosaico Sentinel-2 em cor verdadeira como fundo. Se for usar algum externo, respeite os termos e a atribuição.
- **Rasters no site.** PNG/WebP reprojetados para **EPSG:3857** (a fonte `image` do MapLibre interpola os cantos em Mercator), acompanhados dos 4 cantos em lon/lat. Mire em menos de 300 KB por quadro.
- **Dados tabulares:** JSON pequenos (séries por pasto, ranking, chuva).
- **Publicação:** GitHub Pages via GitHub Actions (build do Vite + `actions/deploy-pages`). Configure o `base` do Vite com o caminho do repositório (site de projeto em `https://<usuário>.github.io/<repositório>/`).
- **Paleta do vigor:** sequencial intuitiva (marrom → verde), conferida para daltonismo. A legenda em palavras ("pasto fraco", "pasto vigoroso") vem antes dos números.
- **Desempenho:** carregar só o que a seção visível precisa. Precisa funcionar bem em 4G.
- **Acessibilidade:** fontes grandes, contraste alto, alvos de toque grandes e textos alternativos nas imagens.
- **Rótulos:** todas as imagens e gráficos mostram a data e a fonte.

---

## 7. Entregáveis extras

- **Álbum em PDF (A3 paisagem):** uma rota `/album` no próprio site, impressa em PDF com Playwright. Conteúdo: capa, uma página por década da linha do tempo, o ano da fazenda, o boletim dos pastos, alagamento e relevo.
- **Vídeo timelapse:** MP4 H.264 em 1080×1080, cerca de 1 segundo por ano de 1985 até hoje, com o ano bem grande no canto e o contorno da fazenda. Deve ficar com **menos de 16 MB**.

---

## 8. Limitações (mostrar no site, em linguagem simples)

- O satélite mede **vigor**, não **espécie**. Ele não separa com segurança humidícola de capim-capeta. Manchas com comportamento diferente podem aparecer, mas sem garantia de diagnóstico.
- Com 10 m de resolução não dá para ver gado, cercas finas nem plantas individuais.
- **De outubro a abril** há muita nuvem: menos imagens ópticas e meses que podem ficar "sem dados".
- As imagens anteriores a 2017 (Landsat, 30 m) são menos nítidas.
- O vigor é **relativo**: serve para comparar pastos e anos, não diz quantos quilos de capim há por hectare.
- O radar pode não detectar água sob capim alto.

---

## 9. Privacidade e hospedagem

- **Repositório público** no GitHub, com o site no **GitHub Pages** (decisão do Pedro). Tudo o que for commitado fica visível para qualquer pessoa.
- **Nunca versionar:** recibo do CAR, CPF, documentos, dados de imóveis vizinhos. Tudo isso fica em `dados/entrada/privado/` (no `.gitignore`).
- Não colocar dados pessoais (nomes completos, documentos, telefones, endereços) em nenhum arquivo do repositório nem no site.
- O projeto não precisa de chaves de API. Se algum dia precisar, use segredos do GitHub Actions e **nunca** grave a chave no código.
- `dados/cache/` também fica no `.gitignore`. **Não commitar** rasters grandes (mais de ~5 MB).

---

## 10. Fases

Cada fase termina com: commit, uma prévia visual (capturas de tela ou PNGs gerados) e uma lista curta do que o Pedro deve conferir.

**Fase 0: base**
- Estrutura do repositório (seção 11), `pyproject.toml` ou `requirements.txt`, `.gitignore`, `config.yaml` e `README.md`.
- Leitura do CAR → `perimetro.geojson`, área calculada × declarada.
- Teste de acesso às fontes de dados (a partir do ambiente atual, do Actions ou do Colab).
- Imagem Sentinel-2 recente em cor verdadeira com o contorno.
- ✅ Pronto quando o Pedro confirmar que o contorno está certo.
- Criar o `CLAUDE.md` curto.

**Fase 1: primeiro site no ar**
- Etapa `sentinel2` completa para a fazenda inteira.
- Site com a capa e "O ano da fazenda".
- Workflow de deploy no GitHub Pages (ver seção 6).
- ✅ Pronto quando o Pedro abrir no celular e ver a animação.

**Fase 2: pastos**
- Divisão dos pastos. O Pedro pode desenhar em geojson.io ou no Google Earth (exportando em KML). Se ficar difícil, crie uma página simples de desenho sobre o mosaico Sentinel-2 que exporte `pastos.geojson`, com o nome de cada pasto.
- Etapa `estatisticas_pastos` e seção "Boletim dos pastos".
- ✅ Pronto quando o ranking "bater" com a percepção do Pedro.

**Fase 3: linha do tempo**
- Etapa `landsat_historico` e MapBiomas.
- Seção "A fazenda de 1985 até hoje".
- ✅ Pronto quando a sequência de 1985 até hoje estiver completa, sem saltos de cor entre os sensores, e o Pedro aprovar.

**Fase 4: alagamento, relevo e chuva**
- Etapas `alagamento`, `relevo` e `chuva`, e as seções correspondentes.
- Calibrar o limiar de água com datas de cheia informadas pelo Pedro.

**Fase 5: álbum e vídeo**
- PDF A3 e MP4, revisão de textos e acabamento.

**Fase 6 (opcional): atualização automática**
- GitHub Actions mensal: roda o pipeline do último mês, faz commit das saídas leves e o deploy acontece sozinho.

---

## 11. Estrutura sugerida do repositório

```
/
├─ PROJETO.md               # este arquivo
├─ CLAUDE.md                # convenções (criado na Fase 0)
├─ README.md
├─ config.yaml
├─ dados/
│  ├─ entrada/
│  │  ├─ car/               # arquivo do CAR (só o perímetro da fazenda é versionado)
│  │  ├─ perimetro.geojson
│  │  ├─ pastos.geojson
│  │  ├─ pastos.yaml
│  │  └─ privado/           # NUNCA versionado
│  └─ cache/                # NUNCA versionado
├─ pipeline/
│  ├─ executar.py
│  ├─ comum.py              # área de interesse, projeção, STAC, máscaras
│  └─ etapas/…
├─ notebooks/               # versão Colab do pipeline (se necessário)
├─ site/
│  ├─ src/…
│  └─ public/dados/         # saídas leves do pipeline
├─ saidas/                  # album.pdf, timelapse.mp4 (no .gitignore; publicar como release se quiser)
├─ tests/
└─ .github/workflows/
```

---

## 12. Regras de trabalho

- Comunique-se com o Pedro em **português**; mensagens de commit também em português.
- Prefira nomes de arquivos, funções e variáveis em português.
- **Não invente dados.** Se uma fonte falhar ou um mês não tiver imagem válida, mostre "sem dados" e registre no `manifesto.json`.
- **Pergunte antes de:** apagar dados, mudar a visibilidade do repositório, configurar domínio próprio, commitar qualquer coisa de `privado/`, ou adicionar serviços pagos.
- Commits pequenos, um por etapa lógica.
- Ao fim de cada fase, gere as prévias, **olhe para elas** antes de dizer que está pronto e liste o que o Pedro precisa validar.
- Mantenha o `README.md` com: como rodar o pipeline, como rodar o site localmente e como atualizar.

---

## 13. Pendências do Pedro

- [ ] Enviar o arquivo do CAR (de preferência o shapefile/KML do perímetro, não o recibo em PDF) e o código do imóvel.
- [ ] Nome da fazenda e título do site.
- [ ] Divisões e nomes dos pastos (Fase 2).
- [ ] Datas aproximadas de cheias marcantes na baixada (Fase 4).
- [ ] No GitHub, em *Settings → Pages*, escolher **GitHub Actions** como origem (*Source*) do site, caso o Claude Code não consiga ativar isso sozinho (Fase 1).
