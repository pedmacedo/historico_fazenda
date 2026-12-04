// Legenda do vigor: palavras primeiro, números pequenos embaixo.
import type { Manifesto } from "../dados";
import { el, num } from "../util";

export function legendaVigor(man: Manifesto): HTMLElement {
  const p = man.paleta_vigor;
  const min = p[0].ndvi, max = p[p.length - 1].ndvi;
  const gradiente = p.map((s) => `${s.cor} ${(((s.ndvi - min) / (max - min)) * 100).toFixed(1)}%`).join(", ");
  const rampa = el("div", { class: "rampa", "aria-hidden": "true" });
  rampa.style.background = `linear-gradient(90deg, ${gradiente})`;
  return el("div", { class: "legenda-vigor", role: "group", "aria-label": "Legenda das cores do vigor do pasto" },
    rampa,
    el("div", { class: "palavras" }, ...man.classes_vigor.map((c) => el("span", {}, c.nome.replace("Pasto ", "")))),
    el("div", { class: "numeros-rampa" }, el("span", {}, `${num(min, 1)} (fraco)`), el("span", {}, "vigor"),
      el("span", {}, `${num(max, 1)} (forte)`)));
}
