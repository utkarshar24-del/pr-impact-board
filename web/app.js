"use strict";
const $ = (id) => document.getElementById(id);
const LANES = [
  ["first", "Look at these first", "High impact on users, or high risk if wrong."],
  ["quick", "Quick wins", "Low risk, so a short review should be enough."],
  ["next", "Review next", "Moderate risk, or the AI wasn't sure."],
  ["author", "Waiting on the author", "Checks are failing or there's a merge conflict."],
  ["unread", "Not scored", "The AI couldn't score these. Review them yourself."],
];
const CHECKS = { passing: "checks passing", failing: "checks failing", running: "checks running", none: "no checks found", unknown: "checks unknown" };
let shown = null;

// Everything from GitHub or the AI goes in as text, never as markup.
function el(tag, cls, ...kids) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  e.append(...kids.filter((k) => k != null));
  return e;
}
function say(text, bad) {
  $("status").textContent = text;
  $("status").className = bad ? "bad" : "";
}
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

function score(name, n) {
  const dots = el("div", "dots");
  for (let i = 1; i <= 5; i++) dots.append(el("i", i <= n ? "on" : ""));
  dots.setAttribute("aria-hidden", "true");
  return el("div", "score" + (n >= 4 ? " high" : ""), el("b", "", el("span", "", name), el("span", "", `${n} of 5`)), dots);
}
function row(p) {
  const link = el("a", "", p.title);
  if (/^https:\/\/github\.com\//.test(p.url || "")) { link.href = p.url; link.target = "_blank"; link.rel = "noreferrer"; }
  const scored = p.impact != null;
  const partial = scored && (p.files_read < p.changed_files || p.files_cut);
  const main = el("div", "",
    el("h3", "", link),
    el("p", "meta", `#${p.number} by ${p.author}, ${plural(p.changed_files, "file")}, +${p.additions} −${p.deletions}, ${CHECKS[p.checks] || CHECKS.unknown}`),
    p.conflict ? el("p", "flag", "Has a merge conflict") : null,
    p.error ? el("p", "flag", p.error) : null,
    scored ? el("p", "", p.summary) : null,
    scored ? el("p", "", el("strong", "", "Impact: "), p.impact_reason) : null,
    scored ? el("p", "", el("strong", "", "Risk: "), p.risk_reason) : null,
    scored ? el("p", "look", el("strong", "", "Check first: "), p.look_at) : null,
    partial ? el("p", "meta", `Read ${p.files_read} of ${plural(p.changed_files, "file")}${p.files_cut ? `, ${p.files_cut} only in part` : ""}.`) : null);
  const side = scored ? el("div", "scores", score("User impact", p.impact), score("Risk", p.risk), el("div", "meta", `AI confidence: ${p.confidence}`)) : null;
  return el("article", "", main, side);
}
function render(data, sample) {
  shown = data;
  $("empty").hidden = true;
  $("results").hidden = false;
  const more = data.total > data.prs.length + data.failed.length ? ` of ${data.total} recent` : "";
  $("count").textContent = sample ? "Example with made-up pull requests" : `${data.repo}: ${data.prs.length}${more} open ${data.prs.length === 1 && !more ? "pull request" : "pull requests"} reviewed`;
  $("lanes").replaceChildren(...LANES.flatMap(([key, name, why]) => {
    const items = data.prs.filter((p) => p.lane === key);
    return items.length ? [el("section", "", el("h2", "", name), el("p", "why", why), ...items.map(row))] : [];
  }));
  if (data.failed.length) say(`Couldn't load ${data.failed.map((f) => "#" + f.number).join(", ")}. ${data.failed[0].message}`, true);
}
function asText(d) {
  const lines = [`Pull requests to review: ${d.repo}`];
  for (const [key, name] of LANES) {
    const items = d.prs.filter((p) => p.lane === key);
    if (items.length) lines.push("", name);
    for (const p of items) {
      lines.push(`- #${p.number} ${p.title}${p.impact != null ? ` (impact ${p.impact}/5, risk ${p.risk}/5)` : ""}`);
      if (p.impact != null) lines.push(`  ${p.summary} Check first: ${p.look_at}`);
      lines.push(`  ${p.url}`);
    }
  }
  lines.push("", "Scored by AI from the code changes. Nothing was run.");
  return lines.join("\n");
}
async function review(ev) {
  ev.preventDefault();
  const ask = { repo: $("repo").value, days: +$("days").value, limit: +$("limit").value };
  $("go").disabled = $("sample").disabled = true;
  $("results").hidden = true;
  $("empty").hidden = true;
  say("Finding pull requests…");
  let finished = false;
  try {
    const res = await fetch("/api/review", { method: "POST", headers: { "Content-Type": "application/json", "X-Board": "1" }, body: JSON.stringify(ask) });
    const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
    let text = "", count = 0;
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      text += value;
      const lines = text.split("\n");
      text = lines.pop();
      for (const line of lines.filter(Boolean)) {
        const e = JSON.parse(line);
        if (e.type === "error") { finished = true; say(e.message, true); }
        if (e.type === "start") { count = e.count; say(`Reading ${plural(count, "pull request")}…`); }
        if (e.type === "progress") say(`Read ${e.finished} of ${count}…`);
        if (e.type === "done") {
          finished = true;
          if (count) { say(""); render(e, false); try { localStorage.setItem("repo", e.repo); } catch {} }
          else say(`No open pull requests were updated in the last ${ask.days} days. Try a longer period.`);
        }
      }
    }
    if (!finished) throw new Error("ended early");
  } catch {
    say("The review stopped early. Check that the board is still running, then try again.", true);
  }
  $("go").disabled = $("sample").disabled = false;
}
$("form").addEventListener("submit", review);
$("sample").addEventListener("click", async () => {
  try { const d = await (await fetch("/sample.json")).json(); say(""); render(d, true); }
  catch { say("Couldn't load the example. Check that the board is still running.", true); }
});
$("copy").addEventListener("click", async () => {
  try { await navigator.clipboard.writeText(asText(shown)); $("copy").textContent = "Copied"; }
  catch { $("copy").textContent = "Couldn't copy"; }
  setTimeout(() => { $("copy").textContent = "Copy as text"; }, 1800);
});
try { $("repo").value = localStorage.getItem("repo") || ""; } catch {}
