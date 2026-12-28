"use strict";
const $ = (id) => document.getElementById(id);
const make = (tag, text, cls) => { const e = document.createElement(tag); if (text) e.textContent = text; if (cls) e.className = cls; return e; };
const LABEL = { confirmed: "Confirmed", different: "Different", not_found: "Not found", read: "One source" };
let owner = false;

// A knitted elf: one letter is one stitch.
const ELF = [
  "........YY........", ".......GG.........", "......GGGG........", ".....GGGGGG.......", "....GGGGGGGG......",
  "...RRRRRRRRRR.....", "...HHHHHHHHHH.....", ".SSSKKSSSKKSSSS...", "..SSWKSSSWKSSS....", "...SSSSPSSSSS.....",
  "...SRSSSSSSRS.....", "....SSRRRRSS......", ".....SSSSSS.......", "...LLYLLLLYLL.....", "..LLLLRRRRLLLL....",
  ".LLRLLLYYLLLRLL...", ".SS.LLRRRRLL.SS...", "....MMMMMMMM......", "....LLLLLLLL......", "....RR....RR......",
  "....WW....WW......", "....RR....RR......", "..GGGG....GGGG....", ".YGGGG....GGGGY..."];
const YARN = { Y: "#f2b705", G: "#0b6b35", R: "#e01b2c", H: "#7a3b12", S: "#c98755", K: "#2b1210", W: "#fff6df", P: "#ff5fa2", L: "#7ed321", M: "#2b1210" };
function knit() {
  const ns = "http://www.w3.org/2000/svg", svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "0 0 162 218");
  ELF.forEach((row, y) => [...row].forEach((c, x) => {
    if (!YARN[c]) return;
    const p = document.createElementNS(ns, "path");
    p.setAttribute("d", `M${x * 9} ${y * 9}l4.5 4.5 4.5-4.5v7l-4.5 4.5-4.5-4.5z`);
    p.setAttribute("fill", YARN[c]); p.setAttribute("stroke", "#0003"); svg.append(p);
  }));
  $("elf").append(svg);
  const bulbs = ["#ff2e4d", "#ffe14d", "#4dff88", "#4dc3ff", "#ff7bd5"];
  for (let i = 0; i < Math.min(26, Math.floor(innerWidth / 34)); i++) {
    const b = make("i"); b.style.setProperty("--c", bulbs[i % 5]); b.style.setProperty("--d", `${(i % 4) * -0.4}s`); $("lights").append(b);
  }
}

