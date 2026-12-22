(() => {
  const view = document.getElementById("view");
  const toastEl = document.getElementById("toast");
  const playerLayer = document.getElementById("player-layer");
  const video = document.getElementById("video");
  const playerTitle = document.getElementById("player-title");
  const playerStatus = document.getElementById("player-status");
  let currentPlay = null;
  let progressTimer = null;
  let downloadTimer = null;

  const api = async (path, options = {}) => {
    const opts = { ...options };
    if (opts.body && typeof opts.body !== "string") {
      opts.headers = { "Content-Type": "application/json", ...(opts.headers || {}) };
      opts.body = JSON.stringify(opts.body);
    }
    const res = await fetch(path, opts);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || `Erreur ${res.status}`);
    return data;
  };

  const guard = (fn) => async (...args) => {
    try {
      return await fn(...args);
    } catch (err) {
      toast(err.message || "Erreur");
    }
  };

  const toast = (msg) => {
    toastEl.textContent = msg;
    toastEl.classList.remove("hidden");
    clearTimeout(toastEl._t);
    toastEl._t = setTimeout(() => toastEl.classList.add("hidden"), 2800);
  };

  const posterStyle = (item) => {
    const color = (item && item.poster && String(item.poster).startsWith("#")) ? item.poster : "#333";
    return `--poster:${color}`;
  };

  const escapeHtml = (value) =>
    String(value ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;");

  const route = () => {
    const hash = location.hash.replace(/^#/, "") || "/";
    const parts = hash.split("/").filter(Boolean);
    document.querySelectorAll("[data-nav]").forEach((el) => el.classList.remove("active"));
    if (parts[0] === "title") return renderDetail(parts[1], decodeURIComponent(parts.slice(2).join("/")));
    if (parts[0] === "search") {
      document.querySelector('[data-nav="search"]')?.classList.add("active");
      return renderSearch(decodeURIComponent(parts[1] || ""));
    }
    if (parts[0] === "sources") {
      document.querySelector('[data-nav="sources"]')?.classList.add("active");
      return renderSources();
    }
    if (parts[0] === "playlists") {
      document.querySelector('[data-nav="playlists"]')?.classList.add("active");
      return renderPlaylists(parts[1]);
    }
    if (parts[0] === "downloads") {
      document.querySelector('[data-nav="downloads"]')?.classList.add("active");
      return renderDownloads();
    }
    if (parts[0] === "settings") {
      document.querySelector('[data-nav="settings"]')?.classList.add("active");
      return renderSettings();
    }
    document.querySelector('[data-nav="home"]')?.classList.add("active");
    return renderHome();
  };

  const cardHtml = (item, extra = "") => {
    const id = item.id || item.item_id;
    const source = item.source_id;
    const percent = item.percent != null ? Number(item.percent) : null;
    const progress = percent != null ? `<div class="progress"><span style="width:${Math.max(0, Math.min(100, percent))}%"></span></div>` : "";
    const subtitle = item.episode_title ? `Ép. ${escapeHtml(item.episode_id)} · ${Math.round(percent || 0)} %` : escapeHtml(item.year || item.kind || "");
    return `<button class="card" data-focusable tabindex="0" data-open="${escapeHtml(source)}/${escapeHtml(id)}" data-resume="${item.episode_id ? "1" : ""}" data-episode="${escapeHtml(item.episode_id || "")}" style="${posterStyle(item)}">
      <div class="poster">${escapeHtml(item.title || id)}</div>
      <div class="meta">${subtitle}${extra}</div>
      ${progress}
    </button>`;
  };

  const bindCards = (root = document) => {
    root.querySelectorAll("[data-open]").forEach((el) => {
      el.addEventListener("click", () => {
        const [source, ...rest] = el.dataset.open.split("/");
        const id = rest.join("/");
        if (el.dataset.resume === "1" && el.dataset.episode) {
          playItem(source, id, el.dataset.episode, false);
        } else {
          location.hash = `#/title/${encodeURIComponent(source)}/${encodeURIComponent(id)}`;
        }
      });
    });
  };

  async function renderHome() {
    view.innerHTML = `<div class="panel"><p class="muted">Chargement…</p></div>`;
    const data = await api("/api/home");
    const featured = data.featured;
    const hero = featured
      ? `<section class="hero" style="--hero-color:${featured.poster || "#3a1014"}">
          <div class="hero-copy">
            <h1>${escapeHtml(featured.title)}</h1>
            <p>${escapeHtml(featured.synopsis || "")}</p>
            <div class="hero-actions">
              <button class="btn" data-focusable tabindex="0" id="hero-play">Lecture</button>
              <button class="btn ghost" data-focusable tabindex="0" id="hero-info">Plus d'infos</button>
              <button class="btn secondary" data-focusable tabindex="0" id="hero-list">+ Ma liste</button>
            </div>
          </div>
        </section>`
      : `<section class="hero"><div class="hero-copy"><h1>Ani-CLI</h1><p>Ajoutez une source custom pour remplir le catalogue. La démo locale est disponible dans Sources.</p></div></section>`;
    const rows = (data.rows || [])
      .map((row) => {
        const cards = (row.items || []).map((item) => cardHtml(item)).join("");
        return `<section class="row"><h2>${escapeHtml(row.title)}</h2><div class="rail">${cards || "<p class='muted'>Aucun titre</p>"}</div></section>`;
      })
      .join("");
    view.innerHTML = hero + rows;
    bindCards(view);
    if (featured) {
      document.getElementById("hero-play")?.addEventListener("click", guard(() => playItem(featured.source_id, featured.id, "1", false)));
      document.getElementById("hero-info")?.addEventListener("click", () => {
        location.hash = `#/title/${encodeURIComponent(featured.source_id)}/${encodeURIComponent(featured.id)}`;
      });
      document.getElementById("hero-list")?.addEventListener("click", guard(async () => {
        await api("/api/playlists/ma-liste/items", {
          method: "POST",
          body: { source_id: featured.source_id, item_id: featured.id, title: featured.title, poster: featured.poster },
        });
        toast("Ajouté à Ma liste");
      }));
    }
    focusPreferred("#hero-play");
  }

  async function renderSearch(initial = "") {
    view.innerHTML = `<section class="panel">
      <h1>Recherche</h1>
      <input class="search-box" id="q" data-focusable tabindex="0" placeholder="Titre, genre…" value="${escapeHtml(initial)}">
      <div class="grid" id="results"></div>
    </section>`;
    const input = document.getElementById("q");
    const run = async () => {
      const data = await api(`/api/search?q=${encodeURIComponent(input.value)}`);
      document.getElementById("results").innerHTML = (data.results || []).map((item) => cardHtml(item)).join("") || `<p class="muted">Aucun résultat</p>`;
      bindCards(view);
    };
    input.addEventListener("input", () => {
      clearTimeout(input._t);
      input._t = setTimeout(run, 180);
    });
    input.focus();
    await run();
  }

  async function renderDetail(source, id) {
    view.innerHTML = `<div class="panel"><p class="muted">Chargement…</p></div>`;
    const item = await api(`/api/item?source=${encodeURIComponent(source)}&id=${encodeURIComponent(id)}`);
    const playlists = await api("/api/playlists");
    const episodes = (item.episodes || [])
      .map(
        (ep) => `<div class="episode">
          <div><strong>${escapeHtml(ep.number || ep.id)}</strong> · ${escapeHtml(ep.title || "")}</div>
          <div class="row-actions">
            <button class="btn" data-focusable tabindex="0" data-play="${escapeHtml(ep.id)}">Lecture</button>
            <button class="btn secondary" data-focusable tabindex="0" data-dl="${escapeHtml(ep.id)}">Télécharger</button>
          </div>
        </div>`
      )
      .join("");
    const options = (playlists.playlists || [])
      .map((p) => `<option value="${escapeHtml(p.id)}">${escapeHtml(p.name)}</option>`)
      .join("");
    view.innerHTML = `<section class="detail" style="--hero-color:${item.poster || "#222"}">
      <h1>${escapeHtml(item.title)}</h1>
      <p class="muted">${escapeHtml(item.year || "")} · ${escapeHtml((item.genres || []).join(", "))}</p>
      <p>${escapeHtml(item.synopsis || "")}</p>
      <div class="detail-actions">
        <button class="btn" data-focusable tabindex="0" id="play-first">Lecture</button>
        <button class="btn secondary" data-focusable tabindex="0" id="dl-first">Télécharger</button>
        <button class="btn ghost" data-focusable tabindex="0" id="cli-play">Lire avec la CLI</button>
        <select class="field" id="playlist-select" data-focusable tabindex="0">${options}</select>
        <button class="btn ghost" data-focusable tabindex="0" id="add-playlist">Ajouter à la playlist</button>
      </div>
      <div class="episodes">${episodes}</div>
    </section>`;
    const firstEp = (item.episodes && item.episodes[0] && item.episodes[0].id) || "1";
    document.getElementById("play-first").onclick = () => playItem(source, id, firstEp, false);
    document.getElementById("dl-first").onclick = () => downloadItem(source, id, firstEp);
    document.getElementById("cli-play").onclick = async () => {
      await api("/api/cli/play", { method: "POST", body: { query: item.title, episode: firstEp } });
      toast("CLI lancée");
    };
    document.getElementById("add-playlist").onclick = async () => {
      const playlistId = document.getElementById("playlist-select").value;
      await api(`/api/playlists/${encodeURIComponent(playlistId)}/items`, {
        method: "POST",
        body: { source_id: source, item_id: id, title: item.title, poster: item.poster, kind: item.kind },
      });
      toast("Ajouté à la playlist");
    };
    view.querySelectorAll("[data-play]").forEach((btn) => {
      btn.onclick = () => playItem(source, id, btn.dataset.play, false);
    });
    view.querySelectorAll("[data-dl]").forEach((btn) => {
      btn.onclick = () => downloadItem(source, id, btn.dataset.dl);
    });
    focusPreferred("#play-first");
  }

  async function playItem(source, id, episode, fromStart) {
    try {
      await playItemInner(source, id, episode, fromStart);
    } catch (err) {
      toast(err.message || "Lecture impossible");
    }
  }

  async function playItemInner(source, id, episode, fromStart) {
    const data = await api("/api/play", {
      method: "POST",
      body: { source_id: source, item_id: id, episode_id: episode, mode: "browser", from_start: !!fromStart },
    });
    const stream = data.stream || {};
    currentPlay = {
      source_id: source,
      item_id: id,
      episode_id: episode,
      title: stream.title || id,
      episode_title: stream.title,
      poster: stream.item && stream.item.poster,
    };
    playerTitle.textContent = currentPlay.title;
    playerStatus.textContent = stream.demo ? "Lecture de démonstration locale." : "";
    playerLayer.classList.remove("hidden");
    video.src = stream.url;
    const startAt = Number(data.start || 0);
    const onReady = () => {
      if (startAt > 1) video.currentTime = startAt;
      video.play().catch(() => {
        playerStatus.textContent = "Lecture automatique bloquée : appuyez sur Lecture.";
      });
    };
    video.onloadedmetadata = onReady;
    startProgressLoop();
    document.getElementById("player-close").focus();
  }

  function startProgressLoop() {
    stopProgressLoop();
    progressTimer = setInterval(saveProgress, 4000);
  }
  function stopProgressLoop() {
    if (progressTimer) clearInterval(progressTimer);
    progressTimer = null;
  }
  async function saveProgress() {
    if (!currentPlay || !video.duration) return;
    try {
      await api("/api/progress", {
        method: "POST",
        body: {
          ...currentPlay,
          position: video.currentTime,
          duration: video.duration,
        },
      });
    } catch (_err) {
      /* ignore */
    }
  }

  async function downloadItem(source, id, episode) {
    try {
      const data = await api("/api/downloads", {
        method: "POST",
        body: { source_id: source, item_id: id, episode_id: episode },
      });
      toast(`Téléchargement ${data.job.status}`);
      location.hash = "#/downloads";
    } catch (err) {
      toast(err.message || "Téléchargement impossible");
    }
  }

  async function renderSources() {
    const data = await api("/api/sources");
    const cards = (data.sources || [])
      .map((src) => {
        const res = src.resolution || {};
        return `<article class="source-card">
          <h2>${escapeHtml(src.name)} <span class="badge ${src.enabled ? "on" : "off"}">${src.enabled ? "active" : "inactive"}</span></h2>
          <p class="muted">${escapeHtml(src.description || "")}</p>
          <p>Base : ${escapeHtml(src.base_url || "locale")} · Résolue : ${escapeHtml(res.resolved_url || "—")}</p>
          <p class="muted">Secours : ${escapeHtml((src.fallback_urls || []).join(", ") || "aucun")} · ${res.cached ? "cache" : "direct"} ${res.used_fallback ? "· failover" : ""}</p>
          <div class="row-actions">
            <button class="btn" data-focusable tabindex="0" data-toggle="${src.id}" data-on="${src.enabled ? "1" : "0"}">${src.enabled ? "Désactiver" : "Activer"}</button>
            <button class="btn secondary" data-focusable tabindex="0" data-test="${src.id}">Tester</button>
            <button class="btn ghost" data-focusable tabindex="0" data-refresh="${src.id}">Rafraîchir</button>
          </div>
          <pre class="muted" id="test-${src.id}"></pre>
        </article>`;
      })
      .join("");
    view.innerHTML = `<section class="panel">
      <h1>Sources custom</h1>
      <p>Ajoutez uniquement vos propres sources. Aucun domaine tiers n'est fourni par le projet.</p>
      <div class="form-grid">
        <input class="field" id="src-id" data-focusable tabindex="0" placeholder="identifiant (ex. nas-films)">
        <input class="field" id="src-name" data-focusable tabindex="0" placeholder="Nom affiché">
        <input class="field" id="src-base" data-focusable tabindex="0" placeholder="base_url (optionnel)">
        <input class="field" id="src-fallback" data-focusable tabindex="0" placeholder="fallback_urls, séparées par des virgules">
        <input class="field" id="src-health" data-focusable tabindex="0" placeholder="health_path (ex. /health)">
        <button class="btn" id="src-add" data-focusable tabindex="0">Ajouter la source</button>
      </div>
      ${cards}
    </section>`;
    document.getElementById("src-add").onclick = async () => {
      await api("/api/sources", {
        method: "POST",
        body: {
          id: document.getElementById("src-id").value,
          name: document.getElementById("src-name").value,
          base_url: document.getElementById("src-base").value,
          fallback_urls: document.getElementById("src-fallback").value,
          health_path: document.getElementById("src-health").value,
        },
      });
      toast("Source ajoutée");
      renderSources();
    };
    view.querySelectorAll("[data-toggle]").forEach((btn) => {
      btn.onclick = async () => {
        const on = btn.dataset.on === "1";
        await api(`/api/sources/${btn.dataset.toggle}/${on ? "disable" : "enable"}`, { method: "POST", body: {} });
        renderSources();
      };
    });
    view.querySelectorAll("[data-test]").forEach((btn) => {
      btn.onclick = async () => {
        const report = await api(`/api/sources/${btn.dataset.test}/test`, { method: "POST", body: {} });
        const lines = (report.steps || []).map((step) => `${step.ok ? "OK" : "Échec"} · ${step.name}`);
        document.getElementById(`test-${btn.dataset.test}`).textContent = `${report.ok ? "Source opérationnelle" : "Source en erreur"}\n${lines.join("\n")}`;
      };
    });
    view.querySelectorAll("[data-refresh]").forEach((btn) => {
      btn.onclick = async () => {
        await api(`/api/sources/${btn.dataset.refresh}/refresh`, { method: "POST", body: {} });
        toast("Résolution rafraîchie");
        renderSources();
      };
    });
    focusFirst();
  }

  async function renderPlaylists(selected) {
    const data = await api("/api/playlists");
    const playlists = data.playlists || [];
    const current = playlists.find((p) => p.id === selected) || playlists[0];
    const list = playlists
      .map(
        (p) => `<button class="btn ${current && current.id === p.id ? "" : "secondary"}" data-focusable tabindex="0" data-pl="${p.id}">${escapeHtml(p.name)}</button>`
      )
      .join("");
    const items = ((current && current.items) || [])
      .map(
        (item, idx) => `<div class="episode">
          <div>${escapeHtml(item.title)} <span class="muted">${escapeHtml(item.source_id)}</span></div>
          <div class="row-actions">
            <button class="btn ghost" data-focusable tabindex="0" data-up="${idx}">↑</button>
            <button class="btn ghost" data-focusable tabindex="0" data-down="${idx}">↓</button>
            <button class="btn secondary" data-focusable tabindex="0" data-remove="${escapeHtml(item.source_id)}|${escapeHtml(item.item_id)}">Retirer</button>
            <button class="btn" data-focusable tabindex="0" data-open="${escapeHtml(item.source_id)}/${escapeHtml(item.item_id)}">Ouvrir</button>
          </div>
        </div>`
      )
      .join("");
    view.innerHTML = `<section class="panel">
      <h1>Playlists</h1>
      <div class="row-actions">${list}</div>
      <div class="form-grid" style="margin-top:1rem">
        <input class="field" id="pl-name" data-focusable tabindex="0" placeholder="Nouvelle playlist">
        <button class="btn" id="pl-create" data-focusable tabindex="0">Créer</button>
        ${current ? `<input class="field" id="pl-rename" data-focusable tabindex="0" value="${escapeHtml(current.name)}">
        <button class="btn secondary" id="pl-rename-btn" data-focusable tabindex="0">Renommer</button>
        ${current.builtin ? "" : `<button class="btn ghost" id="pl-delete" data-focusable tabindex="0">Supprimer</button>`}` : ""}
      </div>
      <div class="episodes">${items || "<p class='muted'>Playlist vide. Ajoutez un titre depuis sa fiche.</p>"}</div>
    </section>`;
    view.querySelectorAll("[data-pl]").forEach((btn) => {
      btn.onclick = () => {
        location.hash = `#/playlists/${btn.dataset.pl}`;
      };
    });
    document.getElementById("pl-create").onclick = async () => {
      const created = await api("/api/playlists", { method: "POST", body: { name: document.getElementById("pl-name").value } });
      location.hash = `#/playlists/${created.playlist.id}`;
    };
    if (current) {
      document.getElementById("pl-rename-btn").onclick = async () => {
        await api(`/api/playlists/${current.id}/rename`, { method: "POST", body: { name: document.getElementById("pl-rename").value } });
        renderPlaylists(current.id);
      };
      document.getElementById("pl-delete")?.addEventListener("click", async () => {
        await api(`/api/playlists/${current.id}`, { method: "DELETE" });
        location.hash = "#/playlists";
      });
      const move = async (from, to) => {
        const keys = current.items.map((i) => `${i.source_id}:${i.item_id}`);
        if (to < 0 || to >= keys.length) return;
        const [row] = keys.splice(from, 1);
        keys.splice(to, 0, row);
        await api(`/api/playlists/${current.id}/reorder`, { method: "POST", body: { keys } });
        renderPlaylists(current.id);
      };
      view.querySelectorAll("[data-up]").forEach((btn) => {
        btn.onclick = () => move(Number(btn.dataset.up), Number(btn.dataset.up) - 1);
      });
      view.querySelectorAll("[data-down]").forEach((btn) => {
        btn.onclick = () => move(Number(btn.dataset.down), Number(btn.dataset.down) + 1);
      });
      view.querySelectorAll("[data-remove]").forEach((btn) => {
        btn.onclick = async () => {
          const [source, item] = btn.dataset.remove.split("|");
          await api(`/api/playlists/${current.id}/items?source=${encodeURIComponent(source)}&id=${encodeURIComponent(item)}`, { method: "DELETE" });
          renderPlaylists(current.id);
        };
      });
      bindCards(view);
    }
    focusFirst();
  }

  async function renderDownloads() {
    const data = await api("/api/downloads");
    const jobs = (data.jobs || [])
      .map(
        (job) => `<article class="job">
          <strong>${escapeHtml(job.title)}</strong>
          <div class="muted">${escapeHtml(job.status)} · ${escapeHtml(job.tool)} · ${Math.round(job.progress || 0)} %</div>
          <div class="progress" style="position:relative;margin-top:.4rem"><span style="width:${job.progress || 0}%"></span></div>
          ${job.error ? `<p class="muted">${escapeHtml(job.error)}</p>` : ""}
          ${job.status === "running" || job.status === "queued" ? `<button class="btn ghost" data-focusable tabindex="0" data-cancel="${job.id}">Annuler</button>` : ""}
        </article>`
      )
      .join("");
    const files = (data.files || [])
      .map(
        (file) => `<div class="episode">
          <div>${escapeHtml(file.name)} <span class="muted">${Math.round(file.size / 1024)} Ko</span></div>
          <button class="btn" data-focusable tabindex="0" data-file="${escapeHtml(file.rel)}">Lire hors ligne</button>
        </div>`
      )
      .join("");
    view.innerHTML = `<section class="panel">
      <h1>Téléchargements</h1>
      <p class="muted">Dossier : ${escapeHtml(data.download_dir)}</p>
      <h2>En cours / historique</h2>
      ${jobs || "<p class='muted'>Aucun téléchargement.</p>"}
      <h2>Fichiers hors ligne</h2>
      <div class="episodes">${files || "<p class='muted'>Aucun fichier.</p>"}</div>
    </section>`;
    view.querySelectorAll("[data-cancel]").forEach((btn) => {
      btn.onclick = async () => {
        await api(`/api/downloads/${btn.dataset.cancel}/cancel`, { method: "POST", body: {} });
        renderDownloads();
      };
    });
    view.querySelectorAll("[data-file]").forEach((btn) => {
      btn.onclick = () => {
        currentPlay = null;
        playerTitle.textContent = btn.dataset.file;
        playerLayer.classList.remove("hidden");
        video.src = `/downloads/file/${encodeURIComponent(btn.dataset.file)}`;
        video.play().catch(() => {});
      };
    });
    clearTimeout(downloadTimer);
    downloadTimer = setTimeout(() => {
      if (location.hash.startsWith("#/downloads")) renderDownloads();
    }, 1500);
    focusFirst();
  }

  async function renderSettings() {
    const data = await api("/api/settings");
    view.innerHTML = `<section class="panel">
      <h1>Réglages</h1>
      <div class="form-grid">
        <label>Dossier de téléchargement
          <input class="field" id="dl-dir" data-focusable tabindex="0" value="${escapeHtml(data.download_dir)}">
        </label>
        <label>Lecteur
          <input class="field" id="player" data-focusable tabindex="0" value="${escapeHtml(data.player || "auto")}">
        </label>
        <p class="muted">Lecteur détecté : ${escapeHtml(data.detected_player || "aucun")} · CLI : ${escapeHtml(data.cli)}</p>
        <button class="btn" id="save-settings" data-focusable tabindex="0">Enregistrer</button>
      </div>
    </section>`;
    document.getElementById("save-settings").onclick = async () => {
      await api("/api/settings", {
        method: "POST",
        body: {
          download_dir: document.getElementById("dl-dir").value,
          player: document.getElementById("player").value,
        },
      });
      toast("Réglages enregistrés");
    };
    focusFirst();
  }

  function focusables() {
    return [...document.querySelectorAll("[data-focusable]")].filter((el) => {
      if (el.closest(".hidden")) return false;
      const r = el.getBoundingClientRect();
      return r.width > 0 && r.height > 0 && r.bottom > 64 && r.top < window.innerHeight;
    });
  }
  function focusFirst() {
    focusPreferred();
  }
  function focusPreferred(selector) {
    const preferred = selector ? document.querySelector(selector) : null;
    if (preferred) {
      preferred.focus();
      return;
    }
    const hero = document.getElementById("hero-play");
    if (hero) {
      hero.focus();
      return;
    }
    const list = focusables();
    if (list.length) list[0].focus();
  }
  function railCards(rail) {
    return [...rail.querySelectorAll("[data-focusable]")];
  }
  function moveFocus(dx, dy) {
    const current = document.activeElement;
    const list = focusables();
    if (!list.length) return;
    if (!current || !list.includes(current)) {
      focusPreferred();
      return;
    }
    const rail = current.closest(".rail");
    if (rail && dx) {
      const cards = railCards(rail);
      const idx = cards.indexOf(current);
      const next = cards[idx + dx];
      if (next) {
        next.focus();
        next.scrollIntoView({ block: "nearest", inline: "nearest", behavior: "smooth" });
      }
      return;
    }
    if (dy) {
      const rows = [...document.querySelectorAll(".hero, .rail, .nav, .episodes, .form-grid, .panel")];
      const currentRow = current.closest(".rail, .hero, .nav, .episodes, .form-grid") || current.parentElement;
      const rowIndex = rows.indexOf(currentRow);
      const targetRow = rows[rowIndex + dy];
      if (targetRow) {
        const candidates = [...targetRow.querySelectorAll("[data-focusable]")].filter((el) => focusables().includes(el) || el.offsetParent);
        if (candidates.length) {
          const origin = current.getBoundingClientRect();
          const ox = origin.left + origin.width / 2;
          candidates.sort((a, b) => Math.abs(a.getBoundingClientRect().left - ox) - Math.abs(b.getBoundingClientRect().left - ox));
          candidates[0].focus();
          candidates[0].scrollIntoView({ block: "center", inline: "nearest", behavior: "smooth" });
          return;
        }
      }
      if (current.closest(".rail, .hero")) return;
    }
    const origin = current.getBoundingClientRect();
    const ox = origin.left + origin.width / 2;
    const oy = origin.top + origin.height / 2;
    let best = null;
    let bestScore = Infinity;
    for (const el of list) {
      if (el === current) continue;
      const r = el.getBoundingClientRect();
      const x = r.left + r.width / 2;
      const y = r.top + r.height / 2;
      const vx = x - ox;
      const vy = y - oy;
      if (dx && Math.sign(vx) !== dx) continue;
      if (dy && Math.sign(vy) !== dy) continue;
      const score = Math.hypot(vx, vy) + (dx ? Math.abs(vy) * 2.2 : Math.abs(vx) * 2.2);
      if (score < bestScore) {
        bestScore = score;
        best = el;
      }
    }
    if (best) {
      best.focus();
      best.scrollIntoView({ block: "nearest", inline: "nearest", behavior: "smooth" });
    }
  }

  document.getElementById("search-btn").onclick = () => {
    location.hash = "#/search";
  };
  document.getElementById("player-close").onclick = async () => {
    await saveProgress();
    video.pause();
    video.removeAttribute("src");
    playerLayer.classList.add("hidden");
    stopProgressLoop();
    if (location.hash.startsWith("#/title") || location.hash === "#/" || location.hash === "") route();
  };
  video.addEventListener("ended", saveProgress);
  video.addEventListener("pause", saveProgress);

  window.addEventListener("hashchange", route);
  window.addEventListener("keydown", (event) => {
    const key = event.key;
    if (key === "Escape" || key === "Backspace" && event.target === document.body) {
      if (!playerLayer.classList.contains("hidden")) {
        document.getElementById("player-close").click();
        event.preventDefault();
        return;
      }
      if (location.hash && location.hash !== "#/") {
        location.hash = "#/";
        event.preventDefault();
      }
    }
    if (["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(key)) {
      if (event.target && (event.target.tagName === "INPUT" || event.target.tagName === "SELECT") && (key === "ArrowLeft" || key === "ArrowRight")) {
        return;
      }
      event.preventDefault();
      moveFocus(key === "ArrowLeft" ? -1 : key === "ArrowRight" ? 1 : 0, key === "ArrowUp" ? -1 : key === "ArrowDown" ? 1 : 0);
    }
    if (key === "Enter" && document.activeElement && document.activeElement.dataset.focusable !== undefined) {
      if (document.activeElement.tagName !== "INPUT" && document.activeElement.tagName !== "SELECT") {
        document.activeElement.click();
      }
    }
  });

  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  }
  route();
})();
