// icad.js – ליבת הקריפטו של אדמין הרשת. תואם ל-src/icad_core.py (טוקנים ICAD1 / ICAD2, חתימת Ed25519).
// עובד גם בדפדפן וגם ב-Node 20+ (לבדיקות).
const subtle = globalThis.crypto.subtle;
const te = new TextEncoder(), td = new TextDecoder();

export const hex2b = h => Uint8Array.from(h.match(/../g).map(x => parseInt(x, 16)));
export const b2hex = b => [...b].map(x => x.toString(16).padStart(2, "0")).join("");
export function b64u(b) {
  let s = ""; for (const x of b) s += String.fromCharCode(x);
  return btoa(s).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}
export function b64u_d(s) {
  s = s.replace(/-/g, "+").replace(/_/g, "/"); s += "=".repeat((4 - s.length % 4) % 4);
  return Uint8Array.from(atob(s), c => c.charCodeAt(0));
}
export const b64 = b => { let s = ""; for (const x of b) s += String.fromCharCode(x); return btoa(s); };
export const unb64 = s => Uint8Array.from(atob(s), c => c.charCodeAt(0));
export const utf8 = s => te.encode(s);
export const unutf8 = b => td.decode(b);

// json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
export function canon(o) {
  if (Array.isArray(o)) return "[" + o.map(canon).join(",") + "]";
  if (o && typeof o === "object") return "{" + Object.keys(o).sort().map(k => JSON.stringify(k) + ":" + canon(o[k])).join(",") + "}";
  return JSON.stringify(o);
}

// ---------- Ed25519 ----------
const PKCS8 = hex2b("302e020100300506032b657004220420");
let noble = null;
async function nobleLib() {
  if (!noble) noble = await import("https://cdn.jsdelivr.net/npm/@noble/ed25519@2.1.0/+esm");
  return noble;
}

export async function loadSigner(seedHex) {
  seedHex = String(seedHex || "").trim().toLowerCase();
  if (!/^[0-9a-f]{64}$/.test(seedHex)) throw new Error("המפתח חייב להיות 64 תווים הקסדצימליים (השדה seed מתוך keys.json)");
  const seed = hex2b(seedHex);
  try {
    const der = new Uint8Array(48); der.set(PKCS8); der.set(seed, 16);
    const key = await subtle.importKey("pkcs8", der, { name: "Ed25519" }, true, ["sign"]);
    const jwk = await subtle.exportKey("jwk", key);
    const pub = b2hex(b64u_d(jwk.x));
    return { pub, seed, sign: async m => new Uint8Array(await subtle.sign("Ed25519", key, m)) };
  } catch (e) {
    const ed = await nobleLib();
    const pub = b2hex(await ed.getPublicKeyAsync(seed));
    return { pub, seed, sign: async m => ed.signAsync(m, seed) };
  }
}

export async function verify(pubHex, msg, sig) {
  try {
    const k = await subtle.importKey("raw", hex2b(pubHex), { name: "Ed25519" }, false, ["verify"]);
    return await subtle.verify("Ed25519", k, sig, msg);
  } catch (e) {
    try { const ed = await nobleLib(); return await ed.verifyAsync(sig, msg, hex2b(pubHex)); } catch (_) { return false; }
  }
}

// ---------- טוקנים ----------
export async function makeToken(signer, payload) {
  const raw = utf8(canon(payload));
  return "ICAD1." + b64u(raw) + "." + b64u(await signer.sign(raw));
}

const B32 = "0123456789ABCDEFGHJKMNPQRSTVWXYZ";
const EPOCH = Date.UTC(2020, 0, 1);
const COMPACT_BYTES = 14 + 64, COMPACT_CHARS = Math.floor((COMPACT_BYTES * 8 + 4) / 5);
function b32e(data) {
  let bits = ""; for (const b of data) bits += b.toString(2).padStart(8, "0");
  bits += "0".repeat((5 - bits.length % 5) % 5);
  let o = ""; for (let i = 0; i < bits.length; i += 5) o += B32[parseInt(bits.slice(i, i + 5), 2)];
  return o;
}
function b32d(txt, n) {
  let bits = ""; for (const c of txt) bits += B32.indexOf(c).toString(2).padStart(5, "0");
  const o = new Uint8Array(n); for (let i = 0; i < n; i++) o[i] = parseInt(bits.slice(i * 8, i * 8 + 8), 2);
  return o;
}
const days = iso => Math.round((Date.UTC(+iso.slice(0, 4), +iso.slice(5, 7) - 1, +iso.slice(8, 10)) - EPOCH) / 86400000);
const isoOf = d => new Date(EPOCH + d * 86400000).toISOString().slice(0, 10);

