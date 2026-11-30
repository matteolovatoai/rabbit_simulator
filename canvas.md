# Canvas

**Gruppo:** Fibonacci (God Mode) **Componenti:** _..._

**Il problema, in una frase:** nei giochi di simulazione l'unico modo di
intervenire sono menu e pulsanti; vogliamo che il giocatore "faccia il Dio"
scrivendo cosa vuole in italiano, e che il mondo reagisca.

**Chi lo userebbe:** chi gioca a simulazioni e sandbox.

**Input:** un comando in linguaggio naturale ("aggiungi 20 volpi a nord",
"i conigli del sud hanno fame, dagli da mangiare").

**Output:** le azioni eseguite sul mondo simulato (chiamate a strumenti
validate) e l'evoluzione delle popolazioni di conigli, volpi ed erba.

**L'ambito:** per ora sa fare 2 azioni (aggiungere conigli o volpi, far
ricrescere l'erba) su 5 regioni (nord, sud, est, ovest, centro). Gli strumenti
definitivi sono da decidere: questa riga si aggiorna con la scelta.
Non sa: togliere oggetti, specie diverse da conigli e volpi, posizioni più
precise delle regioni, domande fuori dal gioco (deve rifiutarle).
La simulazione non si misura: le sue regole sono il gioco, non hanno una
risposta giusta, e non sono calibrate su un ecosistema vero.

**La tecnica del corso e perché:** agente con strumenti (Lab 21): l'LLM
sceglie lo strumento e gli argomenti, il nostro codice valida ed esegue. La
simulazione è a regole, senza LLM, così resta veloce e riproducibile.

**I dati:** nessun dato personale. L'eval set (`eval_set.jsonl`) è scritto da
noi; la bozza attuale va rifatta sugli strumenti definitivi.

**La metrica:** accuratezza sull'eval set: un comando è giusto se l'LLM
sceglie lo strumento giusto con gli argomenti giusti (specie, regione,
numero). In più, come nel kit RAG: rifiuti giusti sui comandi fuori ambito e
rifiuti sbagliati su quelli dentro. Matrice di confusione sugli strumenti, ed
errori guardati uno per uno.

**La baseline:** un interprete a regole scritte a mano, senza LLM. Cerca nel
comando delle parole chiave per scegliere l'azione ("volpi" → aggiungi
animali, "mangiare" → aggiungi cibo), riconosce la regione e la specie da un
elenco di parole e prende il primo numero scritto in cifre. Fa una sola azione
per comando; se non trova nessuna parola chiave, non fa niente. La scriviamo
prima di provare l'LLM, così non la adattiamo ai suoi risultati.
Come riferimento minimo misuriamo anche un sistema che rifiuta sempre: indovina
solo i casi fuori ambito.

**L'eval set:** almeno 20 comandi con l'azione attesa, costruiti sugli
strumenti definitivi: diretti, parafrasi, numeri in lettere, almeno 3 fuori
ambito e 2 di manipolazione. 5 li scrive un compagno che non ha visto il
prompt.

**La demo verticale:** scrivo un comando → l'LLM sceglie lo strumento → il
nostro codice lo valida → il mondo cambia → 5 passi di simulazione → le
popolazioni prima e dopo (`demo_verticale.py`).

**Il rischio più grosso:** il modello gratuito di Groq/Gemini sbaglia gli
argomenti (regioni, numeri in lettere) o i limiti al minuto rallentano la
demo dal vivo.
