/* Lecteur HLS minimal pour le lecteur HTML5 (sans dépendance). */
(function (global) {
  function HlsLite(video) {
    this.video = video;
    this.timer = null;
    this.mediaSource = null;
  }

  HlsLite.prototype.destroy = function () {
    if (this.timer) {
      clearInterval(this.timer);
      this.timer = null;
    }
    if (this.video) {
      this.video.removeAttribute("src");
      this.video.load();
    }
  };

  HlsLite.prototype.canNative = function () {
    return this.video.canPlayType("application/vnd.apple.mpegurl") !== "";
  };

  HlsLite.prototype.load = async function (url) {
    this.destroy();
    if (this.canNative() || !url.includes(".m3u8") && !url.includes("/api/proxy")) {
      this.video.src = url;
      return;
    }
    const playlist = await fetch(url).then((r) => {
      if (!r.ok) throw new Error("Impossible de charger la playlist HLS.");
      return r.text();
    });
    if (!playlist.includes("#EXTM3U")) {
      this.video.src = url;
      return;
    }
    const mediaUrl = pickMediaPlaylist(playlist, url);
    if (mediaUrl !== url) {
      return this.load(mediaUrl);
    }
    if (this.canNative() || !window.MediaSource) {
      this.video.src = url;
      return;
    }
    await this.playMse(playlist, url);
  };

  HlsLite.prototype.playMse = async function (playlist, playlistUrl) {
    const segments = parseSegments(playlist, playlistUrl);
    if (!segments.length) {
      this.video.src = playlistUrl;
      return;
    }
    const mime = 'video/mp2t; codecs="avc1.42E01E, mp4a.40.2"';
    if (!MediaSource.isTypeSupported(mime) && !MediaSource.isTypeSupported("video/mp4; codecs=\"avc1.42E01E, mp4a.40.2\"")) {
      this.video.src = playlistUrl;
      return;
    }
    const type = MediaSource.isTypeSupported(mime) ? mime : "video/mp4; codecs=\"avc1.42E01E, mp4a.40.2\"";
    const ms = new MediaSource();
    this.mediaSource = ms;
    this.video.src = URL.createObjectURL(ms);
    await new Promise((resolve) => ms.addEventListener("sourceopen", resolve, { once: true }));
    const sb = ms.addSourceBuffer(type);
    for (const segment of segments) {
      const buf = await fetch(segment).then((r) => r.arrayBuffer());
      await appendBuffer(sb, buf);
    }
    if (ms.readyState === "open") {
      try { ms.endOfStream(); } catch (err) { /* lecture déjà avancée */ }
    }
  };

  function appendBuffer(sb, buf) {
    return new Promise((resolve, reject) => {
      const onEnd = () => { cleanup(); resolve(); };
      const onErr = () => { cleanup(); reject(new Error("Lecture HLS impossible dans ce navigateur.")); };
      function cleanup() {
        sb.removeEventListener("updateend", onEnd);
        sb.removeEventListener("error", onErr);
      }
      sb.addEventListener("updateend", onEnd);
      sb.addEventListener("error", onErr);
      sb.appendBuffer(buf);
    });
  }

  function pickMediaPlaylist(text, base) {
    const lines = text.split(/\r?\n/);
    for (let i = 0; i < lines.length; i += 1) {
      if (lines[i].startsWith("#EXT-X-STREAM-INF")) {
        const next = (lines[i + 1] || "").trim();
        if (next) return absolutize(next, base);
      }
    }
    return base;
  }

  function parseSegments(text, base) {
    return text.split(/\r?\n/).map((line) => line.trim()).filter((line) => line && !line.startsWith("#")).map((line) => absolutize(line, base));
  }

  function absolutize(line, base) {
    try { return new URL(line, base).toString(); } catch (err) { return line; }
  }

  global.HlsLite = HlsLite;
})(window);
