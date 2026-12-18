const PF = {
  american(d) { return d >= 2 ? "+" + Math.round((d - 1) * 100) : "-" + Math.round(100 / (d - 1)); },
  money(x) { return (x < 0 ? "-$" : "+$") + Math.abs(x).toFixed(2); },
  signed(x) { return (x > 0 ? "+" : "") + x; },
  pct(x) { return (x >= 0 ? "+" : "") + (x * 100).toFixed(1) + "%"; },
  ordinal(n) {
    const s = ["th", "st", "nd", "rd"], v = n % 100;
    return n + (s[(v - 20) % 10] || s[v] || s[0]);
  },
  until(ms) {
    const diff = ms - Date.now();
    if (diff <= 0) return "started";
    const mins = Math.floor(diff / 60000);
    const d = Math.floor(mins / 1440), h = Math.floor((mins % 1440) / 60), m = mins % 60;
    if (d > 0) return "in " + d + "d " + h + "h";
    if (h > 0) return "in " + h + "h " + m + "m";
    return "in " + m + "m";
  },
  el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  },
  details(td, pairs) {
    pairs.forEach(function (p) {
      const line = PF.el("div", "line");
      line.appendChild(PF.el("span", "k", p[0]));
      line.appendChild(PF.el("span", p[2] ? "warn" : "", p[1]));
      td.appendChild(line);
    });
  },
  post(path, data) {
    return fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data || {})
    }).then(function (r) { return r.json(); });
  },
  bankroll() {
    try { return Number(localStorage.getItem("bankroll")) || 500; } catch (e) { return 500; }
  },
  paper() {
    try { return localStorage.getItem("paperDefault") !== "0"; } catch (e) { return true; }
  },
  refreshCredits() {
    fetch("/credits?league=nba")
      .then(function (r) { return r.json(); })
      .then(function (c) {
        const e = document.getElementById("pf-credits");
        if (e) e.textContent = "Odds credits: " + (c.remaining == null ? "?" : c.remaining);
      })
      .catch(function () {});
  }
};

(function () {
  const style = document.createElement("style");
  style.textContent = `
    .pf-nav{display:flex;flex-wrap:wrap;align-items:center;gap:6px 20px;padding:10px 20px;background:#171a21;border-bottom:1px solid #272c38;font:15px -apple-system,"Segoe UI",Roboto,Arial,sans-serif;color:#c6cbd8}
    .pf-nav a{color:#c6cbd8;text-decoration:none;padding:5px 1px;border-bottom:2px solid transparent}
    .pf-nav a.on{color:#fff;font-weight:bold;border-color:#3b82f6}
    .pf-nav a.dim{color:#8b93a7;font-size:14px}
    .pf-nav a.pf-brand{color:#fff;font-weight:bold;font-size:17px;border:0}
    .pf-nav .pf-credits{color:#8fc1ff;font-size:14px}
    .pf-nav label{font-size:14px;color:#8b93a7}
    .pf-nav input[type=number]{width:76px;margin:0 0 0 4px;padding:5px 8px;background:#1d212b;color:#e8eaf0;border:1px solid #333a49;border-radius:6px;font:inherit}
    .pf-nav input[type=checkbox]{margin:0 4px 0 0}
    .pf-nav button{background:#6b2a2a;color:#fff;border:0;border-radius:6px;padding:6px 12px;font:inherit;font-size:14px;cursor:pointer;margin:0}`;
  document.head.appendChild(style);

  const pad = parseInt(getComputedStyle(document.body).marginLeft, 10) || 0;
  const nav = PF.el("div", "pf-nav");
  nav.style.margin = "-" + pad + "px -" + pad + "px 18px";

  const brand = PF.el("a", "pf-brand", "Prop Finder");
  brand.href = "/today";
  nav.appendChild(brand);
  const here = location.pathname === "/" ? "/projections" : location.pathname;
  [["/today", "Today", ""], ["/projections", "Projections", ""], ["/picks", "Picks", ""], ["/parlay", "Parlays", ""], ["/alts", "Alternates", ""], ["/tds", "Touchdowns", ""], ["/streaks", "Streaks", ""],
   ["/lines", "Game lines", ""], ["/mybets", "My bets", ""], ["/results", "Results", ""],
   ["/pricecheck", "Price check", "dim"]
  ].forEach(function (l) {
    const a = PF.el("a", (here === l[0] ? "on " : "") + l[2], l[1]);
    a.href = l[0];
    nav.appendChild(a);
  });

  const spacer = PF.el("span");
  spacer.style.flex = "1";
  nav.appendChild(spacer);

  const credits = PF.el("span", "pf-credits", "Odds credits: ...");
  credits.id = "pf-credits";
  nav.appendChild(credits);

  const lab = PF.el("label", "", "Bankroll $");
  const inp = document.createElement("input");
  inp.type = "number";
  inp.min = "0";
  inp.value = PF.bankroll();
  inp.title = "Used for suggested bet sizes.";
  inp.oninput = function () {
    try { localStorage.setItem("bankroll", inp.value); } catch (e) {}
    window.dispatchEvent(new Event("pf-bankroll"));
  };
  lab.appendChild(inp);
  nav.appendChild(lab);

  const plab = PF.el("label", "");
  plab.title = "When ticked, bets you log are marked as paper (pretend money).";
  const pcb = document.createElement("input");
  pcb.type = "checkbox";
  pcb.checked = PF.paper();
  pcb.onchange = function () {
    try { localStorage.setItem("paperDefault", pcb.checked ? "1" : "0"); } catch (e) {}
  };
  plab.appendChild(pcb);
  plab.appendChild(document.createTextNode("Paper bets"));
  nav.appendChild(plab);

  const stop = PF.el("button", "", "Stop app");
  stop.onclick = function () {
    if (!confirm("Stop the Prop Finder? Double-click start to run it again.")) return;
    const done = function () {
      document.body.innerHTML = "<p style='padding:30px;font-family:Arial;color:#ddd'>Stopped. You can close this tab.</p>";
    };
    PF.post("/shutdown").then(done).catch(done);
  };
  nav.appendChild(stop);

  document.body.prepend(nav);
  PF.refreshCredits();
})();