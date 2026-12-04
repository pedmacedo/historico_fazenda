// Seção 7 — Sobre os dados: fontes, atualização e limitações em linguagem simples.
import { type Manifesto, type Perimetro } from "../dados";
import { dataPorExtenso, el, mesPorExtenso, num } from "../util";

export async function montar(secao: HTMLElement, man: Manifesto, _p: Perimetro) {
  const f = man.fazenda;
  const semVigor = man.sem_dados.vigor_meses.map(mesPorExtenso);
  const semChuva = man.sem_dados.chuva_meses.map(mesPorExtenso);

  secao.append(
    el("p", { class: "dado-grande" }, "Última atualização: ", el("strong", {}, dataPorExtenso(man.atualizado_em))),
    el("p", {}, `Área da fazenda calculada a partir do perímetro do CAR: ${num(f.area_ha, 4)} ha `
      + `(${num(f.area_alqueires, 2)} alqueires goianos; 1 alqueire goiano = 4,84 ha). `
      + (Math.abs(f.diferenca_ha) < 0.01
        ? "Bate com a área declarada no CAR."
        : `A área declarada no CAR é ${num(f.area_declarada_ha, 4)} ha (diferença de ${num(f.diferenca_ha, 2)} ha).`)),

    el("h3", {}, "De onde vêm as imagens"),
    el("div", { class: "rolagem" }, el("table", { class: "tabela" },
      el("thead", {}, el("tr", {}, el("th", {}, "Fonte"), el("th", {}, "Para quê"), el("th", {}, "Detalhe"))),
      el("tbody", {}, ...man.fontes.map((x) => el("tr", {}, el("td", {}, x.nome), el("td", {}, x.uso),
        el("td", {}, `cada ponto tem ${x.resolucao} · ${x.acesso}`)))))),
    el("p", { class: "nota" }, "Todos os dados são públicos e gratuitos. O site não usa rastreadores nem guarda nada sobre quem visita."),

    el("h3", {}, "O que o satélite consegue e o que não consegue"),
    el("ul", { class: "limitacoes" },
      el("li", {}, el("strong", {}, "Mede vigor, não espécie. "), "O satélite vê o quanto o pasto está verde e vivo, mas não separa com segurança a humidícola do capim-capeta. Manchas com comportamento diferente podem aparecer, sem garantia de diagnóstico."),
      el("li", {}, el("strong", {}, "Não vê detalhes pequenos. "), "Cada ponto da imagem tem 10 m de lado (30 m nas imagens antigas). Não dá para ver gado, cercas finas nem plantas sozinhas."),
      el("li", {}, el("strong", {}, "De outubro a abril há muita nuvem. "), "Nesses meses há menos imagens boas, e alguns meses ficam “sem dados”. Nada é inventado para tapar o buraco."),
      el("li", {}, el("strong", {}, "As imagens antes de 2017 são menos nítidas. "), "Vêm dos satélites Landsat, com pontos de 30 m."),
      el("li", {}, el("strong", {}, "O vigor é relativo. "), "Serve para comparar pastos, meses e anos. Não diz quantos quilos de capim há por hectare."),
      el("li", {}, el("strong", {}, "O radar pode não ver água debaixo de capim alto. "), "Por isso o mapa de alagamento é uma estimativa a ser conferida com quem conhece a baixada."),
      el("li", {}, el("strong", {}, "A chuva é uma média da região. "), "O dado de chuva cobre quadrados de uns 5 km, então vale um único número por mês para a fazenda toda."),
      el("li", {}, el("strong", {}, "O relevo inclui as árvores. "), "O modelo de elevação mede a superfície: a mata aparece mais alta que o chão.")),

    el("h3", {}, "Meses e dados que faltam"),
    el("p", {}, semVigor.length ? `Vigor sem dados (nuvens ou falta de imagem): ${semVigor.join(", ")}.` : "Todos os meses têm dados de vigor."),
    el("p", {}, semChuva.length ? `Chuva ainda não publicada: ${semChuva.join(", ")}.` : "Todos os meses têm dados de chuva."),
    el("p", {}, man.secoes.mapbiomas?.situacao === "ok"
      ? "Dados do MapBiomas carregados."
      : "MapBiomas: aguardando. A coleção mais recente só sai pelo Google Earth Engine, que pede uma conta Google; há um caderno pronto no projeto para baixar esses números."),

    el("details", {}, el("summary", {}, "Saiba mais: termos técnicos"),
      el("dl", {},
        el("dt", {}, el("strong", {}, "Vigor do pasto (NDVI)")),
        el("dd", {}, "Índice de vegetação por diferença normalizada. Compara a luz vermelha (que a folha verde absorve) com o infravermelho próximo (que a folha reflete). Vai de −1 a 1; pasto seco fica perto de 0,2 a 0,3, pasto vigoroso passa de 0,7."),
        el("dt", {}, el("strong", {}, "Mosaico / mediana")),
        el("dd", {}, "Junta várias passagens do satélite no mesmo período e, para cada ponto, fica com o valor do meio, descartando nuvens e sombras. Assim um dia nublado não estraga o mês."),
        el("dt", {}, el("strong", {}, "Máscara de nuvens")),
        el("dd", {}, "Sentinel-2: classificação de cena (SCL), mantendo só vegetação, solo exposto e água. Landsat: banda de qualidade (QA_PIXEL), descartando nuvem, cirro e sombra."),
        el("dt", {}, el("strong", {}, "Harmonização")),
        el("dd", {}, "As imagens do Sentinel-2 processadas a partir de 25/01/2022 têm um deslocamento de +1000 nos números, que é removido antes de calcular o vigor. As do Landsat 4, 5 e 7 são ajustadas para combinar com as do Landsat 8 e 9 (Roy e colegas, 2016), para não haver salto de cor."),
        el("dt", {}, el("strong", {}, "Radar (Sentinel-1, VV, dB)")),
        el("dd", {}, "Eco do radar na polarização vertical, em decibéis, com correção de terreno (RTC). Água parada fica escura."),
        el("dt", {}, el("strong", {}, "Projeção")),
        el("dd", {}, "Cálculos em SIRGAS 2000 / UTM zona 22S (EPSG:31982); imagens do site em Web Mercator (EPSG:3857)."))));
}
