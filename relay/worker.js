// iCademiA cloud relay: ממסר ענן קטן בכתובת של בית התוכנה, במקום ntfy.sh הציבורי.
// תואם לחלק של ntfy שהתוכנות משתמשות בו: POST /<topic>, ו-GET /<t1,t2,...>/json?poll=1&since=25s
// ההודעות נשמרות 12 שעות ב-Durable Object אחד (SQLite). רק שמות חדרים של iCademiA מתקבלים.
const TOPIC = /^(ic274_[0-9A-Za-z]{0,16}_(telemetry|commands)_\d{1,9}|ic280_lic_[0-9A-Za-z]{1,16}|ic5_[0-9a-f]{24})$/;
const KEEP = 12 * 3600, MAX_BODY = 4096, MAX_TOPICS = 200, MAX_ROWS = 2000;
const CORS = { "Access-Control-Allow-Origin": "*", "Access-Control-Allow-Methods": "GET, POST, OPTIONS", "Access-Control-Allow-Headers": "*", "Cache-Control": "no-store" };
const txt = (s, status = 200, type = "text/plain; charset=utf-8") => new Response(s, { status, headers: { ...CORS, "Content-Type": type } });

function parseSince(v, now) {
  if (!v) return now - 30;
  const m = /^(\d{1,10})([smh]?)$/.exec(v);
  if (!m) return null;
  const n = +m[1];
  if (!m[2] && n > 1e9) return n;               // זמן יוניקס
  return now - n * ({ "": 1, s: 1, m: 60, h: 3600 })[m[2]];
}

// הגבלת עומס פשוטה לכל כתובת IP (בזיכרון של כל מופע, בלי הגדרות ובלי עלות): כדי שאף אחד לא יגמור לבד את המכסה החינמית.
// בית ספר שלם יוצא מכתובת אחת ומשתמש בפחות מ-100 בקשות בדקה, אז 300 בדקה משאירים מרווח גדול.
const RL_LIMIT = 300, RL_WINDOW = 60000, rl = new Map();
function limited(req) {
  const ip = req.headers.get("cf-connecting-ip") || "?", now = Date.now();
  let e = rl.get(ip);
  if (!e || now - e.t > RL_WINDOW) { e = { t: now, n: 0 }; rl.set(ip, e); }
  if (rl.size > 20000) for (const [k, v] of rl) if (now - v.t > RL_WINDOW) rl.delete(k);
  return ++e.n > RL_LIMIT;
}

export default {
  async fetch(req, env) {
    if (req.method === "OPTIONS") return new Response(null, { headers: CORS });
    const url = new URL(req.url), path = url.pathname;
    if (path === "/v1/health" || path === "/") return txt('{"healthy":true}', 200, "application/json");
    if (limited(req)) return new Response("too many requests", { status: 429, headers: { ...CORS, "Retry-After": "60" } });
    const hub = env.HUB.get(env.HUB.idFromName("hub"));
    if (req.method === "POST") {
      const topic = path.slice(1);
      if (!TOPIC.test(topic)) return txt("bad topic", 404);
      const body = await req.text();
      if (body.length > MAX_BODY || new TextEncoder().encode(body).length > MAX_BODY) return txt("too large", 413);
      return hub.fetch("https://hub/pub", { method: "POST", body: JSON.stringify({ topic, message: body }) });
    }
    if (req.method === "GET") {
      const m = /^\/([^/]+)\/json$/.exec(path);
      if (!m) return txt("not found", 404);
      const topics = [...new Set(decodeURIComponent(m[1]).split(","))].filter(t => TOPIC.test(t)).slice(0, MAX_TOPICS);
      if (!topics.length) return txt("", 200, "application/x-ndjson");
      const now = Math.floor(Date.now() / 1000), since = parseSince(url.searchParams.get("since"), now);
      if (since === null) return txt("bad since", 400);
      return hub.fetch("https://hub/poll", { method: "POST", body: JSON.stringify({ topics, since: Math.max(since, now - KEEP) }) });
    }
    return txt("method", 405);
  },
};

export class Hub {
  constructor(state) {
    this.state = state; this.sql = state.storage.sql;
    this.sql.exec("CREATE TABLE IF NOT EXISTS m (id TEXT PRIMARY KEY, topic TEXT NOT NULL, time INTEGER NOT NULL, message TEXT NOT NULL)");
    this.sql.exec("CREATE INDEX IF NOT EXISTS m_tt ON m (topic, time)");
  }
  async fetch(req) {
    const u = new URL(req.url), d = await req.json(), now = Math.floor(Date.now() / 1000);
    if (u.pathname === "/pub") {
      const id = crypto.randomUUID().replace(/-/g, "").slice(0, 12);
      this.sql.exec("INSERT INTO m (id, topic, time, message) VALUES (?, ?, ?, ?)", id, d.topic, now, d.message);
      if (!(await this.state.storage.getAlarm())) await this.state.storage.setAlarm(Date.now() + 3600 * 1000);
      return txt(JSON.stringify({ id, time: now, event: "message", topic: d.topic }), 200, "application/json");
    }
    const ph = d.topics.map(() => "?").join(",");
    const rows = this.sql.exec(`SELECT id, topic, time, message FROM m WHERE topic IN (${ph}) AND time >= ? ORDER BY time LIMIT ${MAX_ROWS}`, ...d.topics, d.since).toArray();
    const out = rows.map(r => JSON.stringify({ id: r.id, time: r.time, event: "message", topic: r.topic, message: r.message })).join("\n");
    return txt(out ? out + "\n" : "", 200, "application/x-ndjson");
  }
  async alarm() {
    this.sql.exec("DELETE FROM m WHERE time < ?", Math.floor(Date.now() / 1000) - KEEP);
    const left = this.sql.exec("SELECT COUNT(*) AS n FROM m").one().n;
    if (left) await this.state.storage.setAlarm(Date.now() + 3600 * 1000);
  }
}
