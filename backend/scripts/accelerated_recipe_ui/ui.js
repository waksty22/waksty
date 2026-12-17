"use strict";
const field = (id) => document.getElementById(id);
field("turn").addEventListener("submit", async (event) => {
  event.preventDefault();
  const result = field("result");
  const button = field("submit");
  const payload = {message: field("message").value.trim()};
  const word = field("word").value.trim();
  const meaning = field("meaning").value.trim();
  if (word || meaning || field("confirmed").checked) {
    if (!word || !meaning || !field("confirmed").checked) {
      result.textContent = "Renseigne le mot, sa définition et confirme l’enseignement.";
      return;
    }
    payload.message = word + " désigne " + meaning;
    payload.lesson = {word, meaning, confirmed: true};
  } else if (!payload.message) {
    result.textContent = "Saisis le mot que tu veux rappeler.";
    return;
  }
  button.disabled = true;
  result.textContent = "En cours…";
  try {
    const response = await fetch("/recipe/chat", {
      method: "POST",
      credentials: "omit",
      cache: "no-store",
      headers: {"Content-Type": "application/json",
                "Authorization": "Bearer " + field("token").value.trim()},
      body: JSON.stringify(payload)
    });
    if (!response.ok) {
      result.textContent = response.status === 401
        ? "Le jeton de recette n’est pas reconnu."
        : "Le tour a échoué. Vérifie le rappel avant de renvoyer un enseignement.";
      return;
    }
    const turn = await response.json();
    result.textContent = turn.personal_learning ? "Enseignement enregistré." : turn.reply;
    field("message").value = "";
    field("word").value = "";
    field("meaning").value = "";
    field("confirmed").checked = false;
  } catch {
    result.textContent = "Connexion interrompue. Vérifie le rappel avant de réessayer.";
  } finally {
    button.disabled = false;
  }
});

const camera = field("camera-preview");
const cameraResult = field("camera-result");
const cameraStart = field("camera-start");
const cameraStop = field("camera-stop");
const cameraSend = field("camera-send");
const cameraTeach = field("camera-teach");
const cameraRecall = field("camera-recall");
const voiceButton = field("camera-read");
const voiceStatus = field("camera-voice-status");
let lastVisualResult = "";
let utterance = null;
const silhouetteHints = new Map([
  ["busy_border", "Le fond touche le contour. Éloigne l’objet des bords et choisis un fond uni."],
  ["low_contrast", "Je ne distingue pas l’objet du fond. Essaie un fond d’une autre couleur."],
  ["multiple_shapes", "Je vois plusieurs formes séparées. Montre un seul objet."],
  ["object_too_large", "L’objet occupe presque tout le cadre. Recule un peu."],
  ["object_too_small", "L’objet est trop petit ou trop fin. Rapproche-le."],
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

voiceButton.addEventListener("click", () => {
  const synth = window.speechSynthesis;
  const french = synth?.getVoices().find((voice) =>
    voice.localService === true && /^fr(?:[-_]|$)/i.test(voice.lang));
  if (!french || typeof window.SpeechSynthesisUtterance !== "function") {
    voiceStatus.textContent = "Pas de voix française locale disponible. Le résultat reste affiché.";
    return;
  }
  stopSpeech();
  voiceStatus.textContent = "";
  const reading = new SpeechSynthesisUtterance(lastVisualResult);
  reading.voice = french;
  reading.lang = french.lang;
  utterance = reading;
  reading.onend = () => { if (utterance === reading) utterance = null; };
  reading.onerror = () => {
    if (utterance !== reading) return;
    utterance = null;
    voiceStatus.textContent = "Lecture locale indisponible. Le résultat reste affiché.";
  };
  synth.speak(reading);
});
function allowCameraActions(enabled) {
  [cameraSend, cameraTeach, cameraRecall].forEach((button) => { button.disabled = !enabled; });
}
let stream = null;
let generation = 0;
let upload = null;

function stopCamera(message = "") {
  stopSpeech();
  generation += 1;
  if (upload) upload.abort();
  upload = null;
  if (stream) stream.getTracks().forEach((track) => track.stop());
  stream = null;
  camera.srcObject = null;
  camera.hidden = true;
  cameraStart.disabled = false;
  cameraStop.disabled = true;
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
  cameraStop.disabled = false;
  try {
    const acquired = await navigator.mediaDevices.getUserMedia({video: true, audio: false});
    if (attempt !== generation) {
      acquired.getTracks().forEach((track) => track.stop());
      return;
    }
    stream = acquired;
    camera.srcObject = stream;
    camera.hidden = false;
    await camera.play();
    if (attempt !== generation) return;
    stream.getVideoTracks().forEach((track) => track.addEventListener("ended", () => {
      if (attempt === generation) stopCamera("Caméra déconnectée.");
    }));
    allowCameraActions(true);
    cameraResult.textContent = "Aperçu actif. Aucune image envoyée.";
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
  if (mode === "teach") {
    const word = field("visual-word").value.trim();
    if (!word || !field("visual-confirmed").checked) {
      cameraResult.textContent = "Indique le nom de l’objet et confirme que l’image le montre.";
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
    const limit = mode === "check" ? 320 : 96;
    const scale = Math.min(1, limit / Math.max(camera.videoWidth, camera.videoHeight));
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(camera.videoWidth * scale));
    canvas.height = Math.max(1, Math.round(camera.videoHeight * scale));
    const context = canvas.getContext("2d");
    context.drawImage(camera, 0, 0, canvas.width, canvas.height);
    const frame = context.getImageData(0, 0, canvas.width, canvas.height).data;
    const query = "?width=" + canvas.width + "&height=" + canvas.height +
                  (mode === "teach" ? "&confirmed=true" : "");
    const response = await fetch("/recipe/camera/" + mode + query, {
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
          (mode === "teach" && response.status === 422 ? "Indique un seul nom valide pour l’objet."
            : "Silhouette non exploitable. Vérifie le cadrage."));
      return;
    }
    const result = await response.json();
    if (active !== generation) return;
    if (mode === "teach") {
      visualResult(result.learned ? "Silhouette enseignée : " + result.word + "." : "Enseignement non confirmé.");
      field("visual-confirmed").checked = false;
      field("visual-word").value = "";
      return;
    }
    if (mode === "recall") {
      visualResult(result.candidate ? "Ressemblance avec « " + result.candidate + " » (à confirmer)."
        : result.conflict ? "Ce contour ressemble à plusieurs objets appris. Je ne peux pas choisir un nom."
        : "Je ne retrouve pas cette silhouette. Montre le même côté sur un fond uni.");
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
cameraSend.addEventListener("click", () => sendFrame("check"));
cameraTeach.addEventListener("click", () => sendFrame("teach"));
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
