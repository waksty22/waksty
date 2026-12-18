import {createLiveAudioActivityGate} from "./live-audio-vad.js";

const start = field("start-stream"), stop = field("stop-stream");
const status = field("stream-status"), share = field("share-photo");
const consent = field("stream-consent");
let current, photo, capture;

function closeMedia(owner) {
  owner.mic?.getTracks().forEach(track => track.stop());
  owner.worklet?.disconnect();
  owner.context?.close().catch(()=>{});
}
function finish(message) {
  const active = current;
  if (!active) return;
  current = photo = null;
  clearTimeout(active.timer);
  active.socket?.close();
  closeMedia(active);
  consent.checked = start.disabled = false;
  field("stream-teach").checked = false;
  stop.disabled = share.disabled = true;
  status.textContent = message;
}
stop.onclick = () => finish("Conversation arrêtée.");
consent.onchange = () => { if (!consent.checked) stop.click(); };
window.addEventListener("camera-stop", () => { photo = null; });
share.onclick = () => {
  const active = current, version = generation;
  if (!active || !stream || !camera.videoWidth) {
    status.textContent = "Ouvre d’abord la caméra.";
    return;
  }
  const canvas = document.createElement("canvas");
  const scale = Math.min(1,480/Math.max(camera.videoWidth,camera.videoHeight));
  canvas.width = Math.round(camera.videoWidth*scale);
  canvas.height = Math.round(camera.videoHeight*scale);
  canvas.getContext("2d").drawImage(camera,0,0,canvas.width,canvas.height);
  const thumbnail = document.createElement("canvas");
  const shrink = Math.min(1,96/Math.max(canvas.width,canvas.height));
  thumbnail.width = Math.max(8,Math.round(canvas.width*shrink));
  thumbnail.height = Math.max(8,Math.round(canvas.height*shrink));
  const small = thumbnail.getContext("2d");
  small.drawImage(canvas,0,0,thumbnail.width,thumbnail.height);
  const bytes = small.getImageData(0,0,thumbnail.width,thumbnail.height).data;
  const anchor = new Uint8Array(bytes.length + 2);
  anchor.set([thumbnail.width,thumbnail.height]);
  anchor.set(bytes,2);
  canvas.toBlob(blob => {
    if (active !== current || generation !== version) return;
    photo = blob && blob.size <= 150000 ? {blob, anchor} : null;
    status.textContent = photo ? "Photo prête pour ta prochaine phrase." : "Photo indisponible.";
  }, "image/jpeg", 0.75);
};

async function microphone(owner, processor) {
  const ctx = owner.context = new AudioContext();
  await ctx.resume();
  await ctx.audioWorklet.addModule("/recipe/live/worklet.js");
  if (owner !== current && owner !== capture) return;
  const mic = await navigator.mediaDevices.getUserMedia({audio:{channelCount:1, echoCancellation:true}});
  if (owner !== current && owner !== capture) {
    mic.getTracks().forEach(track => track.stop());
    return;
  }
  owner.mic = mic;
  const node = owner.worklet = new AudioWorkletNode(ctx,processor,{channelCount:1});
  ctx.createMediaStreamSource(mic).connect(node).connect(ctx.destination);
  return node;
}

function play(owner, bytes) {
  const ctx = owner.context;
  const pcm = new Int16Array(bytes);
  const buffer = ctx.createBuffer(1,pcm.length,24000);
  const samples = buffer.getChannelData(0);
  for (let i=0;i<pcm.length;i++) samples[i] = pcm[i]/32768;
  const source = ctx.createBufferSource();
  source.buffer = buffer;
  source.connect(ctx.destination);
  const time = Math.max(ctx.currentTime+0.008,owner.end);
  if (owner.first === null) {
    owner.first = Math.round(performance.now()-owner.speechEnd + 1000*(time-ctx.currentTime));
  }
  source.start(time);
  owner.end = time + buffer.duration;
}

