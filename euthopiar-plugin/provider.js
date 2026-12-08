/*
 * XalyX Anime FR — neutral language/catalogue helpers.
 * Compatible with conservative JavaScript runtimes (no Node APIs).
 * This file intentionally does not scrape websites or extract media URLs.
 */

var LANGUAGE_PRIORITY = {
  VF: 0,
  VOSTFR: 1,
  UNKNOWN: 2
};

function normalizeLanguage(value) {
  var text = String(value || "").toLowerCase().trim();

  if (!text) return "UNKNOWN";
  if (/\b(vf|français|francais|french|audio\s*fr)\b/.test(text)) return "VF";
  if (/\b(vostfr|vostf|sub\s*fr|sous[- ]titres?\s*fr|french\s*sub)\b/.test(text)) return "VOSTFR";

  return "UNKNOWN";
}

function sortByFrenchAvailability(items) {
  return (items || []).slice().sort(function (a, b) {
    var left = LANGUAGE_PRIORITY[normalizeLanguage(a && (a.language || a.audio || a.subtitle))];
    var right = LANGUAGE_PRIORITY[normalizeLanguage(b && (b.language || b.audio || b.subtitle))];

    if (left === undefined) left = LANGUAGE_PRIORITY.UNKNOWN;
    if (right === undefined) right = LANGUAGE_PRIORITY.UNKNOWN;

    return left - right;
  });
}

function buildOfficialSearchUrl(source, title) {
  if (!source || source.enabled !== true || !source.searchUrl) return null;

  var query = encodeURIComponent(String(title || "").trim());
  if (!query) return source.homepage || null;

  return source.searchUrl.indexOf("{query}") >= 0
    ? source.searchUrl.replace("{query}", query)
    : source.searchUrl;
}

/*
 * Euthopiar stream-provider contract:
 * getStreams(tmdbId, mediaType, season, episode, extraArgs)
 *
 * A legal platform search page is not a playable media stream. Returning it
 * as a stream would be misleading and may break playback, so this scaffold
 * deliberately returns an empty list until a documented, authorized playback
 * API is integrated.
 */
async function getStreams(tmdbId, mediaType, season, episode, extraArgs) {
  return [];
}
