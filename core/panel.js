"use strict";
const by = (id) => document.getElementById(id);
let token = "", apps = [], draft = null, epoch = 0;
const message = (value) => { by("status").textContent = value; };
function reset() {
  ++epoch; token = ""; apps = []; draft = null;
  for (const id of ["token","reviewer","question"]) by(id).value = "";
  by("commands").replaceChildren(); by("apps").replaceChildren();
  for (const id of ["data","result"]) by(id).textContent = "";
  by("avatar").textContent = "✦";
  by("actions").hidden = by("preview").hidden = by("ask").hidden = true;
}
async function call(path, access, payload) {
  const options = {headers: {Authorization: "Bearer " + access}};
  if (payload !== undefined) {
    options.method = "POST"; options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(payload);
  }
  const response = await fetch(path, options);
  const body = await response.json();
  if (!response.ok) throw new Error(typeof body.detail === "string" ? body.detail : "Falha na operação.");
  return body;
}
function render() {
  ++epoch; draft = null; by("preview").hidden = true; by("reviewer").value = ""; by("data").textContent = ""; by("result").textContent = "";
  const app = apps.find((item) => item.app === by("apps").value);
  by("commands").replaceChildren();
  by("ask").hidden = !app?.knowledge; by("question").value = "";
  if (!app) return;
  by("avatar").textContent = {spark:"✦",circle:"●",grid:"▦"}[app.avatar] || "✦";
  for (const action of app.actions) {
    const button = document.createElement("button");
    button.textContent = action.label;
    button.onclick = async () => {
      const request = ++epoch;
      draft = null; by("preview").hidden = true; by("data").textContent = ""; by("reviewer").value = "";
      try {
        const body = action.mode === "read" ?
          await call("/v1/actions/" + app.app + "/" + action.id, token, action.example) :
          await call("/v1/drafts", token, {tool:"core.record_review", topic:app.app, ...action.example});
        if (request !== epoch) return;
        if (action.mode === "read") by("data").textContent = JSON.stringify(body.data, null, 2);
        else {
          draft = body.id; by("result").textContent = JSON.stringify(body, null, 2);
          by("preview").hidden = false;
        }
        message("Ação concluída.");
      } catch (error) { if (request === epoch) message(error.message); }
    };
    by("commands").append(button);
  }
}
by("connect").onsubmit = async (event) => {
  event.preventDefault();
  const entered = by("token").value;
  reset(); const request = epoch;
  try {
    const body = await call("/v1/contracts", entered);
    if (request !== epoch) return;
    token = entered; apps = body.apps;
    for (const item of apps) by("apps").add(new Option(item.name, item.app));
    by("actions").hidden = apps.length === 0; render();
    message(apps.length ? "Conectado." : "Nenhuma ação autorizada.");
  } catch (error) { if (request === epoch) message(error.message); }
};
by("apps").onchange = render;
by("disconnect").onclick = () => { reset(); message("Sessão encerrada."); };
by("confirm").onclick = async () => {
  if (!draft) return;
  const request = ++epoch;
  const reviewer = by("reviewer").value;
  by("reviewer").value = "";
  try {
    const result = await call("/v1/drafts/" + draft + "/confirm", reviewer, {confirm:true});
    if (request !== epoch) return;
    by("result").textContent = JSON.stringify(result, null, 2);
    draft = null; message("Revisão local confirmada.");
  } catch (error) { if (request === epoch) message(error.message); }
};

by("ask").onsubmit = async (event) => {
  event.preventDefault();
  const app = apps.find((item) => item.app === by("apps").value);
  if (!app?.knowledge) return;
  const request = ++epoch;
  by("data").textContent = "";
  try {
    const body = await call("/v1/knowledge/" + app.app + "/answer", token, {question:by("question").value});
    if (request !== epoch) return;
    const sources = body.sources.map((item) => item.title + " (" + item.id + ", revisão " + item.revision + ")");
    by("data").textContent = body.answer + (sources.length ? "\n\nFontes:\n" + sources.join("\n") : "");
    message("Consulta concluída.");
  } catch (error) { if (request === epoch) message(error.message); }
};
