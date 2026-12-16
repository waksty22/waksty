// A correction is a separate owner action and never advances the learning state.
export async function correctDefinition({ word, meaning, evidence }, confirm, submit) {
    if (!word || !meaning) {
        throw new Error('Indique le mot et sa nouvelle définition.');
    }
    if (evidence.length < 20 || evidence.length > 500) {
        throw new Error('Décris la preuve de correction en 20 à 500 caractères.');
    }
    if (!confirm(`Corriger la définition de « ${word} » en « ${meaning} » ? L’ancienne définition restera dans l’historique.`)) {
        return false;
    }
    await submit('/api/language/correct', {
        method: 'POST',
        body: { word, meaning, evidence, supervisor_approved: true }
    });
    return true;
}
