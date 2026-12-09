// NoBrick Post console backend (Cloudflare Worker, free tier).
// The posting page (https://teetimetjc.github.io/nobrick/post.html) can't hold the TikTok client secret or call
// TikTok's API from the browser, so this tiny proxy does it. It stores nothing: the access token lives only in the
// operator's browser tab (sessionStorage) and is sent with each request.
const API = "https://open.tiktokapis.com";
const ORIGINS = ["https://teetimetjc.github.io"];

function cors(req) {
  const o = req.headers.get("Origin") || "";
  return {
    "Access-Control-Allow-Origin": ORIGINS.includes(o) ? o : ORIGINS[0],
    "Access-Control-Allow-Methods": "POST, PUT, OPTIONS",
    "Access-Control-Allow-Headers": "Authorization, Content-Type, X-Upload-Url, X-Video-Type",
    "Access-Control-Max-Age": "86400",
    "Vary": "Origin",
  };
}

async function relay(resp, req) {
  const body = await resp.text();
  return new Response(body, {status: resp.status, headers: {...cors(req), "Content-Type": "application/json"}});
}

function tiktokPost(path, req, json) {
  return fetch(API + path, {
    method: "POST",
    headers: {"Authorization": req.headers.get("Authorization") || "", "Content-Type": "application/json; charset=UTF-8"},
    body: JSON.stringify(json || {}),
  });
}

export default {
  async fetch(req, env) {
    if (req.method === "OPTIONS") return new Response(null, {status: 204, headers: cors(req)});
    const path = new URL(req.url).pathname;
    try {
      if (path === "/exchange" && req.method === "POST") {           // OAuth code -> access token
        const {code, redirect_uri} = await req.json();
        const form = new URLSearchParams({client_key: env.TIKTOK_CLIENT_KEY, client_secret: env.TIKTOK_CLIENT_SECRET,
                                          code, grant_type: "authorization_code", redirect_uri});
        return relay(await fetch(API + "/v2/oauth/token/", {method: "POST", body: form,
          headers: {"Content-Type": "application/x-www-form-urlencoded"}}), req);
      }
      if (path === "/creator" && req.method === "POST")                // nickname, avatar, privacy options, limits
        return relay(await tiktokPost("/v2/post/publish/creator_info/query/", req), req);
      if (path === "/init" && req.method === "POST")                   // start a Direct Post (FILE_UPLOAD)
        return relay(await tiktokPost("/v2/post/publish/video/init/", req, await req.json()), req);
      if (path === "/status" && req.method === "POST")                 // processing / published status
        return relay(await tiktokPost("/v2/post/publish/status/fetch/", req, await req.json()), req);
      if (path === "/upload" && req.method === "PUT") {               // send the video bytes to TikTok's upload URL
        const target = req.headers.get("X-Upload-Url") || "";
        let host = "";
        try { host = new URL(target).hostname; } catch (e) {}
        if (!target.startsWith("https://") || !/(^|\.)(tiktokapis|tiktokv|tiktokcdn|tiktok|tiktokcdn-us)\.(com|us)$/.test(host))
          return relay(new Response(JSON.stringify({error: {code: "bad_upload_url", message: "unexpected upload address: " + (host || target.slice(0, 60))}}), {status: 400}), req);
        const buf = await req.arrayBuffer();
        const type = /^video\/(mp4|quicktime|webm)$/.test(req.headers.get("X-Video-Type") || "") ? req.headers.get("X-Video-Type") : "video/mp4";
        const r = await fetch(target, {method: "PUT", body: buf, headers: {"Content-Type": type,
          "Content-Range": `bytes 0-${buf.byteLength - 1}/${buf.byteLength}`}});
        const detail = (await r.text()).slice(0, 300);
        return new Response(JSON.stringify(r.ok ? {status: r.status} : {error: {code: "upload_" + r.status,
          message: `upload failed (${buf.byteLength} bytes, ${type}) ${detail}`}}),
          {status: r.ok ? 200 : r.status, headers: {...cors(req), "Content-Type": "application/json"}});
      }
      return relay(new Response('{"error":"not found"}', {status: 404}), req);
    } catch (e) {
      return relay(new Response(JSON.stringify({error: String(e)}), {status: 500}), req);
    }
  },
};