async function api(path, body) {
  const res = await fetch(path, body ? { method: "POST", headers: { "Content-Type": "application/json", "X-Elf": "1" }, body: JSON.stringify(body) } : {});
  const got = await res.json().catch(() => ({ error: "The elf did not answer. Try again." }));
  if (!res.ok) throw new Error(got.error || "Something went wrong.");
  return got;
}
const status = (t) => { $("status").textContent = t || ""; };
const date = (iso) => new Intl.DateTimeFormat("en-GB", { weekday: "short", day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit", timeZone: "Africa/Accra" }).format(new Date(iso));
function left(iso) {
  const h = (new Date(iso) - Date.now()) / 36e5;
  if (h < 0) return "closed"; if (h < 1) return "less than an hour left";
  if (h < 48) return `${Math.floor(h)} hour${Math.floor(h) === 1 ? "" : "s"} left`; return `${Math.floor(h / 24)} days left`;
}
const day = (iso) => { const d = new Date(iso + "T00:00:00Z"); return isNaN(d) ? iso : new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" }).format(d); };
const plain = (d) => d && d.date ? [day(d.date) + (d.time ? "," : ""), d.time, d.zone].filter(Boolean).join(" ") : "";
function outside(url, text) {
  const a = make("a", text, "button small");
  if (/^https?:\/\//i.test(url)) { a.href = url; a.target = "_blank"; a.rel = "noopener noreferrer"; }
  return a;
}

function card(item) {
  const hours = item.due ? (new Date(item.due) - Date.now()) / 36e5 : null;
  const el = make("article", "", "card" + (hours !== null && hours < 0 ? " past" : hours !== null && hours <= 72 ? " naughty" : ""));
  el.append(make("h3", item.name));
  if (item.organiser) el.append(make("p", item.organiser, "org"));
  el.append(make("p", item.due ? `${date(item.due)}, Ghana time (${left(item.due)})` : "No deadline found. Look at the official page yourself.", "when"));
  const dl = make("dl");
  for (const [key, title] of [["deadline", "Deadline"], ["who", "Who can apply"], ["cost", "Cost"]]) {
    const mine = key === "deadline" ? plain(item.facts.deadline) : item.facts[key], check = (item.checks || {})[key];
    if (!mine && (!check || !check.page || check.status === "not_found")) continue;
    const box = make("div"), dd = make("dd", mine || "Not stated on the flyer");
    const dt = make("dt", title + " ");
    if (check) dt.append(make("b", LABEL[check.status], "chip " + check.status));
    if (check && check.page && (check.status === "different" || !mine)) dd.append(make("small", "Official page: " + (key === "deadline" ? plain(check.page) : check.page)));
    if (check && check.quote) dd.append(make("small", `Its words: “${check.quote}”`));
    if (key === "deadline" && item.facts.deadline.date && !item.facts.deadline.zone && !(check && check.page && check.page.zone)) dd.append(make("small", "No time zone was given, so the elf assumed Ghana time."));
    box.append(dt, dd); dl.append(box);
  }
  el.append(dl);
  if (item.problem) el.append(make("p", item.problem));
  const row = make("div", "", "row");
  if (item.official_url) row.append(outside(item.official_url, "Open the page"));
  if (owner) {
    if (item.due) { const a = make("a", "Add to calendar", "button small"); a.href = `/calendar/${item.id}.ics`; row.append(a); }
    const x = make("button", "Remove", "small"); x.type = "button"; x.setAttribute("aria-label", "Remove " + item.name);
    x.onclick = async () => { if (x.dataset.sure) { try { await api("/api/delete", { id: item.id }); await load(); } catch (e) { status(e.message); } } else { x.dataset.sure = "1"; x.textContent = "Really remove?"; } };
    row.append(x);
  }
  el.append(row);
  return el;
}

async function load() {
  const got = await api("/api/list");
  owner = got.owner;
  $("sample").hidden = owner; $("add").hidden = $("recheck").hidden = !owner; if (owner) $("login").hidden = true;
  const b = got.brief, brief = $("brief"); brief.replaceChildren();
  if (b) {
    brief.append(make("p", `Morning round: ${date(b.written)}. ${b.rechecked} page${b.rechecked === 1 ? "" : "s"} re-checked.`));
    if (!b.changes.length) brief.append(make("p", "No dates moved."));
    b.changes.forEach((c) => brief.append(make("p", "Changed! " + c)));
  }
  const now = Date.now(), groups = [["Naughty: due within 3 days", []], ["Nice: you still have time", []], ["Mystery: no date found", []], ["Closed", []]];
  for (const i of got.items) {
    const h = i.due ? (new Date(i.due) - now) / 36e5 : null;
    groups[h === null ? 2 : h < 0 ? 3 : h <= 72 ? 0 : 1][1].push(i);
  }
  const list = $("list"); list.replaceChildren();
  if (!got.items.length) list.append(make("p", "The list is empty. Feed the elf a flyer above.", "empty"));
  for (const [title, found] of groups) if (found.length) { list.append(make("h3", title, "group")); found.forEach((i) => list.append(card(i))); }
}

// Shrink phone photos before sending them.
async function pack(file) {
  if (file.type !== "application/pdf") {
    const pic = await createImageBitmap(file), k = Math.min(1, 1800 / Math.max(pic.width, pic.height)), c = make("canvas");
    c.width = Math.round(pic.width * k); c.height = Math.round(pic.height * k);
    const g = c.getContext("2d"); g.fillStyle = "#fff"; g.fillRect(0, 0, c.width, c.height); g.drawImage(pic, 0, 0, c.width, c.height);
    file = await new Promise((r) => c.toBlob(r, "image/jpeg", 0.88));
  }
  if (file.size > 6e6) throw new Error("That file is too big. Use one under 6 MB.");
  const text = await new Promise((r, no) => { const f = new FileReader(); f.onload = () => r(f.result); f.onerror = no; f.readAsDataURL(file); });
  return { kind: file.type, data: text.split(",")[1] };
}
async function busy(button, words, work) {
  button.disabled = true; status(words);
  try { await work(); } catch (e) { status(e.message || "That did not work."); } finally { button.disabled = false; }
}

$("open-login").onclick = () => { $("login").hidden = false; $("pass").focus(); };
$("login").onsubmit = (e) => { e.preventDefault(); busy(e.submitter, "Checking...", async () => { await api("/api/login", { passcode: $("pass").value }); $("pass").value = ""; status(""); await load(); }); };
$("file").onchange = () => { $("url-label").textContent = $("file").files.length ? "The official page, if you know it (optional)" : "Or a link"; };
$("add").onsubmit = (e) => {
  e.preventDefault();
  const file = $("file").files[0], url = $("url").value.trim();
  if (!file && !url) return status("Add a flyer or a link first.");
  busy($("go"), "Squinting at the small print. This can take a minute...", async () => {
    const item = await api("/api/add", file ? { ...await pack(file), official: url } : { url });
    $("add").reset(); $("file").onchange(); await load(); status(`Added: ${item.name}`);
  });
};
$("recheck").onclick = () => busy($("recheck"), "Doing the rounds. This can take a few minutes...", async () => { const b = await api("/api/morning", {}); await load(); status(b.changes.length ? "Something changed!" : "All checked. No dates moved."); });
knit();
load().catch((e) => status(e.message));
