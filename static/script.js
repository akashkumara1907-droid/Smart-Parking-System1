const $ = id => document.getElementById(id);
let mode = "login";

function el(tag, text) { const e = document.createElement(tag); e.textContent = text; return e; }

function view(loggedIn) { $("auth").hidden = loggedIn; $("app").hidden = !loggedIn; }

async function api(path, body) {
  const r = await fetch("api/" + path, body && { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  return { ok: r.ok, status: r.status, data: await r.json() };
}

async function refresh() {
  const { ok, status, data: d } = await api("status");
  if (status === 401) return view(false);
  if (!ok) return;
  view(true);
  const used = d.slots.filter(s => s.busy).length;
  $("used").textContent = used;
  $("free").textContent = d.slots.length - used;
  $("total").textContent = "₹" + d.total;
  $("totalLabel").textContent = d.user.admin ? "Revenue" : "Total spent";
  $("who").textContent = d.user.name + (d.user.admin ? " (admin)" : "");
  $("rates").textContent = `Car ₹${d.rates.car}/hour · Bike ₹${d.rates.bike}/hour`;
  $("slots").replaceChildren(...d.slots.map(s => {
    const b = el("button", `${s.type === "car" ? "🚗" : "🏍️"} ${s.id} ${s.plate || (s.busy ? "Taken" : "Free")}`);
    b.type = "button";
    b.className = "slot" + (s.mine ? " mine" : s.busy ? " busy" : "");
    b.onclick = () => { $("plate").value = s.plate || ""; $("type").value = s.type; $("plate").focus(); };
    return b;
  }));
  $("history").replaceChildren(...d.history.map(h => {
    const row = document.createElement("tr");
    row.append(...[h.plate, h.slot, new Date(h.exit * 1000).toLocaleString(), "₹" + h.fee].map(v => el("td", v)));
    return row;
  }));
}

function setMode(m) {
  mode = m;
  $("tabLogin").className = m === "login" ? "on" : "";
  $("tabSignup").className = m === "signup" ? "on" : "";
  $("authBtn").textContent = m === "login" ? "Log in" : "Create account";
  $("authMsg").textContent = "";
}
$("tabLogin").onclick = () => setMode("login");
$("tabSignup").onclick = () => setMode("signup");

$("authForm").onsubmit = async e => {
  e.preventDefault();
  try {
    const r = await api(mode, { name: $("name").value, password: $("password").value });
    if (!r.ok) return void ($("authMsg").textContent = r.data.error);
    e.target.reset();
    $("msg").textContent = "";
    await refresh();
  } catch { $("authMsg").textContent = "Cannot reach the server"; }
};

$("logout").onclick = async () => { await api("logout", {}); $("plate").value = ""; view(false); };

$("form").onsubmit = async e => {
  e.preventDefault();
  try {
    const r = await api(e.submitter?.value || "park", { plate: $("plate").value, type: $("type").value });
    $("msg").textContent = r.data.message || r.data.error;
    $("msg").className = r.ok ? "" : "error";
    if (r.ok) $("plate").value = "";
    await refresh();
  } catch { $("msg").textContent = "Cannot reach the server"; }
};

refresh();
setInterval(refresh, 5000);