start.onclick = async () => {
  if (current || capture || localSession || !consent.checked || !field("token").value.trim()) {
    status.textContent = "Termine les autres captures et confirme l’envoi à Gemini.";
    return;
  }
  stopSpeech();
  clearDictation();
  resetLive();
  const active = current = {end:0};
  start.disabled = true;
  stop.disabled = false;
  status.textContent = "Ouverture du micro…";
  try {
    const node = await microphone(active,"conversation-capture");
    if (!node) return;
    const ctx = active.context;
    const ws = active.socket = new WebSocket((location.protocol === "https:"?"wss://":"ws://")+location.host+"/recipe/live/session");
    ws.binaryType = "arraybuffer";
    let ready = false, size = 0, gate, last = false, preroll = [];
    ws.onopen = () => {
      if (current === active) ws.send(JSON.stringify({token:field("token").value.trim(),consent:true}));
    };
    ws.onmessage = event => {
      if (active !== current) return;
      if (event.data instanceof ArrayBuffer) {
        status.textContent = "Chappie te répond…";
        play(active,event.data);
        return;
      }
      const msg = JSON.parse(event.data);
      if (msg.type === "ready") {
        gate = createLiveAudioActivityGate({hangoverMs:500});
        active.timer = setTimeout(()=>{
          if (current !== active) return;
          ready = true;
          share.disabled = false;
          status.textContent = "Je t’écoute · " + msg.remaining + " tour(s) disponible(s)";
        }, Math.max(0,1000*(active.end-ctx.currentTime)+100));
      } else if (msg.type === "complete") {
        last = !msg.remaining;
        const m = msg.metrics;
        field("timings").textContent = [
          "Parole détectée " + active.duration, "contexte " + m.context_ms,
          "ouverture fournisseur " + m.connect_ms, "fin d’envoi au premier PCM " + m.first_pcm_ms,
          "stockage " + (m.storage_ms ?? "—"),
          "fin de parole à la lecture programmée " + active.first
        ].join(" · ") + " (ms). Ces durées se chevauchent. Sortie audible à vérifier.";
        field("result").textContent = msg.visual_learned ? "Nom et contour retenus ensemble." : msg.learned ? "Tes mots sont retenus. Aucun contour ajouté." : msg.saved ? "" : "Transcription incomplète. Échange non enregistré.";
        loadHistory().catch(()=>field("result").textContent="Historique indisponible.");
      }
    };
    ws.onclose = () => {
      if (current !== active) return;
      ready = false;
      clearTimeout(active.timer);
      active.mic.getTracks().forEach(track=>track.stop());
      active.timer = setTimeout(()=>{
        if (current === active) finish(last ? "Plafond atteint. Tu peux continuer par écrit." : "Session terminée ou indisponible. Vérifie la connexion et les crédits.");
      },Math.max(0,1000*(active.end-ctx.currentTime)+100));
    };
    node.port.onmessage = ({data}) => {
      if (!ready || current !== active || ws.readyState !== WebSocket.OPEN) return;
      const frame = downsamplePCM(data,ctx.sampleRate);
      const now = performance.now();
      const state = gate(data,now);
      const silence = state === "silence";
      if (state === "speech") active.speechEnd = now;
      if (!size) {
        if (silence) {
          preroll = [...preroll.slice(-1),frame];
          return;
        }
        active.began = now;
        share.disabled = true;
        const taught = field("stream-teach").checked;
        field("stream-teach").checked = false;
        ws.send(taught ? (photo ? "teach-with-photo" : "teach") : (photo ? "start-with-photo" : "start"));
        if (photo) {
          ws.send(photo.blob);
          if (taught) ws.send(photo.anchor);
        }
        photo = null;
        for (const chunk of preroll) { ws.send(chunk); size += chunk.byteLength; }
        preroll = [];
        status.textContent = "Je t’écoute…";
      }
      if (!silence || size < 3200) {
        const chunk = frame.slice(0,192000-size);
        ws.send(chunk);
        size += chunk.byteLength;
        if (size < 192000) return;
      }
      active.first = null;
      active.duration = Math.round(active.speechEnd-active.began);
      ws.send("end");
      status.textContent = "Chappie réfléchit…";
      ready = false;
      size = 0;
    };
  } catch {
    if (active === current) finish("Micro indisponible. Vérifie les permissions et la connexion sécurisée.");
  }
};
function suspend() {
  finish("Micro arrêté.");
  cancelCapture();
}
field("voice").addEventListener("toggle",()=>{
  if (!field("voice").open) finish("Micro arrêté.");
});
window.addEventListener("pagehide",suspend);
window.addEventListener("recipe-stop",suspend);
document.addEventListener("visibilitychange",()=>{ if (document.hidden) suspend(); });

