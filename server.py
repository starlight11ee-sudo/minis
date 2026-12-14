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
        "plain": plain,
        "tls_port": TLS_PORT,
        "plain_port": PLAIN_PORT,
        "note": note,
    }


PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#fde3f1">
<title>__NAME__</title>
<style>
:root{--ink:#3a2a5c;--mut:#7d6d9c;--pink:#ff7fb0;--lilac:#a894ff;--sky:#8fd0ff;
  --sans:-apple-system,BlinkMacSystemFont,"SF Pro Rounded","Nunito","Segoe UI",Roboto,sans-serif;--mono:ui-monospace,"SF Mono",Menlo,monospace}
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
html,body{height:100%}
body{margin:0;overflow:hidden;color:var(--ink);font:15px/1.45 var(--sans);background:#fde3f1;
  padding:env(safe-area-inset-top,0) 0 env(safe-area-inset-bottom,0)}
svg{display:block}.ic{width:20px;height:20px;fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}

/* liquid background */
#bg{position:fixed;inset:0;z-index:0;overflow:hidden;background:linear-gradient(160deg,#ffe6f2,#e9e1ff 55%,#dff2ff)}
.b{position:absolute;width:70vmax;height:70vmax;border-radius:50%;animation:drift 18s ease-in-out infinite alternate}
.b1{left:-25vmax;top:-20vmax;background:radial-gradient(circle,#ff9cc7,transparent 65%)}
.b2{right:-30vmax;top:5vmax;background:radial-gradient(circle,#b3a1ff,transparent 65%);animation-duration:22s}
.b3{left:-10vmax;bottom:-30vmax;background:radial-gradient(circle,#8fd6ff,transparent 65%);animation-duration:25s}
.b4{right:-20vmax;bottom:-25vmax;background:radial-gradient(circle,#ffd3a0,transparent 65%);animation-duration:20s}
@keyframes drift{to{transform:translate(8vmax,6vmax) scale(1.15)}}
.im{position:absolute;inset:0;background:center/cover;opacity:0;transition:opacity 1.2s;filter:blur(6px) saturate(1.2)}
.im.on{opacity:.55}

/* glass */
.g{background:linear-gradient(135deg,rgba(255,255,255,.62),rgba(255,255,255,.2));
  -webkit-backdrop-filter:blur(24px) saturate(180%);backdrop-filter:blur(24px) saturate(180%);
  border:1px solid rgba(255,255,255,.75);
  box-shadow:0 12px 32px rgba(125,85,190,.18),inset 0 1.5px 1px rgba(255,255,255,.95),inset 0 -2px 6px rgba(255,255,255,.35)}

.top{position:fixed;z-index:20;left:14px;right:14px;top:calc(10px + env(safe-area-inset-top,0));display:flex;align-items:center;justify-content:space-between}
.brand{display:flex;align-items:center;gap:9px;padding:6px 16px 6px 7px;border-radius:99px;font-weight:800;letter-spacing:.14em}
.brand svg{width:30px;height:30px}
#tab{display:flex;align-items:center;gap:7px;height:44px;padding:0 18px;border-radius:99px;border:1px solid rgba(255,255,255,.75);
  color:var(--ink);font:700 14px var(--sans);cursor:pointer;transition:transform .2s}
#tab:active{transform:scale(.94)}

.hero{position:fixed;z-index:5;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:6px;padding:70px 24px 140px;text-align:center}
.orb{position:relative;width:min(58vw,230px);aspect-ratio:1;border-radius:50%;display:grid;place-items:center;animation:float 5s ease-in-out infinite}
.orb::before{content:"";position:absolute;inset:6% 18% auto;height:26%;border-radius:50%;background:linear-gradient(rgba(255,255,255,.85),transparent);filter:blur(2px)}
.orb svg{width:84%;height:84%;filter:drop-shadow(0 8px 10px rgba(255,100,160,.3))}
@keyframes float{50%{transform:translateY(-10px)}}
h1{margin:14px 0 0;font:900 clamp(40px,14vw,64px)/1 var(--sans);letter-spacing:.08em;text-indent:.08em;
  background:linear-gradient(120deg,#ff6fa6,#a07bff 55%,#4fb8ff);-webkit-background-clip:text;background-clip:text;color:transparent}
.tag{margin:2px 0 14px;color:var(--mut);font-weight:600;letter-spacing:.06em}
.chips{display:flex;gap:8px;flex-wrap:wrap;justify-content:center}
.chip{display:flex;align-items:center;gap:7px;padding:8px 14px;border-radius:99px;font-size:13px;font-weight:700}
.chip small{color:var(--mut);font-weight:600}
.dot{width:8px;height:8px;border-radius:50%;background:#35d49a;box-shadow:0 0 0 3px rgba(53,212,154,.25);animation:pulse 1.8s infinite}
@keyframes pulse{50%{box-shadow:0 0 0 6px rgba(53,212,154,0)}}

.cta{position:fixed;z-index:6;left:50%;bottom:calc(26px + env(safe-area-inset-bottom,0));transform:translateX(-50%);
  width:min(calc(100% - 40px),380px);display:flex;align-items:center;justify-content:center;gap:10px;height:58px;border-radius:99px;
  color:var(--ink);font:800 16px var(--sans);cursor:pointer;transition:transform .2s}
.cta:active{transform:translateX(-50%) scale(.96)}

/* boot */
#boot{position:fixed;inset:0;z-index:50;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:14px;
  background:linear-gradient(160deg,#ffe6f2,#e9e1ff 55%,#dff2ff);transition:opacity .6s,visibility .6s}
#boot.off{opacity:0;visibility:hidden}
#boot svg{width:120px;height:120px;animation:float 2.4s ease-in-out infinite}
#boot b{font:900 22px var(--sans);letter-spacing:.3em;text-indent:.3em}
#boot .bar{width:min(55vw,220px);height:8px;border-radius:9px;padding:0;overflow:hidden}
#boot .bar span{display:block;height:100%;width:0;border-radius:9px;background:linear-gradient(90deg,var(--pink),var(--lilac))}

/* sheet */
#scrim{position:fixed;inset:0;z-index:15;background:rgba(80,50,130,.25);-webkit-backdrop-filter:blur(4px);backdrop-filter:blur(4px);opacity:0;pointer-events:none;transition:opacity .3s}
#scrim.on{opacity:1;pointer-events:auto}
#drawer{position:fixed;bottom:0;left:50%;z-index:16;width:min(100%,480px);max-height:90vh;overflow-y:auto;transform:translate(-50%,106%);
  transition:transform .5s cubic-bezier(.2,.9,.25,1.05);padding:12px 18px calc(24px + env(safe-area-inset-bottom,0));border-radius:34px 34px 0 0;
  background:linear-gradient(160deg,rgba(255,255,255,.8),rgba(255,255,255,.42))}
#drawer.open{transform:translate(-50%,0)}
.grab{width:42px;height:5px;border-radius:9px;background:rgba(90,60,140,.25);margin:0 auto 14px}
.dh{display:flex;align-items:center;justify-content:space-between}
.dh h2{margin:0;font:800 20px var(--sans)}
#x{width:36px;height:36px;border-radius:50%;border:1px solid rgba(255,255,255,.8);color:var(--ink);display:grid;place-items:center;cursor:pointer}
.dp{margin:4px 0 16px;color:var(--mut);font-size:14px}
.btn{width:100%;height:50px;border:0;border-radius:99px;color:#fff;font:800 15px var(--sans);cursor:pointer;display:flex;align-items:center;justify-content:center;gap:8px;
  background:linear-gradient(135deg,#ff7fb0,#a07bff);box-shadow:0 8px 20px rgba(160,100,255,.35),inset 0 1.5px 1px rgba(255,255,255,.6);transition:transform .2s}
.btn:active{transform:scale(.96)}.btn:disabled{opacity:.6}.btn.sm{height:44px;margin-top:10px;font-size:14px}
#key{width:100%;height:50px;margin-bottom:12px;border-radius:99px;border:1px solid rgba(255,255,255,.85);background:rgba(255,255,255,.5);
  color:var(--ink);font:16px var(--mono);text-align:center;letter-spacing:.2em;outline:0}
#err{min-height:20px;margin-top:10px;color:#e0386b;font-weight:700;text-align:center;font-size:13px}
#links{display:none}#links.show{display:block;animation:rise .5s ease}
@keyframes rise{from{opacity:0;transform:translateY(16px)}}
.card{margin-top:12px;padding:16px;border-radius:26px;background:rgba(255,255,255,.4);border:1px solid rgba(255,255,255,.8);box-shadow:inset 0 1px 1px #fff}
.card h3{margin:0;font:800 15px var(--sans);display:flex;align-items:center;gap:8px}
.card h3 s{text-decoration:none;font:700 10px var(--sans);letter-spacing:.08em;padding:3px 9px;border-radius:99px;background:rgba(53,212,154,.2);color:#139a6a}
.card.alt h3 s{background:rgba(79,184,255,.2);color:#1d78b8}
.card p{margin:2px 0 10px;color:var(--mut);font-size:12px}
textarea{width:100%;height:92px;resize:none;border:1px solid rgba(255,255,255,.85);border-radius:18px;background:rgba(255,255,255,.55);color:var(--ink);padding:11px;
  font:11px/1.4 var(--mono);word-break:break-all;outline:0}
.note{margin-top:10px;color:var(--mut);font-size:12px;text-align:center}
.hide{margin-top:16px;width:100%;height:44px;border-radius:99px;border:1px solid rgba(255,255,255,.85);background:rgba(255,255,255,.4);color:var(--mut);font:700 13px var(--sans);cursor:pointer}
@media(prefers-color-scheme:dark){
  :root{--ink:#f6eeff;--mut:#bcaed8}
  body,#boot,#bg{background:linear-gradient(160deg,#2a1636,#1d1a3d 55%,#12283d)}#boot{background:linear-gradient(160deg,#2a1636,#1d1a3d 55%,#12283d)}
  .b{opacity:.55}
  .g{background:linear-gradient(135deg,rgba(255,255,255,.2),rgba(255,255,255,.05));border-color:rgba(255,255,255,.28);box-shadow:0 12px 32px rgba(0,0,0,.35),inset 0 1.5px 1px rgba(255,255,255,.4)}
  #drawer{background:linear-gradient(160deg,rgba(60,40,90,.8),rgba(30,25,60,.7))}
  .card,textarea,#key,.hide,#x,#tab{background:rgba(255,255,255,.08);border-color:rgba(255,255,255,.25)}
  #scrim{background:rgba(0,0,0,.45)}
}
@media(prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}}
</style></head>
<body>
<svg width="0" height="0" style="position:absolute" aria-hidden="true">
<defs>
 <symbol id="i-link" viewBox="0 0 24 24"><path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/><path d="M14 10a4 4 0 0 0-5.7 0l-3 3A4 4 0 0 0 11 18.7l1-1"/></symbol>
 <symbol id="i-copy" viewBox="0 0 24 24"><rect x="9" y="9" width="11" height="11" rx="3"/><path d="M5 15V6a2 2 0 0 1 2-2h9"/></symbol>
 <symbol id="i-x" viewBox="0 0 24 24"><path d="M6 6l12 12M18 6L6 18"/></symbol>
 <symbol id="i-bolt" viewBox="0 0 24 24"><path d="M13 3L5 14h6l-1 7 8-11h-6z"/></symbol>
 <symbol id="i-wifi" viewBox="0 0 24 24"><path d="M2 9a15 15 0 0 1 20 0M5.5 12.5a10 10 0 0 1 13 0M9 16a5 5 0 0 1 6 0"/><circle cx="12" cy="19.5" r=".6"/></symbol>
 <symbol id="i-eye" viewBox="0 0 24 24"><path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/></symbol>
 <symbol id="i-eyeoff" viewBox="0 0 24 24"><path d="M3 3l18 18M10.6 6.1A9.6 9.6 0 0 1 12 6c6 0 10 6 10 6a17 17 0 0 1-3.2 3.7M6.3 7.7A17 17 0 0 0 2 12s4 7 10 7a9.5 9.5 0 0 0 4-.9"/></symbol>
 <symbol id="mascot" viewBox="0 0 200 200">
  <path d="M38 76L50 16L96 52Z" fill="#ff8fb8"/><path d="M162 76L150 16L104 52Z" fill="#ff8fb8"/>
  <path d="M52 62L56 34L78 52Z" fill="#ffd0e2"/><path d="M148 62L144 34L122 52Z" fill="#ffd0e2"/>
  <circle cx="100" cy="112" r="80" fill="#ff8fb8"/>
  <ellipse cx="100" cy="120" rx="66" ry="58" fill="#fff1ea"/>
  <path d="M32 112Q34 40 100 38Q166 40 168 112Q152 78 130 84Q114 62 100 84Q86 62 70 84Q48 78 32 112Z" fill="#ff8fb8"/>
  <path d="M70 52Q86 44 104 48" stroke="#ffc2da" stroke-width="5" fill="none" stroke-linecap="round"/>
  <ellipse cx="74" cy="124" rx="11" ry="14" fill="#3b2a5a"/><ellipse cx="126" cy="124" rx="11" ry="14" fill="#3b2a5a"/>
  <circle cx="70" cy="118" r="4.8" fill="#fff"/><circle cx="79" cy="130" r="2.2" fill="#fff"/>
  <circle cx="122" cy="118" r="4.8" fill="#fff"/><circle cx="131" cy="130" r="2.2" fill="#fff"/>
  <ellipse cx="54" cy="140" rx="10" ry="5.5" fill="#ff8fae" opacity=".65"/><ellipse cx="146" cy="140" rx="10" ry="5.5" fill="#ff8fae" opacity=".65"/>
  <path d="M91 142Q96 149 100 143Q104 149 109 142" stroke="#b8456b" stroke-width="3" fill="none" stroke-linecap="round" stroke-linejoin="round"/>
  <g transform="translate(146 56) rotate(14)"><path d="M0 0L-22-12Q-27 0-22 12Z" fill="#7cc4ff"/><path d="M0 0L22-12Q27 0 22 12Z" fill="#5aaef5"/><circle r="6" fill="#fff"/></g>
  <path d="M26 44l3 8 8 3-8 3-3 8-3-8-8-3 8-3z" fill="#fff"/><path d="M176 112l2 6 6 2-6 2-2 6-2-6-6-2 6-2z" fill="#ffe27a"/>
 </symbol>
</defs></svg>

<div id="bg"><i class="b b1"></i><i class="b b2"></i><i class="b b3"></i><i class="b b4"></i></div>

<div class="top">
  <div class="brand g"><svg><use href="#mascot"/></svg><span>__NAME__</span></div>
  <button id="tab" class="g" aria-label="Open links"><svg class="ic"><use href="#i-link"/></svg><span id="tabt">Links</span></button>
</div>

<section class="hero">
  <div class="orb g"><svg><use href="#mascot"/></svg></div>
  <h1 id="ttl">__NAME__</h1>
  <p class="tag">tiny &middot; fast &middot; cute &#10022;</p>
  <div class="chips">
    <div class="chip g"><i class="dot"></i>Online</div>
    <div class="chip g"><svg class="ic" style="width:16px;height:16px"><use href="#i-bolt"/></svg><span id="ping">--</span></div>
    <div class="chip g"><svg class="ic" style="width:16px;height:16px"><use href="#i-wifi"/></svg>WS <small>ready</small></div>
  </div>
</section>

<button class="cta g" id="cta"><svg class="ic"><use href="#i-link"/></svg>Get my links</button>

<div id="boot"><svg><use href="#mascot"/></svg><b>__NAME__</b><div class="bar g"><span id="bb"></span></div></div>

<div id="scrim"></div>
<aside id="drawer" class="g" aria-hidden="true">
  <div class="grab"></div>
  <div class="dh"><h2>Your links</h2><button id="x" class="g" aria-label="Close"><svg class="ic"><use href="#i-x"/></svg></button></div>
  <p class="dp">Hidden for safety. Tap below to reveal them.</p>
  <div id="gate">
    <input id="key" type="password" placeholder="access key" autocomplete="off" style="display:none">
    <button id="open" class="btn"><svg class="ic"><use href="#i-eye"/></svg><span>Reveal links</span></button>
    <div id="err"></div>
  </div>
  <div id="links">
    <div class="card"><h3>VLESS WS &middot; TLS<s>SECURE</s></h3><p id="tlsp"></p>
      <textarea id="tls" readonly></textarea>
      <button class="btn sm" data-copy="tls"><svg class="ic"><use href="#i-copy"/></svg><span>Copy</span></button></div>
    <div class="note" id="gnote"></div>
    <div class="card alt" id="plaincard"><h3>VLESS WS &middot; Non-TLS<s>PLAIN</s></h3><p id="plainp"></p>
      <textarea id="plain" readonly></textarea>
      <button class="btn sm" data-copy="plain"><svg class="ic"><use href="#i-copy"/></svg><span>Copy</span></button>
      <div class="note" id="note"></div></div>
    <button class="hide" id="hide">Hide links</button>
  </div>
</aside>

<script>
var LOCK=__LOCK__,SLIDES=__SLIDES__,$=function(s){return document.querySelector(s)};
var drawer=$('#drawer'),scrim=$('#scrim'),tab=$('#tab'),tabt=$('#tabt');

/* boot */
(function(){var p=0,bb=$('#bb'),boot=$('#boot');
  var iv=setInterval(function(){p+=Math.ceil(Math.random()*10)+4;if(p>=100){p=100;clearInterval(iv);setTimeout(function(){boot.classList.add('off')},250)}bb.style.width=p+'%'},70)})();

/* optional photo backdrop (only if you add an "images" folder) */
(function(){var n=SLIDES.length,bg=$('#bg'),i=0;if(!n)return;
  function show(){var d=document.createElement('div'),old=bg.querySelectorAll('.im.on');d.className='im';
    d.style.backgroundImage='url("'+SLIDES[i].src+'")';bg.appendChild(d);
    requestAnimationFrame(function(){requestAnimationFrame(function(){d.classList.add('on');
      for(var k=0;k<old.length;k++)old[k].classList.remove('on');
      setTimeout(function(){for(var k=0;k<old.length;k++)old[k].remove()},1300)})});
    i=(i+1)%n}
  show();if(n>1)setInterval(show,6000)})();

/* sheet */
function openD(){drawer.classList.add('open');scrim.classList.add('on');drawer.setAttribute('aria-hidden','false')}
function closeD(){drawer.classList.remove('open');scrim.classList.remove('on');drawer.setAttribute('aria-hidden','true')}
tab.onclick=$('#cta').onclick=function(){drawer.classList.contains('open')?closeD():openD()};
$('#x').onclick=closeD;scrim.onclick=closeD;
document.addEventListener('keydown',function(e){if(e.key==='Escape')closeD()});
if(LOCK)$('#key').style.display='block';

function hideLinks(){$('#links').classList.remove('show');$('#gate').style.display='block';
  $('#tls').value='';$('#plain').value='';$('#err').textContent=''}
$('#hide').onclick=hideLinks;

$('#open').onclick=function(){
  var b=$('#open'),lab=b.querySelector('span'),err=$('#err');
  err.textContent='';b.disabled=true;lab.textContent='Opening...';
  var url='/api/links';if(LOCK)url+='?k='+encodeURIComponent($('#key').value.trim());
  fetch(url,{cache:'no-store'}).then(function(r){if(!r.ok)throw new Error(r.status);return r.json()}).then(function(d){
    $('#tls').value=d.tls;$('#plain').value=d.plain||'';
    $('#tlsp').textContent='Port '+d.tls_port;$('#plainp').textContent='Port '+d.plain_port;
    $('#plaincard').style.display=d.plain?'block':'none';
    $('#gnote').textContent=d.plain?'':(d.note||'');$('#note').textContent='';
    $('#gate').style.display='none';$('#links').classList.add('show');
  }).catch(function(){err.textContent='Oops, wrong key'}).then(function(){b.disabled=false;lab.textContent='Reveal links'});
};

function done(btn){var s=btn.querySelector('span'),t=s.textContent;s.textContent='Copied \u2713';setTimeout(function(){s.textContent=t},1500)}
document.querySelectorAll('[data-copy]').forEach(function(btn){btn.onclick=function(){
  var el=document.getElementById(btn.getAttribute('data-copy'));
  function fb(){el.focus();el.select();el.setSelectionRange(0,99999);try{document.execCommand('copy')}catch(e){}done(btn)}
  if(navigator.clipboard&&window.isSecureContext){navigator.clipboard.writeText(el.value).then(function(){done(btn)},fb)}else{fb()}}});

/* ping */
(function(){function p(){var t=performance.now();
  fetch('/health',{cache:'no-store'}).then(function(){$('#ping').textContent=Math.round(performance.now()-t)+' ms'}).catch(function(){$('#ping').textContent='--'})}
  p();setInterval(function(){if(!document.hidden)p()},15000)})();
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
