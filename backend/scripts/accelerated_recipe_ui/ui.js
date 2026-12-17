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
