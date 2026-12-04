// Gera saidas/album.pdf (A3 deitado) a partir da página /album/ do site já construído (npm run build).
// Uso: npm run album      (dentro de site/)
// Usa o Edge ou o Chrome instalados (playwright-core não baixa navegador).
import { preview } from "vite";
import { chromium } from "playwright-core";
import { mkdirSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, resolve } from "node:path";

const site = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const saida = resolve(site, "..", "saidas", "album.pdf");
const base = process.env.BASE_URL ?? "/historico_fazenda/";
const porta = 4178;

const servidor = await preview({ root: site, base, preview: { port: porta, strictPort: true, open: false } });
let navegador;
for (const canal of [process.env.NAVEGADOR, "msedge", "chrome", undefined].filter((c, i, a) => a.indexOf(c) === i)) {
  try {
    navegador = await chromium.launch({
      channel: canal,
      args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"],
    });
    console.log(`Navegador: ${canal ?? "chromium do playwright"}`);
    break;
  } catch (e) {
    console.log(`Sem ${canal ?? "chromium"}: ${String(e).split("\n")[0]}`);
  }
}
if (!navegador) {
  await servidor.close();
  throw new Error("Nenhum navegador encontrado (instale o Edge ou o Chrome).");
}
try {
  const pagina = await navegador.newPage({ viewport: { width: 1587, height: 1123 }, deviceScaleFactor: 1 });
  pagina.on("console", (m) => { if (m.type() === "error") console.log("[página]", m.text()); });
  await pagina.goto(`http://localhost:${porta}${base}album/`, { waitUntil: "networkidle" });
  await pagina.waitForFunction(() => window.__albumPronto === true || window.__albumErro, null, { timeout: 180000 });
  const erro = await pagina.evaluate(() => window.__albumErro);
  if (erro) throw new Error(erro);
  await pagina.emulateMedia({ media: "print" });
  mkdirSync(dirname(saida), { recursive: true });
  await pagina.pdf({ path: saida, width: "420mm", height: "297mm", printBackground: true, preferCSSPageSize: true,
    margin: { top: "0", right: "0", bottom: "0", left: "0" } });
  console.log(`Álbum gerado: ${saida}`);
} finally {
  await navegador.close();
  await servidor.close();
}
