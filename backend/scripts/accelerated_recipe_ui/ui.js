"use strict";
const field = id => document.getElementById(id);
const transcript = field("conversation");
const auth = () => ({Authorization:"Bearer " + field("token").value.trim()});
let lastRecipeTurn = null, lastTimings = null;
let before = null, loading = 0, pending = null, previous = null;
function proposedLesson(message) {
  if (/^(?:qui|que|quoi|quel(?:le)?s?|comment|où|pourquoi|quand)\b/iu.test(message.trim())) return null;
  return message.trim().match(/^(?:(?:le mot|un|une|le|la) )?([\p{L}\-’']+)\s*(?:,\s*|\s+)(?:désigne|signifie|veut dire|correspond à|c[’']est|est)\s+([^.!?;\n]{2,500})\.?$/iu);
}
function appendMessage(speaker, message, channel = "") {
  const line = document.createElement("p");
  const label = document.createElement("strong");
  label.textContent = speaker + (channel === "local_voice" ? " · voix locale" : channel === "voice" ? " · voix" : channel === "assisted" ? " · assisté" : "");
  if (speaker === "Toi") line.className = "mine";
  line.append(label, document.createTextNode(message));
  if (speaker === "Toi") {
    const lesson = proposedLesson(message);
    if (lesson) {
      const button = document.createElement("button");
      button.textContent = "Revoir cette leçon";
      button.onclick = () => {
        clearLesson();
        field("word").value = lesson[1];
        field("meaning").value = lesson[2];
        openPanel("teaching");
      };
      line.append(document.createElement("br"),button);
    }
  }
  return line;
}
let lastReply = "";
async function loadHistory(older=false) {
  const serial = ++loading;
  const response = await fetch("/recipe/history" + (older && before ? "?before="+before : ""), {headers:auth(), credentials:"omit"});
  if (!response.ok) throw new Error("Accès refusé");
  const data = await response.json();
  if (loading !== serial) return;
  const lines = data.messages.map(m => appendMessage(m.role === "user" ? "Toi":"Chappie", m.content, m.channel));
  before = data.messages[0]?.id || null;
  field("older").hidden = lines.length < 40;
  if (older) {
    const height = transcript.scrollHeight;
    transcript.prepend(...lines);
    transcript.scrollTop += transcript.scrollHeight - height;
    return;
  }
  lastReply = [...data.messages].reverse().find(m=>m.role==="assistant")?.content || "";
  field("listen-reply").disabled = !lastReply;
  transcript.replaceChildren(...lines);
  if (!lines.length) transcript.append(appendMessage("Chappie", "Bonjour ! Qu’est-ce que tu aimerais m’apprendre aujourd’hui ?"));
  transcript.scrollTop = transcript.scrollHeight;
  field("assist-box").hidden = !data.assisted_remaining;
  field("identity").hidden = !data.identity;
  field("saved-profiles").hidden = !data.private_profiles;
  field("continuous").hidden = !data.continuous;
  field("one-turn").hidden = !data.one_turn;
  field("availability").textContent = !(data.continuous || data.one_turn)
    ? "Gemini Live n’est pas activé dans cette recette. Tu peux continuer par écrit."
    : data.live_remaining === null
      ? "Gemini Live disponible."
      : data.live_remaining
      ? data.live_remaining + " échange(s) Gemini Live disponibles." + (data.one_turn ? " Jusqu’à six secondes par tour." : "")
      : "La limite d’échanges Gemini Live de cette recette est atteinte. Tu peux continuer par écrit.";
  field("mode").textContent = data.assisted_remaining ? "Assistance sur demande · " + data.assisted_remaining : "Mémoire locale de recette";
}
field("login").onsubmit = async event => {
  event.preventDefault();
  field("login-status").textContent = "Ouverture…";
  try {
    await loadHistory();
    field("login").hidden = true;
    document.querySelector("main").hidden = false;
    transcript.scrollTop = transcript.scrollHeight;
    if (matchMedia("(min-width:761px)").matches) field("message").focus();
  } catch {
    field("login-status").textContent = "Accès impossible. Vérifie la clé et la connexion.";
  }
};
field("logout").onclick = () => {
  window.dispatchEvent(new Event("recipe-logout"));
  document.querySelector("main").hidden = true;
  field("token").value = "";
  stopCamera(); clearDictation(); resetLive();
  window.dispatchEvent(new Event("recipe-stop"));
  location.replace("/recipe");
};
field("sync").onclick = async () => {
  try {
    await loadHistory();
    if (field("memory").open) await knowledge();
    field("result").textContent = "Échanges actualisés.";
  } catch {
    field("result").textContent = "Actualisation impossible.";
  }
};
field("older").onclick = () => loadHistory(true).catch(()=>field("result").textContent="Historique indisponible.");
function openPanel(id) {
  const panel = field(id);
  panel.open = true;
  for (let parent = panel.parentElement?.closest("details"); parent; parent = parent.parentElement?.closest("details")) parent.open = true;
  panel.scrollIntoView({block:"nearest"});
  panel.querySelector("summary").focus();
}
document.querySelectorAll("[data-open]").forEach(b=>b.onclick=()=>{
  if (b.dataset.open === "teaching" && previous === null) {
    const match = proposedLesson(field("message").value);
    if (match) {field("confirmed").checked = false; field("word").value = match[1]; field("meaning").value = match[2];}
  }
  openPanel(b.dataset.open);
});
function clearLesson() {
  field("word").value = field("meaning").value = field("old-meaning").textContent = "";
  field("word").readOnly = field("confirmed").checked = false;
  previous = null;
  field("teaching").open = false;
}
field("discard").onclick = clearLesson;
for (const id of ["word","meaning"]) {
  field(id).addEventListener("input", () => { field("confirmed").checked = false; });
}
let knowledgeVersion = 0;
async function knowledge() {
  const version = ++knowledgeVersion;
  const box = field("knowledge");
  const resp = await fetch("/recipe/knowledge?query="+encodeURIComponent(field("lookup").value),{headers:auth(),credentials:"omit"});
  if (!resp.ok) throw new Error("Mémoire indisponible");
  const data = await resp.json();
  if (version!==knowledgeVersion) return;
  box.replaceChildren();
  const labels = document.createElement("p");
  labels.textContent = data.objects.length ? "Objets montrés · "+data.objects.join(", ") : "Aucune silhouette apprise.";
  box.append(labels);
  for (const entry of data.sequences || []) {
    const row = document.createElement("p");
    row.textContent = "Liste · " + entry.title + " — " + entry.members.join(" → ");
    box.append(row);
  }
  for (const pref of data.preferences || []) {
    const row = document.createElement("p");
    row.textContent = "Ta préférence · "+pref.topic+" — "+pref.value;
    box.append(row);
  }
  if (data.views?.length) {
    const views = document.createElement("details"), title = document.createElement("summary");
    title.textContent = "Gérer les vues apprises (" + data.views.length + ")";
    views.append(title);
    for(const entry of data.views) {
      const row = document.createElement("p"), remove = document.createElement("button");
      const label = entry.word+" · "+entry.created_at+" · "+entry.id.slice(0,6);
      row.textContent = label+" ";
      remove.textContent = "Retirer cette vue";
      remove.setAttribute("aria-label","Retirer cette vue · "+label);
      remove.onclick = async () => {
        if (!confirm("Retirer de la reconnaissance la vue "+label+" ? Les autres vues, le mot, les propriétés, les échanges et les sauvegardes restent conservés.")) return;
        remove.disabled = true;
        try {
          const resp = await fetch("/recipe/camera/forget?confirmed=true",{method:"POST",
            credentials:"omit",headers:{...auth(),"X-Recipe-Forget":entry.id}});
          if(!resp.ok) throw Error();
          await knowledge();
        } catch { remove.disabled=false; remove.textContent="Actualise pour vérifier le retrait"; }
      };
      row.append(remove);
      views.append(row);
    }
    box.append(views);
  }
  const sounds = document.createElement("div");
  box.append(sounds);
  fetch("/recipe/sounds",{headers:auth(),credentials:"omit",cache:"no-store"})
    .then(response => { if (!response.ok) throw Error(); return response.json(); })
    .then(entries => {
      for (const entry of entries) {
        const row = document.createElement("p"), remove = document.createElement("button");
        row.textContent = entry.name+" · "+entry.kind+" · "+entry.created+" ";
        remove.textContent = "Oublier ce son";
        remove.setAttribute("aria-label","Oublier ce son · "+entry.name);
        remove.onclick = async () => {
          if (!confirm("Retirer cette référence de « "+entry.name+" » de la reconnaissance et ses liens actifs sans autre exemple ? Les anciens échanges et les sauvegardes restent inchangés.")) return;
          remove.disabled = true;
          try {
            const response = await fetch("/recipe/sounds/forget",{method:"POST",credentials:"omit",
              headers:{...auth(),"X-Recipe-Forget":entry.id}});
            if (!response.ok) throw Error();
            row.textContent = (await response.json()).removed ? "Référence retirée." : "Référence déjà absente.";
          } catch { remove.disabled=false; remove.textContent="Échec. Réessayer"; }
        };
        row.append(remove);
        sounds.append(row);
      }
    }).catch(()=>{sounds.textContent="Liste sonore indisponible.";});
  for (const entry of data.definitions) {
    const p = document.createElement("p"), edit = document.createElement("button");
    p.textContent = entry.word+" — "+entry.meaning+" ";
    edit.textContent = "Corriger";
    edit.onclick = ()=>{
      field("word").value = entry.word; field("word").readOnly = true;
      field("old-meaning").textContent = "Définition actuelle · " + entry.meaning;
      previous = entry.meaning;
      field("meaning").value = "";
      field("confirmed").checked = false;
      openPanel("teaching");
      field("meaning").focus();
    };
    p.append(edit);
    box.append(p);
  }
}
field("refresh").onclick = ()=>knowledge().catch(()=>field("knowledge").textContent="Mémoire indisponible.");
field("memory").ontoggle = ()=>{if(field("memory").open) field("refresh").click();};
field("message").onkeydown = event => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing && !matchMedia("(pointer:coarse)").matches) {
    event.preventDefault(); field("turn").requestSubmit();
  }
};
field("turn").onsubmit = event => {event.preventDefault(); sendTurn(false);};
field("teach").onclick = () => sendTurn(true);
field("teach-message").onclick = () => sendTurn(false, true);
async function sendTurn(teaching, teachMessage = false) {
  if (field("submit").disabled) return;
  const result = teaching ? field("old-meaning") : field("result");
  const original = field("message").value;
  const payload = {message: original.trim()};
  if (teaching) {
    const word = field("word").value.trim(), meaning = field("meaning").value.trim().replace(/\.$/,"");
    if (!word || !meaning || !field("confirmed").checked) {
      result.textContent = "Renseigne le mot, sa définition et confirme l’enseignement.";
      return;
    }
    payload.message = word + " désigne " + meaning;
    payload.lesson = {word, meaning, confirmed:true};
    payload.previous = previous;
  } else {
    if (!payload.message) return;
    if (teachMessage) payload.teach_message = true;
    else payload.use_assistance = !field("assist-box").hidden && field("assistance").checked;
  }
  const visual = !teaching && !teachMessage && !payload.use_assistance &&
    !cameraStop.disabled && wantsVisualTurn(payload.message, writtenVisualContext);
  if (visual) payload.visual = true;
  if (!teaching && !teachMessage && !payload.use_assistance && field("immediate").checked && (!visual || /[.!?;]\s+\S/u.test(payload.message))) payload.immediate = true;
  const key = JSON.stringify(payload);
  if (pending?.key !== key) pending = {
    key, id:crypto.randomUUID(), frame:visual ? sampleWrittenPreview() : null
  };
  if (visual && pending.frame !== null) payload.preview_frame = pending.frame;
  payload.request_id = pending.id;
  field("submit").disabled = field("teach").disabled = field("teach-message").disabled = true;
  result.textContent = "Chappie réfléchit…";
  try {
    const holding = /^(?:(?:tu reconnais|c'est quoi|comment (?:ça )?s'appelle) )?(?:l'objet|celui|celle|le truc) (?:dans ma main|que je tiens(?: dans ma main)?)[ .!?]*$/iu.test(payload.message.replaceAll("’", "'"));
    if (visual && pending.frame && (holding || /^(?:(?:tu reconnais|tu vois|c'est quoi|comment (?:ça )?s'appelle|montre-moi|regarde) )?(?:celui|celle|l'objet|le truc) (?:que je viens de déplacer|qui (?:vient de bouger|a bougé))[ .!?]*$/iu.test(payload.message.replaceAll("’", "'")))) {
      if (!pending.start) {
        const pair = pending;
        const source = stream;
        result.textContent = holding ? "Caméra fixe. Déplace la main et l’objet ensemble vers le côté, d’un tiers de l’écran en 2 secondes." : "Déplace un seul objet maintenant, caméra fixe. Deuxième image dans 2 secondes.";
        await new Promise(resolve=>setTimeout(resolve,2000));
        if (document.hidden || !stream || stream !== source || pending !== pair || field("message").value!==original) {
          if (pair === pending) pending = null;
          result.textContent = "Comparaison annulée. Reprends les deux vues.";
          return;
        }
        pair.start = pair.frame;
        pair.frame = sampleWrittenPreview();
        if (!pair.frame) {
          pending = null;
          result.textContent = "Deuxième image absente. Reprends les deux vues.";
          return;
        }
      }
      payload.motion_start = pending.start;
      payload.preview_frame = pending.frame;
    }
    const started = performance.now();
    const response = await fetch("/recipe/chat", {
      method:"POST", credentials:"omit", cache:"no-store",
      headers:{"Content-Type":"application/json", ...auth()}, body:JSON.stringify(payload)
    });
    if (!response.ok) {
      result.textContent = response.status === 409 ? "La mémoire a changé. Relis la définition dans Mémoire."
        : response.status === 422 ? "Vérifie la formulation ou utilise Corriger dans Mémoire pour un mot connu."
        : "Envoi impossible. Vérifie la connexion et les limites de l’assistance.";
      return;
    }
    const turn = await response.json();
    if (!turn.reply) throw new Error("Réponse vide");
    pending = null;
    lastRecipeTurn = payload.request_id;
    visionReport(turn.vision);
    const duration = response.headers.get("Server-Timing")?.match(/chat;dur=([0-9.]+)/)?.[1];
    lastTimings = {roundtrip_ms:Math.round(performance.now()-started)};
    if (duration) lastTimings.server_ms = Number(duration);
    field("timings").textContent = "Échange " + lastRecipeTurn + " · aller-retour " +
      Math.round(performance.now()-started) + " ms · serveur " + (duration || "inconnu") +
      " ms · image " + (payload.preview_frame ? "transmise" : "absente");
    writtenVisualContext = Boolean(visual);
    result.textContent = "";
    if (!teaching && field("message").value===original) field("message").value = "";
    if (teaching) {
      const draft = proposedLesson(original);
      if (field("message").value === original && (original.trim()===payload.message ||
          (draft && draft[1] === payload.lesson.word && draft[2] === payload.lesson.meaning))) {
        field("message").value = "";
      }
      clearLesson();
      field("refresh").click();
      field("discussion").scrollIntoView({block:"nearest"});
    }
    await loadHistory().catch(()=>field("result").textContent="Réponse enregistrée. Rouvre la conversation.");
  } catch {
    result.textContent = "Connexion interrompue. Tu peux réessayer sans dupliquer le message.";
  } finally {
    field("assistance").checked = false;
    field("submit").disabled = field("teach").disabled = field("teach-message").disabled = false;
    if (!teaching) field("message").focus();
  }
}

let writtenVisualContext = false;
// Cap raw RGBA on metered networks or when audio is already queued.
function visionLimit(queuedBytes = 0) {
  const net = navigator.connection;
  return net?.saveData || ["slow-2g", "2g"].includes(net?.effectiveType) || queuedBytes > 32000 ? 128 : 192;
}

function wantsVisualTurn(message, aboutPreview) {
  const text = message.toLocaleLowerCase("fr").replaceAll("’", "'").trim();
  if (/[.!?;]\s+\S/u.test(text) && text.split(/(?<=[.!?;])\s+/u).some(part => wantsVisualTurn(part, false))) return true;
  if (/(?:^| )(?:ce que je viens de te montrer|(?:rouge|verte?|bleue?|jaune|cyan|magenta) (?:à (?:côté|gauche|droite)|près) (?:du|de la|de l'objet|du truc) (?:rouge|verte?|bleue?|jaune|cyan|magenta))[ .!?]*$/u.test(text)) return true;
  return /(?:^| )(?:le plus (?:grand|petit)|la plus (?:grande|petite)|(?:celui|celle|le truc|l'objet) (?:rouge|verte?|bleue?|jaune|cyan|magenta|(?:derrière|devant) l'autre|que je viens de déplacer|qui (?:vient de bouger|a bougé))|(?:celui|celle)-(?:ci|là))[ .!?]*$/u.test(text) ||
    /^(?:(?:celui|celle) (?:de|à) (?:gauche|droite)|(?:celui|celle|le truc|l'objet) (?:dans ma main|que je tiens(?: dans ma main)?))[ .!?]*$/u.test(text) ||
    /^(?:c'est quoi[,]? (?:ça|ca|ceci|cela|le truc|l'objet)|comment (?:ça |ca )?s'appelle|ça s'appelle comment)(?=[\s.,!?]|$)/u.test(text) ||
    /\b(?:cet objet|ceci|cela|ce dernier|cette dernière)(?=[\s.,!?]|$)/u.test(text) ||
    (/\b(?:celui|celle) de (?:gauche|droite)\b/u.test(text) && text.includes("?")) ||
    /(?:^|[\s,])(?:tu vois|vois-tu|tu reconnais|reconnais-tu|ce que tu vois|regarde|je te montre|sur l'image|devant toi)\b/u.test(text) ||
    /^(?:(?:et +)?(?:ça|ceci)\s*[,!?]?$|(?:ça s'appelle|ceci est|qu'est-ce que c'est|comment ça s'appelle)\b)/u.test(text) ||
    /^(?:[çc]a(?:,\s*|\s+)(?:c'est|ce sont|[çc]a s'appelle)|ceci s'appelle)\s+/u.test(text) ||
    (aboutPreview && /^(?:ce sont|c'est)\s+(?:un|une|des|le|la|les)\s+\S+/u.test(text));
}

function visionReport(snapshot) {
  const panel = field("vision-status");
  panel.hidden = !snapshot;
  if (!snapshot) { panel.textContent = ""; return; }
  const action = snapshot.views_learned > 0 ? snapshot.views_learned + " vue(s) mémorisée(s)" :
    silhouetteHints.get(snapshot.reason) && snapshot.status !== "multiple" ? silhouetteHints.get(snapshot.reason) :
    snapshot.status === "missing" ? "Aucune image récente. Rien appris." :
    ({ambiguous:"Plusieurs noms possibles", unknown:"Objet inconnu", matched:"Ressemblance trouvée",
      multiple_views:"Plusieurs objets détectés"})[snapshot.recognition] || "Aucune association confirmée";
  const details = snapshot.frame_size ?
    " · " + snapshot.frame_size.join(" × ") + " px · " + snapshot.regions + " zone(s) exploitable(s)" : "";
  panel.textContent = action + details + (snapshot.frame_age_ms == null ? "" : " · image reçue il y a " + snapshot.frame_age_ms + " ms à la fin de parole");
}
function currentView() {
  if (!stream || camera.readyState < 2 || camera.paused || document.hidden ||
      !stream.getVideoTracks().some(t=>t.readyState==="live" && !t.muted)) return false;
  return performance.now() - lastCameraFrame <= 1500;
}
function cameraPixels() {
  if (!currentView() || !camera.srcObject || !camera.videoWidth || !camera.videoHeight) return null;
  try {
    const scale = Math.min(1, visionLimit() / Math.max(camera.videoWidth, camera.videoHeight));
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(8, Math.round(camera.videoWidth * scale));
    canvas.height = Math.max(8, Math.round(camera.videoHeight * scale));
    const surface = canvas.getContext("2d", {willReadFrequently:true});
    surface.drawImage(camera, 0, 0, canvas.width, canvas.height);
    const rgba = surface.getImageData(0, 0, canvas.width, canvas.height).data;
    const bytes = new Uint8Array(rgba.length + 2);
    bytes.set([canvas.width, canvas.height]);
    bytes.set(rgba, 2);
    return bytes;
  } catch { return null; }
}
function sampleWrittenPreview() {
  const bytes = cameraPixels();
  if (!bytes) return null;
  try {
    let binary = "";
    for (let offset = 0; offset < bytes.length; offset += 8192) {
      binary += String.fromCharCode(...bytes.subarray(offset, offset + 8192));
    }
    return btoa(binary);
  } catch {
    return null;
  }
}

const camera = field("camera-preview");
const cameraResult = field("camera-result");
const cameraStart = field("camera-start");
const cameraStop = field("camera-stop");
const cameraSend = field("camera-send");
const cameraTeach = field("camera-teach");
const cameraTeachViews = field("camera-teach-views");
const cameraRecall = field("camera-recall");
const voiceButton = field("camera-read");
const voiceStatus = field("camera-voice-status");
let lastVisualResult = "";
let utterance = null;
const silhouetteHints = new Map([
  ["blurred", "L’image est floue. Stabilise la caméra et attends la mise au point."],
  ["busy_border", "Le fond touche le contour. Éloigne l’objet des bords et choisis un fond uni."],
  ["low_contrast", "Je ne distingue pas l’objet du fond. Essaie un fond d’une autre couleur."],
  ["multiple_shapes", "Je vois plusieurs formes séparées. Montre un seul objet."],
  ["object_too_large", "L’objet occupe presque tout le cadre. Recule un peu."],
  ["object_too_small", "L’objet est trop petit ou trop fin. Rapproche-le."],
  ["object_clipped", "L’objet touche le bord. Recule un peu."],
  ["inconsistent_views", "Les couleurs divergent fortement. Vérifie que le même objet est cadré à chaque prise."],
  ["same_view", "Je n’ai pas obtenu deux angles différents. Fais tourner le même objet."],
  ["invalid_frame", "L’image est trop petite ou incomplète."],
]);

function stopSpeech() {
  if (!utterance) return;
  utterance = null;
  window.speechSynthesis.cancel();
}

function visualResult(message) {
  stopSpeech();
  lastVisualResult = message;
  cameraResult.textContent = message;
  voiceStatus.textContent = "";
  voiceButton.disabled = !message;
}

voiceButton.addEventListener("click", () => readAloud(lastVisualResult,voiceStatus));
field("listen-reply").onclick = () => readAloud(lastReply,field("result"));
function readAloud(message,feedback) {
  if (utterance) { stopSpeech(); return; }
  if (!message || !speechStop.disabled || !liveCancel.disabled) {
    feedback.textContent = "Termine d’abord la capture en cours.";
    return;
  }
  const synth = window.speechSynthesis;
  const french = frenchVoice();
  if (!french || typeof window.SpeechSynthesisUtterance !== "function") {
    feedback.textContent = "Pas de voix française locale disponible. Le résultat reste affiché.";
    return;
  }
  stopSpeech();
  feedback.textContent = "";
  const reading = new SpeechSynthesisUtterance(message);
  reading.voice = french;
  reading.lang = french.lang;
  utterance = reading;
  reading.onend = () => { if (utterance === reading) utterance = null; };
  reading.onerror = () => {
    if (utterance !== reading) return;
    utterance = null;
    feedback.textContent = "Lecture locale indisponible. Le résultat reste affiché.";
  };
  synth.speak(reading);
}
function allowCameraActions(enabled) {
  [cameraSend, cameraTeach, cameraTeachViews, cameraRecall].forEach((button) => { button.disabled = !enabled; });
}
let stream = null;
let lastCameraFrame = -Infinity;
function trackFrames(active) {
  if (active !== generation || !stream) return;
  if (camera.requestVideoFrameCallback) {
    camera.requestVideoFrameCallback(()=>{
      if (active !== generation || !stream) return;
      lastCameraFrame = performance.now();
      trackFrames(active);
    });
  }
}
camera.addEventListener("timeupdate",()=>{
  if (!camera.requestVideoFrameCallback && stream && !camera.paused) lastCameraFrame = performance.now();
});
let generation = 0;
let upload = null;

function stopCamera(message = "") {
  writtenVisualContext = false;
  if (pending?.frame != null) pending = null;
  window.dispatchEvent(new Event("camera-stop"));
  stopSpeech();
  generation += 1;
  lastCameraFrame = -Infinity;
  visionReport(null);
  if (upload) upload.abort();
  upload = null;
  if (stream) stream.getTracks().forEach((track) => track.stop());
  stream = null;
  camera.srcObject = null;
  camera.hidden = true;
  cameraStart.disabled = false;
  cameraStart.hidden = false;
  cameraStop.disabled = true;
  cameraStop.hidden = true;
  allowCameraActions(false);
  if (message) cameraResult.textContent = message;
}
cameraStop.addEventListener("click", () => stopCamera("Caméra arrêtée."));
window.addEventListener("pagehide", () => stopCamera());
document.addEventListener("visibilitychange", () => {
  if (document.hidden && !cameraStop.disabled) stopCamera("Caméra arrêtée en quittant l’écran.");
});
cameraStart.addEventListener("click", async () => {
  if (!navigator.mediaDevices?.getUserMedia) {
    cameraResult.textContent = "Caméra indisponible : ouvre la recette sur localhost ou en HTTPS.";
    return;
  }
  const attempt = ++generation;
  cameraStart.disabled = true;
  cameraStart.hidden = true;
  cameraStop.disabled = false;
  cameraStop.hidden = false;
  try {
    const acquired = await navigator.mediaDevices.getUserMedia({video:{facingMode:{ideal:field("facing").value}},audio:false});
    if (attempt !== generation) {
      acquired.getTracks().forEach((track) => track.stop());
      return;
    }
    stream = acquired;
    camera.srcObject = stream;
    camera.hidden = false;
    trackFrames(attempt);
    await camera.play();
    if (attempt === generation) window.dispatchEvent(new Event("camera-on"));
    if (attempt !== generation) return;
    stream.getVideoTracks().forEach((track) => track.addEventListener("ended", () => {
      if (attempt === generation) stopCamera("Caméra déconnectée.");
    }));
    allowCameraActions(true);
    cameraResult.textContent = "Caméra active. Lorsque tu lui écris à propos de ce que tu montres, Chappie test reçoit une image.";
  } catch {
    if (attempt === generation) stopCamera("Accès caméra refusé ou caméra indisponible.");
  }
});
async function sendFrame(mode) {
  if (!stream || !camera.videoWidth || !camera.videoHeight || upload) return;
  const token = field("token").value.trim();
  if (!token) {
    cameraResult.textContent = "Saisis d’abord le jeton de recette.";
    return;
  }
  const headers = {"Content-Type": "application/octet-stream", "Authorization": "Bearer " + token};
  const multi = mode === "teach-views";
  const teaching = mode === "teach" || multi;
  if (teaching) {
    const word = field("visual-word").value.trim();
    if (!word) {
      cameraResult.textContent = "Indique le nom de l’objet montré.";
      return;
    }
    headers["X-Recipe-Object"] = encodeURIComponent(word);
  }
  visualResult("");
  const active = generation;
  const controller = new AbortController();
  upload = controller;
  allowCameraActions(false);
  cameraResult.textContent = "Envoi de l’image de test…";
  try {
    const limit = visionLimit();
    const scale = Math.min(1, limit / Math.max(camera.videoWidth, camera.videoHeight));
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(camera.videoWidth * scale));
    canvas.height = Math.max(1, Math.round(camera.videoHeight * scale));
    const context = canvas.getContext("2d");
    const captures = multi ? 3 : 1;
    const frame = new Uint8Array(canvas.width * canvas.height * 4 * captures);
    for (let i=0; i<captures; i++) {
      if (i > 0) {
        cameraResult.textContent = "Tourne le même objet · vue " + (i+1) + "/" + captures;
        await new Promise(resolve => setTimeout(resolve, 2000));
      }
      if (active !== generation || controller.signal.aborted || !stream ||
          !camera.videoWidth || !camera.videoHeight) return;
      if (!currentView()) {
        visualResult("Image figée ou caméra indisponible. Aucun envoi. Réactive la caméra.");
        return;
      }
      context.drawImage(camera, 0, 0, canvas.width, canvas.height);
      frame.set(context.getImageData(0, 0, canvas.width, canvas.height).data,
                i * canvas.width * canvas.height * 4);
    }
    cameraResult.textContent = "Analyse de la leçon…";
    const query = "?width=" + canvas.width + "&height=" + canvas.height +
                  (teaching ? "&confirmed=true" : "") + (multi ? "&views=3" : "") +
                  (mode === "recall" ? "&scene=true" : "");
    const response = await fetch("/recipe/camera/" + (multi ? "teach" : mode) + query, {
      method: "POST", credentials: "omit", cache: "no-store", headers,
      body: frame, signal: controller.signal,
    });
    if (active !== generation) return;
    if (response.status === 401) {
      cameraResult.textContent = "Le jeton de recette n’est pas reconnu.";
      return;
    }
    if (!response.ok) {
      const error = await response.json().catch(() => null);
      if (active !== generation) return;
      visualResult(mode === "check" ? "Réception de l’image non confirmée."
        : silhouetteHints.get(error?.detail?.silhouette_reason) ??
          (teaching && response.status === 422 ? "Indique un seul nom valide pour l’objet."
            : "Silhouette non exploitable. Vérifie le cadrage."));
      return;
    }
    const result = await response.json();
    if (active !== generation) return;
    if (teaching) {
      visualResult(result.learned ? (multi ? "Objet enseigné : " + result.word +
        " · " + result.views_learned + " vues mémorisées." : "Silhouette enseignée : " + result.word + ".") : "Enseignement non confirmé.");
      field("refresh").click();
      field("visual-word").value = "";
      return;
    }
    if (mode === "recall") {
      if (result.regions) {
        if (result.fragment_candidate) {
          visualResult("Deux formes distinctes ou « " + result.fragment_candidate + " » partiellement masqué ? Montre un autre angle.");
          return;
        }
        const labels = result.regions.map(r => r.candidate ? "ressemblance avec « " + r.candidate + " »" :
          r.conflict ? "plusieurs possibilités" : "objet inconnu");
        visualResult("De gauche à droite · " + labels.join(" · ") + ". À confirmer.");
        return;
      }
      visualResult(result.candidate ? "Ressemblance avec « " + result.candidate + " » (à confirmer)."
        : result.conflict ? "Ce contour ressemble à plusieurs objets appris. Je ne peux pas choisir un nom."
        : "Je ne retrouve pas cette silhouette. Montre le même côté sur un fond uni.");
      return;
    }
    if (mode === "inspect" && result.analyzed) {
      visualResult("Image analysée · " + result.percent + " % du cadre occupé par l’objet. Rien enregistré.");
      return;
    }
    if (result.received !== true || result.analyzed !== false || result.learned !== false) {
      throw new Error("Unexpected receipt");
    }
    cameraResult.textContent = "Image reçue (" + result.width + " × " + result.height + "). Ni analysée ni apprise.";
  } catch {
    if (active === generation) cameraResult.textContent = "Réponse non confirmée. Vérifie le rappel avant de réessayer.";
  } finally {
    if (upload === controller) {
      upload = null;
      if (stream) allowCameraActions(true);
    }
  }
}
cameraSend.addEventListener("click", () => sendFrame("inspect"));
cameraTeach.addEventListener("click", () => sendFrame("teach"));
cameraTeachViews.addEventListener("click", () => sendFrame("teach-views"));
cameraRecall.addEventListener("click", () => sendFrame("recall"));

const Dictation = window.SpeechRecognition ?? window.webkitSpeechRecognition;
const speechStart = field("speech-start");
const speechStop = field("speech-stop");
const speechPrepare = field("speech-prepare");
const speechStatus = field("speech-status");
const speechOptions = {langs: ["fr-FR"], processLocally: true};
let speechVersion = 0;
let recognizer = null;

function clearDictation() {
  speechVersion += 1;
  const previous = recognizer;
  recognizer = null;
  try { previous?.abort(); } catch { /* Session already ended. */ }
  speechStart.disabled = false;
  speechStop.disabled = true;
}

speechStop.addEventListener("click", () => {
  clearDictation();
  speechStatus.textContent = "Dictée annulée. Rien n’a été envoyé.";
});
window.addEventListener("pagehide", clearDictation);
document.addEventListener("visibilitychange", () => {
  if (document.hidden && !speechStop.disabled) {
    clearDictation();
    speechStatus.textContent = "Dictée arrêtée en quittant l’écran.";
  }
});

speechPrepare.addEventListener("click", async () => {
  if (typeof Dictation?.install !== "function") return;
  speechPrepare.disabled = true;
  try {
    const installed = await Dictation.install(speechOptions);
    speechStatus.textContent = installed ? "Français local prêt. Tu peux lancer la dictée."
      : "Le français local n’a pas pu être installé. Tu peux écrire.";
    speechPrepare.hidden = installed;
  } catch {
    speechStatus.textContent = "Installation indisponible. Tu peux écrire.";
  } finally {
    speechPrepare.disabled = false;
  }
});

speechStart.addEventListener("click", async () => {
  if (field("message").value.trim() || field("word").value.trim() ||
      field("meaning").value.trim() || field("confirmed").checked) {
    speechStatus.textContent = "Envoie ou efface le brouillon avant de dicter une question.";
    return;
  }
  if (typeof Dictation?.available !== "function" || !("processLocally" in Dictation.prototype)) {
    speechStatus.textContent = "Ce navigateur ne propose pas de dictée locale vérifiable. Tu peux écrire.";
    return;
  }
  stopSpeech();
  const version = ++speechVersion;
  speechStart.disabled = true;
  speechStop.disabled = false;
  speechStatus.textContent = "Vérification de la dictée française locale…";
  try {
    const availability = await Dictation.available(speechOptions);
    if (version !== speechVersion) return;
    if (availability !== "available") {
      speechPrepare.hidden = availability !== "downloadable" || typeof Dictation.install !== "function";
      clearDictation();
      speechStatus.textContent = "Le français local n’est pas prêt. Aucun micro activé.";
      return;
    }
    const session = new Dictation();
    session.processLocally = true;
    if (session.processLocally !== true) throw new Error("Local dictation not enforced");
    session.lang = "fr-FR";
    session.continuous = false;
    session.interimResults = false;
    recognizer = session;
    session.onstart = () => {
      if (version === speechVersion) speechStatus.textContent = "Écoute locale…";
    };
    session.onresult = (event) => {
      if (version !== speechVersion) return;
      const result = event.results[event.resultIndex];
      if (!result?.isFinal) return;
      const text = result[0]?.transcript?.trim().slice(0, 1000);
      if (!text) return;
      field("message").value = text;
      speechStatus.textContent = "Texte dicté. Vérifie-le puis appuie sur Envoyer.";
    };
    session.onerror = () => {
      if (version !== speechVersion) return;
      clearDictation();
      speechStatus.textContent = "Dictée locale indisponible ou micro refusé. Tu peux écrire.";
    };
    session.onend = () => {
      if (version !== speechVersion) return;
      recognizer = null;
      speechStart.disabled = false;
      speechStop.disabled = true;
      if (speechStatus.textContent === "Écoute locale…") {
        speechStatus.textContent = "Aucun texte dicté. Tu peux réessayer ou écrire.";
      }
    };
    session.start();
  } catch {
    if (version !== speechVersion) return;
    clearDictation();
    speechStatus.textContent = "Impossible de démarrer la dictée locale. Tu peux écrire.";
  }
});

const liveRecord = field("live-record");
const liveStop = field("live-stop");
const liveCancel = field("live-cancel");
const liveSend = field("live-send");
const liveConsent = field("live-consent");
const livePlayer = field("live-player");
const liveStatus = field("live-status");
let liveVersion = 0;
let liveAudio = null;
let liveStream = null;
let liveWorklet = null;
let liveTimer = null;
let livePCM = null;
let liveRequest = null;
let liveAudioURL = null;

function releaseLiveCapture() {
  clearTimeout(liveTimer);
  liveTimer = null;
  if (liveWorklet) {
    liveWorklet.port.onmessage = null;
    liveWorklet.disconnect();
  }
  if (liveStream) liveStream.getTracks().forEach((track) => track.stop());
  if (liveAudio) void liveAudio.close().catch(() => {});
  liveWorklet = liveStream = liveAudio = null;
  liveStop.disabled = true;
}

function clearLiveResponse() {
  livePlayer.pause();
  livePlayer.removeAttribute("src");
  livePlayer.hidden = true;
  if (liveAudioURL) URL.revokeObjectURL(liveAudioURL);
  liveAudioURL = null;
}
function resetLive(message = "") {
  liveVersion += 1;
  releaseLiveCapture();
  liveRequest?.abort();
  liveRequest = livePCM = null;
  clearLiveResponse();
  liveRecord.disabled = false;
  liveCancel.disabled = true;
  liveSend.disabled = true;
  liveConsent.checked = false;
  if (message) liveStatus.textContent = message;
}
liveCancel.addEventListener("click", () => resetLive("Vocal annulé. Le chat écrit reste disponible."));
window.addEventListener("pagehide", () => resetLive());
document.addEventListener("visibilitychange", () => {
  if (document.hidden && !liveCancel.disabled) {
    resetLive("Vocal arrêté en quittant l’écran.");
  }
});

// Keep a contiguous half-second. Prefer the least disrupted interval in
// the authorised buffer, never splice, filter or synthesize missing audio.
// A stable sinusoid obeys x[n] + x[n-2] = k*x[n-1] for a constant k.
// This score only selects a window. The common brain still decides whether
// it is a tone, and independently checks the frequency and ambiguity.
function steadyWindow(samples, rate) {
  const size = Math.floor(rate / 2);
  if (samples.length <= size) return samples;
  let best = samples.length - size;
  let lowest = Infinity;
  const hop = Math.max(1, Math.floor(rate / 40));
  for (let start = best; start >= 0; start -= hop) {
    let energy = 0, cross = 0, power = 0;
    for (let i = start + 2; i < start + size; i++) {
      const centre = samples[i - 1], adjacent = samples[i] + samples[i - 2];
      energy += centre * centre;
      cross += centre * adjacent;
      power += adjacent * adjacent;
    }
    if (energy <= 0) continue;
    const residual = Math.max(0, power - cross * cross / energy) / energy;
    if (residual + 1e-12 < lowest) {
      lowest = residual;
      best = start;
    }
  }
  return samples.subarray(best, best + size);
}

function downsamplePCM(samples, rate) {
  const size = Math.min(96000, Math.floor(samples.length * 16000 / rate));
  const result = new DataView(new ArrayBuffer(size * 2));
  for (let i = 0; i < size; i += 1) {
    const first = Math.floor(i * rate / 16000);
    const last = Math.min(samples.length, Math.max(first + 1, Math.floor((i + 1) * rate / 16000)));
    let level = 0;
    for (let j = first; j < last; j += 1) level += samples[j];
    level = Math.max(-1, Math.min(1, level / (last - first)));
    result.setInt16(i * 2, Math.round(level * (level < 0 ? 32768 : 32767)), true);
  }
  return result.buffer;
}

liveRecord.addEventListener("click", async () => {
  const token = field("token").value.trim();
  if (!token || !window.AudioContext || !window.AudioWorkletNode || !navigator.mediaDevices?.getUserMedia) {
    liveStatus.textContent = "Jeton ou capture audio locale indisponible. Le chat écrit reste disponible.";
    return;
  }
  resetLive();
  stopSpeech();
  clearDictation();
  const version = liveVersion;
  liveRecord.disabled = true;
  liveCancel.disabled = false;
  try {
    const status = await fetch("/recipe/live/status", {
      credentials: "omit", cache: "no-store", headers: {"Authorization": "Bearer " + token},
    });
    if (version !== liveVersion) return;
    if (!status.ok) throw new Error("Status rejected");
    const config = await status.json();
    if (version !== liveVersion) return;
    if (!config.enabled || config.remaining < 1) {
      resetLive("Gemini Live n’est pas activé ou le plafond est atteint. Aucun micro activé.");
      return;
    }
    const mic = await navigator.mediaDevices.getUserMedia({video: false, audio: {channelCount: 1}});
    if (version !== liveVersion) {
      mic.getTracks().forEach((track) => track.stop());
      return;
    }
    liveStream = mic;
    liveTimer = setTimeout(() => {
      if (version === liveVersion) resetLive("Le micro n’a pas démarré. Aucune phrase n’a été envoyée.");
    }, 8000);
    const audio = new AudioContext();
    liveAudio = audio;
    await audio.audioWorklet.addModule("/recipe/live/worklet.js");
    if (version !== liveVersion) return;
    const worklet = new AudioWorkletNode(audio, "recipe-capture", {channelCount: 1});
    liveWorklet = worklet;
    worklet.port.onmessage = ({data}) => {
      if (version !== liveVersion) return;
      livePCM = downsamplePCM(data.captured, data.rate);
      releaseLiveCapture();
      if (livePCM.byteLength < 3200) {
        resetLive("Phrase trop courte. Rien n’a été envoyé.");
        return;
      }
      liveSend.disabled = false;
      liveStatus.textContent = "Phrase prête. Confirme puis envoie-la, ou annule.";
    };
    audio.createMediaStreamSource(mic).connect(worklet);
    worklet.connect(audio.destination); // The worklet outputs silence, not microphone monitoring.
    await audio.resume();
    if (version !== liveVersion || !liveWorklet) return;
    clearTimeout(liveTimer);
    liveStop.disabled = false;
    liveStatus.textContent = "Enregistrement local en cours…";
    liveTimer = setTimeout(() => liveWorklet?.port.postMessage("stop"), 6000);
  } catch {
    if (version === liveVersion) resetLive("Micro ou Gemini Live indisponible. Le chat écrit reste disponible.");
  }
});
liveStop.addEventListener("click", () => liveWorklet?.port.postMessage("stop"));
liveSend.addEventListener("click", async () => {
  if (!livePCM || !liveConsent.checked) {
    liveStatus.textContent = "Confirme d’abord cet envoi vocal à Gemini.";
    return;
  }
  const token = field("token").value.trim();
  if (!token) {
    liveStatus.textContent = "Saisis le jeton de recette avant l’envoi.";
    return;
  }
  const controller = new AbortController();
  liveRequest = controller;
  const version = liveVersion;
  const audio = livePCM;
  livePCM = null;
  liveSend.disabled = true;
  liveConsent.checked = false;
  liveStatus.textContent = "Gemini Live prépare sa réponse…";
  try {
    const response = await fetch("/recipe/live/turn", {
      method: "POST", cache: "no-store", credentials: "omit", signal: controller.signal,
      headers: {"Authorization": "Bearer " + token, "Content-Type": "application/octet-stream",
                "X-Recipe-Live": "confirmed"},
      body: audio,
    });
    if (!response.ok) throw new Error("Live unavailable");
    const blob = await response.blob();
    if (version !== liveVersion) return;
    clearLiveResponse();
    liveAudioURL = URL.createObjectURL(blob);
    livePlayer.src = liveAudioURL;
    livePlayer.hidden = false;
    liveStatus.textContent = "Réponse prête.";
    livePlayer.play().catch(()=>{if(version===liveVersion) liveStatus.textContent="Appuie sur Lecture pour écouter.";});
    loadHistory().catch(()=>{});
  } catch {
    if (version === liveVersion) liveStatus.textContent = "Pas de réponse vocale. Le chat écrit reste disponible.";
  } finally {
    if (version === liveVersion) {
      liveRequest = null;
      liveRecord.disabled = false;
      liveCancel.disabled = true;
    }
  }
});

// Hands-free local conversation is distinct from draft dictation and Gemini.
// Never fall back to remote speech recognition or a non-local synthesis voice.
const localStart = field("local-start"), localStop = field("local-stop");
const localConsent = field("local-consent"), localStatus = field("local-status");
let localSession = null;
function frenchVoice() {
  return window.speechSynthesis?.getVoices().find(voice =>
    voice.localService === true && /^fr(?:[-_]|$)/i.test(voice.lang));
}
function endLocal(message) {
  const owner = localSession;
  if (!owner) return;
  localSession = null;
  clearTimeout(owner.timer);
  owner.request?.abort();
  try { owner.recognition?.abort(); } catch { /* Already stopped. */ }
  if (owner.reading) window.speechSynthesis.cancel();
  localConsent.checked = localStart.disabled = false;
  localStop.disabled = true;
  localStatus.textContent = message;
}
function localTimeout(owner, ms) {
  clearTimeout(owner.timer);
  owner.timer = setTimeout(()=>{
    if (owner===localSession) endLocal("Pause prolongée. Conversation arrêtée.");
  },ms);
}
async function localTurn(owner,text) {
  if (owner!==localSession || !localConsent.checked) return;
  localStatus.textContent = "Chappie réfléchit…";
  owner.request = new AbortController();
  localTimeout(owner,15000);
  try {
    const response = await fetch("/recipe/chat",{
      method:"POST", headers:{...auth(),"Content-Type":"application/json"},
      credentials:"omit", signal:owner.request.signal,
      body:JSON.stringify({message:text,request_id:crypto.randomUUID(),local_speech:true})
    });
    if (!response.ok) throw new Error();
    const turn = await response.json();
    if (owner!==localSession) return;
    if (!turn.reply || turn.personal_learning !== false) throw new Error();
    owner.request = null;
    loadHistory().catch(()=>{field("result").textContent="Actualise les échanges pour voir la réponse.";});
    const lesson = proposedLesson(text);
    if (lesson && !field("word").value && !field("meaning").value && previous===null) {
      endLocal("Écoute arrêtée. Vérifie la définition avant de la confirmer.");
      clearLesson();
      field("word").value = lesson[1];
      field("meaning").value = lesson[2];
      openPanel("teaching");
      return;
    }
    const voice = frenchVoice();
    if (!voice) throw new Error();
    owner.reading = new SpeechSynthesisUtterance(turn.reply);
    owner.reading.voice = voice;
    owner.reading.lang = voice.lang;
    localStatus.textContent = "Chappie te répond…";
    localTimeout(owner,45000);
    owner.reading.onerror = ()=>{
      if (owner===localSession) endLocal("Lecture locale interrompue. La réponse reste dans le chat.");
    };
    owner.reading.onend = ()=>{
      if (owner!==localSession) return;
      owner.reading = null;
      clearTimeout(owner.timer);
      owner.timer = setTimeout(()=>listenLocal(owner),200);
    };
    window.speechSynthesis.speak(owner.reading);
  } catch {
    if (owner===localSession) endLocal("Conversation interrompue. Actualise les échanges avant de réessayer.");
  }
}
function listenLocal(owner) {
  if (owner!==localSession) return;
  if (!localConsent.checked || document.hidden) { endLocal("Écoute arrêtée."); return; }
  try {
    const session = owner.recognition = new Dictation();
    session.processLocally = true;
    if (session.processLocally !== true) throw new Error();
    session.lang = "fr-FR";
    session.continuous = session.interimResults = false;
    const active = ()=>owner===localSession && owner.recognition===session;
    let text = "";
    localTimeout(owner,30000);
    session.onstart = ()=>{ if (active()) localStatus.textContent = "Je t’écoute sur cet appareil…"; };
    session.onresult = event=>{
      if (!active()) return;
      const result = event.results[event.resultIndex];
      if (!result?.isFinal || text) return;
      text = result[0]?.transcript?.trim() || "";
      if (text.length>1000) { endLocal("Phrase trop longue. Essaie une phrase plus courte."); return; }
    };
    session.onerror = event=>{
      if (!active()) return;
      if (event.error === "not-allowed" || event.error === "service-not-allowed") {
        endLocal("Le navigateur a refusé la dictée ou l’accès au micro.");
      } else if (event.error === "audio-capture") {
        endLocal("Le navigateur ne trouve pas de micro utilisable.");
      } else {
        endLocal("La dictée locale a été interrompue. Tu peux continuer par écrit.");
      }
    };
    session.onend = ()=>{
      if (!active()) return;
      owner.recognition = null;
      if (text) localTurn(owner,text);
      else endLocal("Aucune phrase détectée. Écoute arrêtée.");
    };
    session.start();
  } catch {
    endLocal("La dictée locale n’est pas disponible sur cet appareil.");
  }
}
localStart.onclick = async ()=>{
  if (localSession || !localConsent.checked || !speechStop.disabled || !liveCancel.disabled) {
    localStatus.textContent = "Arrête les autres captures et confirme l’enregistrement des phrases.";
    return;
  }
  if (typeof Dictation?.available !== "function" || !("processLocally" in Dictation.prototype)) {
    localStatus.textContent = "Ce navigateur ne permet pas de garantir une dictée hors ligne. Aucun micro activé.";
    return;
  }
  if (typeof window.SpeechSynthesisUtterance !== "function") {
    localStatus.textContent = "La lecture vocale n’est pas prise en charge par ce navigateur.";
    return;
  }
  if (!frenchVoice()) {
    localStatus.dataset.waitingVoice = "true";
    localStatus.textContent = "Aucune voix française locale détectée pour lire les réponses. Le micro est coupé.";
    return;
  }
  delete localStatus.dataset.waitingVoice;
  stopSpeech();
  const owner = localSession = {};
  localStart.disabled = true;
  localStop.disabled = false;
  localStatus.textContent = "Vérification de la dictée française. Le micro est encore coupé…";
  localTimeout(owner,10000);
  try {
    const availability = await Dictation.available(speechOptions);
    if (owner!==localSession) return;
    if (availability!=="available") {
      speechPrepare.hidden = availability!=="downloadable" || typeof Dictation.install!=="function";
      endLocal(!speechPrepare.hidden
        ? "Le français hors ligne peut être installé avec « Installer le français hors ligne ». Aucun micro activé."
        : availability === "downloading"
          ? "Téléchargement du français hors ligne en cours. Aucun micro activé."
          : "La dictée française hors ligne n’est pas disponible sur cet appareil. Aucun micro activé.");
      return;
    }
    localStatus.textContent = "Ouverture du micro. Attends « Je t’écoute » avant de parler.";
    listenLocal(owner);
  } catch {
    if (owner===localSession) endLocal("Vérification de la dictée locale impossible.");
  }
};
window.speechSynthesis?.addEventListener?.("voiceschanged", ()=>{
  if (localStatus.dataset.waitingVoice && frenchVoice()) {
    delete localStatus.dataset.waitingVoice;
    localStatus.textContent = "Voix française détectée pour lire les réponses. Le micro est coupé. Appuie à nouveau sur « Discuter sans Gemini » pour lancer la dictée.";
  }
});
localStop.onclick = ()=>endLocal("Écoute et lecture arrêtées.");
localConsent.onchange = ()=>{if (!localConsent.checked) endLocal("Accord retiré. Micro arrêté.");};
for (const event of ["pagehide","recipe-stop","recipe-logout"]) {
  window.addEventListener(event,()=>endLocal("Écoute arrêtée."));
}
document.addEventListener("visibilitychange",()=>{
  if (document.hidden) endLocal("Écoute arrêtée en quittant l’écran.");
});
field("voice").addEventListener("toggle",()=>{
  if (!field("voice").open) {
    endLocal("Écoute arrêtée.");
    clearDictation();
    resetLive();
  }
});

// Notes stay in the authenticated journal unless explicitly included in an export.
(() => {
  const panel = field("validation-panel"), note = field("validation-note");
  const stage = field("stage"), check = field("check"), form = field("observation");
  const scenario = field("scenario");
  field("pass").onclick = () => { outcome.value = "observed"; };
  field("fail").onclick = () => {
    outcome.value = "wrong";
    outcome.focus();
    status.textContent = "Choisis le motif puis enregistre.";
  };
  const outcome = field("outcome"), status = field("validation-status");
  const area = field("validation"), submit = field("record-check");
  let report, pendingAttempt, trace;
  const launch = field("launch-test"), back = field("return-test"), observation = field("trial-note");
  function focusTrial() {
    const n = Number(scenario.value);
    const target = ({
      3:"vision",4:"vision",5:"vision",6:"vision",7:"vision",8:"identity",9:"identity",
      10:"voice",11:"voice",12:"vision",13:"private-backup",14:"memory",
      17:"disposition",18:"disposition",19:"voice",20:"voice",26:"vision",27:"identity",
      28:"identity",29:"tones",32:"private-backup",34:"voice",36:"identity"
    })[n];
    if (target && field(target).hidden) {
      status.textContent = "Cette fonction exige le lanceur local avec comparaison et les accords des participants.";
      return;
    }
    back.hidden = false;
    back.textContent = "Verdict · essai " + n;
    if (target) {
      openPanel(target);
      // The control stays within reach after scrolling to the tool on mobile.
      field(target).append(back);
    } else {
      document.querySelector(".history-actions").append(back);
      field("message").focus();
    }
  }
  launch.onclick = focusTrial;
  back.onclick = () => {
    back.hidden = true;
    area.open = true;
    if (!field("attach-turn").checked && !field("external-sha").required) {
      trace = lastRecipeTurn;
      field("turn-code").textContent = trace || "";
      field("trace-option").hidden = !trace;
    }
    field("device").focus();
    form.scrollIntoView({block:"center"});
  };
  const labels = ["Architecture cognitive", "Mémoire", "Langage", "Communication",
    "Perception", "Raisonnement", "Personnalité", "Autonomie", "Interface"];
  labels.forEach((name,i) => stage.add(new Option(name, String.fromCharCode(65+i))));
  function paragraph(parent, text) {
    const row = document.createElement("p");
    row.textContent = text;
    parent.append(row);
  }
  function showAttempts() {
    const list = field("attempts");
    list.replaceChildren();
    const rows = report.attempts.filter(a => a.objective === check.value);
    if (!rows.length) paragraph(list,"Aucun essai enregistré pour cet objectif.");
    for (const a of rows) {
      paragraph(list,[a.scenario && "Essai " + a.scenario, a.recorded_at + " UTC", a.device, a.outcome === "observed" ?
        "Test humain réussi" : "Test humain échoué", report.outcomes[a.outcome],
        a.note, a.elapsed_ms === null ? "" : a.elapsed_ms + " ms", a.version || "Version inconnue",
        a.timings && Object.entries(a.timings).map(([k,v])=>k + " " + v).join(" · "),
        a.turn && "Échange " + a.turn].filter(Boolean).join(" · "));
    }
  }
  function protocol() {
    const item = report.objectives.find(o => o.id === check.value);
    const box = field("protocol");
    box.replaceChildren();
    paragraph(box,item.status + " · " + item.module);
    paragraph(box,item.conditions);
    const probe = item.scenarios.find(s => s.number === Number(scenario.value));
    back.hidden = true;
    launch.hidden = !probe;
    observation.value = "";
    field("include-notes").checked = false;
    if (probe) {
      paragraph(box, probe.goals.join(" · "));
      launch.textContent = report.attempts.some(a => a.scenario === probe.number) ?
        "Refaire cet essai" : "Lancer cet essai";
    }
    paragraph(box,probe ? probe.exercise : item.exercise);
    if (probe) {
      paragraph(box, probe.device + " · environ " + probe.minutes + " min");
      paragraph(box, probe.setup);
      paragraph(box, probe.instructions);
      paragraph(box, "Réussite attendue — " + probe.expected);
      paragraph(box, "Échec — " + probe.failure);
      paragraph(box, "À relever — " + probe.evidence);
    }
    paragraph(box,item.comparison);
    paragraph(box,item.scope === "externe" ? "Version normale à préciser ci-dessous." : "Recette · " + (report.version || "Version inconnue"));

    paragraph(box,"Critère de Chappie normal — " + item.expected);
    paragraph(box,"En cas d’échec — " + item.diagnostic);
    const proof = document.createElement("details");
    const title = document.createElement("summary");
    title.textContent = "Preuves du registre inclus dans cette version";
    paragraph(proof, ({auto:"Test automatique", simulation:"Simulation", partial:"Partiel"})[item.normal.state] || item.normal.state);
    proof.append(title);
    paragraph(proof,[item.normal.state, item.normal.validated_commit, ...item.normal.tests].join(" · "));
    box.append(proof);
    const external = item.scope === "externe";
    field("external-label").hidden = !external;
    field("external-sha").required = external;
    field("external-sha").value = "";
    outcome.replaceChildren(new Option("Sélectionner un résultat",""));
    for (const [key,label] of Object.entries(report.outcomes)) {
      if (external || key !== "observed" || item.status !== "Bloqué") outcome.add(new Option(label,key));
    }
    field("pass").disabled = (!external && item.status === "Bloqué") || (report.hosted && probe?.local_only);
    if (report.hosted && probe?.local_only) {
      paragraph(box,"Reprise persistante à essayer sur PC uniquement.");
      outcome.querySelector('option[value="observed"]')?.remove();
    }
    field("elapsed").value = "";
    field("attach-turn").checked = false;
    trace = field("external-sha").required ? null : lastRecipeTurn;
    field("trace-option").hidden = !trace;
    field("turn-code").textContent = trace || "";
    status.textContent = "";
    showAttempts();
  }
  function selectStage() {
    check.replaceChildren();
    report.objectives.filter(o => o.id.startsWith(stage.value)).forEach(o => {
      const row = report.attempts.find(a => !a.scenario && a.objective === o.id && a.version && o.scope === "recette" && a.version === report.version);
      const mark = row ? (row.outcome === "observed" ? "✓ " : "✗ ") : "";
      check.add(new Option(mark + o.id + " · " + o.title, o.id));
    });
    protocol();
  }
  function refreshCampaign() {
    const value = scenario.value;
    scenario.replaceChildren(new Option("Tous les objectifs",""));
    const probes = report.objectives.flatMap(o => o.scenarios.map(p => ({...p, objective:o.id})));
    for (const p of probes.sort((a,b) => a.number-b.number)) {
      const row = report.attempts.find(a => a.scenario === p.number && a.version && a.version === report.version);
      const mark = row ? (row.outcome === "observed" ? "✓ " : "✗ ") : "";
      const option = new Option(mark + p.number + " · " + p.exercise, String(p.number));
      option.dataset.target = p.objective;
      scenario.add(option);
    }
    scenario.value = value;
    const latest = new Map();
    for (const a of report.attempts) {
      if (a.scenario && report.version && a.version === report.version && !latest.has(a.scenario)) {
        latest.set(a.scenario, a.outcome);
      }
    }
    const passed = [...latest.values()].filter(v => v === "observed").length;
    field("campaign-summary").textContent = "Essais humains sur cette version · " +
      passed + " réussis · " + (latest.size-passed) + " en échec · " +
      (probes.length-latest.size) + " sans verdict. Dernier essai par scénario.";

  }
  scenario.onchange = () => {
    const target = scenario.selectedOptions[0].dataset.target;
    if (target) {
      stage.value = target[0];
      selectStage();
      check.value = target;
    }
    protocol();
  };
  stage.onchange = () => { scenario.value = ""; selectStage(); };
  check.onchange = () => { scenario.value = ""; protocol(); };
  area.ontoggle = async () => {
    if (!area.open || submit.disabled) return;
    if (report) {
      if (!field("attach-turn").checked) {
        trace = field("external-sha").required ? null : lastRecipeTurn;
        field("turn-code").textContent = trace || "";
        field("trace-option").hidden = !trace;
      }
      return;
    }
    note.textContent = "Chargement…";
    try {
      const response = await fetch("/recipe/validation",{headers:auth(), credentials:"omit"});
      if (!response.ok) throw Error();
      report = await response.json();
      refreshCampaign();
      note.textContent = (report.version || "Version non vérifiée") +
        (report.hosted ? " · Serveur temporaire. Exporte tes essais avant un redémarrage." : " · Journal du dossier de recette.");
      selectStage();
      panel.hidden = false;
    } catch {
      report = null;
      note.textContent = "Checklist indisponible. Referme puis rouvre le centre.";
    }
  };
  form.onsubmit = async event => {
    event.preventDefault();
    if (submit.disabled) return;
    const data = {note:observation.value.trim() || null, session:report.session, objective:check.value, scenario:Number(scenario.value)||null, device:field("device").value,
      external_version:field("external-sha").value || null,
      outcome:outcome.value, turn:field("attach-turn").checked ? trace : null,
      elapsed_ms:field("elapsed").value === "" ? null : Number(field("elapsed").value)};
    if (data.turn && trace === lastRecipeTurn) data.timings = lastTimings;
    const key = JSON.stringify(data);
    if (pendingAttempt?.key !== key) pendingAttempt = {key, id:crypto.randomUUID()};
    scenario.disabled = stage.disabled = check.disabled = submit.disabled = true;
    try {
      const response = await fetch("/recipe/validation",{method:"POST", credentials:"omit",
        headers:{...auth(),"Content-Type":"application/json"},
        body:JSON.stringify({...data,attempt:pendingAttempt.id})});
      if (response.status === 422) {
        status.textContent = "Enregistrement refusé. Vérifie le scénario, la référence et retire toute donnée sensible de la note.";
        return;
      }
      if (!response.ok) throw Error();
      const saved = await response.json();
      report.attempts.unshift(saved);
      refreshCampaign();
      pendingAttempt = null;
      const selected = check.value;
      selectStage();
      check.value = selected;
      protocol();
      status.textContent = "Essai enregistré.";
    } catch {
      status.textContent = "Enregistrement non confirmé. Réessaie ou recharge après un redémarrage.";
    } finally { scenario.disabled = stage.disabled = check.disabled = submit.disabled = false; }
  };
  field("download-checks").onclick = () => {
    const {objectives,version,outcomes} = report;
    const attempts = field("include-notes").checked ? report.attempts :
      report.attempts.map(({note, ...rest}) => rest);
    field("include-notes").checked = false;
    const file = new Blob([JSON.stringify({version,objectives,outcomes,attempts},null,2)],{type:"application/json"});
    const link = document.createElement("a");
    link.href = URL.createObjectURL(file);
    link.download = "chappie-essais.json";
    link.click();
    setTimeout(()=>URL.revokeObjectURL(link.href),30000);
  };
})();

async function inspectDisposition(observation) {
  const panel = field("affect");
  const button = field("causal").querySelector("button");
  if (button.disabled) return;
  button.disabled = true;
  try {
    const response = await fetch(observation ? "/recipe/observation" : "/recipe/disposition",
      observation ? {method:"POST", headers:{...auth(),"Content-Type":"application/json"},
        body:JSON.stringify(observation), credentials:"omit"} : {headers:auth(), credentials:"omit"});
    if (!response.ok) throw Error();
    const {history,proposal} = await response.json();
    if (observation) field("causal").reset();
    panel.replaceChildren();
    for (const event of history) {
      const p = document.createElement("p"), s = event.state;
      p.textContent = s ? [event.event_label, "joie " + s.joy, "curiosité " + s.curiosity,
        "peur " + s.fear, "frustration " + s.frustration, "tristesse " + s.sadness, "énergie " + s.energy].join(" · ") : "État non vérifiable";
      panel.append(p);
    }
    const question = proposal.question;
    panel.append(document.createTextNode(question ? question.topic + " — " + question.prompt :
      "Aucune initiative pour le moment. Il faut trois échanges cohérents et une observation à explorer."));
  } catch {
    panel.textContent = "État indisponible. Vérifie la connexion puis actualise.";
  } finally { button.disabled = false; }
}
field("inspect").onclick = () => inspectDisposition();
field("causal").onsubmit = event => {
  event.preventDefault();
  inspectDisposition({event:field("event-name").value, outcome:field("consequence").value,
    confirmed:field("approve-event").checked});
};

(() => {
  const button = field("backup-download"), result = field("backup-result");
  const key = field("backup-key"), confirmation = field("backup-again");
  let controller;
  function clear() { key.value = confirmation.value = ""; }
  window.addEventListener("recipe-logout", () => {
    controller?.abort();
    clear();
    result.textContent = "";
  });
  button.onclick = async () => {
    if (key.value.trim().length < 16 || confirmation.value !== key.value ||
        key.value === field("token").value.trim()) {
      result.textContent = "Choisis une phrase distincte du jeton, de 16 caractères minimum, et confirme-la.";
      return;
    }
    button.disabled = true;
    controller = new AbortController();
    result.textContent = "Chiffrement en cours…";
    try {
      const transfer = fetch("/recipe/memory/export", {method:"POST", cache:"no-store",
        signal:controller.signal, credentials:"omit", body:key.value,
        headers:{...auth(), "X-Recipe-Export":"encrypted"}});
      clear();
      const response = await transfer;
      if (!response.ok) throw Error();
      const blob = await response.blob();
      if (controller.signal.aborted) return;
      const link = document.createElement("a");
      link.href = URL.createObjectURL(blob);
      link.download = "Chappie-" + Date.now() + ".ceui";
      link.click();
      setTimeout(()=>URL.revokeObjectURL(link.href),60000);
      result.textContent = "Téléchargement demandé. Vérifie le fichier et sa restauration avant toute mise à jour.";
    } catch {
      if (!controller.signal.aborted) result.textContent = "Échec de la sauvegarde. Conserve la session.";
    } finally { button.disabled = false; clear(); }
  };
})();
