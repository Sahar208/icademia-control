// iCademiA cloud relay: ממסר ענן קטן בכתובת של בית התוכנה, במקום ntfy.sh הציבורי.
// תואם לחלק של ntfy שהתוכנות משתמשות בו: POST /<topic>, ו-GET /<t1,t2,...>/json?poll=1&since=25s
// ערוץ מהיר: GET /ws?rooms=<t1,t2,...> פותח WebSocket. כל הודעה שמתפרסמת בחדר נשלחת אליו מיד, באותה צורה כמו בסקר.
//   עם &net=1 ההודעה הראשונה היא {"event":"net","net":מזהה}. אותו מזהה חוזר גם בכותרת X-Icad-Net של כל תשובה.
//   מזהה הרשת הוא חתימה של כתובת האינטרנט: שני מחשבים באותו בית ספר מקבלים אותו מזהה, ומהמזהה אי אפשר לדעת את הכתובת.
//   הלקוח שולח {"sub":[חדרים]} להחלפת חדרים, {"pub":חדר,"m":תוכן} להודעה חיה שלא נשמרת, ו-"ping" (נענה בלי להעיר את הממסר).
// ההודעות נשמרות 12 שעות ב-Durable Object אחד (SQLite). רק שמות חדרים של iCademiA מתקבלים.
const TOPIC = /^(ic274_[0-9A-Za-z]{0,16}_(telemetry|commands)_\d{1,9}|ic280_lic_[0-9A-Za-z]{1,16}|ic5_[0-9a-f]{24})$/;
const KEEP = 12 * 3600, MAX_BODY = 4096, MAX_TOPICS = 200, MAX_ROWS = 2000, MAX_WS_ROOMS = 8, WS_PER_MIN = 120;
const CORS = { "Access-Control-Allow-Origin": "*", "Access-Control-Allow-Methods": "GET, POST, OPTIONS", "Access-Control-Allow-Headers": "*", "Cache-Control": "no-store" };
const txt = (s, status = 200, type = "text/plain; charset=utf-8") => new Response(s, { status, headers: { ...CORS, "Content-Type": type } });

// IPv4 שלם. ב-IPv6 כל מחשב מקבל כתובת משלו, ולכן רק התחילית של הארגון (48/)
function netKey(ip) {
  if (!ip.includes(":")) return ip;
  const [a, b] = ip.split("::"), h = a.split(":").filter(Boolean), t = (b || "").split(":").filter(Boolean);
  const all = ip.includes("::") ? [...h, ...Array(Math.max(0, 8 - h.length - t.length)).fill("0"), ...t] : h;
  return all.slice(0, 3).map(x => parseInt(x, 16).toString(16)).join(":");
}

const newId = () => crypto.randomUUID().replace(/-/g, "").slice(0, 12);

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

const wsRooms = a => Array.isArray(a) ? [...new Set(a)].filter(t => typeof t === "string" && TOPIC.test(t)).slice(0, MAX_WS_ROOMS) : [];

export default {
  async fetch(req, env) {
    if (req.method === "OPTIONS") return new Response(null, { headers: CORS });
    const url = new URL(req.url), path = url.pathname;
    if (path === "/v1/health" || path === "/") return txt('{"healthy":true}', 200, "application/json");
    if (limited(req)) return new Response("too many requests", { status: 429, headers: { ...CORS, "Retry-After": "60" } });
    const hub = env.HUB.get(env.HUB.idFromName("hub")), ip = req.headers.get("cf-connecting-ip") || "";
    if (req.method === "POST") {
      const topic = path.slice(1);
      if (!TOPIC.test(topic)) return txt("bad topic", 404);
      const body = await req.text();
      if (body.length > MAX_BODY || new TextEncoder().encode(body).length > MAX_BODY) return txt("too large", 413);
      return hub.fetch("https://hub/pub", { method: "POST", body: JSON.stringify({ topic, message: body, ip }) });
    }
    if (req.method === "GET") {
      if (path === "/ws") {
        if ((req.headers.get("Upgrade") || "").toLowerCase() !== "websocket") return txt("websocket only", 426);
        const rooms = wsRooms((url.searchParams.get("rooms") || "").split(","));
        if (!rooms.length) return txt("bad topic", 404);
        return hub.fetch("https://hub/ws?rooms=" + rooms.join(",") + (url.searchParams.get("net") === "1" ? "&ip=" + encodeURIComponent(ip) : ""), { headers: { Upgrade: "websocket" } });
      }
      const m = /^\/([^/]+)\/json$/.exec(path);
      if (!m) return txt("not found", 404);
      const topics = [...new Set(decodeURIComponent(m[1]).split(","))].filter(t => TOPIC.test(t)).slice(0, MAX_TOPICS);
      if (!topics.length) return txt("", 200, "application/x-ndjson");
      const now = Math.floor(Date.now() / 1000), since = parseSince(url.searchParams.get("since"), now);
      if (since === null) return txt("bad since", 400);
      return hub.fetch("https://hub/poll", { method: "POST", body: JSON.stringify({ topics, since: Math.max(since, now - KEEP), ip }) });
    }
    return txt("method", 405);
  },
};

