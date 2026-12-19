// Live illustration of one AetherGrid lease (ADR 0123). It is an illustration,
// not a recording: the recorded run is at demo.aethergrid.co.ke. It shows what
// the system does when an owner is cut off: the lease expires, reconciliation
// reclaims the job, a new owner starts attempt 2, and the old owner's late
// renewal is refused (ADR 0034, ADR 0038, ADR 0108).
(function () {
  "use strict";

  const root = document.getElementById("lease-demo");
  if (!root) {
    return;
  }

  const TICK_MS = 250;
  const TTL_MS = 10000;
  const RENEW_EVERY_MS = 3000;
  const NODES = ["node-a", "node-b", "node-c"];
  const reduceMotion = window.matchMedia
    ? window.matchMedia("(prefers-reduced-motion: reduce)")
    : null;
  const $ = (id) => document.getElementById(id);
  let timer = null;
  let state = initial();

  function initial() {
    return {
      now: 0,
      owner: "node-b",
      leaseId: "7f3a",
      expires: TTL_MS,
      lastRenew: 0,
      cut: false,
      phase: "running",
      reclaimAt: 0,
      progress: 0.38,
      attempt: 1,
      hb: { "node-a": 0, "node-b": 0, "node-c": 0 },
      cpu: { "node-a": 9, "node-b": 71, "node-c": 7 },
      log: [
        ["09:41:00.0", "scheduler placed invoice-batch-42 on node-b (best fit)", "plain"],
        ["09:41:00.0", "node-b claimed lease 7f3a · ttl 10s", "warn"],
      ],
    };
  }

  function stamp(ms) {
    const seconds = 41 * 60 + ms / 1000;
    const minutes = Math.floor(seconds / 60);
    const rest = (seconds % 60).toFixed(1).padStart(4, "0");
    return "09:" + String(minutes).padStart(2, "0") + ":" + rest;
  }

  function push(message, kind) {
    state.log = state.log.concat([[stamp(state.now), message, kind]]).slice(-6);
  }

  function alive(node) {
    return !(node === "node-b" && state.cut && state.phase !== "healed");
  }

  function renewIfDue(owner) {
    if (state.now - state.lastRenew >= RENEW_EVERY_MS) {
      state.lastRenew = state.now;
      state.expires = state.now + TTL_MS;
      push(owner + " renewed lease " + state.leaseId + " · ttl 10s", "renew");
    }
  }

  function step() {
    state.now += TICK_MS;
    NODES.forEach((node) => {
      if (alive(node) && state.now % 1000 === 0) {
        state.hb[node] = state.now;
      }
      if (alive(node)) {
        const busy = node === state.owner && state.phase !== "reclaiming";
        const base = busy ? 68 : 8;
        state.cpu[node] = Math.max(2, Math.min(96, base + Math.round((Math.random() - 0.5) * 14)));
      }
    });

    if (state.phase === "running" || state.phase === "healed") {
      if (alive(state.owner)) {
        renewIfDue(state.owner);
        state.progress += 0.004;
        if (state.progress >= 1) {
          state.progress = 0;
          push("invoice-batch-42 completed on " + state.owner + " · next batch queued", "good");
        }
      } else if (state.now >= state.expires) {
        state.phase = "reclaiming";
        state.reclaimAt = state.now;
        push("lease " + state.leaseId + " expired · no renewal from node-b for 10s", "bad");
      }
    } else if (state.phase === "reclaiming" && state.now - state.reclaimAt >= 1000) {
      push("reconciler reclaimed invoice-batch-42 · stopped node-b processes", "plain");
      state.owner = "node-c";
      state.leaseId = "9c1e";
      state.attempt = 2;
      state.progress = 0;
      state.lastRenew = state.now;
      state.expires = state.now + TTL_MS;
      state.phase = "taken-over";
      push("node-c claimed lease 9c1e · attempt 2 started", "warn");
    } else if (state.phase === "taken-over") {
      renewIfDue("node-c");
      state.progress += 0.004;
      if (state.now - state.reclaimAt >= 3500) {
        state.phase = "healed";
        push("node-b reconnected · renew on 7f3a REFUSED: lease not held", "refused");
      }
    }
  }

  function render() {
    const remaining = Math.max(0, state.expires - state.now);
    const reclaiming = state.phase === "reclaiming";
    NODES.forEach((node) => {
      const card = $(node);
      const owner = node === state.owner && !reclaiming;
      const down = !alive(node);
      const fenced = node === "node-b" && state.phase === "healed";
      card.className = "node" + (owner ? " owner" : "") + (down ? " down" : "") + (fenced ? " fenced" : "");
      card.querySelector(".role").textContent = owner ? "owner" : down ? "unreachable" : fenced ? "fenced" : "standby";
      card.querySelector(".cpu").textContent = down ? "—" : state.cpu[node] + "%";
      card.querySelector(".meter > span").style.width = (down ? 0 : state.cpu[node]) + "%";
      const ago = ((state.now - state.hb[node]) / 1000).toFixed(1);
      card.querySelector(".hb").textContent = (down ? "last heartbeat " : "heartbeat ") + ago + "s ago";
    });
    $("demo-clock").textContent = stamp(state.now);
    $("demo-attempt").textContent = String(state.attempt);
    $("demo-live").textContent = timer ? "LIVE" : "STILL";
    $("lease-id").textContent = state.leaseId;
    $("lease-owner").textContent = reclaiming ? "released" : state.owner;
    $("lease-text").textContent = reclaiming ? "expired" : "expires in " + (remaining / 1000).toFixed(1) + "s";
    $("lease-bar").style.width = (reclaiming ? 0 : remaining / 100) + "%";
    $("demo-lease").classList.toggle("danger", reclaiming || (state.cut && state.phase === "running"));
    const percent = Math.round(state.progress * 100) + "%";
    $("progress-text").textContent = percent;
    $("progress-bar").style.width = percent;
    const log = $("demo-log");
    log.replaceChildren(
      ...state.log.map(([time, message, kind]) => {
        const item = document.createElement("li");
        const when = document.createElement("time");
        when.textContent = time;
        const what = document.createElement("span");
        what.className = kind;
        what.textContent = message;
        item.append(when, what);
        return item;
      }),
    );
    $("demo-cut").disabled = state.cut;
    $("demo-hint").textContent = !state.cut
      ? "Simulate a network partition"
      : state.phase === "healed"
        ? "The stale owner was refused."
        : "Watch the lease run out…";
  }

  function tick() {
    step();
    render();
  }

  function sync() {
    clearInterval(timer);
    timer = reduceMotion && reduceMotion.matches ? null : setInterval(tick, TICK_MS);
    render();
  }

  $("demo-cut").addEventListener("click", () => {
    if (state.cut) {
      return;
    }
    state.cut = true;
    push("node-b cut off from the control plane · heartbeats stopped", "bad");
    if (!timer) {
      // Reduced motion: show the outcome at once instead of animating towards it.
      for (let i = 0; i < 80 && state.phase !== "healed"; i += 1) {
        step();
      }
    }
    render();
  });

  $("demo-reset").addEventListener("click", () => {
    state = initial();
    render();
  });

  if (reduceMotion && reduceMotion.addEventListener) {
    reduceMotion.addEventListener("change", sync);
  }
  sync();
})();