export async function makeCompact(signer, p) {
  const sym = Number(p.sym), seats = Number(p.seats), exp = days(String(p.expires)), serial = Number(p.serial);
  if (!/^\d+$/.test(String(p.sym)) || sym > 0xffffffff || seats > 0xffff || seats < 0 || exp < 0 || exp > 0xffff || serial > 0xffffffff) return "";
  const body = new Uint8Array(14), v = new DataView(body.buffer);
  v.setUint8(0, 2); v.setUint8(1, p.revoked ? 1 : 0); v.setUint32(2, sym); v.setUint16(6, seats); v.setUint16(8, exp); v.setUint32(10, serial);
  const all = new Uint8Array(78); all.set(body); all.set(await signer.sign(body), 14);
  return "ICAD2." + b32e(all);
}
export const prettyCompact = t => t ? "ICAD2-" + t.slice(6).match(/.{1,5}/g).join("-") : "";

export async function parseToken(token, pubHex) {
  try {
    token = String(token || "").trim();
    if (token.startsWith("ICAD2.")) {
      const raw = b32d(token.slice(6), COMPACT_BYTES), body = raw.slice(0, 14), sig = raw.slice(14);
      if (!(await verify(pubHex, body, sig))) return null;
      const v = new DataView(body.buffer);
      if (v.getUint8(0) !== 2) return null;
      const sym = v.getUint32(2);
      return { v: 2, id: "L-" + sym, serial: v.getUint32(10), sym: String(sym), school: "", seats: v.getUint16(6),
               expires: isoOf(v.getUint16(8)), revoked: !!(v.getUint8(1) & 1), issued: "" };
    }
    const [tag, a, b] = token.split(".");
    if (tag !== "ICAD1") return null;
    const raw = b64u_d(a);
    if (!pubHex) return JSON.parse(unutf8(raw));            // קריאה בלבד, בלי אימות
    return (await verify(pubHex, raw, b64u_d(b))) ? JSON.parse(unutf8(raw)) : null;
  } catch (e) { return null; }
}

export async function openBlob(blob, pubHex) {
  try {
    if (await verify(pubHex, utf8(blob.payload), b64u_d(blob.sig))) return JSON.parse(blob.payload);
  } catch (e) {}
  return null;
}

// ---------- הצפנת מסד הנתונים (AES-GCM, מפתח נגזר מה-seed) ----------
async function dbKey(seed) {
  const base = await subtle.importKey("raw", seed, "HKDF", false, ["deriveKey"]);
  return subtle.deriveKey({ name: "HKDF", hash: "SHA-256", salt: utf8("icademia-web-admin"), info: utf8("schools-db-v1") },
    base, { name: "AES-GCM", length: 256 }, false, ["encrypt", "decrypt"]);
}
export async function encryptDb(seed, obj) {
  const iv = globalThis.crypto.getRandomValues(new Uint8Array(12));
  const ct = new Uint8Array(await subtle.encrypt({ name: "AES-GCM", iv }, await dbKey(seed), utf8(JSON.stringify(obj))));
  return { v: 1, alg: "AES-256-GCM/HKDF(seed)", iv: b64(iv), ct: b64(ct) };
}
export async function decryptDb(seed, env) {
  const pt = await subtle.decrypt({ name: "AES-GCM", iv: unb64(env.iv) }, await dbKey(seed), unb64(env.ct));
  return JSON.parse(unutf8(new Uint8Array(pt)));
}

export const cloudRoom = (sym, suffix, back = 0) => `ic274_${sym}_${suffix}_${Math.floor(Date.now() / 1000 / 600) - back}`;

// ---------- הצפנה בסיסמת ניהול (PBKDF2 → AES-GCM). המפתח לא יוצא מהדפדפן ----------
export const KDF_ITER = 310000;
export async function passKey(password, saltB64) {
  const base = await subtle.importKey("raw", utf8(password), "PBKDF2", false, ["deriveKey"]);
  return subtle.deriveKey({ name: "PBKDF2", hash: "SHA-256", salt: unb64(saltB64), iterations: KDF_ITER },
    base, { name: "AES-GCM", length: 256 }, false, ["encrypt", "decrypt"]);
}
export const newSalt = () => b64(globalThis.crypto.getRandomValues(new Uint8Array(16)));
export async function sealWith(key, saltB64, obj) {
  const iv = globalThis.crypto.getRandomValues(new Uint8Array(12));
  const ct = new Uint8Array(await subtle.encrypt({ name: "AES-GCM", iv }, key, utf8(JSON.stringify(obj))));
  return { v: 2, alg: "AES-256-GCM/PBKDF2-SHA256", iter: KDF_ITER, salt: saltB64, iv: b64(iv), ct: b64(ct) };
}
export async function openWith(key, env) {
  const pt = await subtle.decrypt({ name: "AES-GCM", iv: unb64(env.iv) }, key, unb64(env.ct));
  return JSON.parse(unutf8(new Uint8Array(pt)));
}
