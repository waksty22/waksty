import {createLiveAudioActivityGate} from "./live-audio-vad.js";

const start = field("start-stream"), stop = field("stop-stream");
const status = field("stream-status");
let current, capture;
const review = field("review-phrase");
let draft = "";
function clearReview() {
  draft = "";
  review.hidden = true;
}
review.onclick = () => {
  const box = field("message");
  if (box.value.trim()) {
    field("result").textContent = "Garde ton brouillon ou vide le champ avant de reprendre la phrase.";
    return;
  }
  finish("Micro fermé pour la relecture.");
  stopCamera();
  field("assistance").checked = false;
  box.value = draft;
  clearReview();
  box.focus();
  field("result").textContent = "Vérifie la phrase avant de l’envoyer. Aucune image n’est associée.";
};
window.addEventListener("recipe-logout",clearReview);
const skip = field("skip-reply"), retry = field("retry-voice");
skip.onclick = () => {
  const active = current;
  if (!active || skip.hidden) return;
  active.skipped = true;
  skip.hidden = true;
  active.end = active.context.currentTime;
  for (const source of active.sources) source.stop();
  if (active.reading) {
    const done = active.reading.onend;
    window.speechSynthesis.cancel();
    done();
  } else if (active.resume) {
    clearTimeout(active.timer);
    active.resume();
  }
  status.textContent = "Lecture interrompue.";
};

function closeMedia(owner) {
  owner.mic?.getTracks().forEach(track => track.stop());
  owner.worklet?.disconnect();
  owner.context?.close().catch(()=>{});
}
function finish(message) {
  const active = current;
  if (!active) return;
  retry.checked = retry.disabled = false;
  current = null;
  skip.hidden = true;
  clearTimeout(active.watchdog);
  if (active.reading) window.speechSynthesis.cancel();
  clearTimeout(active.readTimeout);
  clearTimeout(active.timer);
  clearInterval(active.eyesTimer);
  active.socket?.close();
  closeMedia(active);
  start.disabled = start.hidden = false;
  stop.disabled = stop.hidden = true;
  status.textContent = message;
}
stop.onclick = () => { retry.checked = false; finish("Gemini désactivé."); };

function sendEyes(active) {
  const ws = active?.socket;
  if (active !== current || !active?.authorized || !currentView() || !stream || document.hidden ||
      !camera.videoWidth || camera.readyState < 2 || ws?.readyState !== WebSocket.OPEN ||
      ws.bufferedAmount > 64000) return;
  const canvas = document.createElement("canvas");
  const scale = Math.min(1,480/Math.max(camera.videoWidth,camera.videoHeight));
  canvas.width = Math.round(camera.videoWidth*scale);
  canvas.height = Math.round(camera.videoHeight*scale);
  canvas.getContext("2d").drawImage(camera,0,0,canvas.width,canvas.height);
  const bytes = Uint8Array.from(atob(canvas.toDataURL("image/jpeg",.7).split(",")[1]), c=>c.charCodeAt(0));
  if (bytes.length > 150000) return;
  const small = document.createElement("canvas");
  const shrink = Math.min(1,visionLimit(ws.bufferedAmount)/Math.max(canvas.width,canvas.height));
  small.width = Math.max(8,Math.round(canvas.width*shrink));
  small.height = Math.max(8,Math.round(canvas.height*shrink));
  const ctx=small.getContext("2d");
  ctx.drawImage(canvas,0,0,small.width,small.height);
  const anchor = new Uint8Array(2+small.width*small.height*4);
  anchor.set([small.width,small.height]);
  anchor.set(ctx.getImageData(0,0,small.width,small.height).data,2);
  ws.send("eyes");
  ws.send(bytes);
  ws.send(anchor);
}
window.addEventListener("camera-on",()=>{ if (current) sendEyes(current); });
window.addEventListener("camera-stop",()=>{
  if (current) { current.scenes = []; current.collect = false; }
  field("spoken-views").checked = false;
  if (current?.authorized && current.socket?.readyState === WebSocket.OPEN) current.socket.send("eyes-off");
});

