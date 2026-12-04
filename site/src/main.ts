import "./estilo.css";
import { carregar, url, type Manifesto, type Perimetro } from "./dados";
import { Quadro } from "./componentes/quadro";
import { dataPorExtenso, num } from "./util";

// Cada seção é carregada só quando chega perto da tela (economiza dados no 4G).
const SECOES: Record<string, () => Promise<{ montar: (s: HTMLElement, m: Manifesto, p: Perimetro) => Promise<void> }>> = {
  linhaDoTempo: () => import("./secoes/linhaDoTempo"),
  anoDaFazenda: () => import("./secoes/anoDaFazenda"),
  boletim: () => import("./secoes/boletim"),
  alagamento: () => import("./secoes/alagamento"),
  relevo: () => import("./secoes/relevo"),
  chuvaVerde: () => import("./secoes/chuvaVerde"),
  sobre: () => import("./secoes/sobre"),
};

async function iniciar() {
  const [man, perimetro] = await Promise.all([
    carregar<Manifesto>("manifesto.json"),
    carregar<Perimetro>("perimetro.geojson"),
  ]);
  montarCapa(man, perimetro);

  const pendentes = new Set(document.querySelectorAll<HTMLElement>("[data-secao]"));
  const MARGEM = 600;
  function carregarSecao(secao: HTMLElement) {
    if (!pendentes.delete(secao)) return;
    const nome = secao.dataset.secao!;
    // No 4G um arquivo pode falhar de vez em quando: tenta de novo antes de desistir.
    const importar = () => SECOES[nome]().catch(() => new Promise((ok) => setTimeout(ok, 2500)).then(() => SECOES[nome]()));
    importar()
      .then((mod) => mod.montar(secao, man, perimetro))
      .then(() => secao.querySelector(".carregando")?.remove())
      .catch((erro) => {
        console.error(erro);
        const aviso = secao.querySelector(".carregando");
        if (aviso) aviso.textContent = "Não foi possível carregar esta parte. Tente recarregar a página.";
      });
  }
  // Verificação pela posição na tela: funciona em qualquer navegador (inclusive os de TV mais antigos).
  let agendado = false;
  function verificar() {
    agendado = false;
    for (const s of [...pendentes]) {
      const r = s.getBoundingClientRect();
      if (r.top < innerHeight + MARGEM && r.bottom > -MARGEM) carregarSecao(s);
    }
    if (!pendentes.size) {
      removeEventListener("scroll", aoRolar);
      removeEventListener("resize", aoRolar);
    }
  }
  function aoRolar() {
    if (agendado) return;
    agendado = true;
    setTimeout(verificar, 120);
  }
  addEventListener("scroll", aoRolar, { passive: true });
  addEventListener("resize", aoRolar, { passive: true });
  addEventListener("hashchange", aoRolar);
  if ("IntersectionObserver" in window) {
    const observador = new IntersectionObserver((entradas) => {
      for (const e of entradas) if (e.isIntersecting) { observador.unobserve(e.target); carregarSecao(e.target as HTMLElement); }
    }, { rootMargin: `${MARGEM}px 0px` });
    pendentes.forEach((s) => observador.observe(s));
  }
  verificar();
}

function montarCapa(man: Manifesto, perimetro: Perimetro) {
  const f = man.fazenda;
  const definir = (campo: string, html: string) => {
    const e = document.querySelector(`[data-campo="${campo}"]`);
    if (e) e.innerHTML = html;
  };
  document.title = man.titulo;
  definir("nome", f.nome);
  definir("local", `${f.municipio} (${f.uf}) · vista do espaço, de 1985 até hoje`);
  definir("area-ha", `${num(f.area_ha, 1)}<small>hectares</small>`);
  definir("area-alq", `${num(f.area_alqueires, 1)}<small>alqueires</small>`);
  const capa = (man.secoes.capa ?? {}) as { situacao: string };
  const recente = document.querySelector<HTMLElement>('[data-quadro="capa"]')!;
  const q = new Quadro(man, perimetro, {
    escala: true,
    rotulo: `Imagem de satélite recente da ${f.nome}, com o contorno da propriedade em amarelo.`,
  });
  recente.append(q.raiz);
  if (capa.situacao === "ok") {
    q.definirCamada(url("imagens/recente.jpg"), "");
  } else {
    q.definirSemDados("Sem imagem recente sem nuvens");
  }
  const dataImg = (man.secoes.capa as { data?: string } | undefined)?.data;
  definir("legenda-capa", `Contorno da fazenda em amarelo (perímetro do CAR, ${num(f.perimetro_km, 1)} km). `
    + `Imagem Sentinel-2${dataImg ? ` de ${dataPorExtenso(dataImg)}` : ""}.`);
  definir("rodape", `Feito só com dados abertos e gratuitos de satélite. Atualizado em ${dataPorExtenso(man.atualizado_em)}.`);
}

iniciar().catch((e) => {
  console.error(e);
  document.querySelectorAll(".carregando").forEach((c) => (c.textContent = "Não foi possível carregar os dados."));
});
