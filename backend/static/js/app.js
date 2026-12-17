'use strict';

import { initWebSocket } from './websocket.js';
import { playTextToSpeech, initSpeechRecognition, initLiveAudioStream, playAudioChunk, interruptAudioPlayback } from './audio.js';
import { correctDefinition } from './vocabulary.js';
import { apiCall } from './api.js';

document.addEventListener("DOMContentLoaded", () => {
    console.log("Initialisation de l'application modulaire Chappie V34...");

    // Fonction centralisée et robuste pour récupérer le token de partout
    function getToken() {
        const desktop = document.getElementById("token");
        const mobile = document.getElementById("tokenMobile");
        const memory = document.getElementById("tokenMemory");
        
        return desktop?.value?.trim() || mobile?.value?.trim() || memory?.value?.trim() || "";
    }

    // Synchronisation globale des champs de token (appelée par oninput dans le HTML)
    let goalsVersion = 0;
    let sentenceVersion = 0;
    let vocabularyVersion = 0;
    window.syncTokens = function(source) {
        goalsVersion++;
        sentenceVersion++;
        vocabularyVersion++;
        const sentence = document.getElementById("sentenceText");
        if (sentence) sentence.value = "";
        const check = document.getElementById("sentenceCheck");
        if (check) check.disabled = false;
        for (const id of ["personalGoalProposals", "personalGoalsList", "personalGoalsStatus", "goalPriority", "sentenceResult", "vocabularyOutput"]) {
            document.getElementById(id)?.replaceChildren();
        }
        const compare = document.getElementById("compareGoals");
        if (compare) {
            compare.disabled = true;
            compare.onclick = null;
        }
        const ids = { desktop: "token", mobile: "tokenMobile", memory: "tokenMemory" };
        const tokenVal = document.getElementById(ids[source])?.value?.trim() ?? getToken();
        // Editing or clearing credentials ends any session started under the old identity.
        if (liveStarting || liveRecorder || liveSocket) window.stopLive();
        if (locationStarting || locationSessionId) window.stopLocationTracking(true);
        if (cameraStarting || mediaStream) window.stopCamera();
        ["token", "tokenMobile", "tokenMemory"].forEach(id => {
            const el = document.getElementById(id);
            if (el && el.value !== tokenVal) {
                el.value = tokenVal;
            }
        });
    };

    // ==========================================
    // EXPOSITION GLOBALE DES FONCTIONS (HTML ONCLICK)
    // ==========================================

    window.fetchPsychology = async function() {
        const token = getToken();
        if (!token) {
            alert("Veuillez saisir votre jeton API.");
            return;
        }
        try {
            const data = await apiCall('/api/emotions', {
                method: 'GET',
                headers: { 'Authorization': `Bearer ${token}` }
            });
            if (data && data.emotions) {
                const statValues = document.querySelectorAll('.stat-card .stat-value');
                if (statValues.length >= 3) {
                    statValues[0].textContent = Math.round(data.emotions.energy ?? 0) + '%';
                    statValues[1].textContent = Math.round(data.emotions.joy ?? 0) + '%';
                    statValues[2].textContent = Math.round(data.emotions.curiosity ?? 0) + '%';
                }
            }
            const statusEl = document.getElementById('status');
            if (statusEl) statusEl.textContent = "États généraux actualisés.";
        } catch (error) {
            console.error("Erreur fetchPsychology :", error);
            const statusEl = document.getElementById('status');
            if (statusEl) statusEl.textContent = "Erreur de mise à jour des états.";
        }
    };

    const exercise = document.getElementById("sentenceForm");
    if (exercise) {
        const input = document.getElementById("sentenceText");
        const output = document.getElementById("sentenceResult");
        const check = document.getElementById("sentenceCheck");
        input.addEventListener("input", () => {
            sentenceVersion++;
            output.textContent = "";
            check.disabled = false;
        });
        exercise.addEventListener("submit", async event => {
            event.preventDefault();
            const text = input.value.trim();
            if (!text || check.disabled) return;
            const version = ++sentenceVersion;
            check.disabled = true;
            output.textContent = "Vérification en cours…";
            try {
                const result = await apiCall("/api/language/sentence", { method: "POST", body: { text } });
                if (version !== sentenceVersion) return;
                if (result.sentence) {
                    const source = result.relation.source_type === "confirmed" ? "confirmée" : "enseignée";
                    output.textContent = result.sentence + " Relation " + source + " n° " + result.relation.id + ".";
                } else if (result.reason === "insufficient_vocabulary") {
                    output.textContent = "Mots à valider avant de composer cette phrase — " + result.missing.join(", ");
                } else if (result.reason === "ambiguous") {
                    output.textContent = "Plusieurs relations correspondent. Précise le sujet ou le complément.";
                } else {
                    output.textContent = "Je ne connais pas encore de relation vérifiée pour cette phrase.";
                }
            } catch (error) {
                if (version === sentenceVersion) output.textContent = "Vérification impossible. " + error.message;
            } finally {
                if (version === sentenceVersion) check.disabled = false;
            }
        });
    }

    window.loadVocabulary = async function() {
        const version = ++vocabularyVersion;
        const token = getToken();
        try {
            const data = await apiCall('/api/language/vocabulary', {
                headers: { 'Authorization': 'Bearer ' + token }
            });
            if (version !== vocabularyVersion) return;
            const output = document.getElementById('vocabularyOutput');
            if (output) output.textContent = (data.vocabulary || []).map(item =>
                item.word + ' — ' + item.state + (item.meaning ? ' : ' + item.meaning : '')
            ).join('\n') || 'Aucun mot appris pour le moment.';
        } catch (error) {
            if (version !== vocabularyVersion) return;
            const output = document.getElementById('vocabularyOutput');
            if (output) output.textContent = 'Erreur : ' + error.message;
        }
    };

    window.correctVocabulary = async function() {
        const fields = {
            word: document.getElementById('teachWord').value.trim(),
            meaning: document.getElementById('teachMeaning').value.trim(),
            evidence: document.getElementById('teachEvidence').value.trim()
        };
        try {
            const changed = await correctDefinition(fields, message => window.confirm(message),
                (url, options) => apiCall(url, {
                    ...options, headers: { 'Authorization': 'Bearer ' + getToken() }
                }));
            if (changed) await window.loadVocabulary();
        } catch (error) { alert(error.message); }
    };

    window.teachVocabulary = async function() {
        const word = document.getElementById('teachWord')?.value?.trim();
        const state = document.getElementById('teachState')?.value || 'heard';
        const meaning = document.getElementById('teachMeaning')?.value?.trim() || '';
        const evidence = document.getElementById('teachEvidence')?.value?.trim() || '';
        const token = getToken();
        if (!word) return alert('Saisis un mot à enseigner.');
        if (state === 'heard' && meaning) {
            return alert('Laisse la signification vide pour une simple exposition.');
        }
        if (state !== 'heard' && evidence.length < 20) {
            return alert('Décris une preuve concrète (20 caractères minimum) avant de valider cette étape.');
        }
        if ((state === 'understood' || state === 'usable') && !meaning) {
            return alert('Ajoute une définition ou une explication pour valider cette étape.');
        }
        try {
            await apiCall('/api/language/teach', {
                method: 'POST',
                headers: { 'Authorization': 'Bearer ' + token },
                body: {
                    user_id: 'creator', word, state, meaning, evidence: evidence || 'Mot entendu dans une interaction.',
                    supervisor_approved: state !== 'heard'
                }
            });
            await window.loadVocabulary();
        } catch (error) { alert(error.message); }
    };

    window.associateVisionWord = async function() {
        const word = document.getElementById("visionWord")?.value?.trim();
        const observationId = document.getElementById("visionObservationId")?.value?.trim();
        const evidence = document.getElementById("visionEvidence")?.value?.trim();
        const token = getToken();
        if (!word || !observationId) {
            alert("Sélectionne une observation visuelle et indique le mot à associer.");
            return;
        }
        if (!evidence || evidence.length > 500) {
            alert("Décris la preuve visuelle observée (1 à 500 caractères).");
            return;
        }
        try {
            const result = await apiCall("/api/vision/associate", {
                method: "POST",
                headers: { "Authorization": "Bearer " + token },
                body: {
                    word: word,
                    observation_id: observationId,
                    evidence: evidence
                }
            });
            const status = document.getElementById("visionObservationStatus");
            if (status) status.textContent =
                "Association enregistrée : " + result.association.word
                + " ↔ observation visuelle. Le mot n'est pas automatiquement compris.";
        } catch (error) {
            alert(error.message);
        }
    };

    window.loadSensoryObservations = async function() {
        const token = getToken();
        const output = document.getElementById("sensoryHistory");
        if (!output) return;
        try {
            const data = await apiCall("/api/senses/observations", {
                headers: { "Authorization": "Bearer " + token }
            });
            output.replaceChildren();
            const observations = Array.isArray(data.observations) ? data.observations : [];
            if (!observations.length) {
                output.textContent = "Aucune expérience sensorielle enregistrée.";
            } else {
                observations.forEach(item => {
                    const card = document.createElement("div");
                    card.className = "panel";
                    card.style.marginTop = "10px";

                    const heading = document.createElement("h5");
                    const modality = item.modality === "vision" ? "Vision" : "Audio";
                    heading.textContent = modality + " · " + String(item.source || "source inconnue");
                    card.appendChild(heading);

                    const content = document.createElement("p");
                    content.textContent = String(item.content || "Observation vide.");
                    card.appendChild(content);

                    const metadata = item.metadata && typeof item.metadata === "object"
                        ? item.metadata : {};
                    if (item.modality === "vision") {
                        const provenance = document.createElement("p");
                        provenance.className = "muted";
                        const details = [];
                        if (metadata.model) details.push("Modèle : " + String(metadata.model));
                        if (metadata.session_id) details.push("Session : " + String(metadata.session_id));
                        if (Number.isSafeInteger(metadata.frame_sequence)) {
                            details.push("Trame : " + String(metadata.frame_sequence));
                        }
                        if (metadata.semantic_analysis_performed === true) {
                            details.push("Analyse sémantique effectuée");
                        } else {
                            details.push("Réception technique uniquement");
                        }
                        if (metadata.human_review_required === true) {
                            details.push("Validation humaine requise");
                        }
                        provenance.textContent = details.join(" · ");
                        card.appendChild(provenance);

                        if (
                            metadata.semantic_analysis_performed === true
                            && metadata.human_review_required === true
                            && metadata.is_learned_fact === false
                            && typeof item.observation_id === "string"
                            && item.observation_id
                        ) {
                            const select = document.createElement("button");
                            select.type = "button";
                            select.className = "secondary";
                            select.textContent = "Sélectionner pour associer un mot";
                            select.addEventListener("click", () => {
                                const field = document.getElementById("visionObservationId");
                                const status = document.getElementById("visionObservationStatus");
                                if (field) field.value = item.observation_id;
                                if (status) {
                                    status.textContent =
                                        "Observation " + item.observation_id
                                        + " sélectionnée. Enseigne ou vérifie le mot avant de l'associer.";
                                }
                            });
                            card.appendChild(select);
                        }
                    }
                    output.appendChild(card);
                });
            }
            if (window.loadPerceptionFusions) await window.loadPerceptionFusions();
        } catch (error) {
            output.textContent = "Erreur : " + error.message;
        }
    };

    window.loadPerceptionFusions = async function() {
        const token = getToken();
        const container = document.getElementById("perceptionFusionList");
        const status = document.getElementById("perceptionFusionStatus");
        if (!container) return;
        try {
            const data = await apiCall("/api/perception/fusions", {
                headers: { "Authorization": "Bearer " + token }
            });
            container.replaceChildren();
            const fusions = Array.isArray(data.fusions) ? data.fusions : [];
            if (!fusions.length) {
                container.textContent = "Aucun rapprochement audio/vision à examiner.";
            } else {
                fusions.forEach(item => {
                    const card = document.createElement("div");
                    card.className = "panel";
                    card.style.marginTop = "10px";

                    const evidence = item.evidence && typeof item.evidence === "object"
                        ? item.evidence : {};
                    const heading = document.createElement("h5");
                    const delta = Number(item.time_delta_seconds);
                    heading.textContent = "Candidat #" + String(item.id)
                        + (Number.isFinite(delta) ? " · écart " + delta.toFixed(2) + " s" : "");
                    card.appendChild(heading);

                    const state = document.createElement("p");
                    state.className = "status";
                    state.textContent = "Statut : " + String(item.status || "inconnu");
                    card.appendChild(state);

                    const audio = document.createElement("p");
                    audio.textContent = "Audio : " + (
                        typeof evidence.audio_excerpt === "string" ? evidence.audio_excerpt : "—"
                    );
                    card.appendChild(audio);

                    const vision = document.createElement("p");
                    vision.textContent = "Vision : " + (
                        typeof evidence.vision_excerpt === "string" ? evidence.vision_excerpt : "—"
                    );
                    card.appendChild(vision);

                    const warning = document.createElement("p");
                    warning.className = "muted small";
                    warning.textContent = "Une proximité temporelle ne prouve pas que le son et l'image représentent la même chose.";
                    card.appendChild(warning);

                    if (item.status === "candidate") {
                        const label = document.createElement("label");
                        label.textContent = "Preuve ou observation justifiant la décision";
                        card.appendChild(label);

                        const proof = document.createElement("textarea");
                        proof.rows = 2;
                        proof.maxLength = 1000;
                        proof.placeholder = "Décris ce qui permet de confirmer ou de rejeter ce rapprochement (1 à 1000 caractères).";
                        card.appendChild(proof);

                        const actions = document.createElement("div");
                        actions.className = "row-btns";
                        const confirm = document.createElement("button");
                        confirm.type = "button";
                        confirm.textContent = "Confirmer";
                        const reject = document.createElement("button");
                        reject.type = "button";
                        reject.className = "secondary";
                        reject.textContent = "Rejeter";

                        const submit = async decision => {
                            confirm.disabled = true;
                            reject.disabled = true;
                            const saved = await window.reviewPerceptionFusion(
                                item.id, decision, proof.value
                            );
                            if (!saved) {
                                confirm.disabled = false;
                                reject.disabled = false;
                            }
                        };
                        confirm.addEventListener("click", () => submit("confirm"));
                        reject.addEventListener("click", () => submit("reject"));
                        actions.append(confirm, reject);
                        card.appendChild(actions);
                    }

                    if (item.status === "confirmed") {
                        const promotion = evidence.semantic_promotion
                            && typeof evidence.semantic_promotion === "object"
                            ? evidence.semantic_promotion : null;
                        if (promotion && promotion.promoted === true) {
                            const learned = document.createElement("p");
                            learned.className = "status";
                            learned.textContent = "Apprentissage confirmé : " + String(promotion.object_label || "objet")
                                + " est maintenant relié aux observations audio et visuelle.";
                            card.appendChild(learned);
                        } else {
                            const label = document.createElement("label");
                            label.textContent = "Nom de l'objet ou de l'élément identifié";
                            card.appendChild(label);
                            const objectName = document.createElement("input");
                            objectName.type = "text";
                            objectName.maxLength = 120;
                            objectName.placeholder = "Ex. : tasse";
                            card.appendChild(objectName);
                            const proofLabel = document.createElement("label");
                            proofLabel.textContent = "Preuve explicite de l'identité commune";
                            card.appendChild(proofLabel);
                            const proof = document.createElement("textarea");
                            proof.rows = 2;
                            proof.maxLength = 1000;
                            proof.placeholder = "Explique pourquoi le son et l'image désignent bien cet élément.";
                            card.appendChild(proof);
                            const learn = document.createElement("button");
                            learn.type = "button";
                            learn.textContent = "Enregistrer cet apprentissage";
                            learn.addEventListener("click", async () => {
                                learn.disabled = true;
                                const saved = await window.promotePerceptionFusion(
                                    item.id, objectName.value, proof.value
                                );
                                if (!saved) learn.disabled = false;
                            });
                            card.appendChild(learn);
                        }
                    }

                    container.appendChild(card);
                });
            }
            if (status) {
                status.textContent = data.semantic_validation_required
                    ? "Les rapprochements restent des candidats tant qu'une validation humaine avec preuve n'a pas été enregistrée."
                    : "Rapprochements actualisés.";
            }
        } catch (error) {
            container.textContent = "Erreur : " + error.message;
            if (status) status.textContent = "Impossible de charger les rapprochements.";
        }
    };

    window.reviewPerceptionFusion = async function(candidateId, decision, evidence) {
        const id = Number(candidateId);
        const proof = typeof evidence === "string" ? evidence.trim() : "";
        if (!Number.isSafeInteger(id) || id < 1 || !["confirm", "reject"].includes(decision)) {
            alert("Décision de rapprochement invalide.");
            return false;
        }
        if (!proof || proof.length > 1000) {
            alert("Ajoute une preuve de validation entre 1 et 1000 caractères.");
            return false;
        }
        try {
            const result = await apiCall(
                "/api/perception/fusions/" + id + "/review",
                {
                    method: "POST",
                    headers: { "Authorization": "Bearer " + getToken() },
                    body: { decision, evidence: proof }
                }
            );
            const review = result.review || {};
            const status = document.getElementById("perceptionFusionStatus");
            if (status) {
                status.textContent = "Candidat #" + id + " : " + String(review.status || decision)
                    + ". Aucun fait du monde n'a été créé automatiquement.";
            }
            await window.loadPerceptionFusions();
            return true;
        } catch (error) {
            alert(error.message);
            return false;
        }
    };

    window.promotePerceptionFusion = async function(candidateId, objectLabel, evidence) {
        const id = Number(candidateId);
        const label = typeof objectLabel === "string" ? objectLabel.trim() : "";
        const proof = typeof evidence === "string" ? evidence.trim() : "";
        if (!Number.isSafeInteger(id) || id < 1 || !label || label.length > 120 || !proof || proof.length > 1000) {
            alert("Renseigne un nom d'objet et une preuve explicite (1 à 1000 caractères).");
            return false;
        }
        try {
            const result = await apiCall(
                "/api/perception/fusions/" + id + "/learn",
                {
                    method: "POST",
                    headers: { "Authorization": "Bearer " + getToken() },
                    body: { object_label: label, evidence: proof }
                }
            );
            const promotion = result.promotion || {};
            const status = document.getElementById("perceptionFusionStatus");
            if (status) {
                status.textContent = "Apprentissage enregistré : " + String(promotion.object_label || label)
                    + " est relié aux observations audio et visuelle dans le modèle du monde.";
            }
            await window.loadPerceptionFusions();
            if (window.loadKnownObjects) await window.loadKnownObjects();
            return true;
        } catch (error) {
            alert(error.message);
            return false;
        }
    };

    window.loadKnownObjects = async function() {
        const token = getToken();
        const output = document.getElementById("knownObjectsOutput");
        if (!output) return;
        output.replaceChildren();
        try {
            const data = await apiCall("/api/learning/objects", {
                headers: { "Authorization": "Bearer " + token }
            });
            const objects = Array.isArray(data.objects) ? data.objects : [];
            if (!objects.length) {
                output.textContent = "Aucun objet reconnu pour le moment.";
                return;
            }

            for (const object of objects) {
                const card = document.createElement("section");
                card.className = "info-card";
                card.style.marginBottom = "10px";

                const heading = document.createElement("h4");
                heading.textContent = String(object.word || "Objet") + " (" + String(object.vocabulary_state || "état inconnu") + ")";
                card.appendChild(heading);

                const properties = Array.isArray(object.properties) ? object.properties : [];
                if (!properties.length) {
                    const empty = document.createElement("p");
                    empty.className = "muted";
                    empty.textContent = "Aucune propriété apprise.";
                    card.appendChild(empty);
                }

                for (const property of properties) {
                    const row = document.createElement("div");
                    row.style.cssText = "padding:10px 0;border-top:1px solid #263449;display:grid;gap:7px";
                    const description = document.createElement("p");
                    description.textContent = property.property_key + " : " + property.property_value
                        + " — " + property.source_type + ", confiance "
                        + Math.round(Number(property.confidence || 0) * 100) + "%";
                    row.appendChild(description);

                    if (property.source_type === "confirmed") {
                        const confirmed = document.createElement("span");
                        confirmed.className = "badge";
                        confirmed.textContent = "✓ Confirmé par le Créateur";
                        row.appendChild(confirmed);
                    } else {
                        const proof = document.createElement("textarea");
                        proof.maxLength = 1000;
                        proof.rows = 2;
                        proof.placeholder = "Preuve de confirmation (obligatoire)";
                        proof.setAttribute("aria-label", "Preuve de confirmation pour " + property.property_key);
                        const confirmButton = document.createElement("button");
                        confirmButton.type = "button";
                        confirmButton.textContent = "Confirmer cette propriété";
                        confirmButton.addEventListener("click", () => {
                            window.confirmObjectProperty(object.word, property.property_key, property.property_value, proof, confirmButton);
                        });
                        row.append(proof, confirmButton);
                    }
                    card.appendChild(row);
                }

                const experiences = Array.isArray(object.experiences) ? object.experiences : [];
                if (experiences.length) {
                    const experienceTitle = document.createElement("p");
                    experienceTitle.className = "muted";
                    experienceTitle.style.marginTop = "8px";
                    experienceTitle.textContent = experiences.length + " expérience(s) enregistrée(s).";
                    card.appendChild(experienceTitle);
                }
                output.appendChild(card);
            }
        } catch (error) {
            output.textContent = "Erreur : " + error.message;
        }
    };

    window.confirmObjectProperty = async function(word, property, value, proofInput, button) {
        const evidence = proofInput?.value?.trim() || "";
        const status = document.getElementById("objectLearningStatus");
        if (!evidence) {
            if (status) status.textContent = "Ajoute une preuve explicite avant de confirmer.";
            proofInput?.focus();
            return;
        }
        if (button) button.disabled = true;
        try {
            const result = await apiCall("/api/learning/object-property/confirm", {
                method: "POST",
                headers: { "Authorization": "Bearer " + getToken() },
                body: { word, property, value, evidence }
            });
            if (status) status.textContent = result.confirmed_by_owner
                ? "Confirmé par le Créateur : " + word + " — " + property + " : " + value
                : "Confirmation enregistrée.";
            await window.loadKnownObjects();
        } catch (error) {
            if (status) status.textContent = "Confirmation refusée : " + error.message;
            if (button) button.disabled = false;
        }
    };

    window.teachObjectProperty = async function() {
        const word = document.getElementById("objectWord")?.value?.trim();
        const property = document.getElementById("objectProperty")?.value;
        const value = document.getElementById("objectValue")?.value?.trim();
        const evidence = document.getElementById("objectEvidence")?.value?.trim() || "";
        const status = document.getElementById("objectLearningStatus");
        if (!word || !value) return alert("Indique un objet et une valeur.");
        try {
            const result = await apiCall("/api/learning/object-property", {
                method: "POST",
                headers: { "Authorization": "Bearer " + getToken() },
                body: { word, property, value, evidence, confidence: 0.9 }
            });
            if (status) status.textContent = "Appris : " + result.property.word
                + " — " + result.property.property_key + " : "
                + result.property.property_value;
            await window.loadKnownObjects();
        } catch (error) {
            if (status) status.textContent = "Non enregistré : " + error.message;
        }
    };

    window.loadObjectExperienceEpisodes = async function() {
        const select = document.getElementById("experienceEpisode");
        const status = document.getElementById("experienceEpisodeStatus");
        if (!select) return;
        const selected = select.value;
        try {
            const data = await apiCall("/api/autobiography/timeline?limit=30", {
                headers: { "Authorization": "Bearer " + getToken() }
            });
            const events = Array.isArray(data.events) ? data.events : [];
            select.replaceChildren();
            const none = document.createElement("option");
            none.value = "";
            none.textContent = "Aucun épisode lié";
            select.appendChild(none);
            for (const event of events) {
                if (!Number.isSafeInteger(event.id) || event.id < 1) continue;
                const option = document.createElement("option");
                option.value = String(event.id);
                const actor = event.actor === "assistant" ? "Chappie" : "Créateur";
                const excerpt = String(event.content || "").replace(/\s+/g, " ").trim().slice(0, 90);
                option.textContent = "#" + event.id + " · " + actor + " · " + excerpt;
                select.appendChild(option);
            }
            if (selected && [...select.options].some(option => option.value === selected)) {
                select.value = selected;
            }
            if (status) status.textContent = events.length
                ? "Sélection facultative : seuls les épisodes de ton compte sont proposés."
                : "Aucun épisode disponible pour le moment.";
        } catch (error) {
            if (status) status.textContent = "Impossible de charger les épisodes : " + error.message;
        }
    };

    window.recordObjectExperience = async function() {
        const word = document.getElementById("experienceWord")?.value?.trim();
        const action = document.getElementById("experienceAction")?.value?.trim();
        const outcome = document.getElementById("experienceOutcome")?.value?.trim();
        const status = document.getElementById("objectExperienceStatus");
        if (!word || !action || !outcome) {
            return alert("Renseigne l'objet, l'action et le résultat observé.");
        }
        try {
            const episodeValue = document.getElementById("experienceEpisode")?.value || "";
            const episodeId = episodeValue ? Number(episodeValue) : null;
            if (episodeValue && (!Number.isSafeInteger(episodeId) || episodeId < 1)) {
                throw new Error("Épisode autobiographique invalide.");
            }
            const result = await apiCall("/api/learning/object-experience", {
                method: "POST",
                headers: { "Authorization": "Bearer " + getToken() },
                body: {
                    word, action, outcome, confidence: 0.6,
                    ...(episodeId ? { autobiographical_event_id: episodeId } : {})
                }
            });
            if (status) status.textContent = "Expérience mémorisée pour "
                + result.experience.word
                + (result.experience.autobiographical_event_id
                    ? " · liée à l'épisode #" + result.experience.autobiographical_event_id
                    : "")
                + ". Elle n'est pas encore une règle générale.";
            await window.loadKnownObjects();
        } catch (error) {
            if (status) status.textContent = "Non enregistrée : " + error.message;
        }
    };

    window.compareKnownObjects = async function() {
        const first = document.getElementById("compareObjectA")?.value?.trim();
        const second = document.getElementById("compareObjectB")?.value?.trim();
        const output = document.getElementById("objectComparisonOutput");
        if (!first || !second) return alert("Indique deux objets à comparer.");
        try {
            const data = await apiCall("/api/learning/object-compare", {
                method: "POST",
                headers: { "Authorization": "Bearer " + getToken() },
                body: { first, second }
            });
            const comparison = data.comparison;
            const detailsFor = (key, word, value) => {
                const entries = (comparison.property_details?.[key]?.[word] || [])
                    .filter(item => item.value === value);
                return entries.map(item => item.source_type + ", confiance "
                    + Math.round(item.confidence * 100) + "%").join(" ; ");
            };
            const describeValues = (key, word, values) => values.length
                ? values.map(value => value + (detailsFor(key, word, value)
                    ? " [" + detailsFor(key, word, value) + "]" : "")).join(", ")
                : "inconnu";
            const shared = Object.entries(comparison.shared_properties || {})
                .map(([key, values]) => key + " : " + values.map(value => {
                    const firstMeta = detailsFor(key, first, value);
                    const secondMeta = detailsFor(key, second, value);
                    const meta = [firstMeta && first + " : " + firstMeta,
                        secondMeta && second + " : " + secondMeta].filter(Boolean).join(" / ");
                    return value + (meta ? " [" + meta + "]" : "");
                }).join(", "));
            const differences = Object.entries(comparison.differences || {})
                .map(([key, values]) => key + " — " + first + " : "
                    + describeValues(key, first, values[first] || [])
                    + " / " + second + " : "
                    + describeValues(key, second, values[second] || []));
            if (output) output.textContent =
                "Points communs\\n" + (shared.join("\\n") || "Aucun connu")
                + "\\n\\nDifférences connues\\n"
                + (differences.join("\\n") || "Aucune différence enregistrée")
                + "\\n\\n" + comparison.warning;
        } catch (error) {
            if (output) output.textContent = "Comparaison impossible : " + error.message;
        }
    };

    let skillCatalogCache = [];

    window.loadSkillCatalog = async function() {
        const data = await apiCall("/api/cognition/skills/catalog");
        skillCatalogCache = data.systems || [];
        const select = document.getElementById("assessmentSystem");
        if (!select) return;
        select.replaceChildren();
        skillCatalogCache.forEach(system => {
            const option = document.createElement("option");
            option.value = system.key;
            option.textContent = system.name;
            select.appendChild(option);
        });
        window.updateSkillBranches();
    };

    window.updateSkillBranches = function() {
        const systemSelect = document.getElementById("assessmentSystem");
        const branchSelect = document.getElementById("assessmentBranch");
        if (!systemSelect || !branchSelect) return;
        const system = skillCatalogCache.find(item => item.key === systemSelect.value);
        branchSelect.replaceChildren();
        (system?.branches || []).forEach(branch => {
            const option = document.createElement("option");
            option.value = branch.key;
            option.textContent = branch.name;
            branchSelect.appendChild(option);
        });
    };

    window.loadSkills = async function() {
        const summaryEl = document.getElementById("summary");
        const tree = document.getElementById("skillsTree");
        try {
            if (!skillCatalogCache.length) await window.loadSkillCatalog();
            const data = await apiCall("/api/skills");
            const profile = data.cognition || {};
            const systems = profile.systems || {};
            if (tree) {
                tree.replaceChildren();
                Object.entries(systems).forEach(([systemKey, system]) => {
                    const details = document.createElement("details");
                    const summary = document.createElement("summary");
                    summary.textContent = (system.name || systemKey) + " · " +
                        Number(system.average_level || 0).toFixed(1) + "/30";
                    details.appendChild(summary);
                    const progress = document.createElement("div");
                    progress.className = "skill-progress";
                    const fill = document.createElement("span");
                    fill.style.width = Math.max(0, Math.min(100, Number(system.average_level || 0) / 30 * 100)) + "%";
                    progress.appendChild(fill);
                    details.appendChild(progress);
                    Object.entries(system.sub_branches || {}).forEach(([branchKey, branch]) => {
                        const row = document.createElement("div");
                        row.className = "skill-branch-row";
                        const label = document.createElement("span");
                        label.textContent = branch.name || branchKey;
                        const value = document.createElement("small");
                        value.textContent = Number(branch.level || 0) + "/30";
                        row.append(label, value);
                        details.appendChild(row);
                    });
                    tree.appendChild(details);
                });
                if (!Object.keys(systems).length) tree.textContent = "Aucune donnée cognitive disponible.";
            }
            if (summaryEl) {
                summaryEl.textContent = "Maturité : " + Number(profile.global_maturity || 0).toFixed(2) +
                    "/30 · Évaluations supervisées : " +
                    Number(data.skills?.validated_branch_assessments || 0) +
                    " · Les anciens XP agrégés ne déterminent plus la maturité.";
            }
        } catch (error) {
            if (summaryEl) summaryEl.textContent = "Erreur de synchronisation : " + error.message;
            if (tree) tree.textContent = "Impossible de charger l'arbre cognitif.";
        }
    };

    window.recordSkillAssessment = async function() {
        const value = id => document.getElementById(id)?.value?.trim() || "";
        const status = document.getElementById("assessmentStatus");
        try {
            const result = await apiCall("/api/cognition/skills/assessments", {
                method: "POST",
                body: {
                    system: value("assessmentSystem"),
                    branch: value("assessmentBranch"),
                    score: Number(value("assessmentScore")),
                    evidence: value("assessmentEvidence"),
                    supervisor_approved: document.getElementById("assessmentApproval")?.checked === true
                }
            });
            if (status) status.textContent = result.assessment?.passed
                ? "Compétence validée. Maturité calculée : " + Number(result.maturity || 0).toFixed(2) + "/30."
                : "Test enregistré, mais non réussi : aucun niveau n'est ajouté. Une nouvelle preuve sera nécessaire.";
            const evidence = document.getElementById("assessmentEvidence");
            if (evidence) evidence.value = "";
            const approval = document.getElementById("assessmentApproval");
            if (approval) approval.checked = false;
            await window.loadSkills();
        } catch (error) {
            if (status) status.textContent = "Évaluation refusée : " + error.message;
        }
    };

    window.loadGoals = async function() {
        const token = getToken();
        try {
            const data = await apiCall('/api/goals', { headers: { 'Authorization': `Bearer ${token}` } });
            const memoryOutput = document.getElementById('memoryOutput');
            if (memoryOutput) {
                memoryOutput.textContent = JSON.stringify(data, null, 2);
            }
        } catch (e) { console.error(e); }
    };

    window.loadSummary = async function() {
        const token = getToken();
        try {
            const data = await apiCall('/api/memory/summary', { headers: { 'Authorization': `Bearer ${token}` } });
            const memoryOutput = document.getElementById('memoryOutput');
            if (memoryOutput) {
                memoryOutput.textContent = data.summary || "Aucun résumé disponible.";
            }
        } catch (e) { console.error(e); }
    };

    window.loadDreams = async function() {
        const token = getToken();
        try {
            const data = await apiCall('/api/dreams', { headers: { 'Authorization': `Bearer ${token}` } });
            const memoryOutput = document.getElementById('memoryOutput');
            if (memoryOutput) {
                memoryOutput.textContent = JSON.stringify(data, null, 2);
            }
        } catch (e) { console.error(e); }
    };

    window.loadThoughts = async function() {
        const token = getToken();
        try {
            const data = await apiCall('/api/thoughts', { headers: { 'Authorization': `Bearer ${token}` } });
            const memoryOutput = document.getElementById('memoryOutput');
            if (memoryOutput) {
                memoryOutput.textContent = JSON.stringify(data, null, 2);
            }
        } catch (e) { console.error(e); }
    };

    window.loadMoodHistory = async function() {
        const token = getToken();
        try {
            const data = await apiCall('/api/mood/history', { headers: { 'Authorization': `Bearer ${token}` } });
            const memoryOutput = document.getElementById('memoryOutput');
            if (memoryOutput) {
                memoryOutput.textContent = JSON.stringify(data, null, 2);
            }
        } catch (e) { console.error(e); }
    };

    window.consolidate = async function() {
        const token = getToken();
        const output = document.getElementById("memoryOutput");
        try {
            const data = await apiCall("/api/memory/consolidate", {
                method: "POST", headers: { "Authorization": "Bearer " + token }
            });
            if (output) output.textContent = JSON.stringify(data.consolidation || data, null, 2);
        } catch (error) {
            if (output) output.textContent = "Erreur de consolidation : " + error.message;
        }
    };

    window.resetLife = async function() {
        if (!confirm("Attention : cette action efface les souvenirs du stockage actuellement actif. Continuer ?")) return;
        const phrase = prompt('Pour confirmer, saisis exactement : REINITIALISER CHAPPIE');
        if (phrase !== "REINITIALISER CHAPPIE") {
            alert("Réinitialisation annulée : phrase incorrecte.");
            return;
        }
        const token = getToken();
        try {
            await apiCall('/api/reset', {
                method: 'POST',
                headers: { 'Authorization': `Bearer ${token}` },
                body: { confirmation: phrase }
            });
            alert("Le stockage actif de Chappie a été réinitialisé. L'autre base est restée intacte.");
            window.fetchPsychology();
        } catch (e) {
            alert("Erreur lors de la réinitialisation : " + (e?.message || "erreur inconnue"));
        }
    };

    // ==========================================
    // GEMINI LIVE (WEBSOCKET /ws)
    // ==========================================
    let liveSocket = null;
    let liveRecorder = null;
    let liveSetup = null;
    let liveSessionRejected = false;
    let liveStartGeneration = 0;
    let liveStarting = false;
    const liveBtn = document.getElementById("liveBtn");

    function releaseLiveMicrophone() {
        if (liveRecorder && typeof liveRecorder.stop === "function") liveRecorder.stop();
        liveRecorder = null;
        if (liveBtn) liveBtn.textContent = "▶ Démarrer la conversation live";
    }
    const liveStatus = document.getElementById("liveStatus");

    window.toggleLive = async function() {
        if (liveStarting || liveRecorder || liveSocket) {
            window.stopLive();
            return;
        }

        const currentToken = getToken();
        if (!currentToken) {
            if (liveStatus) liveStatus.textContent = "Saisis ton jeton API avant de démarrer.";
            alert("Veuillez saisir votre jeton API (CHAPPIE_API_TOKEN).");
            return;
        }

        const sessionGeneration = ++liveStartGeneration;
        let sessionReady = false;
        liveStarting = true;
        liveSessionRejected = false;
        if (liveStatus) liveStatus.textContent = "Connexion au flux Live en cours...";

        const wsProtocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
        const wsUrlFactory = async () => {
            const ticketData = await apiCall('/api/live/ticket', {
                method: 'POST',
                headers: { 'Authorization': `Bearer ${currentToken}` }
            });
            if (!ticketData || !ticketData.ticket) {
                throw new Error('Le serveur n’a pas délivré de ticket Live.');
            }
            return `${wsProtocol}//${window.location.host}/ws?ticket=${encodeURIComponent(ticketData.ticket)}`;
        };

        const latency = document.getElementById("liveLatency");
        const estimates = [];
        if (latency) latency.textContent = "";
        liveSocket = initWebSocket(wsUrlFactory, (data) => {
            if (sessionGeneration !== liveStartGeneration) return;
            if (data.type === "connected") sessionReady = true;
            if (data.message && liveStatus) {
                liveStatus.textContent = data.message;
            }

            if (data.type === "audio_context_ready" && liveRecorder?.handleServerMessage) {
                liveRecorder.handleServerMessage(data);
            }

            if (data.type === "user_text" && typeof data.text === "string") {
                const transcript = document.getElementById("liveTranscript");
                if (transcript) {
                    transcript.textContent += "\nToi : " + data.text;
                    transcript.scrollTop = transcript.scrollHeight;
                }
            }

            if (data.type === "text" && typeof data.text === "string") {
                const transcript = document.getElementById("liveTranscript");
                if (transcript) {
                    transcript.textContent += "\nChappie : " + data.text;
                    transcript.scrollTop = transcript.scrollHeight;
                }
                // The transcription accompanies Gemini's native audio. Do not
                // start a second browser TTS voice over the native Live voice.
            }

            if (data.type === "audio_stream" && data.audio) {
                const timing = liveRecorder?.timing;
                const received = performance.now();
                playAudioChunk(data.audio, data.sample_rate || 24000, scheduled => {
                    if (!latency || !timing || sessionGeneration !== liveStartGeneration) return;
                    const sample = timing.scheduled(received, scheduled);
                    if (!sample) return;
                    estimates.push(sample.estimatedMs);
                    if (estimates.length > 100) estimates.shift();
                    const ordered = [...estimates].sort((a, b) => a - b);
                    const quantile = p => Math.round(ordered[Math.ceil(p * ordered.length) - 1]);
                    latency.textContent = [
                        "Fin de voix détectée → lecture planifiée " + Math.round(sample.estimatedMs) + " ms",
                        "Voix détectée sur " + Math.round(sample.voiceSpanMs) + " ms",
                        "Avant envoi de fin " + Math.round(sample.tailMs) + " ms",
                        "Attente du premier audio " + Math.round(sample.responseMs) + " ms",
                        "Mise en lecture " + Math.round(sample.queueMs) + " ms",
                        ordered.length + " tours mesurés · p50 " + quantile(0.50) + " ms · p95 " + quantile(0.95) + " ms"
                    ].join(" · ");
                });
            }

            if (["interrupt", "speech_blocked", "turn_complete", "error"].includes(data.type)) {
                liveRecorder?.timing?.reset();
            }
            if (data.type === "interrupt") {
                interruptAudioPlayback();
                console.info("Gemini Live a interrompu sa réponse audio.");
            }

            if (data.type === "speech_blocked") {
                if (liveStatus) liveStatus.textContent = data.message || "Réponse vocale bloquée par le vocabulaire acquis.";
            }

            if (data.type === "error" || data.error) {
                console.error("Erreur Gemini Live (erreur serveur).");
                if (liveStatus) liveStatus.textContent = "Erreur Gemini Live : " + (data.message || data.error);
            }
        }, (state, detail) => {
            if (sessionGeneration !== liveStartGeneration) return;
            if (state === "close" || state === "open") sessionReady = false;
            if (state === "close") interruptAudioPlayback();
            liveRecorder?.handleSocketState?.(state);
            if (state === "open" && liveStatus) liveStatus.textContent = "Chargement de la mémoire de Chappie…";
            if (state === "error") {
                if (liveStatus) liveStatus.textContent = "Connexion Live impossible : " + (detail?.message || "ticket indisponible");
                const status = Number(detail?.status);
                if (status >= 400 && status < 500 && ![408, 425, 429].includes(status)) {
                    window.stopLive();
                    if (liveStatus) liveStatus.textContent = "Accès Live refusé. Vérifie ton jeton.";
                }
            }
            if (state === "close" && detail?.code === 1008) {
                window.stopLive();
                if (liveStatus) liveStatus.textContent = detail.reason === "gemini_policy"
                    ? "Gemini a interrompu la session (1008). Micro arrêté. Tu peux relancer le mode Live."
                    : "Session refusée ou expirée. Relance le mode Live.";
            }
        });

        try {
            liveSetup = new AbortController();
            const recorder = await initLiveAudioStream(
                liveSocket, () => sessionReady && sessionGeneration === liveStartGeneration, liveSetup.signal
            );
            if (sessionGeneration === liveStartGeneration) liveSetup = null;
            if (sessionGeneration !== liveStartGeneration || liveSessionRejected) {
                if (recorder && typeof recorder.stop === "function") recorder.stop();
                if (sessionGeneration === liveStartGeneration) liveStarting = false;
                return;
            }
            liveRecorder = recorder;
            liveStarting = false;
            if (liveRecorder && liveBtn) {
                liveBtn.textContent = "⏹ Arrêter la conversation live";
                if (liveStatus && !sessionReady) liveStatus.textContent = "Microphone prêt. Connexion à Chappie...";
            }
        } catch (e) {
            if (sessionGeneration !== liveStartGeneration) return;
            window.stopLive();
            console.error("Erreur initialisation micro live :", e);
            if (liveStatus) liveStatus.textContent = "Erreur d'accès au microphone.";
        }
    };

    window.stopLive = function() {
        liveStartGeneration += 1;
        liveSetup?.abort();
        liveSetup = null;
        liveStarting = false;
        liveSessionRejected = true;
        releaseLiveMicrophone();
        interruptAudioPlayback();

        if (liveSocket) {
            liveSocket.close();
            liveSocket = null;
        }

        if (liveBtn) {
            liveBtn.textContent = "▶ Démarrer la conversation live";
        }
        if (liveStatus) {
            liveStatus.textContent = "Session Live terminée.";
        }
    };

    // ==========================================
    // CAMÉRA / ANALYSE VISION (CORRIGÉ & AJOUTÉ)
    // ==========================================
    let mediaStream = null;
    let cameraGeneration = 0;
    let cameraStarting = false;
    let visionRequest = 0;

    window.startCamera = async function() {
        if (cameraStarting || mediaStream) return;
        cameraStarting = true;
        const generation = ++cameraGeneration;
        const videoElement = document.getElementById("camera");
        const visionOut = document.getElementById("visionOut");
        try {
            const stream = await navigator.mediaDevices.getUserMedia({
                video: { facingMode: "user" },
                audio: false
            });
            if (generation !== cameraGeneration || !videoElement) {
                stream.getTracks().forEach(track => track.stop());
                return;
            }
            mediaStream = stream;
            videoElement.srcObject = mediaStream;
            if (visionOut) visionOut.textContent = "Caméra active. Prêt pour l'analyse.";
        } catch (err) {
            if (generation !== cameraGeneration) return;
            window.stopCamera();
            console.error("Erreur d'accès à la caméra :", err);
            if (visionOut) visionOut.textContent = "Erreur : Permissions refusées ou caméra indisponible.";
        } finally {
            if (generation === cameraGeneration) cameraStarting = false;
        }
    };

    window.stopCamera = function() {
        cameraGeneration++;
        cameraStarting = false;
        visionRequest++;
        if (mediaStream) {
            mediaStream.getTracks().forEach(track => track.stop());
            mediaStream = null;
        }
        const videoElement = document.getElementById("camera");
        if (videoElement) videoElement.srcObject = null;
        const visionOut = document.getElementById("visionOut");
        if (visionOut) visionOut.textContent = "Caméra inactive.";
    };

    window.captureVision = async function() {
        const videoElement = document.getElementById("camera");
        const visionOut = document.getElementById("visionOut");
        if (!mediaStream) {
            alert("Veuillez d'abord activer la caméra.");
            return;
        }

        const canvas = document.createElement("canvas");
        canvas.width = videoElement.videoWidth || 640;
        canvas.height = videoElement.videoHeight || 480;
        const ctx = canvas.getContext("2d");
        ctx.drawImage(videoElement, 0, 0, canvas.width, canvas.height);
        const imageBase64 = canvas.toDataURL("image/jpeg", 0.8);

        if (visionOut) visionOut.textContent = "Analyse de l'image par Chappie...";
        
        const token = getToken();
        if (!token) {
            alert("Veuillez saisir votre jeton API.");
            return;
        }

        const request = ++visionRequest;
        try {
            const response = await apiCall('/api/vision/analyze', {
                method: 'POST',
                headers: { 'Authorization': `Bearer ${token}` },
                body: {
                    image: imageBase64,
                    question: "Décris ce que tu vois.",
                    ...(locationSessionId && latestLocation ? {
                        session_id: locationSessionId,
                        latitude: latestLocation.latitude,
                        longitude: latestLocation.longitude
                    } : {})
                }
            });
            if (request !== visionRequest) return;
            if (visionOut) {
                visionOut.textContent = response.analysis
                    + "\n\nObservation sensorielle enregistrée. "
                    + "Cette description n'est pas encore un savoir acquis.";
            }
            const observationField = document.getElementById("visionObservationId");
            if (observationField) observationField.value = response.observation_id || "";
            const observationLabel = document.getElementById("visionObservationStatus");
            if (observationLabel) observationLabel.textContent =
                response.observation_id ? "Observation enregistrée — associe maintenant un mot enseigné." : "Observation non enregistrée.";
            if (response.place_observation && visionOut) {
                visionOut.textContent += "\nSouvenir de lieu enregistré : " +
                    (response.place_observation.identity_status === "candidate"
                        ? "ressemblance possible à vérifier."
                        : "nouvelle observation non confirmée.");
            }
            if (window.loadWorldMap) await window.loadWorldMap();
        } catch (error) {
            if (request !== visionRequest) return;
            console.error("Erreur analyse vision :", error);
            if (visionOut) visionOut.textContent = "Erreur lors de l'analyse visuelle : " + error.message;
        }
    };

    // ==========================================
    // RECONNAISSANCE VOCALE & CHAT STANDARD
    // ==========================================
    let dictation = null;
    const dictationButton = document.getElementById("micBtn");
    const dictationStatus = document.getElementById("dictationStatus");

    function stopDictation(note = "") {
        const previous = dictation;
        dictation = null;
        if (previous) {
            previous.onend = previous.onerror = previous.onresult = null;
            previous.abort();
        }
        if (dictationButton) dictationButton.textContent = "🎙️ Dicter";
        if (dictationStatus) dictationStatus.textContent = note;
    }

    window.toggleMic = function() {
        if (dictation) {
            stopDictation("Dictée arrêtée.");
            return;
        }
        const original = chatInput?.value;
        const recognition = initSpeechRecognition(text => {
            if (recognition !== dictation || !chatInput) return;
            if (chatInput.value !== original) {
                stopDictation("Brouillon modifié pendant la dictée. Texte saisi conservé.");
                return;
            }
            chatInput.value = [original, text].filter(Boolean).join(" ");
            stopDictation("Dictée ajoutée au message.");
        });
        if (!recognition) {
            stopDictation("Dictée indisponible sur ce navigateur.");
            return;
        }
        dictation = recognition;
        recognition.onerror = () => stopDictation("La dictée a échoué. Vérifie l’accès au microphone.");
        recognition.onend = () => {
            dictation = null;
            stopDictation("Dictée terminée.");
        };
        try {
            recognition.start();
            if (dictationStatus) dictationStatus.textContent = "Écoute en cours…";
            if (dictationButton) dictationButton.textContent = "Arrêter la dictée";
        } catch {
            stopDictation("Impossible de démarrer la dictée.");
        }
    };
    window.addEventListener("pagehide", () => stopDictation());

    let pendingChat = null;
    const chatInput = document.getElementById("msg");
    const chatHistory = document.getElementById("chatHistory");
    chatInput?.addEventListener("keydown", event => {
        if (event.key !== "Enter" || event.isComposing || !(event.ctrlKey || event.metaKey)) return;
        event.preventDefault();
        if (!event.repeat) window.sendMessage();
    });

    // A reply from the previous identity must neither appear nor be spoken.
    function clearLocalConversation() {
        stopDictation();
        pendingChat?.abort();
        pendingChat = null;
        window.speechSynthesis?.cancel();
        chatHistory?.replaceChildren();
        if (chatInput) chatInput.value = "";
        const button = document.getElementById("sendBtn");
        if (button) button.disabled = false;
        for (const id of ["out", "liveTranscript", "liveLatency"]) {
            const node = document.getElementById(id);
            if (node) node.textContent = "";
        }
    }

    for (const id of ["token", "tokenMobile", "tokenMemory"]) {
        document.getElementById(id)?.addEventListener?.("input", clearLocalConversation);
    }

    function appendChatTurn(message, reply) {
        const user = document.createElement("div");
        const assistant = document.createElement("div");
        user.className = "msg-bubble msg-user";
        assistant.className = "msg-bubble msg-chappie";
        user.textContent = "Toi : " + message;
        assistant.textContent = "Chappie : " + reply;
        chatHistory.append(user, assistant);
        chatHistory.scrollTop = chatHistory.scrollHeight;
    }

    window.sendMessage = async function() {
        const msgInput = document.getElementById("msg");
        const outDiv = document.getElementById("out");
        const sendBtn = document.getElementById("sendBtn");
        if (!msgInput || pendingChat) return;

        const draft = msgInput.value;
        const message = draft.trim();
        if (!message) return;

        if (dictation) stopDictation();
        if (outDiv) outDiv.textContent = "Chappie réfléchit...";
        // A disabled, focused button sends the keyboard cursor back to the
        // document. Move it before disabling, never after an async reply.
        if (sendBtn && document.activeElement === sendBtn) msgInput.focus();
        if (sendBtn) sendBtn.disabled = true;

        const controller = new AbortController();
        pendingChat = controller;
        const timeoutId = window.setTimeout(() => controller.abort(), 120000);

        try {
            const data = await apiCall('/api/chat', {
                method: 'POST',
                body: { user_id: 'creator', message },
                signal: controller.signal
            });

            if (controller !== pendingChat) return;
            const reply = typeof data?.reply === "string" ? data.reply.trim() : "";
            if (!reply) {
                const detail = typeof data?.detail === "string" ? data.detail.trim() : "";
                if (detail) throw new Error(detail);

                // Silence is a valid newborn state, not a transport failure.
                // Keep the user's message available while Chappie learns usable words.
                if (outDiv) {
                    outDiv.textContent =
                        "Je n'ai pas encore appris de mot que je peux utiliser pour répondre. " +
                        "Tu peux m'enseigner un mot dans l'espace d'apprentissage.";
                }
                return;
            }

            if (chatHistory) appendChatTurn(message, reply);
            if (outDiv) {
                const note = data.reply_mode === "imitation"
                    ? "Chappie répète un mot qu'il vient d'entendre."
                    : "";
                outDiv.textContent = chatHistory ? note : [reply, note].filter(Boolean).join("\n");
            }
            if (msgInput.value === draft) msgInput.value = "";
            playTextToSpeech(reply);
        } catch (error) {
            if (controller !== pendingChat) return;
            const message = error?.name === "AbortError"
                ? "Le délai de réponse a dépassé 120 secondes. Ton message est conservé : réessaie."
                : (error?.message || "Erreur inconnue pendant la réponse de Chappie.");
            if (outDiv) outDiv.textContent = "Erreur : " + message;
        } finally {
            window.clearTimeout(timeoutId);
            if (controller === pendingChat) {
                pendingChat = null;
                if (sendBtn) sendBtn.disabled = false;
            }
        }
    };


    // V50.9 — supervised learning center (read-only agenda)
    const dismissedAgendaItems = new Set();

    window.loadSupervisedAgenda = async function() {
        const list = document.getElementById("learningAgendaList");
        const status = document.getElementById("learningAgendaStatus");
        if (!list) return;
        if (status) status.textContent = "Lecture des pistes d'apprentissage…";
        try {
            const data = await apiCall("/api/learning/supervised-agenda");
            const agenda = Array.isArray(data.agenda) ? data.agenda : [];
            const visible = agenda.filter(item =>
                !dismissedAgendaItems.has(String(item.kind) + ":" + String(item.source_id))
            );
            list.replaceChildren();
            if (!visible.length) {
                const empty = document.createElement("div");
                empty.className = "agenda-empty";
                empty.textContent = agenda.length
                    ? "Aucune piste affichée. Les pistes écartées restent dans l'historique et peuvent réapparaître au prochain rechargement."
                    : "Aucune piste prioritaire pour le moment. Chappie n'a rien à proposer à partir des données disponibles.";
                list.appendChild(empty);
            }
            visible.forEach(item => {
                const card = document.createElement("article");
                card.className = "agenda-card priority-" + (["high", "medium", "low"].includes(item.priority) ? item.priority : "low");
                const meta = document.createElement("div");
                meta.className = "agenda-meta";
                const type = document.createElement("span");
                type.className = "badge";
                type.textContent = item.kind === "review_hypothesis" ? "Hypothèse à réexaminer" : "Observation à comprendre";
                const priority = document.createElement("span");
                priority.className = "badge";
                priority.textContent = "Priorité " + (item.priority === "high" ? "haute" : item.priority === "medium" ? "moyenne" : "basse");
                meta.append(type, priority);
                const title = document.createElement("h4");
                title.textContent = item.topic || "Sujet non précisé";
                const reason = document.createElement("p");
                reason.textContent = item.reason || "Piste proposée à partir de l'historique.";
                const next = document.createElement("p");
                next.style.marginTop = "7px";
                next.textContent = "Prochaine étape possible : " + (item.suggested_next_step || "En discuter avec le superviseur.");
                const actions = document.createElement("div");
                actions.className = "agenda-actions";
                const prepare = document.createElement("button");
                prepare.type = "button";
                prepare.textContent = item.kind === "review_hypothesis" ? "Préparer une simulation" : "Examiner l'observation";
                prepare.addEventListener("click", () => {
                    if (item.kind === "review_hypothesis") {
                        const hypothesisId = document.getElementById("causalHypothesisId");
                        const environment = document.getElementById("causalEnvironment");
                        const procedure = document.getElementById("causalProcedure");
                        if (hypothesisId) hypothesisId.value = String(item.source_id);
                        if (environment) environment.value = "simulation";
                        if (procedure && !procedure.value.trim()) procedure.value = "Proposer une simulation simple qui pourrait aussi bien contredire que soutenir l'hypothèse. À vérifier et compléter par le superviseur.";
                        const target = procedure || document.getElementById("causalExperimentPrediction");
                        if (target) { target.scrollIntoView({ behavior: "smooth", block: "center" }); target.focus(); }
                        if (status) status.textContent = "Piste sélectionnée. Complète le protocole et la prédiction, puis coche toi-même la confirmation avant tout enregistrement.";
                    } else {
                        const observationId = document.getElementById("causalObservationId");
                        const hypothesis = document.getElementById("causalHypothesis");
                        if (observationId) observationId.value = String(item.source_id);
                        const target = hypothesis || observationId;
                        if (target) { target.scrollIntoView({ behavior: "smooth", block: "center" }); target.focus(); }
                        if (status) status.textContent = "Observation sélectionnée. Formule toi-même une hypothèse ; aucune hypothèse ni expérience n'a été créée.";
                    }
                });
                const dismiss = document.createElement("button");
                dismiss.type = "button";
                dismiss.className = "secondary";
                dismiss.textContent = "Écarter cette piste";
                dismiss.addEventListener("click", () => {
                    dismissedAgendaItems.add(String(item.kind) + ":" + String(item.source_id));
                    card.remove();
                    if (!list.querySelector(".agenda-card")) {
                        const empty = document.createElement("div");
                        empty.className = "agenda-empty";
                        empty.textContent = "Toutes les pistes affichées ont été écartées pour cette session.";
                        list.appendChild(empty);
                    }
                });
                actions.append(prepare, dismiss);
                card.append(meta, title, reason, next, actions);
                list.appendChild(card);
            });
            if (status) status.textContent = visible.length + " piste(s) à examiner · lecture seule · aucune expérience créée.";
        } catch (error) {
            if (status) status.textContent = "Impossible de charger les propositions : " + error.message;
            list.replaceChildren();
            const message = document.createElement("div");
            message.className = "agenda-empty";
            message.textContent = "Le centre d'apprentissage n'a pas pu récupérer les données. Réessaie après vérification de la connexion.";
            list.appendChild(message);
        }
    };

    // V50.13 — provenance-aware knowledge library
    window.loadAcquiredKnowledge = async function() {
        const list = document.getElementById("acquiredKnowledgeList");
        const status = document.getElementById("acquiredKnowledgeStatus");
        const query = document.getElementById("acquiredKnowledgeQuery")?.value?.trim() || "";
        if (!list) return;
        if (status) status.textContent = "Recherche des connaissances et vérification de leur provenance…";
        try {
            const params = new URLSearchParams({ query, limit: "12" });
            const data = await apiCall("/api/learning/knowledge?" + params.toString());
            const items = Array.isArray(data.items) ? data.items : [];
            list.replaceChildren();
            if (!items.length) {
                const empty = document.createElement("div");
                empty.className = "agenda-empty";
                empty.textContent = query
                    ? "Aucun élément correspondant dans les données actuellement disponibles."
                    : "Aucun souvenir, épisode ou résultat d'évaluation disponible pour le moment.";
                list.appendChild(empty);
            }
            const labels = {
                confirmed_memory: "Souvenir confirmé",
                taught_not_independently_verified: "Enseigné · maîtrise non vérifiée",
                observed_not_understood: "Observé · compréhension non vérifiée",
                hypothesis_unverified: "Hypothèse non vérifiée",
                experience_only_not_proof_of_learning: "Expérience · pas une preuve d'apprentissage",
                supervised_skill_validated: "Compétence validée sous supervision",
                supervised_assessment_not_validated: "Évaluation non validée",
                assessment_provenance_unconfirmed: "Provenance de l'évaluation incertaine"
            };
            items.forEach(item => {
                const card = document.createElement("article");
                card.className = "agenda-card";
                const meta = document.createElement("div");
                meta.className = "agenda-meta";
                const kind = document.createElement("span");
                kind.className = "badge";
                kind.textContent = item.kind === "skill_assessment" ? "Compétence"
                    : item.kind === "experience" ? "Expérience" : "Souvenir";
                const state = document.createElement("span");
                state.className = "badge";
                state.textContent = labels[item.status] || "Statut inconnu";
                meta.append(kind, state);
                const title = document.createElement("h4");
                title.textContent = item.skill || item.category || "Élément mémorisé";
                const content = document.createElement("p");
                content.textContent = item.content || "Aucun détail disponible.";
                const source = document.createElement("p");
                source.className = "muted small";
                source.textContent = "Source : " + (item.source || "non précisée")
                    + " · Référence : " + String(item.source_id)
                    + (item.timestamp ? " · Date : " + item.timestamp : "");
                card.append(meta, title, content, source);
                if (item.score !== undefined) {
                    const score = document.createElement("p");
                    score.className = "muted small";
                    score.textContent = "Évaluation : " + Number(item.score).toFixed(0) + "/100"
                        + (item.supervisor_approved ? " · supervision approuvée" : " · supervision non confirmée");
                    card.appendChild(score);
                }
                list.appendChild(card);
            });
            if (status) status.textContent = items.length + " élément(s) affiché(s) · " +
                String(data.candidate_count || 0) + " candidat(s) retrouvé(s) · lecture seule.";
        } catch (error) {
            if (status) status.textContent = "Impossible de charger la bibliothèque : " + error.message;
            list.replaceChildren();
            const message = document.createElement("div");
            message.className = "agenda-empty";
            message.textContent = "La bibliothèque n'a pas pu récupérer les données. Réessaie après vérification de la connexion.";
            list.appendChild(message);
        }
    };

    // V50.10 — supervised personal learning goals
    window.loadPersonalLearningGoals = async function() {
        const proposalsList = document.getElementById("personalGoalProposals");
        const goalsList = document.getElementById("personalGoalsList");
        const status = document.getElementById("personalGoalsStatus");
        if (!proposalsList || !goalsList) return;
        const version = ++goalsVersion;
        const current = () => version === goalsVersion;
        const compare = document.getElementById("compareGoals");
        const priority = document.getElementById("goalPriority");
        const selected = new Set();
        let selectionVersion = 0;
        if (priority) priority.textContent = "";
        if (compare) {
            compare.disabled = true;
            compare.onclick = async () => {
                if (!current() || !priority || selected.size < 2 || selected.size > 10) return;
                const request = ++selectionVersion;
                compare.disabled = true;
                priority.textContent = "Comparaison en cours…";
                try {
                    const result = await apiCall("/api/cognition/priorities", {
                        method: "POST", body: { goal_ids: [...selected] }
                    });
                    if (!current() || request !== selectionVersion) return;
                    const goal = result.goals.find(item => item.id === result.recommended_goal_id);
                    if (goal && selected.has(goal.id)) {
                        const reason = result.reason === "documented_preference"
                            ? "Une préférence documentée appuie cet objectif."
                            : "Des étapes sont déjà validées avec preuve.";
                        priority.textContent = "Je propose « " + goal.title + " ». " + reason + " À toi de décider.";
                    } else {
                        priority.textContent = result.reason === "conflicting_preferences"
                            ? "Plusieurs préférences se contredisent. Choisis l’objectif à privilégier."
                            : "Les preuves ne suffisent pas à départager ces objectifs.";
                    }
                } catch (error) {
                    if (current() && request === selectionVersion) {
                        priority.textContent = "Comparaison impossible. " + error.message;
                    }
                } finally {
                    if (current() && request === selectionVersion) compare.disabled = false;
                }
            };
        }
        if (status) status.textContent = "Lecture des objectifs et propositions…";
        try {
            if (!skillCatalogCache.length) await window.loadSkillCatalog();
            if (!current()) return;
            const data = await apiCall("/api/learning/goals");
            if (!current()) return;
            const proposals = data.suggestions?.proposals || [];
            const goals = data.persisted?.goals || [];
            proposalsList.replaceChildren();
            goalsList.replaceChildren();

            if (!proposals.length) {
                const empty = document.createElement("div");
                empty.className = "agenda-empty";
                empty.textContent = "Aucune nouvelle proposition. Les objectifs actifs existants restent suivis ci-dessous.";
                proposalsList.appendChild(empty);
            }
            proposals.forEach(proposal => {
                const card = document.createElement("article");
                card.className = "agenda-card";
                const title = document.createElement("h4");
                title.textContent = proposal.title;
                const reason = document.createElement("p");
                reason.textContent = proposal.reason || "Proposition issue de l'historique d'apprentissage.";
                const criterion = document.createElement("p");
                criterion.textContent = "Critère de réussite : " + proposal.criterion;
                const steps = document.createElement("ol");
                (proposal.steps || []).forEach(description => {
                    const li = document.createElement("li");
                    li.textContent = description;
                    steps.appendChild(li);
                });
                const adopt = document.createElement("button");
                adopt.type = "button";
                adopt.textContent = "Adopter cet objectif";
                adopt.addEventListener("click", async () => {
                    if (!current()) return;
                    adopt.disabled = true;
                    try {
                        await apiCall("/api/goals", {
                            method: "POST",
                            body: { title: proposal.title, steps: proposal.steps }
                        });
                        if (!current()) return;
                        if (status) status.textContent = "Objectif adopté et enregistré. Il pourra progresser avec des preuves.";
                        await window.loadPersonalLearningGoals();
                    } catch (error) {
                        if (!current()) return;
                        adopt.disabled = false;
                        if (status) status.textContent = "Objectif non enregistré : " + error.message;
                    }
                });
                card.append(title, reason, criterion, steps, adopt);
                proposalsList.appendChild(card);
            });

            if (!goals.length) {
                const empty = document.createElement("div");
                empty.className = "agenda-empty";
                empty.textContent = "Aucun objectif adopté pour le moment.";
                goalsList.appendChild(empty);
            }
            goals.forEach(goal => {
                const card = document.createElement("article");
                card.className = "agenda-card";
                const title = document.createElement("h4");
                title.textContent = goal.title;
                const progress = document.createElement("p");
                progress.textContent = "Progression : " + Math.round(goal.progress || 0) + " % · " + goal.status;
                card.append(title, progress);
                if (compare && priority && goal.status === "active"
                    && Number.isSafeInteger(goal.id) && goal.steps?.some(step => step.status === "pending")) {
                    const label = document.createElement("label");
                    label.className = "inline-check";
                    const include = document.createElement("input");
                    include.type = "checkbox";
                    const description = document.createElement("span");
                    description.textContent = "Comparer « " + goal.title + " »";
                    label.append(include, description);
                    card.appendChild(label);
                    include.addEventListener("change", () => {
                        if (!current()) return;
                        selectionVersion++;
                        if (include.checked) selected.add(goal.id);
                        else selected.delete(goal.id);
                        priority.textContent = selected.size > 10 ? "Choisis dix objectifs au maximum." : "";
                        compare.disabled = selected.size < 2 || selected.size > 10;
                    });
                }
                (goal.steps || []).forEach(step => {
                    const row = document.createElement("div");
                    row.className = "goal-step-row";
                    const label = document.createElement("p");
                    label.textContent = (step.status === "completed" ? "✓ " : "○ ") + step.description;
                    const evidence = document.createElement("textarea");
                    evidence.rows = 2;
                    evidence.maxLength = 2000;
                    evidence.placeholder = "Décris une preuve réelle pour cette étape…";
                    evidence.value = step.evidence || "";
                    const save = document.createElement("button");
                    save.type = "button";
                    save.className = "secondary";
                    save.textContent = step.status === "completed" ? "Actualiser la preuve" : "Enregistrer la preuve";
                    save.addEventListener("click", async () => {
                        if (!current()) return;
                        if (!evidence.value.trim()) {
                            if (status) status.textContent = "Ajoute une preuve avant de valider l'étape.";
                            evidence.focus();
                            return;
                        }
                        save.disabled = true;
                        try {
                            await apiCall("/api/learning/goals/steps", {
                                method: "POST",
                                body: {
                                    goal_id: goal.id,
                                    step_id: step.id,
                                    evidence: evidence.value.trim(),
                                    completed: true
                                }
                            });
                            if (!current()) return;
                            if (status) status.textContent = "Preuve enregistrée. Progression recalculée à partir des étapes documentées.";
                            await window.loadPersonalLearningGoals();
                        } catch (error) {
                            if (!current()) return;
                            save.disabled = false;
                            if (status) status.textContent = "Preuve non enregistrée : " + error.message;
                        }
                    });
                    row.append(label, evidence, save);
                    card.appendChild(row);
                });

                const linkedAssessments = goal.skill_assessments || [];
                if (linkedAssessments.length) {
                    const linkedTitle = document.createElement("h5");
                    linkedTitle.textContent = "Évaluations de compétences reliées";
                    card.appendChild(linkedTitle);
                    linkedAssessments.forEach(assessment => {
                        const line = document.createElement("p");
                        const [systemKey, branchKey] = assessment.test_name.split(":");
                        const system = skillCatalogCache.find(item => item.key === systemKey);
                        const branch = system?.branches?.find(item => item.key === branchKey);
                        line.textContent = (system?.name || systemKey) + " · " +
                            (branch?.name || branchKey) + " · " + assessment.score + "/100 · " +
                            (assessment.passed ? "évaluation réussie" : "évaluation non réussie");
                        card.appendChild(line);
                    });
                }

                const completedSteps = (goal.steps || []).filter(step =>
                    step.status === "completed" && String(step.evidence || "").trim()
                );
                if (completedSteps.length) {
                    const assessmentPanel = document.createElement("div");
                    assessmentPanel.className = "goal-skill-assessment";
                    const heading = document.createElement("h5");
                    heading.textContent = "Relier une compétence à cet objectif";
                    const note = document.createElement("p");
                    note.className = "muted";
                    note.textContent = "Choisis une étape déjà prouvée, puis réalise une évaluation distincte. Seule une évaluation supervisée réussie fera progresser l'arbre.";
                    const stepSelect = document.createElement("select");
                    completedSteps.forEach(step => {
                        const option = document.createElement("option");
                        option.value = String(step.id);
                        option.textContent = step.description;
                        stepSelect.appendChild(option);
                    });
                    const branchSelect = document.createElement("select");
                    skillCatalogCache.forEach(system => {
                        const group = document.createElement("optgroup");
                        group.label = system.name;
                        (system.branches || []).forEach(branch => {
                            const option = document.createElement("option");
                            option.value = system.key + ":" + branch.key;
                            option.textContent = branch.name;
                            group.appendChild(option);
                        });
                        branchSelect.appendChild(group);
                    });
                    const scoreLabel = document.createElement("label");
                    scoreLabel.textContent = "Score observé (0 à 100)";
                    const scoreInput = document.createElement("input");
                    scoreInput.type = "number";
                    scoreInput.min = "0";
                    scoreInput.max = "100";
                    scoreInput.value = "75";
                    const evidenceLabel = document.createElement("label");
                    evidenceLabel.textContent = "Preuve de l'évaluation (20 à 2000 caractères)";
                    const assessmentEvidence = document.createElement("textarea");
                    assessmentEvidence.rows = 3;
                    assessmentEvidence.maxLength = 2000;
                    assessmentEvidence.placeholder = "Décris l'exercice supplémentaire, la réponse de Chappie et comment tu as vérifié le résultat.";
                    const approvalLabel = document.createElement("label");
                    approvalLabel.className = "inline-check";
                    const approval = document.createElement("input");
                    approval.type = "checkbox";
                    const approvalText = document.createElement("span");
                    approvalText.textContent = "Je confirme avoir personnellement supervisé et vérifié cette évaluation.";
                    approvalLabel.append(approval, approvalText);
                    const assess = document.createElement("button");
                    assess.type = "button";
                    assess.textContent = "Valider l'évaluation de compétence";
                    assess.addEventListener("click", async () => {
                        if (!current()) return;
                        const proof = assessmentEvidence.value.trim();
                        const score = Number(scoreInput.value);
                        if (!approval.checked) {
                            if (status) status.textContent = "Coche la validation du superviseur après avoir vérifié l'exercice.";
                            return;
                        }
                        if (proof.length < 20 || proof.length > 2000 || !Number.isFinite(score) || score < 0 || score > 100) {
                            if (status) status.textContent = "Vérifie le score et saisis une preuve de 20 à 2000 caractères.";
                            return;
                        }
                        const [system, branch] = branchSelect.value.split(":");
                        assess.disabled = true;
                        try {
                            const result = await apiCall("/api/cognition/skills/assessments", {
                                method: "POST",
                                body: {
                                    system, branch, score, evidence: proof,
                                    supervisor_approved: true,
                                    goal_id: goal.id,
                                    goal_step_id: Number(stepSelect.value)
                                }
                            });
                            if (!current()) return;
                            if (status) status.textContent = result.assessment?.passed
                                ? "Évaluation liée et réussie. L'arbre des compétences a été recalculé."
                                : "Évaluation liée mais non réussie : aucun niveau supplémentaire n'est attribué.";
                            await window.loadSkills();
                            if (!current()) return;
                            await window.loadPersonalLearningGoals();
                        } catch (error) {
                            if (!current()) return;
                            assess.disabled = false;
                            if (status) status.textContent = "Évaluation refusée : " + error.message;
                        }
                    });
                    assessmentPanel.append(
                        heading, note, stepSelect, branchSelect,
                        scoreLabel, scoreInput, evidenceLabel, assessmentEvidence,
                        approvalLabel, assess
                    );
                    card.appendChild(assessmentPanel);
                } else {
                    const note = document.createElement("p");
                    note.className = "muted";
                    note.textContent = "Une étape doit d'abord être validée avec une preuve avant de pouvoir relier une évaluation de compétence.";
                    card.appendChild(note);
                }
                goalsList.appendChild(card);
            });
            if (status) status.textContent = proposals.length + " proposition(s) · " + goals.length + " objectif(s) persisté(s). Aucune proposition n'a été adoptée automatiquement.";
        } catch (error) {
            if (!current()) return;
            goalsList.replaceChildren();
            proposalsList.replaceChildren();
            if (status) status.textContent = "Impossible de charger les objectifs : " + error.message;
        }
    };

    // V34 — causal learning controls
    window.createCausalObservation = async function() {
        const value = id => document.getElementById(id)?.value?.trim() || "";
        const status = document.getElementById("causalLearningStatus");
        try {
            const result = await apiCall("/api/learning/causal/observations", {
                method: "POST",
                body: { event: value("causalEvent"), context: value("causalContext"),
                    outcome: value("causalOutcome"), source_type: "observed",
                    evidence: "Observation saisie et confirmée par le superviseur.", confidence: 0.7 }
            });
            const field = document.getElementById("causalObservationId");
            if (field && result.observation?.id) field.value = result.observation.id;
            if (status) status.textContent = "Observation enregistrée. Identifiant : " + (result.observation?.id ?? "—");
            await window.loadCausalLearning();
        } catch (error) { if (status) status.textContent = "Erreur : " + error.message; }
    };

    window.createCausalHypothesis = async function() {
        const value = id => document.getElementById(id)?.value?.trim() || "";
        const status = document.getElementById("causalLearningStatus");
        try {
            const result = await apiCall("/api/learning/causal/hypotheses", {
                method: "POST",
                body: { observation_id: Number(value("causalObservationId")),
                    statement: value("causalHypothesis"),
                    predicted_effect: value("causalPrediction"), confidence: 0.3 }
            });
            const field = document.getElementById("causalHypothesisId");
            if (field && result.hypothesis?.id) field.value = result.hypothesis.id;
            if (status) status.textContent = "Hypothèse enregistrée, elle reste à vérifier. ID : " + (result.hypothesis?.id ?? "—");
            await window.loadCausalLearning();
        } catch (error) { if (status) status.textContent = "Erreur : " + error.message; }
    };

    window.createCausalExperiment = async function() {
        const value = id => document.getElementById(id)?.value?.trim() || "";
        const approved = document.getElementById("causalSupervisorApproval")?.checked === true;
        const status = document.getElementById("causalLearningStatus");
        try {
            const result = await apiCall("/api/learning/causal/experiments", {
                method: "POST",
                body: { hypothesis_id: Number(value("causalHypothesisId")),
                    environment: value("causalEnvironment"), procedure: value("causalProcedure"),
                    prediction: value("causalExperimentPrediction"), supervisor_approved: approved }
            });
            const field = document.getElementById("causalExperimentId");
            if (field && result.experiment?.id) field.value = result.experiment.id;
            if (status) status.textContent = "Protocole enregistré. ID : " + (result.experiment?.id ?? "—");
            await window.loadCausalLearning();
        } catch (error) { if (status) status.textContent = "Erreur : " + error.message; }
    };

    window.evaluateCausalExperiment = async function() {
        const value = id => document.getElementById(id)?.value?.trim() || "";
        const status = document.getElementById("causalLearningStatus");
        const id = Number(value("causalExperimentId"));
        try {
            await apiCall("/api/learning/causal/experiments/" + id + "/result", {
                method: "POST",
                body: { observed_result: value("causalObservedResult"), evaluation: value("causalEvaluation") }
            });
            if (status) status.textContent = "Résultat évalué et enregistré.";
            await window.loadCausalLearning();
        } catch (error) { if (status) status.textContent = "Erreur : " + error.message; }
    };

    window.loadCausalLearning = async function() {
        const output = document.getElementById("causalLearningOutput");
        try {
            const data = await apiCall("/api/learning/causal");
            if (output) output.textContent = JSON.stringify(data, null, 2);
        } catch (error) { if (output) output.textContent = "Erreur de chargement : " + error.message; }
    };

    // V34 — consent-based location tracking and spatial memory
    let locationGeneration = 0;
    let locationStarting = false;
    let locationHeaders = null;
    let locationWatchId = null;
    let locationSessionId = null;
    let latestLocation = null;
    let leafletMap = null;
    let spatialLayer = null;
    let samplesSinceRefresh = 0;

    function setLocationStatus(message) {
        const el = document.getElementById("locationStatus");
        if (el) el.textContent = message;
    }

    function renderWorldMap(data) {
        const mapElement = document.getElementById("chappieWorldMap");
        const stats = document.getElementById("worldMapStats");
        const placesList = document.getElementById("worldPlacesList");
        if (stats) {
            const st = data.statistics || {};
            stats.textContent = (st.sessions || 0) + " sessions · " +
                (st.location_samples || 0) + " positions · " +
                (st.known_place_observations || 0) + " observations de lieux";
        }
        if (placesList) {
            placesList.replaceChildren();
            const places = data.places || [];
            if (!places.length) {
                placesList.textContent = "Aucun lieu observé pour le moment.";
            } else {
                places.slice(0, 12).forEach(place => {
                    const item = document.createElement("div");
                    item.className = "info-card";
                    const title = document.createElement("strong");
                    title.textContent = place.label || "Lieu non identifié";
                    const description = document.createElement("p");
                    description.className = "muted";
                    description.textContent = place.description || "Aucune description.";
                    const meta = document.createElement("small");
                    meta.textContent = (place.identity_status || "unconfirmed") + " · " +
                        (place.observations_count || 1) + " observation(s)" +
                        (place.similarity_score ? " · ressemblance " + Math.round(place.similarity_score * 100) + "% (candidat)" : "");
                    item.append(title, description, meta);
                    if (place.identity_status !== "confirmed") {
                        const labelInput = document.createElement("input");
                        labelInput.maxLength = 120;
                        labelInput.placeholder = "Nom du lieu après vérification";
                        const confirmButton = document.createElement("button");
                        confirmButton.type = "button";
                        confirmButton.textContent = "Confirmer ce lieu";
                        confirmButton.addEventListener("click", async () => {
                            const label = labelInput.value.trim();
                            if (!label) {
                                setLocationStatus("Donne un nom au lieu avant de le confirmer.");
                                return;
                            }
                            try {
                                await apiCall("/api/world/places/" + encodeURIComponent(place.place_id) + "/confirm", {
                                    method: "POST",
                                    body: { label, evidence: "Lieu vérifié et confirmé manuellement par le superviseur." }
                                });
                                setLocationStatus("Lieu confirmé : " + label);
                                await window.loadWorldMap();
                            } catch (error) {
                                setLocationStatus("Confirmation impossible : " + error.message);
                            }
                        });
                        item.append(labelInput, confirmButton);
                    }
                    placesList.appendChild(item);
                });
            }
        }
        if (!mapElement || !window.L) {
            if (mapElement) mapElement.textContent = "La bibliothèque cartographique n'a pas pu être chargée.";
            return;
        }
        if (!leafletMap) {
            leafletMap = window.L.map(mapElement, { scrollWheelZoom: false }).setView([46.6, 2.45], 6);
            window.L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
                maxZoom: 19, attribution: '&copy; OpenStreetMap contributors'
            }).addTo(leafletMap);
            spatialLayer = window.L.layerGroup().addTo(leafletMap);
        }
        spatialLayer.clearLayers();
        const visits = data.visits || [];
        const bySession = new Map();
        visits.forEach(point => {
            const coords = [Number(point.latitude), Number(point.longitude)];
            if (!Number.isFinite(coords[0]) || !Number.isFinite(coords[1])) return;
            if (!bySession.has(point.session_id)) bySession.set(point.session_id, []);
            bySession.get(point.session_id).push(coords);
            window.L.circleMarker(coords, { radius: 5, weight: 1, fillOpacity: 0.75 })
                .bindTooltip(new Date(point.recorded_at).toLocaleString("fr-FR"))
                .addTo(spatialLayer);
        });
        bySession.forEach(coords => {
            if (coords.length > 1) window.L.polyline(coords, { weight: 3, opacity: 0.75 }).addTo(spatialLayer);
        });
        (data.places || []).forEach(place => {
            if (place.latitude == null || place.longitude == null) return;
            const popup = document.createElement("div");
            const strong = document.createElement("strong");
            strong.textContent = place.label || "Lieu non identifié";
            const p = document.createElement("p");
            p.textContent = place.description || "";
            popup.append(strong, p);
            window.L.marker([Number(place.latitude), Number(place.longitude)])
                .bindPopup(popup).addTo(spatialLayer);
        });
        const all = visits.map(p => [Number(p.latitude), Number(p.longitude)])
            .concat((data.places || []).filter(p => p.latitude != null && p.longitude != null)
                .map(p => [Number(p.latitude), Number(p.longitude)]))
            .filter(p => Number.isFinite(p[0]) && Number.isFinite(p[1]));
        if (all.length) leafletMap.fitBounds(window.L.latLngBounds(all), { padding: [24, 24], maxZoom: 15 });
        setTimeout(() => leafletMap.invalidateSize(), 100);
    }

    window.loadWorldMap = async function() {
        try {
            const data = await apiCall("/api/world/map");
            renderWorldMap(data.map || {});
        } catch (error) { setLocationStatus("Impossible de charger la carte : " + error.message); }
    };

    function endLocationSession(sessionId, headers) {
        return apiCall("/api/world/location/session/stop", {
            method: "POST", headers, keepalive: true, body: { session_id: sessionId }
        });
    }

    window.startLocationTracking = async function() {
        if (!navigator.geolocation) {
            setLocationStatus("La géolocalisation n'est pas disponible sur ce navigateur.");
            return;
        }
        if (locationStarting || locationWatchId !== null) return;
        const generation = ++locationGeneration;
        const headers = { Authorization: "Bearer " + getToken() };
        locationStarting = true;
        try {
            const session = await apiCall("/api/world/location/session", {
                method: "POST", headers, body: { consented: true, device_label: "Navigateur Chappie" }
            });
            const sessionId = session.session.session_id;
            if (generation !== locationGeneration) {
                await endLocationSession(sessionId, headers);
                return;
            }
            locationHeaders = headers;
            locationSessionId = sessionId;
            samplesSinceRefresh = 0;
            setLocationStatus("Session autorisée. Demande de position au navigateur…");
            locationWatchId = navigator.geolocation.watchPosition(async position => {
                if (generation !== locationGeneration) return;
                latestLocation = position.coords.accuracy <= 250 ? position.coords : null;
                try {
                    await apiCall("/api/world/location", {
                        method: "POST", headers,
                        body: {
                            session_id: sessionId,
                            latitude: position.coords.latitude, longitude: position.coords.longitude,
                            accuracy_m: position.coords.accuracy, altitude_m: position.coords.altitude,
                            heading_deg: position.coords.heading, speed_mps: position.coords.speed,
                            recorded_at: new Date(position.timestamp).toISOString()
                        }
                    });
                    if (generation !== locationGeneration) return;
                    samplesSinceRefresh += 1;
                    setLocationStatus("Localisation active · précision " +
                        Math.round(position.coords.accuracy) + " m. Arrête le suivi à tout moment.");
                    if (samplesSinceRefresh >= 3) {
                        samplesSinceRefresh = 0;
                        await window.loadWorldMap();
                    }
                } catch (error) {
                    if (generation === locationGeneration) setLocationStatus("Position non enregistrée : " + error.message);
                }
            }, error => {
                if (generation !== locationGeneration) return;
                setLocationStatus("Erreur de localisation : " + error.message + " — fermeture de la session.");
                window.stopLocationTracking();
            }, { enableHighAccuracy: true, maximumAge: 10000, timeout: 20000 });
        } catch (error) {
            if (generation !== locationGeneration) return;
            if (locationSessionId) window.stopLocationTracking();
            setLocationStatus("Impossible de démarrer la session : " + error.message);
        } finally {
            if (generation === locationGeneration) locationStarting = false;
        }
    };

    window.stopLocationTracking = async function(leaving = false) {
        const generation = ++locationGeneration;
        locationStarting = false;
        if (locationWatchId !== null) navigator.geolocation.clearWatch(locationWatchId);
        locationWatchId = null;
        const sessionId = locationSessionId;
        const headers = locationHeaders;
        locationSessionId = null;
        locationHeaders = null;
        latestLocation = null;
        setLocationStatus("Suivi arrêté. Aucune position n'est collectée en dehors d'une session active.");
        if (sessionId) {
            try {
                await endLocationSession(sessionId, headers);
            } catch (error) {
                if (generation === locationGeneration) {
                    setLocationStatus("Suivi arrêté localement. Fermeture serveur à vérifier : " + error.message);
                }
                return;
            }
        }
        if (!leaving && generation === locationGeneration) await window.loadWorldMap();
    };

    window.stopSpeech = function() {
        if ("speechSynthesis" in window) window.speechSynthesis.cancel();
        interruptAudioPlayback();
    };

    window.recordVoice = function() {
        alert("La reconnaissance de profil vocal n'est pas encore implémentée : aucune empreinte biométrique réelle n'est entraînée.");
    };

    window.addEventListener("pagehide", () => {
        window.stopLive();
        window.stopCamera();
        window.stopLocationTracking(true);
    });

    // Charger automatiquement les états si un token est déjà enregistré au démarrage
    const assessmentSystemSelect = document.getElementById("assessmentSystem");
    if (assessmentSystemSelect) assessmentSystemSelect.addEventListener("change", window.updateSkillBranches);

    const savedToken = getToken();
    if (savedToken) {
        window.fetchPsychology();
        window.loadWorldMap();
        window.loadCausalLearning();
        window.loadSupervisedAgenda();
        window.loadPersonalLearningGoals();
        window.loadAcquiredKnowledge();
        window.loadObjectExperienceEpisodes();
        window.loadSkills();
    }
});
