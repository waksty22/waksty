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
function allowCameraActions(enabled) {
  [cameraSend, cameraTeach, cameraRecall].forEach((button) => { button.disabled = !enabled; });
}
let stream = null;
let generation = 0;
let upload = null;

function stopCamera(message = "") {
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
      cameraResult.textContent = mode === "check" ? "Réception de l’image non confirmée."
        : "Silhouette non exploitable. Place un seul objet devant un fond uni et laisse une marge.";
      return;
    }
    const result = await response.json();
    if (active !== generation) return;
    if (mode === "teach") {
      cameraResult.textContent = result.learned ? "Silhouette enseignée : " + result.word + "." : "Enseignement non confirmé.";
      field("visual-confirmed").checked = false;
      field("visual-word").value = "";
      return;
    }
    if (mode === "recall") {
      cameraResult.textContent = result.candidate ? "Ressemblance avec « " + result.candidate + " » (à confirmer)."
        : result.conflict ? "Plusieurs silhouettes correspondent. Aucun nom proposé."
        : "Je ne retrouve pas cette silhouette.";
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