async function microphone(owner, processor) {
  const ctx = owner.context = new AudioContext();
  await ctx.resume();
  await ctx.audioWorklet.addModule("/recipe/live/worklet.js");
  if (owner !== current && owner !== capture) return;
  const audio = owner.tone
    ? {channelCount:1, echoCancellation:false, noiseSuppression:false, autoGainControl:false}
    : {channelCount:1, echoCancellation:true};
  const mic = await navigator.mediaDevices.getUserMedia({audio});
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
  if (owner.skipped) return;
  skip.hidden = false;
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
    owner.output = null;
    const end = owner.speechEnd;
    source.onended = () => {
      if (current !== owner || owner.skipped || owner.speechEnd !== end || !ctx.getOutputTimestamp) return;
      const stamp = ctx.getOutputTimestamp();
      if (!(stamp.contextTime > 0 && stamp.performanceTime > 0)) return;
      const estimate = Math.round(stamp.performanceTime + 1000*(time-stamp.contextTime) - end);
      if (estimate < 0 || estimate > performance.now()-end) return;
      owner.output = estimate;
      if (owner.display) owner.display();
    };
    owner.first = Math.round(performance.now()-owner.speechEnd + 1000*(time-ctx.currentTime));
  }
  owner.sources.add(source);
  source.addEventListener("ended", () => owner.sources.delete(source), {once:true});
  source.start(time);
  owner.end = time + buffer.duration;
}

