(() => {
  const view = document.getElementById("view");
  const toasts = document.getElementById("toasts");
  const playerLayer = document.getElementById("player-layer");
  const video = document.getElementById("video");
  const hls = new window.HlsLite(video);

  const state = {
    route: "home",
    site: localStorage.getItem("ani-cli-ui-site") || "anidb",
    home: null,
    current: null,
    stream: null,
    sources: [],
  };

  function toast(message, ok = false) {
    const node = document.createElement("div");
    node.className = "toast" + (ok ? " ok" : "");
    node.textContent = message;
    toasts.appendChild(node);
    setTimeout(() => node.remove(), 5200);
  }

  async function api(path, options = {}) {
    const opts = { ...options };
    if (opts.body && typeof opts.body !== "string") {
      opts.headers = { "Content-Type": "application/json", ...(opts.headers || {}) };
      opts.body = JSON.stringify(opts.body);
    }
    let response;
    try {
      response = await fetch(path, opts);
    } catch (err) {
      throw new Error("Impossible de joindre le serveur local ani-cli-ui.");
    }
    const text = await response.text();
    let data = {};
    try { data = text ? JSON.parse(text) : {}; } catch (err) {
      throw new Error("Réponse serveur illisible.");
    }
    if (!response.ok || data.ok === false) {
      throw new Error(data.error || `Erreur HTTP ${response.status}`);
    }
    return data;
  }

  function setNav(route) {
    document.querySelectorAll(".nav-btn").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.nav === route);
    });
  }

  function card(item, extra = "") {
    const title = item.title || item.name || "Sans titre";
    const meta = extra || [item.site, item.episode ? `Ép. ${item.episode}` : "", item.label || ""].filter(Boolean).join(" · ");
    return `<button class="card focusable" data-open='${escapeAttr(JSON.stringify(item))}'>
      <div class="title">${escapeHtml(title)}</div>
      <div class="meta">${escapeHtml(meta)}</div>
    </button>`;
  }

  function escapeHtml(value) {
    return String(value || "").replace(/[&<>"']/g, (ch) => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    }[ch]));
  }
  function escapeAttr(value) {
    return escapeHtml(value).replace(/'/g, "&#39;");
  }

  function sourceOptions(selected) {
    const sources = state.sources.length ? state.sources : [
      { id: "anidb", name: "AniDB" },
      { id: "sama", name: "Anime-Sama" },
      { id: "franime", name: "FRAnime" },
      { id: "aniworld", name: "AniWorld" },
    ];
    return sources.map((src) => `<option value="${escapeAttr(src.id)}" ${src.id === selected ? "selected" : ""}>${escapeHtml(src.name)}</option>`).join("");
  }

  async function loadSources() {
    const data = await api("/api/sources");
    state.sources = data.sources || [];
  }

  async function renderHome() {
    state.route = "home";
    setNav("home");
    const data = await api("/api/home");
    state.home = data;
    state.sources = data.sources || state.sources;
    const cont = data.continue || [];
    const playlists = data.playlists || [];
    const downloads = data.downloads || [];
    const sources = data.sources || [];
    view.innerHTML = `
      <section class="hero">
        <h1>Regardez avec les sources d'ani-cli</h1>
        <p>Recherche réelle, épisodes réels et lecture branchée sur le script <code>ani-cli</code>. Aucun catalogue démo.</p>
        <form class="hero-form" id="hero-search">
          <select class="focusable" id="hero-site">${sourceOptions(state.site)}</select>
          <input class="focusable" id="hero-query" type="search" placeholder="Titre d'anime…" autofocus>
          <button class="primary focusable" type="submit">Rechercher</button>
        </form>
      </section>
      <section class="row">
        <h2>Reprendre la lecture</h2>
        ${cont.length ? `<div class="scroller">${cont.map((item) => card(item, `${item.site} · ép. ${item.episode} · ${formatTime(item.position)}`)).join("")}</div>` : `<p class="empty">Aucun visionnage en cours. Lancez une recherche pour commencer.</p>`}
      </section>
      <section class="row">
        <h2>Playlists / Ma liste</h2>
        <div class="scroller">${playlists.map((pl) => `<button class="card focusable" data-playlist="${escapeAttr(pl.id)}"><div class="title">${escapeHtml(pl.name)}</div><div class="meta">${(pl.items || []).length} titre(s)</div></button>`).join("")}</div>
      </section>
      <section class="row">
        <h2>Téléchargements</h2>
        ${downloads.length ? `<div class="scroller">${downloads.map((job) => `<button class="card focusable" data-download="${escapeAttr(job.id)}"><div class="title">${escapeHtml(job.title)}</div><div class="meta">${escapeHtml(job.status)} · ${Math.round(job.progress || 0)}%</div></button>`).join("")}</div>` : `<p class="empty">Aucun téléchargement pour le moment. Dossier : ${escapeHtml(data.download_dir || "")}</p>`}
      </section>
      <section class="row">
        <h2>Sources actives</h2>
        <div class="scroller">${sources.map((src) => `<button class="card focusable" data-nav="sources"><div class="title">${escapeHtml(src.name)}</div><div class="meta">${escapeHtml(src.kind === "custom" ? "plugin custom" : "source ani-cli")}</div></button>`).join("")}</div>
      </section>
    `;
    bindOpenCards();
    document.getElementById("hero-search").addEventListener("submit", (ev) => {
      ev.preventDefault();
      state.site = document.getElementById("hero-site").value;
      localStorage.setItem("ani-cli-ui-site", state.site);
      renderSearch(document.getElementById("hero-query").value);
    });
    document.querySelectorAll("[data-playlist]").forEach((btn) => btn.addEventListener("click", () => renderPlaylists(btn.dataset.playlist)));
    document.querySelectorAll("[data-download]").forEach((btn) => btn.addEventListener("click", () => renderDownloads()));
    focusFirst();
  }

  async function renderSearch(query) {
    state.route = "search";
    setNav("search");
    view.innerHTML = `
      <section class="page">
        <h1>Recherche</h1>
        <form class="hero-form" id="search-form">
          <select class="focusable" id="search-site">${sourceOptions(state.site)}</select>
          <input class="focusable" id="search-query" type="search" value="${escapeAttr(query || "")}" placeholder="Titre d'anime…">
          <button class="primary focusable" type="submit">Rechercher</button>
        </form>
        <div id="search-results"><p class="muted">Saisissez un titre pour interroger la source sélectionnée.</p></div>
      </section>
    `;
    document.getElementById("search-form").addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const site = document.getElementById("search-site").value;
      const q = document.getElementById("search-query").value.trim();
      state.site = site;
      localStorage.setItem("ani-cli-ui-site", site);
      const box = document.getElementById("search-results");
      if (!q) {
        toast("Saisissez un titre à rechercher.");
        return;
      }
      box.innerHTML = `<p class="muted">Recherche en cours sur ${escapeHtml(site)}…</p>`;
      try {
        const data = await api(`/api/search?site=${encodeURIComponent(site)}&q=${encodeURIComponent(q)}`);
        if (!data.results.length) {
          box.innerHTML = `<p class="empty">Aucun résultat pour « ${escapeHtml(q)} ».</p>`;
          return;
        }
        box.innerHTML = `<div class="grid">${data.results.map((item) => `<button class="tile focusable" data-open='${escapeAttr(JSON.stringify(item))}'><strong>${escapeHtml(item.title)}</strong><div class="muted">${escapeHtml(item.id)}</div></button>`).join("")}</div>`;
        bindOpenCards();
        focusFirst();
      } catch (err) {
        box.innerHTML = `<p class="empty">${escapeHtml(err.message)}</p>`;
        toast(err.message);
      }
    });
    if (query) document.getElementById("search-form").requestSubmit();
    else focusFirst();
  }

  async function openAnime(item) {
    state.current = item;
    state.route = "anime";
    view.innerHTML = `<section class="page"><p class="muted">Chargement des saisons…</p></section>`;
    try {
      const seasonsData = await api(`/api/seasons?site=${encodeURIComponent(item.site)}&id=${encodeURIComponent(item.id)}`);
      const seasons = seasonsData.seasons || [];
      const season = item.season || (seasons[0] && seasons[0].id) || "";
      const epData = await api(`/api/episodes?site=${encodeURIComponent(item.site)}&id=${encodeURIComponent(item.id)}&season=${encodeURIComponent(season)}`);
      const resume = epData.resume;
      view.innerHTML = `
        <section class="page">
          <h1>${escapeHtml(item.title)}</h1>
          <p class="muted">${escapeHtml(item.site)} · ${escapeHtml(item.id)}</p>
          <div class="toolbar">
            <label>Saison
              <select class="focusable" id="season-select">${seasons.map((s) => `<option value="${escapeAttr(s.id)}" ${s.id === season ? "selected" : ""}>${escapeHtml(s.label)}</option>`).join("")}</select>
            </label>
            <label>Audio
              <select class="focusable" id="mode-select">
                <option value="dub">VF / doublage</option>
                <option value="sub">VOST / sous-titré</option>
              </select>
            </label>
            <button class="ghost focusable" id="add-list" type="button">Ajouter à Ma liste</button>
            <button class="ghost focusable" id="launch-cli" type="button">Lancer ani-cli</button>
          </div>
          ${resume ? `<p class="empty">Reprise possible : épisode ${escapeHtml(resume.episode)} à ${formatTime(resume.position)}</p>` : ""}
          <div class="episode-list">
            ${(epData.episodes || []).map((ep) => `<button class="episode focusable" data-ep="${escapeAttr(ep)}">${escapeHtml(ep)}</button>`).join("")}
          </div>
        </section>
      `;
      document.getElementById("season-select").addEventListener("change", () => {
        openAnime({ ...item, season: document.getElementById("season-select").value });
      });
      document.getElementById("add-list").addEventListener("click", async () => {
        try {
          await api("/api/playlists/items", { method: "POST", body: { playlist_id: "ma-liste", item: { ...item, season } } });
          toast("Ajouté à Ma liste.", true);
        } catch (err) { toast(err.message); }
      });
      document.getElementById("launch-cli").addEventListener("click", () => launchCli(item, resume && resume.episode));
      document.querySelectorAll("[data-ep]").forEach((btn) => {
        btn.addEventListener("click", () => startPlayback(item, document.getElementById("season-select").value, btn.dataset.ep, document.getElementById("mode-select").value, resume));
      });
      focusFirst();
    } catch (err) {
      view.innerHTML = `<section class="page"><p class="empty">${escapeHtml(err.message)}</p></section>`;
      toast(err.message);
    }
  }

  async function startPlayback(item, season, episode, mode, resume) {
    toast("Résolution du flux via ani-cli…", true);
    try {
      const stream = await api(`/api/stream?site=${encodeURIComponent(item.site)}&id=${encodeURIComponent(item.id)}&season=${encodeURIComponent(season || "")}&episode=${encodeURIComponent(episode)}&mode=${encodeURIComponent(mode || "dub")}`);
      state.stream = { ...stream, item, season, episode, mode };
      document.getElementById("player-title").textContent = `${item.title} · épisode ${episode}`;
      document.getElementById("player-meta").textContent = `${item.site} · ${mode === "sub" ? "VOST" : "VF"}`;
      playerLayer.classList.remove("hidden");
      playerLayer.setAttribute("aria-hidden", "false");
      const looksHls = (stream.url || "").includes("m3u8");
      if (looksHls) {
        document.getElementById("player-meta").textContent = `${item.site} · préparation du flux…`;
        toast("Préparation du flux pour le lecteur intégré…", true);
      }
      const playUrl = looksHls
        ? `/api/play-file?site=${encodeURIComponent(item.site)}&url=${encodeURIComponent(stream.url)}`
        : (stream.proxy || stream.url);
      hls.destroy();
      video.src = playUrl;
      const startAt = resume && String(resume.episode) === String(episode) ? Number(resume.position || 0) : 0;
      video.onloadedmetadata = () => {
        document.getElementById("player-meta").textContent = `${item.site} · ${mode === "sub" ? "VOST" : "VF"}`;
        if (startAt > 5 && startAt < (video.duration || Infinity) - 8) video.currentTime = startAt;
        video.play().catch(() => toast("Lecture automatique bloquée : appuyez sur lecture."));
      };
      video.onerror = () => {
        toast("Impossible de lire ce flux dans le navigateur. Essayez mpv, VLC ou le téléchargement.");
      };
      video.focus();
    } catch (err) {
      toast(err.message);
    }
  }

  async function saveProgress() {
    if (!state.stream || !video.duration) return;
    const { item, season, episode, mode } = state.stream;
    try {
      await api("/api/history/progress", {
        method: "POST",
        body: {
          site: item.site,
          id: item.id,
          title: item.title,
          season,
          episode,
          mode,
          position: video.currentTime || 0,
          duration: video.duration || 0,
        },
      });
    } catch (err) {
      toast(err.message);
    }
  }

  function closePlayer() {
    saveProgress();
    video.pause();
    hls.destroy();
    playerLayer.classList.add("hidden");
    playerLayer.setAttribute("aria-hidden", "true");
  }

  async function launchCli(item, episode) {
    try {
      const data = await api("/api/play/cli", {
        method: "POST",
        body: { site: item.site === "sama" ? "anime-sama" : item.site, title: item.title, query: item.title, episode: episode || "", index: 1, mode: "dub" },
      });
      toast(`ani-cli lancé (pid ${data.pid}).`, true);
    } catch (err) { toast(err.message); }
  }

  async function renderPlaylists(focusId) {
    state.route = "playlists";
    setNav("playlists");
    try {
      const data = await api("/api/playlists");
      const playlists = data.playlists || [];
      view.innerHTML = `
        <section class="page">
          <h1>Playlists</h1>
          <form class="toolbar" id="new-playlist">
            <input class="focusable" id="playlist-name" placeholder="Nouvelle playlist">
            <button class="primary focusable" type="submit">Créer</button>
          </form>
          ${playlists.map((pl) => `
            <article class="playlist-card" data-pl="${escapeAttr(pl.id)}">
              <div class="toolbar">
                <strong>${escapeHtml(pl.name)}</strong>
                <button class="ghost focusable" data-rename="${escapeAttr(pl.id)}" type="button">Renommer</button>
                ${pl.builtin ? "" : `<button class="danger focusable" data-delete="${escapeAttr(pl.id)}" type="button">Supprimer</button>`}
                <button class="ghost focusable" data-up="${escapeAttr(pl.id)}" type="button">Monter</button>
                <button class="ghost focusable" data-down="${escapeAttr(pl.id)}" type="button">Descendre</button>
              </div>
              <div class="scroller">${(pl.items || []).map((item) => card(item)).join("") || `<p class="muted">Playlist vide.</p>`}</div>
            </article>
          `).join("")}
        </section>
      `;
      bindOpenCards();
      document.getElementById("new-playlist").addEventListener("submit", async (ev) => {
        ev.preventDefault();
        try {
          await api("/api/playlists", { method: "POST", body: { name: document.getElementById("playlist-name").value } });
          toast("Playlist créée.", true);
          renderPlaylists();
        } catch (err) { toast(err.message); }
      });
      document.querySelectorAll("[data-rename]").forEach((btn) => btn.addEventListener("click", async () => {
        const name = prompt("Nouveau nom de la playlist");
        if (name == null) return;
        try {
          await api("/api/playlists/rename", { method: "POST", body: { id: btn.dataset.rename, name } });
          renderPlaylists();
        } catch (err) { toast(err.message); }
      }));
      document.querySelectorAll("[data-delete]").forEach((btn) => btn.addEventListener("click", async () => {
        try {
          await api(`/api/playlists/${encodeURIComponent(btn.dataset.delete)}`, { method: "DELETE" });
          toast("Playlist supprimée.", true);
          renderPlaylists();
        } catch (err) { toast(err.message); }
      }));
      document.querySelectorAll("[data-up], [data-down]").forEach((btn) => btn.addEventListener("click", async () => {
        const ids = playlists.map((pl) => pl.id);
        const id = btn.dataset.up || btn.dataset.down;
        const idx = ids.indexOf(id);
        const swap = btn.dataset.up ? idx - 1 : idx + 1;
        if (swap < 0 || swap >= ids.length) return;
        [ids[idx], ids[swap]] = [ids[swap], ids[idx]];
        try {
          await api("/api/playlists/reorder", { method: "POST", body: { order: ids } });
          renderPlaylists();
        } catch (err) { toast(err.message); }
      }));
      if (focusId) {
        const node = document.querySelector(`[data-pl="${focusId}"]`);
        if (node) node.scrollIntoView({ block: "center" });
      }
      focusFirst();
    } catch (err) { toast(err.message); }
  }

  async function renderDownloads() {
    state.route = "downloads";
    setNav("downloads");
    try {
      const data = await api("/api/downloads");
      view.innerHTML = `
        <section class="page">
          <h1>Téléchargements</h1>
          <p class="muted">Dossier : ${escapeHtml(data.directory || "")}</p>
          ${(data.items || []).map((job) => `
            <article class="playlist-card">
              <strong>${escapeHtml(job.title)} · ép. ${escapeHtml(job.episode)}</strong>
              <div class="muted">${escapeHtml(job.status)} · ${escapeHtml(job.tool)} ${job.error ? "· " + escapeHtml(job.error) : ""}</div>
              <div class="progress"><span style="width:${Math.round(job.progress || 0)}%"></span></div>
              <div class="toolbar">
                ${job.status === "done" ? `<button class="primary focusable" data-offline="${escapeAttr(job.id)}" type="button">Lire hors ligne</button>` : ""}
                <button class="danger focusable" data-del-dl="${escapeAttr(job.id)}" type="button">Supprimer</button>
              </div>
            </article>
          `).join("") || `<p class="empty">Aucun téléchargement.</p>`}
        </section>
      `;
      document.querySelectorAll("[data-offline]").forEach((btn) => btn.addEventListener("click", () => {
        playerLayer.classList.remove("hidden");
        document.getElementById("player-title").textContent = "Lecture hors ligne";
        video.src = `/api/downloads/${encodeURIComponent(btn.dataset.offline)}/file`;
        video.play().catch(() => {});
        video.focus();
      }));
      document.querySelectorAll("[data-del-dl]").forEach((btn) => btn.addEventListener("click", async () => {
        try {
          await api(`/api/downloads/${encodeURIComponent(btn.dataset.delDl)}`, { method: "DELETE" });
          renderDownloads();
        } catch (err) { toast(err.message); }
      }));
      focusFirst();
    } catch (err) { toast(err.message); }
  }

  async function renderSources() {
    state.route = "sources";
    setNav("sources");
    try {
      const data = await api("/api/sources");
      const status = await api("/api/sources/status").catch((err) => ({ sources: {}, errors: { all: { error: err.message } } }));
      view.innerHTML = `
        <section class="page">
          <h1>Sources</h1>
          <div class="toolbar">
            <button class="primary focusable" id="refresh-sources" type="button">Tester / rafraîchir les domaines</button>
          </div>
          <div class="grid">
            ${(data.sources || []).map((src) => {
              const st = (status.sources || {})[src.id] || {};
              const ok = st.ok;
              return `<article class="source-card">
                <div class="badge ${ok ? "ok" : "bad"}">${ok ? "joignable" : (src.kind === "custom" ? "plugin" : "à tester")}</div>
                <h3>${escapeHtml(src.name)}</h3>
                <p class="muted">${escapeHtml(st.active_url || src.homepage || src.id)}</p>
                ${src.error ? `<p class="empty">${escapeHtml(src.error)}</p>` : ""}
                <button class="ghost focusable" data-test="${escapeAttr(src.id)}" type="button">Tester</button>
              </article>`;
            }).join("")}
          </div>
          <h2>Ajouter une source custom</h2>
          <form class="form-grid" id="custom-source">
            <label>Nom affiché <input class="focusable" name="name" required placeholder="Mon catalogue"></label>
            <label>Identifiant (optionnel, normalisé automatiquement) <input class="focusable" name="id" placeholder="mon-catalogue"></label>
            <label>Page d'accueil <input class="focusable" name="homepage" placeholder="https://exemple.test/"></label>
            <label>URLs de secours (une par ligne) <textarea class="focusable" name="fallbacks"></textarea></label>
            <button class="primary focusable" type="submit">Créer le plugin</button>
          </form>
        </section>
      `;
      document.getElementById("refresh-sources").addEventListener("click", async () => {
        try {
          await api("/api/sources/refresh", { method: "POST", body: {} });
          toast("Domaines rafraîchis.", true);
          renderSources();
        } catch (err) { toast(err.message); }
      });
      document.querySelectorAll("[data-test]").forEach((btn) => btn.addEventListener("click", async () => {
        try {
          const result = await api("/api/sources/test", { method: "POST", body: { id: btn.dataset.test } });
          toast(`${btn.dataset.test} → ${result.result.active_url}`, true);
        } catch (err) { toast(err.message); }
      }));
      document.getElementById("custom-source").addEventListener("submit", async (ev) => {
        ev.preventDefault();
        const form = new FormData(ev.target);
        try {
          const created = await api("/api/sources/custom", {
            method: "POST",
            body: {
              name: form.get("name"),
              id: form.get("id"),
              homepage: form.get("homepage"),
              fallbacks: form.get("fallbacks"),
            },
          });
          toast(created.message || "Source créée.", true);
          renderSources();
        } catch (err) { toast(err.message); }
      });
      focusFirst();
    } catch (err) { toast(err.message); }
  }

  function bindOpenCards() {
    document.querySelectorAll("[data-open]").forEach((btn) => {
      btn.addEventListener("click", () => {
        try { openAnime(JSON.parse(btn.dataset.open)); }
        catch (err) { toast("Impossible d'ouvrir ce titre."); }
      });
    });
  }

  function formatTime(seconds) {
    const total = Math.max(0, Math.floor(Number(seconds) || 0));
    const m = Math.floor(total / 60);
    const s = String(total % 60).padStart(2, "0");
    return `${m}:${s}`;
  }

  function focusables() {
    const root = playerLayer.classList.contains("hidden") ? document : playerLayer;
    return [...root.querySelectorAll(".focusable, video")].filter((el) => !el.disabled && el.offsetParent !== null);
  }

  function focusFirst() {
    const first = focusables()[0];
    if (first) first.focus();
  }

  function moveFocus(dx, dy) {
    const items = focusables();
    if (!items.length) return;
    const current = document.activeElement;
    const idx = Math.max(0, items.indexOf(current));
    if (dx || dy) {
      const origin = (current && current.getBoundingClientRect()) || items[0].getBoundingClientRect();
      let best = null;
      let bestScore = Infinity;
      items.forEach((el) => {
        if (el === current) return;
        const rect = el.getBoundingClientRect();
        const cx = rect.left + rect.width / 2 - (origin.left + origin.width / 2);
        const cy = rect.top + rect.height / 2 - (origin.top + origin.height / 2);
        if (dx && Math.sign(cx) !== dx) return;
        if (dy && Math.sign(cy) !== dy) return;
        const score = Math.hypot(cx, cy);
        if (score < bestScore) {
          bestScore = score;
          best = el;
        }
      });
      (best || items[(idx + (dx > 0 || dy > 0 ? 1 : -1) + items.length) % items.length]).focus();
    }
  }

  document.querySelectorAll("[data-nav]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const route = btn.dataset.nav;
      if (route === "home") renderHome().catch((err) => toast(err.message));
      if (route === "search") renderSearch("").catch((err) => toast(err.message));
      if (route === "playlists") renderPlaylists().catch((err) => toast(err.message));
      if (route === "downloads") renderDownloads().catch((err) => toast(err.message));
      if (route === "sources") renderSources().catch((err) => toast(err.message));
    });
  });
  document.getElementById("mini-search").addEventListener("submit", (ev) => {
    ev.preventDefault();
    renderSearch(document.getElementById("mini-query").value);
  });
  document.getElementById("player-back").addEventListener("click", closePlayer);
  document.getElementById("player-mpv").addEventListener("click", async () => {
    if (!state.stream) return;
    try {
      await api("/api/play/external", { method: "POST", body: { url: state.stream.url, title: state.stream.item.title, player: "mpv" } });
      toast("Lecture mpv lancée.", true);
    } catch (err) { toast(err.message); }
  });
  document.getElementById("player-vlc").addEventListener("click", async () => {
    if (!state.stream) return;
    try {
      await api("/api/play/external", { method: "POST", body: { url: state.stream.url, title: state.stream.item.title, player: "vlc" } });
      toast("Lecture VLC lancée.", true);
    } catch (err) { toast(err.message); }
  });
  document.getElementById("player-cli").addEventListener("click", () => {
    if (state.stream) launchCli(state.stream.item, state.stream.episode);
  });
  document.getElementById("player-layer").insertAdjacentHTML("beforeend", `<div class="toolbar" style="padding:0 1.4rem 1rem"><button class="primary focusable" id="download-current" type="button">Télécharger cet épisode</button></div>`);
  document.getElementById("download-current").addEventListener("click", async () => {
    if (!state.stream) return;
    try {
      await api("/api/downloads", {
        method: "POST",
        body: {
          url: state.stream.url,
          title: state.stream.item.title,
          episode: state.stream.episode,
          site: state.stream.item.site,
          anime_id: state.stream.item.id,
          season: state.stream.season,
        },
      });
      toast("Téléchargement démarré.", true);
    } catch (err) { toast(err.message); }
  });

  video.addEventListener("pause", saveProgress);
  video.addEventListener("ended", saveProgress);
  setInterval(() => {
    if (!playerLayer.classList.contains("hidden") && !video.paused) saveProgress();
  }, 8000);

  document.addEventListener("keydown", (ev) => {
    const tag = (ev.target && ev.target.tagName) || "";
    if (ev.key === "Escape" || ev.key === "Backspace" && tag !== "INPUT" && tag !== "TEXTAREA") {
      if (!playerLayer.classList.contains("hidden")) {
        ev.preventDefault();
        closePlayer();
        return;
      }
      if (state.route !== "home") {
        ev.preventDefault();
        renderHome().catch((err) => toast(err.message));
      }
    }
    if (["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(ev.key) && tag !== "INPUT" && tag !== "TEXTAREA" && tag !== "SELECT") {
      ev.preventDefault();
      moveFocus(ev.key === "ArrowRight" ? 1 : ev.key === "ArrowLeft" ? -1 : 0, ev.key === "ArrowDown" ? 1 : ev.key === "ArrowUp" ? -1 : 0);
    }
    if (ev.key === "Enter" && tag === "VIDEO") {
      ev.preventDefault();
      if (video.paused) video.play(); else video.pause();
    }
  });

  loadSources().then(() => renderHome()).catch((err) => {
    view.innerHTML = `<section class="page"><p class="empty">${escapeHtml(err.message)}</p></section>`;
    toast(err.message);
  });
})();
