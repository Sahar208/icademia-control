// הממסר האמיתי (relay/worker.js) על המחשב הזה, בלי Cloudflare. הרצה: npm i --no-save miniflare@4 && node tests/relay_local.mjs 8799
import { Miniflare } from "miniflare";
import { readFileSync } from "fs";
const mf = new Miniflare({
  modules: true, script: readFileSync(new URL("../relay/worker.js", import.meta.url), "utf8"), compatibilityDate: "2026-01-01",
  durableObjects: { HUB: { className: "Hub", useSQLite: true } }, port: +(process.argv[2] || 8799),
});
await mf.ready;
console.log("relay up");
