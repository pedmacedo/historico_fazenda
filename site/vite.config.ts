import { defineConfig } from "vite";
import { fileURLToPath } from "node:url";

const raiz = fileURLToPath(new URL(".", import.meta.url));

// Site de projeto no GitHub Pages: https://pedmacedo.github.io/historico_fazenda/
export default defineConfig({
  base: process.env.BASE_URL ?? "/historico_fazenda/",
  build: {
    rollupOptions: {
      input: {
        principal: `${raiz}index.html`,
        album: `${raiz}album/index.html`,
      },
    },
    chunkSizeWarningLimit: 1500,
  },
  // As bibliotecas pesadas só são importadas quando a seção aparece; pré-empacotá-las evita
  // recarregamentos do servidor de desenvolvimento.
  optimizeDeps: { include: ["maplibre-gl", "chart.js", "three", "three/examples/jsm/controls/OrbitControls.js"] },
  worker: { format: "es" },
  server: { port: 5173 },
});
