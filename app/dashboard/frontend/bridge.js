/* FinSight AI: bridge between the dashboard page and the Python backend.
 *
 * The dashboard runs inside the Streamlit app as a component (an iframe). Each API call the page
 * makes (e.g. POST /api/predict) is sent to Python as the component's value; Python answers it
 * through app/client.py (REST API -> model / database) and sends the answer back in the component's
 * arguments. Requests carry an id, so an answer is always matched to the call that asked for it.
 */
(() => {
  "use strict";
  const pending = new Map();   // id -> { req, resolve, reject, sentAt }
  let ready = false;
  let seq = 0;
  let lastSent = "";

  const post = (type, data = {}) => window.parent.postMessage({ isStreamlitMessage: true, type, ...data }, "*");

  function flush(force = false) {
    if (!ready || !pending.size) return;
    const reqs = [...pending.values()].map((p) => p.req);
    const signature = reqs.map((r) => r.id).join(",");
    if (!force && signature === lastSent) return;
    lastSent = signature;
    const now = Date.now();
    pending.forEach((p) => { p.sentAt = now; });
    post("streamlit:setComponentValue", { value: { requests: reqs, sent: now }, dataType: "json" });
  }

  window.addEventListener("message", (event) => {
    const msg = event.data;
    if (!msg || msg.type !== "streamlit:render") return;
    ready = true;
    const responses = (msg.args && msg.args.responses) || {};
    Object.entries(responses).forEach(([id, res]) => {
      const p = pending.get(id);
      if (!p) return;
      pending.delete(id);
      if (res.ok) p.resolve(res.body);
      else p.reject(Object.assign(new Error(res.detail || `Request failed (${res.status})`), { status: res.status }));
    });
    flush();
  });

  // If an answer has not arrived after a few seconds (e.g. two calls merged into one rerun), ask again.
  // Python remembers what it already did, so a repeated request is never executed twice.
  setInterval(() => {
    const now = Date.now();
    if ([...pending.values()].some((p) => now - p.sentAt > 4000)) flush(true);
  }, 1000);

  window.FinSightBridge = {
    request(path, { method = "GET", body = null } = {}) {
      const id = `${Date.now().toString(36)}-${(++seq).toString(36)}`;
      return new Promise((resolve, reject) => {
        pending.set(id, { req: { id, path, method, body }, resolve, reject, sentAt: 0 });
        flush();
      });
    },
  };

  post("streamlit:componentReady", { apiVersion: 1 });
  post("streamlit:setFrameHeight", { height: window.innerHeight || 900 });
})();