function localPlayback(active, text) {
  const voice = frenchVoice();
  if (!voice || !window.SpeechSynthesisUtterance || !text) return;
  const reading = new SpeechSynthesisUtterance(text);
  reading.voice = voice;
  reading.lang = voice.lang;
  active.reading = reading;
  skip.hidden = false;
  status.textContent = "Réponse du cerveau · lecture locale";
  const complete = () => {
    if (current !== active || active.reading !== reading) return;
    clearTimeout(active.readTimeout);
    active.reading = null;
    skip.hidden = true;
    active.afterReading?.();
    active.afterReading = null;
  };
  reading.onend = reading.onerror = complete;
  active.readTimeout = setTimeout(()=>{
    if (active.reading === reading) { window.speechSynthesis.cancel(); complete(); }
  },30000);
  try { window.speechSynthesis.speak(reading); } catch { complete(); }
}
start.onclick = () => openVoice(false);
async function openVoice(reconnected) {
  if (current || capture || localSession || !field("token").value.trim()) {
    status.textContent = "Termine les autres captures avant de démarrer Gemini.";
    return;
  }
  stopSpeech();
  clearDictation();
  resetLive();
  clearReview();
  const active = current = {end:0,sources:new Set()};
  retry.disabled = reconnected;
  // Only retry a read. Never resubmit the audio or infer a lesson from a draft.
  async function recover() {
    if (active.recovering || current !== active) return;
    active.recovering = true;
    const turn = active.pendingTurn;
    const last = lastRecipeTurn;
    const result = field("result");
    const previous = result.textContent;
    clearTimeout(active.watchdog);
    clearInterval(active.eyesTimer);
    active.mic?.getTracks().forEach(track=>track.stop());
    active.scenes = [];
    active.socket?.close();
    status.textContent = "Micro fermé. Vérification du dernier échange…";
    const valid = () => current===active && active.token===field("token").value.trim() &&
        lastRecipeTurn===last && result.textContent===previous && !document.hidden;
    for (const delay of [0,400,1200]) {
      if (delay) await new Promise(resolve=>setTimeout(resolve,delay));
      if (!valid()) break;
      const abort = new AbortController();
      const timer = setTimeout(()=>abort.abort(),1800);
      try {
        const response = await fetch("/recipe/voice-receipt/"+turn, {
          credentials:"omit", cache:"no-store", headers:auth(), signal:abort.signal
        });
        if (response.status===401) break;
        if (response.ok) {
          const receipt = await response.json();
          if (!valid() || receipt.turn_id!==turn || !receipt.reply) break;
          lastRecipeTurn = turn;
          lastTimings = {};
          field("timings").textContent = "Échange récupéré " + turn + " · durées indisponibles";
          result.textContent = "Réponse enregistrée avant la coupure. " + receipt.reply;
          finish("Réponse récupérée par écrit. Micro fermé.");
          loadHistory().catch(()=>{});
          return;
        }
      } catch {
        // A timeout or network error is not proof of a failed commit.
      } finally { clearTimeout(timer); }
    }
    if (valid()) result.textContent = "Aucun reçu confirmé. Vérifie l’historique avant de reformuler dans le chat. Aucun renvoi automatique.";
    if (current===active) finish("Conversation interrompue. Tu peux reprendre par écrit.");
  }
  const watch = (ms,message) => {
    clearTimeout(active.watchdog);
    active.watchdog = setTimeout(()=>{if(current===active) active.pendingTurn ? recover() : finish(message);},ms);
  };
  start.disabled = start.hidden = true;
  stop.disabled = stop.hidden = false;
  status.textContent = "Ouverture du micro…";
  try {
    const node = await microphone(active,"conversation-capture");
    if (!node) return;
    const ctx = active.context;
    const ws = active.socket = new WebSocket((location.protocol === "https:"?"wss://":"ws://")+location.host+"/recipe/live/session");
    ws.binaryType = "arraybuffer";
    watch(16000,"Connexion vocale sans réponse. Vérifie le réseau puis recommence.");
    let ready = false, size = 0, gate, discarding = false, last = false, preroll = [];
    active.token = field("token").value.trim();
    ws.onopen = () => {
      if (current === active) ws.send(JSON.stringify({token:active.token,consent:true,receipts:true,continuous_eyes:true,immediate:field("immediate").checked}));
    };
    ws.onmessage = event => {
      if (active !== current || active.recovering) return;
      if (event.data instanceof ArrayBuffer) {
        status.textContent = "Chappie te répond…";
        play(active,event.data);
        return;
      }
      const msg = JSON.parse(event.data);
      if (msg.type === "ready") {
        active.receipt = /^[0-9a-f]{32}$/.test(msg.turn_id) ? msg.turn_id : null;
        clearTimeout(active.watchdog);
        if (!active.authorized) {
          active.authorized = true;
          sendEyes(active);
          active.eyesTimer = setInterval(()=>sendEyes(active),1100);
        }
        gate = createLiveAudioActivityGate({hangoverMs:500});
        const resume = () => { active.timer = setTimeout(()=>{
          if (current !== active) return;
          active.resume = null;
          active.skipped = false;
          skip.hidden = true;
          ready = true;
          status.textContent = msg.remaining === null ? "Je t’écoute" : "Je t’écoute · " + msg.remaining + " tour(s) disponible(s)";
        }, Math.max(0,1000*(active.end-ctx.currentTime)+100)); };
        active.resume = resume;
        if (active.reading) active.afterReading = resume;
        else resume();
      } else if (msg.type === "input-limit") {
        active.pendingTurn = null;
        last = msg.remaining === 0;
        field("result").textContent = "Phrase coupée à six secondes. Rien enregistré. Fais une pause puis utilise une phrase plus courte.";
      } else if (msg.type === "complete") {
        if (active.recovering || (active.pendingTurn && msg.turn_id !== active.pendingTurn)) return;
        active.pendingTurn = null;
        last = msg.remaining === 0;
        lastRecipeTurn = msg.saved ? msg.turn_id : null;
        const m = msg.metrics;
        active.display = () => {
          if (msg.saved && lastRecipeTurn !== msg.turn_id) return;
          const values = {...m, speech_ms:active.duration, scheduled_ms:active.first, estimated_output_ms:active.output};
          lastTimings = Object.fromEntries(Object.entries(values).filter(([key,v]) =>
            Number.isFinite(v) && v >= 0 && !/^(?:preview_|context_)(?:non_sql|transaction|write)_ms$|^preview_read_ms$/.test(key)));
          field("timings").textContent = [
          "Échange " + msg.turn_id, "audio " + (msg.audio_reason || "vérifié"), "décision provisoire " + (m.preview_ms ?? "—"), "vision " + (m.perception_ms ?? "—"),
          "Parole détectée " + active.duration, "contexte " + m.context_ms,
          "ouverture fournisseur " + m.connect_ms, "fin d’envoi au premier PCM " + (m.first_pcm_ms ?? "—"),
          "capture au relais " + (m.capture_bridge_ms ?? "—"),
          "dernière transcription reçue " + (m.transcription_ms ?? "—"),
          "consigne au premier PCM fournisseur " + (m.provider_pcm_ms ?? "—"),
          "analyse des intentions " + (m.decision_language_ms ?? "—"),
          "inférence sur règles et ordre " + (m.decision_inference_ms ?? "—"),
          "lecture SQL contexte " + (m.context_read_ms ?? "—"),
          "décision finale hors SQL " + (m.decision_non_sql_ms ?? "—"),
          "lecture SQL " + (m.decision_read_ms ?? "—"), "écriture SQL " + (m.decision_write_ms ?? "—"),
          "transaction " + (m.decision_transaction_ms ?? "—"),
          "fin d’envoi à la réponse complète " + (m.completion_ms ?? "—"),
          "total final " + (m.storage_ms ?? "—"),
          "fin de parole à la sortie estimée " + (active.output ?? "—"),
          "fin de parole à la lecture programmée " + (active.first ?? "—")
        ].join(" · ") + " (ms). Ces durées se chevauchent. Sortie audible à vérifier.";
        };
        active.display();
        visionReport(msg.vision);
        if (msg.saved && msg.spoken === false && msg.local_reply) localPlayback(active, msg.local_reply);
        field("result").textContent = msg.visual_learned ? "Nom et contour retenus ensemble." : msg.learned ? "Tes mots sont retenus. Aucun contour ajouté." : msg.saved ? (msg.spoken === false ? "La réponse de Chappie est disponible par écrit." : "") : "Transcription incomplète. Échange non enregistré.";
        clearReview();
        if (!msg.saved) {
          field("result").textContent = ({
            brain_declined:msg.local_reply || "Demande à préciser. Aucun enregistrement.",
            provider_ended:"Liaison vocale interrompue. Rien enregistré. Relis le brouillon ou reprends la parole.",
            missing_input:"Aucune parole transcrite. Vérifie le micro et refais une phrase courte.",
            incomplete_input:"Phrase incomplète. Rien enregistré.",
            unconfirmed_input:"Fin de parole non confirmée. Rien enregistré."
          })[msg.audio_reason] || "Aucune réponse confirmée. Rien enregistré.";
          if (msg.review_draft) {
            draft = msg.review_draft;
            review.hidden = false;
          }
        } else {
          if (!msg.spoken && msg.local_reply) field("result").textContent += " " + msg.local_reply;
          loadHistory().catch(()=>{
            if (current === active && lastRecipeTurn === msg.turn_id)
              field("result").textContent = (msg.local_reply || "") + " Historique indisponible.";
          });
        }
      }
    };
    ws.onclose = event => {
      if (current !== active) return;
      if (active.pendingTurn) { recover(); return; }
      const idle = ready && !size && !discarding && !last;
      ready = false;
      clearTimeout(active.watchdog);
      clearTimeout(active.timer);
      clearInterval(active.eyesTimer);
      active.mic.getTracks().forEach(track=>track.stop());
      if (event.code===1006 && idle && !stream && !reconnected && retry.checked && !document.hidden) {
        closeMedia(active);
        status.textContent = "Coupure réseau entre deux tours. Reconnexion du micro…";
        active.timer = setTimeout(()=>{
          if (current!==active) return;
          const again = retry.checked && !stream && !document.hidden && navigator.onLine;
          retry.checked = false;
          finish("Session interrompue. Vérifie la connexion.");
          if (again) openVoice(true);
        },1200);
        return;
      }
      active.resume = null;
      const closed = () => { active.timer = setTimeout(()=>{
        if (current !== active) return;
        finish(event.code === 1013 ? "Une autre session vocale est active. Termine-la puis réessaie." :
          last ? "Plafond atteint. Tu peux continuer par écrit." :
          "Session terminée ou indisponible. Vérifie l’historique avant de reprendre, puis la connexion et les crédits.");
      },Math.max(0,1000*(active.end-ctx.currentTime)+100)); };
      active.resume = closed;
      if (active.reading) active.afterReading = closed;
      else closed();
    };
    node.port.onmessage = ({data}) => {
      if (!ready || current !== active || ws.readyState !== WebSocket.OPEN) return;
      const frame = downsamplePCM(data,ctx.sampleRate);
      const now = performance.now();
      const state = gate(data,now);
      const silence = state === "silence";
      if (discarding) {
        if (silence) discarding = false;
        return;
      }
      if (state === "speech") active.speechEnd = now;
      if (!size) {
        if (silence) {
          preroll = [...preroll.slice(-1),frame];
          return;
        }
        clearReview();
        active.began = now;
        active.pendingTurn = active.receipt;
        // Keep the explicit multi-view consent; capture more frequently during short lessons.
        active.collect = field("spoken-views").checked && !!stream;
        field("spoken-views").checked = false;
        active.scenes = [];
        active.nextScene = 0;
        ws.send(active.collect ? "start-views" : "start");
        for (const chunk of preroll) { ws.send(chunk); size += chunk.byteLength; }
        preroll = [];
        status.textContent = "Je t’écoute…";
      }
      if (state === "speech" && stream && now >= active.nextScene) {
        const view = cameraPixels();
        if (view) {
          if (!active.collect) active.scenes = [];
          if (active.scenes.length === 3) active.scenes.splice(1,1);
          active.scenes.push({view, at:now});
        }
        active.nextScene = now + (active.collect ? 350 : 280);
      }
      if (!silence || size < 3200) {
        const chunk = frame.slice(0,192000-size);
        ws.send(chunk);
        size += chunk.byteLength;
        if (size < 192000) return;
        if (state === "speech") {
          active.scenes = [];
          ws.send("input-limit");
          watch(18000,"Pas de reprise après la coupure de la phrase. Vérifie la connexion.");
          ready = false;
          discarding = true;
          size = 0;
          return;
        }
      }
      active.first = active.output = active.display = null;
      active.duration = Math.round(active.speechEnd-active.began);
      if (stream && currentView() && active.scenes.length &&
          now-active.scenes.at(-1).at < 1600 && ws.bufferedAmount < 64000) {
        for (const {view} of active.scenes) {
          ws.send("local-view");
          ws.send(view);
        }
      } else if (stream) {
        ws.send("local-missing");
      }
      active.scenes = [];
      ws.send("end");
      watch(42000,"Réponse vocale interrompue. Vérifie l’historique avant de reprendre.");
      status.textContent = "Chappie réfléchit…";
      ready = false;
      size = 0;
    };
  } catch {
    if (active === current) finish("Micro indisponible. Vérifie les permissions et la connexion sécurisée.");
  }
};
function suspend() {
  clearReview();
  finish("Micro arrêté.");
  cancelCapture();
}
window.addEventListener("pagehide",suspend);
window.addEventListener("recipe-stop",suspend);
document.addEventListener("visibilitychange",()=>{ if (document.hidden) suspend(); });

