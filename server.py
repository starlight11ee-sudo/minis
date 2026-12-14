#!/usr/bin/env python3
"""
MINIS - minimal VLESS over WebSocket server.

- No pip packages needed (pure Python standard library).
- Open the domain in a browser: shows the VLESS WS TLS and non-TLS links
  with copy buttons.
- UUID: env UUID if set, otherwise the built-in DEFAULT_UUID (no setup needed).
"""
import asyncio
import base64
import hashlib
import hmac
import ipaddress
import json
import os
import socket
import struct
import uuid as uuidlib
from urllib.parse import parse_qs, quote, unquote

PORT = int(os.environ.get("PORT", "8080"))
EXTRA_PORTS = [int(x) for x in os.environ.get("EXTRA_PORTS", "80").replace(" ", "").split(",") if x.isdigit()]
NAME = os.environ.get("CONFIG_NAME", "MINIS")
TLS_PORT = int(os.environ.get("TLS_PORT", "443"))
# Non-TLS: Railway TCP Proxy host/port are picked up automatically (or set PLAIN_HOST / PLAIN_PORT).
PLAIN_HOST = (os.environ.get("PLAIN_HOST") or os.environ.get("RAILWAY_TCP_PROXY_DOMAIN") or "").strip()
PLAIN_PORT = int(os.environ.get("PLAIN_PORT") or os.environ.get("RAILWAY_TCP_PROXY_PORT") or "80")
ACCESS_KEY = os.environ.get("ACCESS_KEY", "")  # optional: if set, links need this key
ALLOW_PRIVATE = os.environ.get("ALLOW_PRIVATE", "") == "1"  # only for local tests
MAX_FRAME = 16 * 1024 * 1024
WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
READ_SIZE = 64 * 1024


# Built-in UUID: works out of the box on any platform (Back4App, Railway, ...) with no variables.
# Keep your GitHub repo PRIVATE, because this value is the "password" of the proxy.
DEFAULT_UUID = "b9a55760-8495-5c53-81b2-5306e999e850"


def get_uuid() -> str:
    env = os.environ.get("UUID", "").strip()
    if env:
        try:
            return str(uuidlib.UUID(env))
        except ValueError:
            pass
    if DEFAULT_UUID:
        return DEFAULT_UUID
    seed = os.environ.get("RAILWAY_SERVICE_ID") or os.environ.get("RAILWAY_PROJECT_ID")
    if seed:
        return str(uuidlib.uuid5(uuidlib.NAMESPACE_DNS, "vless-ws-" + seed))
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".uuid")
    try:
        with open(path) as f:
            return str(uuidlib.UUID(f.read().strip()))
    except Exception:
        u = str(uuidlib.uuid4())
        try:
            with open(path, "w") as f:
                f.write(u)
        except OSError:
            pass
        return u


UUID = get_uuid()
UUID_BYTES = uuidlib.UUID(UUID).bytes
WS_PATH = "/ws/" + UUID


# ---------------------------------------------------------------- links + web page
def build_links(req_host: str):
    tls_host = os.environ.get("TLS_HOST") or req_host or os.environ.get("RAILWAY_PUBLIC_DOMAIN") or "YOUR-DOMAIN"
    plain_host = PLAIN_HOST
    p = quote(WS_PATH, safe="")
    tls = (
        f"vless://{UUID}@{tls_host}:{TLS_PORT}?encryption=none&security=tls"
        f"&sni={tls_host}&alpn=http%2F1.1&fp=chrome&type=ws&host={tls_host}&path={p}"
        f"#{quote(NAME + '-TLS')}"
    )
    plain = None
    note = ""
    if plain_host:
        plain = (
            f"vless://{UUID}@{plain_host}:{PLAIN_PORT}?encryption=none&security=none"
            f"&type=ws&host={plain_host}&path={p}#{quote(NAME + '-NonTLS')}"
        )
    else:
        note = "For Non-TLS, add a TCP Proxy in Railway (port 80 or 8080) and redeploy. Until then, use the TLS link."
    return {
        "tls": tls,
        "tls_title": "VLESS WS \u00b7 TLS",
        "plain_title": "VLESS WS \u00b7 Non-TLS",
        "plain": plain,
        "tls_port": TLS_PORT,
        "plain_port": PLAIN_PORT,
        "note": note,
    }


PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#fde3f1">
<meta name="description" content="MINIS - tiny friends with big feelings.">
<title>__NAME__</title>
<style>
:root{--ink:#3a2a5c;--mut:#7d6d9c;--sans:-apple-system,BlinkMacSystemFont,"SF Pro Rounded","Nunito","Segoe UI",Roboto,sans-serif;--mono:ui-monospace,"SF Mono",Menlo,monospace}
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
html{scroll-behavior:smooth}
body{margin:0;overflow-x:hidden;color:var(--ink);font:15px/1.45 var(--sans);background:#fde3f1}
svg{display:block}.ic{width:20px;height:20px;fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}
#bg{position:fixed;inset:0;z-index:0;overflow:hidden;background:linear-gradient(160deg,#ffe6f2,#e9e1ff 55%,#dff2ff)}
.b{position:absolute;width:70vmax;height:70vmax;border-radius:50%;animation:drift 18s ease-in-out infinite alternate}
.b1{left:-25vmax;top:-20vmax;background:radial-gradient(circle,#ff9cc7,transparent 65%)}
.b2{right:-30vmax;top:5vmax;background:radial-gradient(circle,#b3a1ff,transparent 65%);animation-duration:22s}
.b3{left:-10vmax;bottom:-30vmax;background:radial-gradient(circle,#8fd6ff,transparent 65%);animation-duration:25s}
.b4{right:-20vmax;bottom:-25vmax;background:radial-gradient(circle,#ffd3a0,transparent 65%);animation-duration:20s}
@keyframes drift{to{transform:translate(8vmax,6vmax) scale(1.15)}}
.im{position:absolute;inset:0;background:center/cover;opacity:0;transition:opacity 1.2s;filter:blur(6px) saturate(1.2)}.im.on{opacity:.55}
.g{background:linear-gradient(135deg,rgba(255,255,255,.62),rgba(255,255,255,.2));-webkit-backdrop-filter:blur(24px) saturate(180%);backdrop-filter:blur(24px) saturate(180%);
  border:1px solid rgba(255,255,255,.75);box-shadow:0 12px 32px rgba(125,85,190,.18),inset 0 1.5px 1px rgba(255,255,255,.95),inset 0 -2px 6px rgba(255,255,255,.35)}

.top{position:fixed;z-index:20;left:14px;top:calc(10px + env(safe-area-inset-top,0))}
.brand{display:flex;align-items:center;gap:9px;padding:6px 16px 6px 7px;border-radius:99px;font-weight:800;letter-spacing:.14em}
.brand svg{width:30px;height:30px}
main{position:relative;z-index:5}
.hero{min-height:100svh;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:6px;padding:80px 24px 60px;text-align:center}
.orb{position:relative;width:min(58vw,230px);aspect-ratio:1;border-radius:50%;display:grid;place-items:center;animation:float 5s ease-in-out infinite}
.orb::before{content:"";position:absolute;inset:6% 18% auto;height:26%;border-radius:50%;background:linear-gradient(rgba(255,255,255,.85),transparent);filter:blur(2px)}
.orb svg{width:84%;height:84%;filter:drop-shadow(0 8px 10px rgba(255,100,160,.3))}
@keyframes float{50%{transform:translateY(-10px)}}
h1{margin:14px 0 0;font:900 clamp(44px,15vw,70px)/1 var(--sans);letter-spacing:.08em;text-indent:.08em;
  background:linear-gradient(120deg,#ff6fa6,#a07bff 55%,#4fb8ff);-webkit-background-clip:text;background-clip:text;color:transparent}
.tag{margin:4px 0 18px;color:var(--mut);font-weight:600;letter-spacing:.04em}
.go{display:inline-flex;align-items:center;gap:8px;height:48px;padding:0 24px;border-radius:99px;color:var(--ink);font:800 14px var(--sans);text-decoration:none}
.go svg{animation:nudge 1.6s ease-in-out infinite}@keyframes nudge{50%{transform:translateY(4px)}}

.sec{padding:20px 18px 90px;max-width:980px;margin:0 auto}
.sec h2{margin:0;text-align:center;font:900 28px var(--sans)}
.sec>p{margin:4px 0 22px;text-align:center;color:var(--mut)}
.grid{display:grid;grid-template-columns:repeat(2,1fr);gap:14px}
@media(min-width:720px){.grid{grid-template-columns:repeat(3,1fr);gap:18px}}
.mc{padding:16px 12px 14px;border-radius:30px;text-align:center;cursor:pointer;user-select:none}
.mc.poke{animation:poke .5s}
@keyframes poke{40%{transform:scale(.94)}70%{transform:scale(1.06)}}
.mc svg.m{width:82%;margin:0 auto 6px;overflow:visible}
.mc b{display:block;font:800 17px var(--sans)}
.mc span{font-size:12px;font-weight:700;color:var(--mut)}
.mc.sad span{color:#6f78d6}
footer{padding:0 0 40px;text-align:center;color:var(--mut);font-size:13px;font-weight:600}

/* mini animations */
.m *{transform-box:fill-box;transform-origin:center}
.m.happy{animation:hop 1s ease-in-out infinite}
.m.excited{animation:jump 1.3s ease-in-out infinite}
.m.calm{animation:float 4s ease-in-out infinite}
.m.sad{animation:sway 3.6s ease-in-out infinite;transform-origin:50% 90%}
.m.love{animation:wig 1.4s ease-in-out infinite}
.m.sleepy{animation:breathe 3.2s ease-in-out infinite}
@keyframes hop{0%,100%{transform:translateY(0) scale(1.03,.97)}50%{transform:translateY(-14px) scale(.97,1.03)}}
@keyframes jump{0%,100%{transform:translateY(0) rotate(0)}30%{transform:translateY(-24px) rotate(-8deg)}60%{transform:translateY(-24px) rotate(8deg)}80%{transform:translateY(0)}}
@keyframes sway{0%,100%{transform:rotate(-3deg) translateY(4px)}50%{transform:rotate(3deg) translateY(6px)}}
@keyframes wig{0%,100%{transform:rotate(-5deg)}50%{transform:rotate(5deg)}}
@keyframes breathe{50%{transform:scale(1.05)}}
.bl{animation:blink 4.2s infinite}@keyframes blink{0%,93%,100%{transform:scaleY(1)}96%{transform:scaleY(.1)}}
.tear{animation:tear 1.9s ease-in infinite}@keyframes tear{0%{transform:translateY(0);opacity:0}15%{opacity:1}100%{transform:translateY(42px);opacity:0}}
.fl{animation:fly 2.4s ease-out infinite;opacity:0}@keyframes fly{0%{opacity:0;transform:translateY(8px) scale(.5)}30%{opacity:1}100%{opacity:0;transform:translateY(-32px) scale(1.1)}}

/* hidden corner */
#dot{position:fixed;z-index:12;right:4px;bottom:calc(4px + env(safe-area-inset-bottom,0));width:44px;height:44px;border:0;background:transparent;cursor:pointer;padding:0}
#dot::after{content:"";position:absolute;left:50%;top:50%;width:7px;height:7px;margin:-3.5px;border-radius:50%;background:#ff7fb0;opacity:.4;transition:.3s}
#dot:active::after{opacity:1;transform:scale(2)}
#boot{position:fixed;inset:0;z-index:50;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:14px;background:linear-gradient(160deg,#ffe6f2,#e9e1ff 55%,#dff2ff);transition:opacity .6s,visibility .6s}
#boot.off{opacity:0;visibility:hidden}
#boot svg{width:120px;height:120px;animation:float 2.4s ease-in-out infinite}
#boot b{font:900 22px var(--sans);letter-spacing:.3em;text-indent:.3em}
#boot .bar{width:min(55vw,220px);height:8px;border-radius:9px;overflow:hidden}
#boot .bar span{display:block;height:100%;width:0;border-radius:9px;background:linear-gradient(90deg,#ff7fb0,#a894ff)}
#scrim{position:fixed;inset:0;z-index:15;background:rgba(80,50,130,.25);-webkit-backdrop-filter:blur(4px);backdrop-filter:blur(4px);opacity:0;pointer-events:none;transition:opacity .3s}
#scrim.on{opacity:1;pointer-events:auto}
#drawer{position:fixed;bottom:0;left:50%;z-index:16;width:min(100%,480px);max-height:90vh;overflow-y:auto;transform:translate(-50%,106%);transition:transform .5s cubic-bezier(.2,.9,.25,1.05);
  padding:12px 18px calc(24px + env(safe-area-inset-bottom,0));border-radius:34px 34px 0 0;background:linear-gradient(160deg,rgba(255,255,255,.8),rgba(255,255,255,.42))}
#drawer.open{transform:translate(-50%,0)}
.grab{width:42px;height:5px;border-radius:9px;background:rgba(90,60,140,.25);margin:0 auto 14px}
.dh{display:flex;align-items:center;justify-content:space-between}.dh h2{margin:0;font:800 20px var(--sans)}
#x{width:36px;height:36px;border-radius:50%;border:1px solid rgba(255,255,255,.8);color:var(--ink);display:grid;place-items:center;cursor:pointer}
.dp{margin:4px 0 16px;color:var(--mut);font-size:14px}
.btn{width:100%;height:50px;border:0;border-radius:99px;color:#fff;font:800 15px var(--sans);cursor:pointer;display:flex;align-items:center;justify-content:center;gap:8px;
  background:linear-gradient(135deg,#ff7fb0,#a07bff);box-shadow:0 8px 20px rgba(160,100,255,.35),inset 0 1.5px 1px rgba(255,255,255,.6);transition:transform .2s}
.btn:active{transform:scale(.96)}.btn:disabled{opacity:.6}.btn.sm{height:44px;margin-top:10px;font-size:14px}
#key{width:100%;height:50px;margin-bottom:12px;border-radius:99px;border:1px solid rgba(255,255,255,.85);background:rgba(255,255,255,.5);color:var(--ink);font:16px var(--mono);text-align:center;letter-spacing:.2em;outline:0}
#err{min-height:20px;margin-top:10px;color:#e0386b;font-weight:700;text-align:center;font-size:13px}
#links{display:none}#links.show{display:block;animation:rise .5s ease}@keyframes rise{from{opacity:0;transform:translateY(16px)}}
.card{margin-top:12px;padding:16px;border-radius:26px;background:rgba(255,255,255,.4);border:1px solid rgba(255,255,255,.8);box-shadow:inset 0 1px 1px #fff}
.card h3{margin:0;font:800 15px var(--sans);display:flex;align-items:center;gap:8px}
.card h3 s{text-decoration:none;font:700 10px var(--sans);letter-spacing:.08em;padding:3px 9px;border-radius:99px;background:rgba(53,212,154,.2);color:#139a6a}
.card.alt h3 s{background:rgba(79,184,255,.2);color:#1d78b8}
.card p{margin:2px 0 10px;color:var(--mut);font-size:12px}
textarea{width:100%;height:92px;resize:none;border:1px solid rgba(255,255,255,.85);border-radius:18px;background:rgba(255,255,255,.55);color:var(--ink);padding:11px;font:11px/1.4 var(--mono);word-break:break-all;outline:0}
.note{margin-top:10px;color:var(--mut);font-size:12px;text-align:center}
.hide{margin-top:16px;width:100%;height:44px;border-radius:99px;border:1px solid rgba(255,255,255,.85);background:rgba(255,255,255,.4);color:var(--mut);font:700 13px var(--sans);cursor:pointer}
@media(prefers-color-scheme:dark){
  :root{--ink:#f6eeff;--mut:#bcaed8}
  body,#bg,#boot{background:linear-gradient(160deg,#2a1636,#1d1a3d 55%,#12283d)}.b{opacity:.55}
  .g{background:linear-gradient(135deg,rgba(255,255,255,.2),rgba(255,255,255,.05));border-color:rgba(255,255,255,.28);box-shadow:0 12px 32px rgba(0,0,0,.35),inset 0 1.5px 1px rgba(255,255,255,.4)}
  #drawer{background:linear-gradient(160deg,rgba(60,40,90,.85),rgba(30,25,60,.75))}
  .card,textarea,#key,.hide,#x{background:rgba(255,255,255,.08);border-color:rgba(255,255,255,.25)}#scrim{background:rgba(0,0,0,.45)}.mc.sad span{color:#9ea8ff}
}
@media(prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}.fl{opacity:1}}
</style></head>
<body>
<svg width="0" height="0" style="position:absolute" aria-hidden="true"><defs>
 <symbol id="i-x" viewBox="0 0 24 24"><path d="M6 6l12 12M18 6L6 18"/></symbol>
 <symbol id="i-copy" viewBox="0 0 24 24"><rect x="9" y="9" width="11" height="11" rx="3"/><path d="M5 15V6a2 2 0 0 1 2-2h9"/></symbol>
 <symbol id="i-down" viewBox="0 0 24 24"><path d="M6 9l6 6 6-6"/></symbol>
 <symbol id="mascot" viewBox="0 0 200 200">
  <path d="M38 76L50 16L96 52Z" fill="#ff8fb8"/><path d="M162 76L150 16L104 52Z" fill="#ff8fb8"/>
  <path d="M52 62L56 34L78 52Z" fill="#ffd0e2"/><path d="M148 62L144 34L122 52Z" fill="#ffd0e2"/>
  <circle cx="100" cy="112" r="80" fill="#ff8fb8"/><ellipse cx="100" cy="120" rx="66" ry="58" fill="#fff1ea"/>
  <path d="M32 112Q34 40 100 38Q166 40 168 112Q152 78 130 84Q114 62 100 84Q86 62 70 84Q48 78 32 112Z" fill="#ff8fb8"/>
  <path d="M70 52Q86 44 104 48" stroke="#ffc2da" stroke-width="5" fill="none" stroke-linecap="round"/>
  <ellipse cx="74" cy="124" rx="11" ry="14" fill="#3b2a5a"/><ellipse cx="126" cy="124" rx="11" ry="14" fill="#3b2a5a"/>
  <circle cx="70" cy="118" r="4.8" fill="#fff"/><circle cx="79" cy="130" r="2.2" fill="#fff"/><circle cx="122" cy="118" r="4.8" fill="#fff"/><circle cx="131" cy="130" r="2.2" fill="#fff"/>
  <ellipse cx="54" cy="140" rx="10" ry="5.5" fill="#ff8fae" opacity=".65"/><ellipse cx="146" cy="140" rx="10" ry="5.5" fill="#ff8fae" opacity=".65"/>
  <path d="M91 142Q96 149 100 143Q104 149 109 142" stroke="#b8456b" stroke-width="3" fill="none" stroke-linecap="round" stroke-linejoin="round"/>
  <g transform="translate(146 56) rotate(14)"><path d="M0 0L-22-12Q-27 0-22 12Z" fill="#7cc4ff"/><path d="M0 0L22-12Q27 0 22 12Z" fill="#5aaef5"/><circle r="6" fill="#fff"/></g>
  <path d="M26 44l3 8 8 3-8 3-3 8-3-8-8-3 8-3z" fill="#fff"/><path d="M176 112l2 6 6 2-6 2-2 6-2-6-6-2 6-2z" fill="#ffe27a"/>
 </symbol>
</defs></svg>

<div id="bg"><i class="b b1"></i><i class="b b2"></i><i class="b b3"></i><i class="b b4"></i></div>
<div class="top"><div class="brand g"><svg><use href="#mascot"/></svg><span>__NAME__</span></div></div>

<main>
  <section class="hero">
    <div class="orb g"><svg><use href="#mascot"/></svg></div>
    <h1>__NAME__</h1>
    <p class="tag">little friends with big feelings &#10022;</p>
    <a class="go g" href="#minis">Meet the minis <svg class="ic"><use href="#i-down"/></svg></a>
  </section>
  <section class="sec" id="minis">
    <h2>Meet the minis</h2>
    <p>every mini feels something different. tap one to say hi!</p>
    <div class="grid" id="grid"></div>
  </section>
  <footer>made with &#9825; &middot; __NAME__</footer>
</main>

<button id="dot" aria-label="more"></button>
<div id="boot"><svg><use href="#mascot"/></svg><b>__NAME__</b><div class="bar g"><span id="bb"></span></div></div>

<div id="scrim"></div>
<aside id="drawer" class="g" aria-hidden="true">
  <div class="grab"></div>
  <div class="dh"><h2>Secret corner</h2><button id="x" class="g" aria-label="Close"><svg class="ic"><use href="#i-x"/></svg></button></div>
  <p class="dp">psst... you found it &#10022;</p>
  <div id="gate">
    <input id="key" type="password" placeholder="access key" autocomplete="off" style="display:none">
    <button id="open" class="btn"><span>Open</span></button>
    <div id="err"></div>
  </div>
  <div id="links">
    <div class="card"><h3><span id="tlst"></span><s>SECURE</s></h3><p id="tlsp"></p>
      <textarea id="tls" readonly></textarea>
      <button class="btn sm" data-copy="tls"><svg class="ic"><use href="#i-copy"/></svg><span>Copy</span></button></div>
    <div class="note" id="gnote"></div>
    <div class="card alt" id="plaincard"><h3><span id="plaint"></span><s>PLAIN</s></h3><p id="plainp"></p>
      <textarea id="plain" readonly></textarea>
      <button class="btn sm" data-copy="plain"><svg class="ic"><use href="#i-copy"/></svg><span>Copy</span></button>
      <div class="note" id="note"></div></div>
    <button class="hide" id="hide">Hide</button>
  </div>
</aside>

<script>
var LOCK=__LOCK__,SLIDES=__SLIDES__,$=function(s){return document.querySelector(s)};
var drawer=$('#drawer'),scrim=$('#scrim');

/* ---- minis ---- */
var INK='#3b2a5a',SPK='M0-8l2.5 5.5L8 0l-5.5 2.5L0 8l-2.5-5.5L-8 0l5.5-2.5z',HRT='M0 6C-12-4-10-14-3-13C0-12 0-10 0-9C0-10 0-12 3-13C10-14 12-4 0 6Z';
function fx(x,y,d,s){return '<g transform="translate('+x+' '+y+')"><g class="fl" style="animation-delay:'+d+'s">'+s+'</g></g>'}
function mini(c,ear,m){
  var h=c.h,i=c.i,e='',f='';
  if(ear=='cat')e='<path d="M38 76L50 16L96 52Z" fill="'+h+'"/><path d="M162 76L150 16L104 52Z" fill="'+h+'"/><path d="M52 62L56 34L78 52Z" fill="'+i+'"/><path d="M148 62L144 34L122 52Z" fill="'+i+'"/>';
  else if(ear=='bunny')e='<ellipse cx="68" cy="34" rx="16" ry="38" fill="'+h+'" transform="rotate(-10 68 34)"/><ellipse cx="132" cy="34" rx="16" ry="38" fill="'+h+'" transform="rotate(10 132 34)"/><ellipse cx="68" cy="38" rx="8" ry="26" fill="'+i+'" transform="rotate(-10 68 38)"/><ellipse cx="132" cy="38" rx="8" ry="26" fill="'+i+'" transform="rotate(10 132 38)"/>';
  else e='<circle cx="48" cy="42" r="22" fill="'+h+'"/><circle cx="152" cy="42" r="22" fill="'+h+'"/><circle cx="48" cy="42" r="11" fill="'+i+'"/><circle cx="152" cy="42" r="11" fill="'+i+'"/>';
  var base=e+'<circle cx="100" cy="112" r="80" fill="'+h+'"/><ellipse cx="100" cy="120" rx="66" ry="58" fill="#fff1ea"/><path d="M32 112Q34 40 100 38Q166 40 168 112Q152 78 130 84Q114 62 100 84Q86 62 70 84Q48 78 32 112Z" fill="'+h+'"/>';
  if(c.b)base+='<g transform="translate(146 56) rotate(14)"><path d="M0 0L-22-12Q-27 0-22 12Z" fill="'+c.b+'"/><path d="M0 0L22-12Q27 0 22 12Z" fill="'+c.b+'" opacity=".85"/><circle r="6" fill="#fff"/></g>';
  var bl='<ellipse cx="54" cy="140" rx="10" ry="5.5" fill="#ff8fae" opacity=".6"/><ellipse cx="146" cy="140" rx="10" ry="5.5" fill="#ff8fae" opacity=".6"/>';
  var eye=function(x,r,hh){return '<g class="bl"><ellipse cx="'+x+'" cy="126" rx="'+r+'" ry="'+hh+'" fill="'+INK+'"/><circle cx="'+(x-4)+'" cy="'+(120)+'" r="5" fill="#fff"/><circle cx="'+(x+5)+'" cy="132" r="2.3" fill="#fff"/></g>'};
  var sm='<path d="M92 142Q100 151 108 142" stroke="#b8456b" stroke-width="3" fill="none" stroke-linecap="round"/>';
  var open='<path d="M84 140Q100 168 116 140Z" fill="#b8456b"/><path d="M92 153Q100 160 108 153Q100 148 92 153Z" fill="#ff8fa8"/>';
  if(m=='calm')f=eye(74,11,14)+eye(126,11,14)+sm;
  if(m=='happy')f='<path d="M62 128Q74 108 86 128M114 128Q126 108 138 128" stroke="'+INK+'" stroke-width="5" fill="none" stroke-linecap="round"/>'+open+fx(168,80,0,'<path d="'+SPK+'" fill="#ffd54a"/>')+fx(30,90,1.1,'<path d="'+SPK+'" fill="#fff"/>');
  if(m=='excited')f=eye(74,13,16)+eye(126,13,16)+open+fx(170,70,0,'<path d="'+SPK+'" fill="#ffd54a"/>')+fx(28,74,.7,'<path d="'+SPK+'" fill="#ff7fb0"/>')+fx(100,22,1.4,'<path d="'+SPK+'" fill="#7cc4ff"/>');
  if(m=='sad')f='<g class="bl"><ellipse cx="74" cy="128" rx="12" ry="13" fill="'+INK+'"/><circle cx="69" cy="122" r="6" fill="#fff"/><circle cx="80" cy="134" r="2.5" fill="#fff"/><ellipse cx="126" cy="128" rx="12" ry="13" fill="'+INK+'"/><circle cx="121" cy="122" r="6" fill="#fff"/><circle cx="132" cy="134" r="2.5" fill="#fff"/></g>'+
    '<path d="M58 112L86 103M142 112L114 103" stroke="'+INK+'" stroke-width="4" stroke-linecap="round"/><path d="M90 152Q100 142 110 152" stroke="#b8456b" stroke-width="3.5" fill="none" stroke-linecap="round"/>'+
    '<path class="tear" d="M74 142Q67 154 74 160Q81 154 74 142Z" fill="#7cc4ff"/><path class="tear" style="animation-delay:.9s" d="M126 142Q119 154 126 160Q133 154 126 142Z" fill="#9fd6ff"/>';
  if(m=='love')f='<g transform="translate(74 124) scale(1.5)"><path d="'+HRT+'" fill="#ff4d85"/></g><g transform="translate(126 124) scale(1.5)"><path d="'+HRT+'" fill="#ff4d85"/></g>'+sm+fx(166,76,0,'<path d="'+HRT+'" fill="#ff4d85" transform="scale(.9)"/>')+fx(34,84,1,'<path d="'+HRT+'" fill="#ff8fb8" transform="scale(.7)"/>');
  if(m=='sleepy')f='<path d="M62 124Q74 138 86 124M114 124Q126 138 138 124" stroke="'+INK+'" stroke-width="5" fill="none" stroke-linecap="round"/><ellipse cx="100" cy="148" rx="5" ry="6" fill="#b8456b"/>'+
    '<text class="fl" x="150" y="66" font-size="26" font-weight="800" fill="#8a78d6">z</text><text class="fl" style="animation-delay:1.2s" x="170" y="44" font-size="18" font-weight="800" fill="#8a78d6">z</text>';
  return '<svg viewBox="0 0 200 200" class="m '+m+'" aria-hidden="true">'+base+bl+f+'</svg>';
}
var CAST=[['Mimi','happy','feeling happy',{h:'#ff8fb8',i:'#ffd0e2',b:'#7cc4ff'},'cat'],
 ['Bobo','calm','just chilling',{h:'#8fc7ff',i:'#d4eaff'},'bear'],
 ['Lulu','sad','a little sad',{h:'#b9a5ff',i:'#e3dbff'},'bunny'],
 ['Pip','love','head over heels',{h:'#ffb38a',i:'#ffe0cf',b:'#ff4d85'},'cat'],
 ['Nono','sleepy','so sleepy',{h:'#8fe0c0',i:'#d3f6e8'},'bear'],
 ['Kiki','excited','super excited!',{h:'#ffd35c',i:'#fff0b8',b:'#ff7fb0'},'bunny']];
$('#grid').innerHTML=CAST.map(function(a){return '<div class="mc g '+a[1]+'">'+mini(a[3],a[4],a[1])+'<b>'+a[0]+'</b><span>'+a[2]+'</span></div>'}).join('');
document.querySelectorAll('.mc').forEach(function(c){c.onclick=function(){c.classList.remove('poke');void c.offsetWidth;c.classList.add('poke')}});

/* boot */
(function(){var p=0,bb=$('#bb'),boot=$('#boot');
  var iv=setInterval(function(){p+=Math.ceil(Math.random()*10)+4;if(p>=100){p=100;clearInterval(iv);setTimeout(function(){boot.classList.add('off')},250)}bb.style.width=p+'%'},70)})();

/* optional photo backdrop */
(function(){var n=SLIDES.length,bg=$('#bg'),i=0;if(!n)return;
  function show(){var d=document.createElement('div'),old=bg.querySelectorAll('.im.on');d.className='im';d.style.backgroundImage='url("'+SLIDES[i].src+'")';bg.appendChild(d);
    requestAnimationFrame(function(){requestAnimationFrame(function(){d.classList.add('on');for(var k=0;k<old.length;k++)old[k].classList.remove('on');
      setTimeout(function(){for(var k=0;k<old.length;k++)old[k].remove()},1300)})});i=(i+1)%n}
  show();if(n>1)setInterval(show,6000)})();

/* hidden corner */
function openD(){drawer.classList.add('open');scrim.classList.add('on');drawer.setAttribute('aria-hidden','false')}
function closeD(){drawer.classList.remove('open');scrim.classList.remove('on');drawer.setAttribute('aria-hidden','true')}
$('#dot').onclick=function(){drawer.classList.contains('open')?closeD():openD()};
$('#x').onclick=closeD;scrim.onclick=closeD;
document.addEventListener('keydown',function(e){if(e.key==='Escape')closeD()});
if(LOCK)$('#key').style.display='block';
function hideLinks(){$('#links').classList.remove('show');$('#gate').style.display='block';$('#tls').value='';$('#plain').value='';$('#err').textContent=''}
$('#hide').onclick=hideLinks;
$('#open').onclick=function(){
  var b=$('#open'),lab=b.querySelector('span'),err=$('#err');
  err.textContent='';b.disabled=true;lab.textContent='...';
  var url='/api/links';if(LOCK)url+='?k='+encodeURIComponent($('#key').value.trim());
  fetch(url,{cache:'no-store'}).then(function(r){if(!r.ok)throw new Error(r.status);return r.json()}).then(function(d){
    $('#tls').value=d.tls;$('#plain').value=d.plain||'';
    $('#tlst').textContent=d.tls_title;$('#plaint').textContent=d.plain_title;
    $('#tlsp').textContent='Port '+d.tls_port;$('#plainp').textContent='Port '+d.plain_port;
    $('#plaincard').style.display=d.plain?'block':'none';
    $('#gnote').textContent=d.plain?'':(d.note||'');$('#note').textContent='';
    $('#gate').style.display='none';$('#links').classList.add('show');
  }).catch(function(){err.textContent='Oops, wrong key'}).then(function(){b.disabled=false;lab.textContent='Open'});
};
function done(btn){var s=btn.querySelector('span'),t=s.textContent;s.textContent='Copied \u2713';setTimeout(function(){s.textContent=t},1500)}
document.querySelectorAll('[data-copy]').forEach(function(btn){btn.onclick=function(){
  var el=document.getElementById(btn.getAttribute('data-copy'));
  function fb(){el.focus();el.select();el.setSelectionRange(0,99999);try{document.execCommand('copy')}catch(e){}done(btn)}
  if(navigator.clipboard&&window.isSecureContext){navigator.clipboard.writeText(el.value).then(function(){done(btn)},fb)}else{fb()}}});
</script></body></html>
"""


IMG_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "images")
IMG_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".gif": "image/gif"}

# No default photos: MINIS uses an animated liquid-glass background.
# Optional: put your own pictures in an "images" folder next to server.py and they fade in behind the glass.
DEFAULT_SLIDES = []


def local_images():
    try:
        names = sorted(n for n in os.listdir(IMG_DIR) if os.path.splitext(n)[1].lower() in IMG_TYPES)
    except OSError:
        return []
    return names


def slides_json() -> str:
    names = local_images()
    if names:
        items = [{"src": "/img/" + quote(n), "cap": os.path.splitext(n)[0].replace("_", " ").replace("-", " ").upper()} for n in names]
    else:
        items = [{"src": u, "cap": c.upper()} for u, c in DEFAULT_SLIDES]
    return json.dumps(items).replace("</", "<\\/")


def render_page() -> bytes:
    out = (
        PAGE.replace("__NAME__", NAME.replace("<", "").replace(">", "").replace("&", ""))
        .replace("__LOCK__", "true" if ACCESS_KEY else "false")
        .replace("__SLIDES__", slides_json())
    )
    return out.encode()


def json_bytes(obj) -> bytes:
    return json.dumps(obj).encode()


async def http_reply(writer, status: str, body: bytes, ctype="text/plain; charset=utf-8"):
    head = (
        f"HTTP/1.1 {status}\r\nContent-Type: {ctype}\r\n"
        f"Content-Length: {len(body)}\r\nCache-Control: no-store\r\n"
        f"Connection: close\r\n\r\n"
    ).encode()
    writer.write(head + body)
    try:
        await writer.drain()
    except Exception:
        pass


# ---------------------------------------------------------------- websocket
def unmask(data: bytes, mask: bytes) -> bytes:
    n = len(data)
    if n == 0:
        return data
    m = (mask * (n // 4 + 1))[:n]
    return (int.from_bytes(data, "big") ^ int.from_bytes(m, "big")).to_bytes(n, "big")


def make_frame(op: int, data: bytes) -> bytes:
    n = len(data)
    b0 = 0x80 | op
    if n < 126:
        head = bytes([b0, n])
    elif n < 65536:
        head = bytes([b0, 126]) + struct.pack(">H", n)
    else:
        head = bytes([b0, 127]) + struct.pack(">Q", n)
    return head + data


class WS:
    def __init__(self, reader, writer):
        self.r = reader
        self.w = writer
        self.lock = asyncio.Lock()
        self.closed = False

    async def _write(self, data: bytes):
        async with self.lock:
            self.w.write(data)
            await self.w.drain()

    async def send(self, data: bytes):
        await self._write(make_frame(0x2, data))

    async def close(self, code: int = 1000):
        if not self.closed:
            self.closed = True
            try:
                await self._write(make_frame(0x8, struct.pack(">H", code)))
            except Exception:
                pass

    async def recv(self):
        """Return next complete message (bytes), or None when closed."""
        buf = bytearray()
        while True:
            try:
                h = await self.r.readexactly(2)
            except (asyncio.IncompleteReadError, ConnectionError):
                return None
            fin = h[0] & 0x80
            op = h[0] & 0x0F
            masked = h[1] & 0x80
            ln = h[1] & 0x7F
            if ln == 126:
                ln = struct.unpack(">H", await self.r.readexactly(2))[0]
            elif ln == 127:
                ln = struct.unpack(">Q", await self.r.readexactly(8))[0]
            if ln > MAX_FRAME:
                return None
            mask = await self.r.readexactly(4) if masked else None
            data = await self.r.readexactly(ln) if ln else b""
            if mask:
                data = unmask(data, mask)
            if op == 0x8:
                return None
            if op == 0x9:
                await self._write(make_frame(0xA, data))
                continue
            if op == 0xA:
                continue
            buf += data
            if len(buf) > MAX_FRAME:
                return None
            if fin:
                return bytes(buf)


async def ws_keepalive(ws: WS):
    try:
        while True:
            await asyncio.sleep(25)
            await ws._write(make_frame(0x9, b""))
    except Exception:
        pass


# ---------------------------------------------------------------- vless
def parse_vless(b: bytes):
    if len(b) < 24:
        raise ValueError("short header")
    if b[1:17] != UUID_BYTES:
        raise ValueError("bad uuid")
    pos = 17
    pos += 1 + b[pos]
    cmd = b[pos]
    pos += 1
    port = int.from_bytes(b[pos:pos + 2], "big")
    pos += 2
    at = b[pos]
    pos += 1
    if at == 1:
        addr = socket.inet_ntoa(b[pos:pos + 4])
        pos += 4
    elif at == 2:
        ln = b[pos]
        pos += 1
        addr = b[pos:pos + ln].decode("utf-8", "ignore")
        pos += ln
    elif at == 3:
        addr = socket.inet_ntop(socket.AF_INET6, b[pos:pos + 16])
        pos += 16
    else:
        raise ValueError("bad address type")
    if pos > len(b):
        raise ValueError("truncated header")
    return b[0], cmd, addr, port, b[pos:]


def allowed_ip(ip: str) -> bool:
    if ALLOW_PRIVATE:
        return True
    try:
        a = ipaddress.ip_address(ip.split("%")[0])
    except ValueError:
        return False
    return a.is_global and not a.is_multicast


async def resolve(addr: str, port: int, kind: int):
    """Return allowed (family, ip) candidates, IPv4 first. Blocks private/internal targets."""
    loop = asyncio.get_running_loop()
    infos = await loop.getaddrinfo(addr, port, type=kind)
    infos.sort(key=lambda i: 0 if i[0] == socket.AF_INET else 1)
    out = []
    for fam, _, _, _, sa in infos:
        if allowed_ip(sa[0]):
            out.append((fam, sa[0]))
    if not out:
        raise ValueError("target blocked or unresolved")
    return out


async def open_tcp(addr: str, port: int):
    last = None
    for _, ip in await resolve(addr, port, socket.SOCK_STREAM):
        try:
            return await asyncio.wait_for(asyncio.open_connection(ip, port), 10)
        except Exception as e:  # try next address
            last = e
    raise last or ValueError("connect failed")


async def tcp_tunnel(ws: WS, ver: int, addr: str, port: int, payload: bytes):
    r, w = await open_tcp(addr, port)
    sock = w.get_extra_info("socket")
    if sock is not None:
        try:
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except OSError:
            pass
    if payload:
        w.write(payload)
        await w.drain()
    hdr = bytes([ver, 0])

    async def up():
        while True:
            m = await ws.recv()
            if m is None:
                break
            w.write(m)
            await w.drain()

    async def down():
        first = True
        while True:
            d = await r.read(READ_SIZE)
            if not d:
                break
            await ws.send(hdr + d if first else d)
            first = False

    tasks = [asyncio.create_task(up()), asyncio.create_task(down())]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for t in tasks:
            t.cancel()
        try:
            w.close()
        except Exception:
            pass


class _UdpProto(asyncio.DatagramProtocol):
    def __init__(self, queue):
        self.q = queue

    def datagram_received(self, data, addr):
        self.q.put_nowait(data)


async def udp_tunnel(ws: WS, ver: int, addr: str, port: int, payload: bytes):
    fam, ip = (await resolve(addr, port, socket.SOCK_DGRAM))[0]
    q: asyncio.Queue = asyncio.Queue()
    loop = asyncio.get_running_loop()
    transport, _ = await loop.create_datagram_endpoint(
        lambda: _UdpProto(q), remote_addr=(ip, port)
    )
    hdr = bytes([ver, 0])
    buf = bytearray(payload)

    def flush():
        while len(buf) >= 2:
            ln = (buf[0] << 8) | buf[1]
            if len(buf) < 2 + ln:
                break
            transport.sendto(bytes(buf[2:2 + ln]))
            del buf[:2 + ln]

    async def up():
        flush()
        while True:
            m = await ws.recv()
            if m is None:
                break
            buf.extend(m)
            flush()

    async def down():
        first = True
        while True:
            d = await q.get()
            msg = struct.pack(">H", len(d)) + d
            await ws.send(hdr + msg if first else msg)
            first = False

    tasks = [asyncio.create_task(up()), asyncio.create_task(down())]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for t in tasks:
            t.cancel()
        transport.close()


async def ws_tunnel(reader, writer, headers):
    key = headers.get("sec-websocket-key", "")
    if not key:
        await http_reply(writer, "400 Bad Request", b"bad request")
        return
    accept = base64.b64encode(hashlib.sha1((key + WS_GUID).encode()).digest()).decode()
    writer.write(
        (
            "HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\n"
            f"Connection: Upgrade\r\nSec-WebSocket-Accept: {accept}\r\n\r\n"
        ).encode()
    )
    await writer.drain()
    ws = WS(reader, writer)
    ka = asyncio.create_task(ws_keepalive(ws))
    print(f"[ws] handshake ok proto={headers.get('x-forwarded-proto','-')} "
          f"host={headers.get('host','-')}", flush=True)
    try:
        first = await asyncio.wait_for(ws.recv(), 30)
        if not first:
            return
        ver, cmd, addr, port, payload = parse_vless(first)
        print(f"[ws] cmd={cmd} -> {addr}:{port}", flush=True)
        if cmd == 1:
            await tcp_tunnel(ws, ver, addr, port, payload)
        elif cmd == 2:
            await udp_tunnel(ws, ver, addr, port, payload)
    except Exception as e:
        print(f"[ws] closed: {type(e).__name__}: {e}", flush=True)
    finally:
        ka.cancel()
        await ws.close()


# ---------------------------------------------------------------- http entry
async def handle(reader, writer):
    try:
        try:
            head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 15)
        except Exception:
            return
        lines = head.decode("latin-1").split("\r\n")
        parts = lines[0].split(" ")
        if len(parts) < 2:
            return
        target = parts[1]
        headers = {}
        for line in lines[1:]:
            if ":" in line:
                k, v = line.split(":", 1)
                headers[k.strip().lower()] = v.strip()
        path, _, query = target.partition("?")

        if headers.get("upgrade", "").lower() == "websocket" and path == WS_PATH:
            await ws_tunnel(reader, writer, headers)
        elif path == "/health":
            await http_reply(writer, "200 OK", b"ok")
        elif path == "/api/links":
            key = parse_qs(query).get("k", [""])[0]
            if ACCESS_KEY and not hmac.compare_digest(key.encode(), ACCESS_KEY.encode()):
                await http_reply(writer, "403 Forbidden", b'{"error":"denied"}', "application/json")
            else:
                host = headers.get("host", "").split(":")[0]
                await http_reply(writer, "200 OK", json_bytes(build_links(host)), "application/json")
        elif path.startswith("/img/"):
            name = unquote(path[5:])
            ext = os.path.splitext(name)[1].lower()
            full = os.path.join(IMG_DIR, name)
            if os.path.basename(name) == name and ext in IMG_TYPES and os.path.isfile(full):
                with open(full, "rb") as fh:
                    await http_reply(writer, "200 OK", fh.read(), IMG_TYPES[ext])
            else:
                await http_reply(writer, "404 Not Found", b"not found")
        elif path in ("/", "/index.html"):
            await http_reply(writer, "200 OK", render_page(), "text/html; charset=utf-8")
        else:
            await http_reply(writer, "404 Not Found", b"not found")
    except Exception as e:
        print(f"[http] error: {type(e).__name__}: {e}", flush=True)
    finally:
        try:
            writer.close()
        except Exception:
            pass


async def _listen(port: int):
    try:
        return await asyncio.start_server(handle, None, port, limit=READ_SIZE, backlog=1024)
    except OSError:
        return await asyncio.start_server(handle, "0.0.0.0", port, limit=READ_SIZE, backlog=1024)


async def main():
    # Main port (Railway domain) + extra port (Railway TCP Proxy usually targets :80).
    servers = [await _listen(PORT)]
    ports = [PORT]
    for p in EXTRA_PORTS:
        if p in ports:
            continue
        try:
            servers.append(await _listen(p))
            ports.append(p)
        except OSError as e:
            print(f"[vless-ws] extra port {p} not available: {e}", flush=True)
    print(f"[vless-ws] listening on :{', :'.join(map(str, ports))}  uuid={UUID}", flush=True)
    await asyncio.gather(*(sv.serve_forever() for sv in servers))


if __name__ == "__main__":
    asyncio.run(main())
