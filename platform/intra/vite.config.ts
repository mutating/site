import { readFileSync } from "node:fs";
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [
    react(),
    {
      name: "intra-assets",
      generateBundle() {
        for (const [fileName, path] of [
          ["assets/theme-bootstrap.js", "../../packages/ui/dist/theme-bootstrap.js"],
          ["assets/favicon.ico", "../web/public/favicon.ico"],
        ]) {
          this.emitFile({ type: "asset", fileName, source: readFileSync(new URL(path, import.meta.url)) });
        }
      },
      transformIndexHtml() {
        return [
          { tag: "script", attrs: { src: "/assets/theme-bootstrap.js" }, injectTo: "head-prepend" },
          { tag: "link", attrs: { rel: "icon", href: "/assets/favicon.ico" } },
        ];
      },
    },
  ],
});
