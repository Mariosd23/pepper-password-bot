// Pepper 96.6 dashboard — zero-dependency local server.
// Usage: node server.js [--port 2525] [--host 127.0.0.1]
const http = require("http");
const fs = require("fs");
const path = require("path");

const args = process.argv.slice(2);
function arg(name, fallback) {
  const i = args.findIndex(a => a === `--${name}` || a === `-${name[0]}`);
  return i >= 0 && args[i + 1] ? args[i + 1] : fallback;
}
const PORT = Number(process.env.PORT || arg("port", 2525));
const HOST = process.env.HOST || arg("host", "127.0.0.1");

const BOT_DIR = path.resolve(__dirname, "..", "competition-bot", "pepper-bot");
const INDEX = path.join(__dirname, "index.html");
const SLOTS = ["06:00", "08:00", "10:00", "12:00", "14:00", "16:00", "18:00"];

function readJsonl(file) {
  try {
    return fs.readFileSync(file, "utf8").split(/\r?\n/)
      .filter(Boolean)
      .map(l => { try { return JSON.parse(l); } catch { return null; } })
      .filter(Boolean);
  } catch { return []; }
}

function statusPayload() {
  const today = new Date().toLocaleDateString("sv-SE"); // YYYY-MM-DD local (machine is Athens time)
  const entries = readJsonl(path.join(BOT_DIR, "pepper_passwords.jsonl"))
    .filter(r => (r.datetime || "").startsWith(today))
    .map(r => ({
      slot: r.slot || "", status: r.status || "", password: r.password || "",
      time: (r.datetime || "").slice(11, 16), recording: r.recording || "",
    }));
  const submissions = readJsonl(path.join(BOT_DIR, "submissions.jsonl"))
    .filter(r => r.date === today && r.ok)
    .map(r => ({
      password: r.password || "",
      time: (r.datetime || "").slice(11, 16),
      // legacy rows default to the primary entrant
      entrant: r.entrant || "primary",
    }));
  const passwords = [...new Set(entries.filter(e => e.status === "FOUND" && e.password).map(e => e.password))];

  const now = new Date();
  const mins = now.getHours() * 60 + now.getMinutes();
  const next = SLOTS.find(s => mins < parseInt(s, 10) * 60 - 5) || null;

  return { date: today, entries, submissions, passwords, slots: SLOTS, nextSlot: next, generatedAt: now.toISOString() };
}

const server = http.createServer((req, res) => {
  const url = new URL(req.url, `http://${req.headers.host}`);
  if (url.pathname === "/api/status") {
    res.writeHead(200, { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" });
    res.end(JSON.stringify(statusPayload()));
  } else if (url.pathname === "/" || url.pathname === "/index.html") {
    res.writeHead(200, { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store" });
    res.end(fs.readFileSync(INDEX));
  } else {
    res.writeHead(404); res.end("not found");
  }
});

server.listen(PORT, HOST, () => {
  console.log(`Pepper 96.6 dashboard → http://${HOST}:${PORT}/`);
});
