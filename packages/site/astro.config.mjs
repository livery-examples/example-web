import { defineConfig } from "astro/config";

export default defineConfig({
  site: process.env.SITE_URL || "https://examples.livery.sh",
  output: "static",
  build: {
    assets: "_astro",
    assetsPrefix: ".",
  },
});