const profiles = new Map();
const notice = field("identity-status");
const mode = field("modality");
const participant = field("participant"), supervisor = field("supervisor");
function cancelCapture() {
  const owner = capture;
  if (!owner) return;
  capture = null;
  owner.controller.abort();
  clearTimeout(owner.timer);
  owner.reject?.(new Error());
  closeMedia(owner);
  mode.disabled = false;
}
function faceFrame() {
  if (!stream || !camera.videoWidth) throw new Error();
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 240;
  const g = canvas.getContext("2d");
  const w = camera.videoWidth, h = camera.videoHeight, n = Math.min(w,h);
  g.drawImage(camera,(w-n)/2,(h-n)/2,n,n,0,0,240,240);
  const rgba = g.getImageData(0,0,240,240).data;
  return Uint8Array.from({length:240*240},(_,i)=>
    (rgba[4*i]*3+rgba[4*i+1]*6+rgba[4*i+2])/10);
}
async function voiceFrame(owner) {
  const node = await microphone(owner,"recipe-capture");
  if (!node) throw new Error();
  notice.textContent = "Prononce ta phrase maintenant (2,5 s).";
  return new Promise((resolve,reject)=>{
    owner.reject = reject;
    node.port.onmessage = ({data})=>resolve(downsamplePCM(data.captured,data.rate));
    owner.timer = setTimeout(()=>node.port.postMessage("stop"),2500);
  });
}
async function identityRequest(kind,action,owner,body) {
  const revoke = action==="revoke";
  const request = fetch("/recipe/identity/"+kind+"/"+action,{
    method:"POST", credentials:"omit", body, signal:owner?.controller.signal, keepalive:revoke,
    headers:{...auth(),"Content-Type":"application/octet-stream","X-Profile":profiles.get(kind)||"",
      "X-Participant":participant.checked?"yes":"no","X-Supervisor":supervisor.checked?"yes":"no"}
  });
  const result = await request;
  if (!result.ok) throw new Error();
  return result.json();
}
async function revoke(kind) {
  cancelCapture();
  participant.checked = supervisor.checked = false;
  if (!profiles.has(kind)) {
    notice.textContent = "Aucun profil dans cet onglet pour cette modalité.";
    return;
  }
  try {
    await identityRequest(kind,"revoke");
    profiles.delete(kind);
    notice.textContent = "Profil révoqué.";
  } catch {
    notice.textContent = "Révocation non confirmée. Réessaie. Expiration automatique après dix minutes.";
  }
}
async function compare(action) {
  const kind = mode.value;
  if (!participant.checked || !supervisor.checked || current || localSession || liveStream || liveAudio || !speechStop.disabled || capture) {
    notice.textContent = "Confirme les deux accords et arrête toute autre capture audio.";
    return;
  }
  if ((action==="enroll") === profiles.has(kind)) {
    notice.textContent = action==="enroll" ? "Révoque d’abord le profil existant." : "Enregistre d’abord ton profil.";
    return;
  }
  stopSpeech();
  const owner = capture = {controller:new AbortController()};
  mode.disabled = true;
  try {
    const sample = kind==="face" ? faceFrame() : await voiceFrame(owner);
    if (capture!==owner) return;
    owner.mic?.getTracks().forEach(track=>track.stop());
    if (action==="enroll") {
      const result = await identityRequest(kind,"reserve",owner);
      if (capture!==owner) return;
      profiles.set(kind,result.profile);
    }
    const result = await identityRequest(kind,action,owner,sample);
    if (capture!==owner) return;
    notice.textContent = {enrolled:"Profil enregistré dans cet onglet.",similar:"Ressemblance possible, identité non prouvée.",unknown:"Aucune correspondance fiable."}[result.result];
  } catch {
    if (capture!==owner) return;
    if (action==="enroll" && profiles.has(kind)) await revoke(kind);
    notice.textContent = "Capture indisponible. Vérifie le micro ou cadre un seul visage éclairé dans la caméra active.";
  } finally {
    if (capture===owner) {
      cancelCapture();
      participant.checked = supervisor.checked = false;
    }
  }
}
field("enroll").onclick = ()=>compare("enroll");
field("verify").onclick = ()=>compare("verify");
field("revoke").onclick = ()=>revoke(mode.value);
for (const box of [participant,supervisor]) box.onchange = ()=>{ if (!box.checked && capture) revoke(mode.value); };
function clearProfiles() {
  for (const kind of profiles.keys()) revoke(kind);
}
window.addEventListener("recipe-logout",clearProfiles);
window.addEventListener("pagehide",clearProfiles);
for (const id of ["live-record","speech-start","camera-read","local-start","listen-reply"]) field(id).addEventListener("click",event=>{
  if (current || capture || localSession) {
    event.stopImmediatePropagation();
    field("result").textContent = "Arrête d’abord le micro en cours.";
  }
},true);