export class Hub {
  constructor(state) {
    this.state = state; this.sql = state.storage.sql;
    this.sql.exec("CREATE TABLE IF NOT EXISTS m (id TEXT PRIMARY KEY, topic TEXT NOT NULL, time INTEGER NOT NULL, message TEXT NOT NULL)");
    this.sql.exec("CREATE INDEX IF NOT EXISTS m_tt ON m (topic, time)");
    this.rate = new WeakMap();
    // בזמן שקט הממסר "ישן" והחיבורים נשארים פתוחים: בלי זה המכסה החינמית הייתה נגמרת
    this.state.setWebSocketAutoResponse(new WebSocketRequestResponsePair("ping", "pong"));
  }
  async netId(ip) {
    if (!ip) return "";
    if (!this.key) {
      let salt = await this.state.storage.get("net_salt");
      if (!salt) { salt = crypto.randomUUID() + crypto.randomUUID(); await this.state.storage.put("net_salt", salt); }
      this.key = await crypto.subtle.importKey("raw", new TextEncoder().encode(salt), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
    }
    const d = new Uint8Array(await crypto.subtle.sign("HMAC", this.key, new TextEncoder().encode(netKey(ip))));
    return [...d.slice(0, 8)].map(x => x.toString(16).padStart(2, "0")).join("");
  }
  async reply(ip, s, type) {
    const r = txt(s, 200, type);
    try { r.headers.set("X-Icad-Net", await this.netId(ip)); } catch (e) { }
    return r;
  }
  push(topic, message, id, time, from) {
    const line = JSON.stringify({ id, time, event: "message", topic, message });
    for (const ws of this.state.getWebSockets()) {
      if (ws === from) continue;
      try { if ((ws.deserializeAttachment() || []).includes(topic)) ws.send(line); } catch (e) { }
    }
  }
  webSocketMessage(ws, data) {
    const now = Date.now();
    let r = this.rate.get(ws);
    if (!r || now - r.t > 60000) { r = { t: now, n: 0 }; this.rate.set(ws, r); }
    if (++r.n > WS_PER_MIN) { if (r.n > WS_PER_MIN * 5) ws.close(1008, "too many"); return; }
    if (typeof data !== "string" || data.length > MAX_BODY * 2) return;
    let d; try { d = JSON.parse(data); } catch (e) { return; }
    if (d && d.sub) { const rooms = wsRooms(d.sub); if (rooms.length) ws.serializeAttachment(rooms); return; }
    if (d && typeof d.pub === "string" && TOPIC.test(d.pub) && typeof d.m === "string" && new TextEncoder().encode(d.m).length <= MAX_BODY)
      this.push(d.pub, d.m, newId(), Math.floor(now / 1000), ws);
  }
  webSocketClose(ws) { try { ws.close(); } catch (e) { } }
  webSocketError(ws) { try { ws.close(); } catch (e) { } }
  async fetch(req) {
    const u = new URL(req.url), now = Math.floor(Date.now() / 1000);
    if (u.pathname === "/ws") {
      const [client, server] = Object.values(new WebSocketPair());
      this.state.acceptWebSocket(server);
      server.serializeAttachment(u.searchParams.get("rooms").split(","));
      if (u.searchParams.get("ip")) try { server.send(JSON.stringify({ event: "net", net: await this.netId(u.searchParams.get("ip")) })); } catch (e) { }
      return new Response(null, { status: 101, webSocket: client });
    }
    const d = await req.json();
    if (u.pathname === "/pub") {
      const id = newId();
      this.sql.exec("INSERT INTO m (id, topic, time, message) VALUES (?, ?, ?, ?)", id, d.topic, now, d.message);
      if (!(await this.state.storage.getAlarm())) await this.state.storage.setAlarm(Date.now() + 3600 * 1000);
      this.push(d.topic, d.message, id, now, null);
      return this.reply(d.ip, JSON.stringify({ id, time: now, event: "message", topic: d.topic }), "application/json");
    }
    const ph = d.topics.map(() => "?").join(",");
    const rows = this.sql.exec(`SELECT id, topic, time, message FROM m WHERE topic IN (${ph}) AND time >= ? ORDER BY time LIMIT ${MAX_ROWS}`, ...d.topics, d.since).toArray();
    const out = rows.map(r => JSON.stringify({ id: r.id, time: r.time, event: "message", topic: r.topic, message: r.message })).join("\n");
    return this.reply(d.ip, out ? out + "\n" : "", "application/x-ndjson");
  }
  async alarm() {
    this.sql.exec("DELETE FROM m WHERE time < ?", Math.floor(Date.now() / 1000) - KEEP);
    const left = this.sql.exec("SELECT COUNT(*) AS n FROM m").one().n;
    if (left) await this.state.storage.setAlarm(Date.now() + 3600 * 1000);
  }
}