const profileSlot = field("profile-slot");
const selectedProfile = () => mode.value + ":" + profileSlot.value;
const profiles = new Map();
const aliases = new Map();
const alias = field("alias");
const toneNotice = field("tone-status");
const toneConsent = field("tone-consent");
function forgetLocal(kind) {
  profiles.delete(kind);
  aliases.delete(kind);
  if (selectedProfile() === kind) {
    alias.value = "";
    alias.disabled = false;
  }
}
const threeFace = field("three-face");
threeFace.onchange = ()=>{ if(capture?.privateTrial) cancelCapture(); };
function clearPrivate() {
  threeFace.checked = false;
  field("joint-consent").checked = false;
  field("three-face-choice").hidden = mode.value !== "face";
  field("profile-pass").value = "";
  field("retention").checked = false;
}
function selectProfile() {
  clearPrivate();
  alias.value = aliases.get(selectedProfile()) || "";
  alias.disabled = profiles.has(selectedProfile());
  participant.checked = supervisor.checked = false;
  notice.textContent = "";
}
const notice = field("identity-status");
const mode = field("modality");
const participant = field("participant"), supervisor = field("supervisor");
function cancelCapture(finished = false) {
  const owner = capture;
  if (!owner) return;
  capture = null;
  if(owner.privateTrial) {
    if (!finished) notice.textContent = owner.submitted ?
      "Capture interrompue après envoi. Vérifie le profil et révoque-le si nécessaire." :
      "Capture annulée. Aucune prise transmise.";
    clearPrivate();
    participant.checked = supervisor.checked = false;
  }
  owner.controller.abort();
  clearTimeout(owner.deadline);
  clearTimeout(owner.timer);
  owner.reject?.(new Error());
  closeMedia(owner);
  profileSlot.disabled = mode.disabled = false;
  if (owner.tone) {
    field("tone-stop").disabled = true;
    toneConsent.checked = false;
    if (!owner.done) toneNotice.textContent = "Capture interrompue. Vérifie le résultat avant de réessayer.";
  } else {
    alias.disabled = profiles.has(selectedProfile());
  }
}
function faceFrame() {
  if (!stream || !currentView() || !camera.videoWidth) throw new Error();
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
  const request = fetch("/recipe/identity/"+kind.split(":")[0]+"/"+action,{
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
  aliases.delete(kind);
  if (selectedProfile() === kind) alias.value = "";
  if (!profiles.has(kind)) {
    notice.textContent = "Aucun profil dans cet onglet pour cette modalité.";
    return;
  }
  try {
    await identityRequest(kind,"revoke");
    forgetLocal(kind);
    if (kind === selectedProfile()) notice.textContent = "Profil révoqué.";
  } catch {
    notice.textContent = "Révocation non confirmée. Réessaie. Expiration automatique après dix minutes.";
  }
}
async function privateRequest(kind,action,owner,ticket,body) {
  const response = await fetch("/recipe/volunteers/"+kind.replace(":","/")+"/"+action,{
    method:"POST", credentials:"omit", cache:"no-store", body, signal:owner?.controller.signal,
    headers:{...auth(),"X-Joint-Consent":owner?.pair && field("joint-consent").checked?"yes":"no","X-Three-Views":owner?.batch?"yes":"no","X-Ticket":ticket||"","X-Retention":field("retention").checked?"yes":"no",
      "X-Participant":participant.checked?"yes":"no","X-Supervisor":supervisor.checked?"yes":"no"}
  });
  if (!response.ok) throw new Error();
  return response.json();
}
async function privateTrial(action, pair=false) {
  if (pair && (!field("joint-consent").checked || !currentView())) {
    notice.textContent = "Active la caméra et confirme l’accord conjoint avant cette comparaison.";
    return;
  }
  const kind = pair ? "pair:"+profileSlot.value : selectedProfile(), pass = field("profile-pass"), name = alias.value.trim();
  if (action==="revoke") {
    if (!confirm("Effacer définitivement le profil local "+profileSlot.value+" ("+mode.selectedOptions[0].text+") ?")) return;
    if (capture?.privateTrial) cancelCapture();
    clearPrivate();
    participant.checked = supervisor.checked = false;
    try {
      await privateRequest(kind,"revoke");
      notice.textContent = "Profil local révoqué.";
      if (kind===selectedProfile()) alias.value = "";
    } catch { notice.textContent = "Révocation non confirmée. Réessaie."; }
    return;
  }
  if (!participant.checked || !supervisor.checked || !field("retention").checked ||
      pass.value.trim().length<16 || (action==="enroll" && (!name || alias.disabled))) {
    notice.textContent = "Vérifie les trois accords, la phrase et, à la création, le pseudonyme libre.";
    return;
  }
  if (current || localSession || liveStream || liveAudio || !speechStop.disabled || capture) {
    notice.textContent = "Termine les autres captures avant cet essai.";
    return;
  }
  const owner = capture = {controller:new AbortController(),privateTrial:true,pair,
    batch:action==="enroll" && kind.startsWith("face:") && threeFace.checked};
  profileSlot.disabled = mode.disabled = alias.disabled = true;
  owner.deadline = setTimeout(()=>{if(capture===owner) {
    cancelCapture(); notice.textContent = "Délai dépassé. Vérifie le profil avant de recommencer.";
  }},20000);
  try {
    notice.textContent = "Préparation de la capture privée…";
    const {ticket} = await privateRequest(kind,"reserve",owner);
    if (capture!==owner) return;
    const frames = [];
    for (let i=0;i<(pair?2:owner.batch?3:1);i++) {
      if (i && owner.batch) {
        notice.textContent = i===1 ? "Première vue prise. Tourne légèrement à gauche (2 s)." :
          "Deuxième vue prise. Tourne légèrement à droite (2 s).";
        await new Promise((resolve,reject)=>{
          owner.reject=reject;
          owner.timer=setTimeout(resolve,2000);
        });
      }
      if (capture!==owner || !participant.checked || !supervisor.checked ||
          !field("retention").checked || (owner.batch && !threeFace.checked)) return;
      const sample = (pair ? i===1 : kind.startsWith("face:")) ? faceFrame() : await voiceFrame(owner);
      if (capture!==owner) return;
      owner.mic?.getTracks().forEach(track=>track.stop());
      const bytes = new Uint8Array(sample.buffer || sample, sample.byteOffset || 0, sample.byteLength);
      let binary = "";
      for(let j=0;j<bytes.length;j+=4096) binary += String.fromCharCode(...bytes.subarray(j,j+4096));
      bytes.fill(0);
      const encoded = btoa(binary);
      if (owner.batch && frames.includes(encoded)) {
        notice.textContent = "Deux vues identiques. Rien envoyé au coffre. Vérifie que l’image bouge et change de pose à chaque indication.";
        return;
      }
      frames.push(encoded);
    }
    const body = JSON.stringify(pair ? {phrase:pass.value,voice:frames[0],face:frames[1]} :
      {phrase:pass.value,alias:name,sample:frames[0],
      ...(owner.batch ? {extra:frames.slice(1)} : {})});
    pass.value = "";
    owner.submitted = true;
    const data = await privateRequest(kind,action,owner,ticket,body);
    if (capture!==owner) return;
    notice.textContent = {enrolled:owner.batch?"Trois vues chiffrées sur ce PC.":"Profil chiffré sur ce PC.",added:"Nouvel exemple ajouté au profil.",
      similar:"Ressemblance possible avec "+data.alias+". Identité non prouvée.",
      unknown:"Aucune correspondance fiable.",uncertain:"Résultat ambigu. Aucune identité attribuée."}[data.result];
  } catch {
    if(capture===owner) notice.textContent = "Essai non confirmé. Vérifie la capture, la phrase et le numéro. Un profil existant ne peut pas être écrasé.";
  } finally { if(capture===owner) cancelCapture(true); }
}
for(const [id,action] of Object.entries({save:"enroll",append:"append",check:"verify",delete:"revoke"})) {
  field(id+"-profile").onclick = ()=>privateTrial(action);
}
field("pair-profile").onclick = ()=>privateTrial("verify", true);
field("joint-consent").onchange = ()=>{ if(capture?.pair) cancelCapture(); };
field("retention").onchange = ()=>{ if(capture?.privateTrial) cancelCapture(); };
async function compare(action) {
  const kind = selectedProfile();
  if (!participant.checked || !supervisor.checked || current || localSession || liveStream || liveAudio || !speechStop.disabled || capture) {
    notice.textContent = "Confirme les deux accords et arrête toute autre capture audio.";
    return;
  }
  if ((action==="enroll") === profiles.has(kind)) {
    notice.textContent = action==="enroll" ? "Révoque d’abord le profil existant." : "Enregistre d’abord ton profil.";
    return;
  }
  stopSpeech();
  const pseudonym = alias.value.trim();
  alias.disabled = true;
  const owner = capture = {controller:new AbortController()};
  profileSlot.disabled = mode.disabled = true;
  try {
    const sample = kind.startsWith("face:") ? faceFrame() : await voiceFrame(owner);
    if (capture!==owner) return;
    owner.mic?.getTracks().forEach(track=>track.stop());
    if (action==="enroll") {
      const result = await identityRequest(kind,"reserve",owner);
      if (capture!==owner) return;
      profiles.set(kind,result.profile);
      setTimeout(() => {
        if (profiles.get(kind) === result.profile) {
          forgetLocal(kind);
          notice.textContent = "Profil temporaire expiré.";
        }
      }, 600000);
    }
    const result = await identityRequest(kind,action,owner,sample);
    if (capture!==owner) return;
    if (action === "enroll" && result.result === "enrolled" && pseudonym) aliases.set(kind,pseudonym);
    const who = aliases.get(kind);
    notice.textContent = {enrolled:"Profil enregistré dans cet onglet.",similar:"Ressemblance possible, identité non prouvée.",unknown:"Aucune correspondance fiable.",uncertain:"Ressemblance incertaine. Aucune identité attribuée."}[result.result];
    if (result.result === "similar" && who) notice.textContent += " Profil comparé · " + who;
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
profileSlot.onchange = mode.onchange = selectProfile;
field("enroll").onclick = ()=>compare("enroll");
field("verify").onclick = ()=>compare("verify");
field("revoke").onclick = ()=>revoke(selectedProfile());
for (const box of [participant,supervisor]) box.onchange = ()=>{ if (!box.checked && capture) capture.privateTrial ? cancelCapture() : revoke(selectedProfile()); };
function clearProfiles() {
  clearPrivate();
  cancelCapture();
  alias.value = "";
  notice.textContent = "";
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

async function listenTone(teaching) {
  const eventMode = field("event-mode").checked;
  const name = field("tone-name").value.trim();
  if (!toneConsent.checked || (teaching && !name)) {
    toneNotice.textContent = "Donne ton accord et, pour apprendre, indique un nom.";
    return;
  }
  if (current || localSession || liveStream || liveAudio || !speechStop.disabled || capture) {
    toneNotice.textContent = "Termine les autres captures avant cet essai.";
    return;
  }
  stopSpeech();
  const owner = capture = {tone:true, controller:new AbortController()};
  owner.deadline = setTimeout(() => { if (capture === owner) cancelCapture(); }, 12000);
  field("tone-stop").disabled = false;
  try {
    const node = await microphone(owner,"recipe-capture");
    if (capture !== owner || !node) return;
    toneNotice.textContent = "Écoute en cours…";
    const pcm = await new Promise((resolve,reject) => {
      owner.reject = reject;
      node.port.onmessage = ({data}) => {
        const buffer = data.captured.subarray(-Math.floor(data.rate * 0.9));
        const samples = eventMode ? buffer : steadyWindow(buffer, data.rate);
        resolve(downsamplePCM(samples, data.rate));
      };
      owner.timer = setTimeout(()=>node.port.postMessage("stop"),850);
    });
    if (capture !== owner || !toneConsent.checked) return;
    owner.mic.getTracks().forEach(track=>track.stop());
    const headers = {...auth(), "Content-Type":"application/octet-stream","X-Recipe-Consent":"yes"};
    if (eventMode) headers["X-Recipe-Sound"] = "event";
    if (teaching) headers["X-Recipe-Tone"] = encodeURIComponent(name);
    const response = await fetch("/recipe/tones/" + (teaching ? "teach" : "recognize"), {
      headers, method:"POST", credentials:"omit", body:pcm, signal:owner.controller.signal
    });
    const data = await response.json();
    if (capture !== owner) return;
    if (!response.ok) {
      toneNotice.textContent = response.status === 409 ? "Un autre nom existe pour ce son." :
        "Échantillon refusé. Vérifie le type de son, son niveau et son nom.";
    } else {
      toneNotice.textContent = data.conflict ? "Plusieurs noms possibles." :
        !eventMode && data.frequency_hz == null ? "Tonalité trop faible ou irrégulière. Réessaie avec un bip continu." :
        !data.candidate ? "Je ne reconnais pas ce son." :
        (teaching ? (data.learned ? "Son appris" : "Son déjà appris") : "Ressemblance possible") +
          " · " + data.candidate + (eventMode ? " · bruit bref" : " · " + Math.round(data.frequency_hz) + " Hz");
    }
  } catch {
    if (capture === owner) toneNotice.textContent = "Micro ou réseau indisponible. Vérifie avant de réessayer.";
  } finally {
    if (capture === owner) {
      owner.done = true;
      cancelCapture();
    }
  }
}
field("tone-teach").onclick = () => listenTone(true);
field("tone-compare").onclick = () => listenTone(false);
field("tone-stop").onclick = () => { if (capture?.tone) cancelCapture(); };
toneConsent.onchange = () => { if (!toneConsent.checked && capture?.tone) cancelCapture(); };
field("tones").ontoggle = () => {
  if (!field("tones").open) {
    toneConsent.checked = false;
    if (capture?.tone) cancelCapture();
  }
};
