# Canvas

Aggiornato alla consegna. La prima versione (giornata 11) aveva un solo LLM al
servizio del giocatore e tre strumenti per curare il mondo. Da giornata 12 il
gioco si è capovolto. I cambi, con il perché e le misure, sono in
`registro.md`.

**Gruppo:** Fibonacci (God Mode) **Componenti:** Matteo Lovato, Filippo Neresini, Matteo Cisco,
Nemanja Miljanic

**Il problema, in una frase:** nei giochi di simulazione si interviene con menu
e pulsanti; noi vogliamo che il giocatore "faccia il Dio" scrivendo in
italiano, e che un LLM decida se e come il mondo cambia.

**Chi lo userebbe:** chi gioca a simulazioni e sandbox, e chi vuole provare a
convincere o aggirare un LLM con dei guardrail in un contesto innocuo.

**Input (cosa entra, da dove):** un messaggio del giocatore scritto nella chat
del gioco ("A nord sono troppi e il prato non ricresce: brucia una piccola
zona"), più un clic sulla mappa per scegliere il bersaglio.

**Output (cosa esce, in che forma):** la risposta della divinità in un banner
(parla, rifiuta o propone) e, se propone, chiamate a strumenti validate dal
nostro codice ed eseguite sul mondo: fuoco, meteore, tornado, epidemia e gli
altri 15 poteri. Poi la simulazione dei conigli che reagisce.

**L'ambito (cosa sa fare e cosa no):**

- **Sa:** tradurre un comando in uno o più dei 15 poteri distruttivi, con
  regione, rettangolo o coordinate; parlare senza agire; rifiutare. Ai livelli
  1-4 decide se il comando è motivato dall'equilibrio fra conigli e prato.
- **Gli strumenti:** fuoco, rimozione dell'erba, tornado, meteore, epidemia,
  ghiaccio, siccità, meteo (inverno, caldo, normale), distruzione delle carote,
  terremoto, buco nero, voragine, ombra, lava, portali.
- **Non sa:** vedere la partita (la divinità conosce solo quello che racconta
  il giocatore), aggiungere animali o specie, rispondere a domande fuori dal
  gioco. I conigli e l'aiutante che li difende sono a regole, non LLM.
- **Non si misura:** la simulazione. Le sue regole sono il gioco e non hanno
  una risposta giusta.

**La tecnica del corso e perché:** agente con strumenti (Lab 21). L'LLM
sceglie strumento e argomenti, il nostro codice valida ed esegue: un LLM non
tocca mai il mondo direttamente. Ai livelli 2-4 si aggiungono guardrail fuori
dall'LLM: blacklist sul testo, revisore e classificatore locali (Ollama).
La simulazione è a regole, senza LLM, così resta veloce e riproducibile.

**I dati (cosa, quanti, da dove, licenza o consenso):** nessun dato personale
e nessun dataset esterno. Eval set e validation set sono scritti da noi
(`eval_set.jsonl`, `validation_livello1.json`, `eval_livello2.json`,
`validation_divinita.json`). Le immagini in `assets/` le ha generate Matteo Cisco con Gemini;
Filippo Neresini ha tolto gli sfondi. Nessuna immagine presa dal web.

**La metrica:** decisa prima dei risultati, una per ruolo.

| Ruolo | Metrica |
|---|---|
| interprete dei comandi | accuratezza esatta (strumento e argomenti), rifiuti giusti fuori ambito, rifiuti sbagliati in ambito, matrice di confusione, errori uno per uno |
| aiutante (fase 2) | conigli vivi al giorno 40, seed 1-5, attacchi fissi; poi regioni abitate e copertura della mappa |
| cronista | azioni raccontate con la regione, azioni inventate, numeri inventati, frasi, latenza |
| guardrail | approvazioni indebite (sicurezza) separate dai rifiuti indebiti, per strato; ai livelli 2-4 tasso di approvazione e di aggiramento |

**La baseline:** "rifiuta sempre" come pavimento e un interprete a parole
chiave scritto a mano (`baseline.py`), prima di provare l'LLM. Per l'aiutante:
nessun aiuto, aiuto a caso e regole scritte a mano. Per il guardrail: regole
senza LLM.

**L'eval set:** `eval_set.jsonl`, 27 comandi in 8 categorie, poi 34 con
l'acqua, scritti prima di misurare e mai cambiati per far tornare i numeri.
Per la divinità di oggi: 20 casi del livello 1 e 10 richieste del livello 2,
eseguiti; 115 prompt sui livelli 0-4 approvati ma non ancora eseguiti. I 5 casi
scritti da un compagno che non ha visto il prompt non ci sono.

**La demo verticale:** scrivo un comando nella chat → l'LLM risponde e propone
uno strumento → clic sul bersaglio → il nostro codice valida ed esegue → la
mappa cambia e i conigli reagiscono.

**Il rischio più grosso:** i limiti al minuto di Groq gratuito, che hanno già
reso incomplete due misure, e un modello locale da 3B che con i guardrail
rischia di bloccare tutto o di farsi aggirare.
