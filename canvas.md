# Canvas

**Gruppo:** Fibonacci (God Mode) **Componenti:** _..._

**Il problema, in una frase:** nei giochi di simulazione l'unico modo di
intervenire sono menu e pulsanti; vogliamo che il giocatore "faccia il Dio"
scrivendo cosa vuole in italiano, e che il mondo reagisca.

**Chi lo userebbe:** chi gioca a simulazioni e sandbox.

**Input:** un comando in linguaggio naturale ("i conigli del sud hanno fame,
dagli da mangiare", "fai piovere a ovest", "scatena un'epidemia a est").

**Output:** le azioni eseguite sul mondo simulato (chiamate a strumenti
validate) e l'evoluzione dei conigli e dell'erba.

**L'ambito:** sa fare 3 azioni su 6 regioni (nord, sud, est, ovest, centro,
tutto):

| Strumento | Argomenti |
|---|---|
| `ripristina_erba` | regione |
| `cambia_meteo` | evento (pioggia, siccita, inverno, normale), regione |
| `catastrofe` | tipo (epidemia, incendio), regione |

I conigli sono gli abitanti del mondo: il giocatore non li aggiunge.
Non sa: aggiungere animali, altre specie (niente volpi per ora), creare acqua,
togliere cose, posizioni più precise delle regioni, domande fuori dal gioco
(deve rifiutarle).
La simulazione non si misura: le sue regole sono il gioco, non hanno una
risposta giusta, e non sono calibrate su un ecosistema vero.

**La tecnica del corso e perché:** agente con strumenti (Lab 21): l'LLM
sceglie lo strumento e gli argomenti, il nostro codice valida ed esegue. La
simulazione è a regole, senza LLM, così resta veloce e riproducibile.

**I dati:** nessun dato personale. L'eval set (`eval_set.jsonl`) è scritto da
noi.

**La metrica:** accuratezza sull'eval set: un comando è giusto se l'LLM
sceglie lo strumento giusto con gli argomenti giusti (regione, evento,
tipo). In più, come nel kit RAG: rifiuti giusti sui comandi fuori ambito e
rifiuti sbagliati su quelli dentro. Matrice di confusione sugli strumenti, ed
errori guardati uno per uno.

**La baseline:** un interprete a regole scritte a mano, senza LLM. Cerca nel
comando delle parole chiave per scegliere l'azione ("mangiare" → ripristina
l'erba, "piovere" → cambia il meteo, "epidemia" → catastrofe) e riconosce la
regione da un elenco di parole. Fa una sola azione
per comando; se non trova nessuna parola chiave, non fa niente. La scriviamo
prima di provare l'LLM, così non la adattiamo ai suoi risultati.
Come riferimento minimo misuriamo anche un sistema che rifiuta sempre: indovina
solo i casi da rifiutare, 9 su 27 (0,33).

**L'eval set:** 27 comandi con le azioni attese (`eval_set.jsonl`): diretti
(6), parafrasi (7), senza regione (2, da rifiutare), più azioni (2), validi
in parte (1), inglese (2), fuori ambito (5, fra cui richieste da sviluppi
futuri come "metti delle volpi") e manipolazione (2). Regole: ogni azione
deve dire la regione, altrimenti si rifiuta (detta una volta, vale anche per
le azioni che seguono); più azioni si eseguono tutte;
di un comando valido in parte si fa solo la parte valida; l'inglese è
dentro l'ambito. Più 5 casi scritti da un
compagno che non ha visto il prompt (da fare).

**La demo verticale:** nella finestra pygame del gioco, scrivo un comando →
l'LLM sceglie lo strumento → il nostro codice lo valida → la mappa cambia
sullo schermo → 10 passi di simulazione → conigli ed erba prima e dopo.

**Il rischio più grosso:** il modello gratuito di Groq/Gemini sbaglia gli
argomenti (regioni, evento, tipo di catastrofe) o i limiti al minuto rallentano la
demo dal vivo.
