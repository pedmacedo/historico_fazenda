// Seção 5 — Relevo em 3D (o módulo three.js só é baixado quando a seção aparece).
import { BASE_DADOS, type Manifesto, type Perimetro } from "../dados";
import { el } from "../util";

export async function montar(secao: HTMLElement, _man: Manifesto, _perimetro: Perimetro) {
  const caixa = el("div", { class: "caixa-relevo" });
  secao.append(caixa);
  const { montarRelevo3D } = await import("./relevo3d");
  await montarRelevo3D(caixa, BASE_DADOS, { interativo: true, exageroInicial: 4 });
}
