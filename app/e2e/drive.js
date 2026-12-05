// Drives Kibo.app built with `--features e2e` (see app/e2e/run.sh). It runs in every page the window loads and
// reports what it sees through document.title, which the shell appends to $KIBO_E2E_LOG.
// __FOLDERS__ (the folders to type on each welcome screen, in order) is filled in by run.sh.
(() => {
  if (window.__kiboE2e) return;
  window.__kiboE2e = true;
  // One title per 200 ms: WebKit reports only the last of several titles set in the same moment.
  let n = 0;
  const queue = [];
  const say = (m) => queue.push(`e2e ${++n} ${m}`);
  setInterval(() => { if (queue.length) document.title = queue.shift(); }, 200);
  const $ = (id) => document.getElementById(id);
  if (!location.host.startsWith("127.0.0.1")) {
    // The start-up page: answer every screen as a person would, once per screen.
    say(`start ${location.href}`);
    const seen = new Set();
    const folders = __FOLDERS__;
    setInterval(async () => {
      const shown = [...document.querySelectorAll("section")].filter((s) => !s.hidden).map((s) => s.id).join();
      const view = `${shown} | ${$("step-title").textContent} | ${shown === "ask" ? $("ask-text").textContent : ""}`;
      if (!seen.has(view)) { seen.add(view); say(`view ${view}`); }
      if (shown === "welcome") {
        if (!$("welcome-error").hidden) say(`welcome-error ${$("welcome-error").textContent}`);
        $("vault").value = folders.length > 1 ? folders.shift() : folders[0];
        say(`folder ${$("vault").value}`);
        $("go").click();
      }
      if (shown === "ask") { say(`yes ${$("ask-text").textContent}`); $("yes").click(); }
      if (shown === "progress" && !$("failed").hidden) say(`failed ${$("line").textContent.slice(-400)}`);
    }, 700);
  } else {
    // The interface: it loaded; then a link to another site must open in the browser and leave the window here.
    say(`interface ${location.host}`);
    setTimeout(() => {
      const a = Object.assign(document.createElement("a"), { href: "https://github.com/GustavoD1/kibo", target: "_blank" });
      document.body.append(a);
      a.click();
    }, 2000);
    setTimeout(() => { location.href = "https://github.com/GustavoD1/kibo#same-window"; }, 3000);
    setTimeout(() => say(`still ${location.host}`), 5000);
  }
})();
