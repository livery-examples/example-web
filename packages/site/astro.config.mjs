import { defineConfig } from "astro/config";

export default defineConfig({
  site: process.env.SITE_URL || "https://example-web.livery.sh",
  output: "static",
});
