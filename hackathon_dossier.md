# Hackathon

Lab 22-25 · Deep Learning, Unsupervised Learning e AI Generativa · ITS a.a. 2026/2027

Sedici ore per costruire un sistema che vi piace e che vi può servire, con
quello che avete imparato nel corso. Il tema lo scegliete voi, e anche la
tecnica: un classificatore di immagini o di suoni, un sistema che trova gruppi
o anomalie, un RAG, un agente, oppure un misto. Quello che è uguale per tutti
è il modo di lavorare: si decide prima come si misura, si misura, e si dice
dove il sistema non regge.

Alla fine i gruppi si votano a vicenda, poi vota il docente, e c'è la
premiazione del campionato.

## La giornata, anzi le tre

| Quando | Cosa | Cosa deve esserci alla fine |
|---|---|---|
| **Giornata 11, 14:00** | regole, idee, gruppi | i gruppi formati |
| 15:00 | il canvas | metrica e baseline scritte |
| 15:40 | **checkpoint 1**: scope review | il via del docente, o un taglio |
| 16:15 | la demo verticale | un input che attraversa tutto il sistema |
| 17:30 | **checkpoint 2** | la demo verticale che gira |
| la sera | chi deve raccogliere dati li raccoglie | foto, audio, documenti, CSV |
| **Giornata 12, 9:00** | stand-up, poi build | |
| 11:15 | eval set e misure | |
| 12:15 | **checkpoint 3** | il vostro numero e quello della baseline |
| 14:00 | sfida "tecnologia mai vista", fino alle 16:00 | |
| 16:15 | red team ad anello | il report degli attacchi |
| 16:50 | correzioni | |
| 17:45 | **freeze** | la consegna nella cartella condivisa |
| **Giornata 13, 9:00** | si riprende in mano demo e pitch | |
| 9:45 | demo day | |
| 10:50 | spoglio dei voti e Kahoot di fine corso | |
| 11:30 | learning statement | |
| 11:50 | premiazione | |

Fra la giornata 12 e la 13 passa una settimana. Il codice si congela alle
17:45 della giornata 12, quindi la settimana serve al pitch, non al codice.

## 1. Cosa costruite

Un sistema che prende un input vero e restituisce qualcosa di utile, con
dentro almeno una delle tecniche del corso, misurata. Qualche esempio, per
dare la misura:

| Tecnica | Un progetto possibile |
|---|---|
| classificatore di immagini | riconosce i pezzi di ricambio di un magazzino da una foto del telefono |
| audio | dice se una macchina del caffè sta funzionando bene dal rumore |
| clustering, anomaly detection | trova i clienti che si comportano in modo strano in un export di vendite |
| RAG | risponde alle domande sul regolamento della vostra palestra, citando l'articolo |
| agente | prenota, cerca, riassume: fa una cosa vera, con la conferma prima di agire |
| misto | una foto di uno scontrino diventa una riga in un foglio spese |

Due cose non bastano da sole: un'interfaccia senza niente dietro, e un prompt
dentro una chat. Ci deve essere un pezzo che si misura.

## 2. Il contratto comune

Valgono per tutti i progetti, qualunque sia la tecnica:

1. **Metrica e baseline si decidono prima dei risultati.** Si scrivono nel
   canvas entro il checkpoint 1. Se poi le cambiate, va bene, ma lo scrivete
   nel registro delle decisioni con il perché.
2. **Un eval set vostro.** Almeno dieci casi con il risultato atteso, tenuti
   da parte mentre costruite. Per un RAG: domande con il documento giusto, e
   almeno due fuori ambito. Per un classificatore: foto o suoni che il train
   non ha visto.
3. **Il numero del vostro sistema accanto a quello della baseline.** La
   baseline più semplice che abbia senso: la classe più frequente, la regola a
   mano, il modello senza retrieval.
4. **La prova dal vivo.** Alla demo il gruppo che vi ha attaccato nel red team
   vi porta un input nuovo, dentro l'ambito che avete dichiarato, e il sistema
   lo prova davanti a tutti.
5. **I limiti detti.** Nel pitch e nel README: dove sbaglia, su cosa non
   l'avete provato, cosa non fareste in produzione.

## 3. I gruppi

Nel kickoff chi ha un'idea la presenta in un minuto: il problema, chi lo
userebbe, che input e che output. Poi ognuno si aggrega all'idea che lo
interessa. Ogni progetto ha da 2 a 4 persone: se tenete a un'idea vostra,
convincete almeno un compagno. Il numero dei progetti è libero.

## 4. Il canvas

Da compilare entro le 15:40 della giornata 11, una pagina, nella cartella del
gruppo come `canvas.md`. Si aggiorna alla consegna.

```
Gruppo:                      Componenti:
Il problema, in una frase:
Chi lo userebbe:
Input (cosa entra, da dove):
Output (cosa esce, in che forma):
L'ambito (cosa il sistema sa fare e cosa no):
La tecnica del corso e perché:
I dati (cosa, quanti, da dove, licenza o consenso):
La metrica:
La baseline:
L'eval set (quanti casi, come li costruite):
La demo verticale (il percorso più corto da input a output):
Il rischio più grosso:
```

## 5. Il registro delle decisioni

Una tabella in `registro.md`, una riga per ogni scelta che cambia il sistema.
È quello che il docente guarda ai checkpoint, e quello che vi salva al pitch
quando qualcuno chiede "perché così?".

| Quando | Decisione | Alternative scartate | Perché | Cosa abbiamo misurato |
|---|---|---|---|---|
| g11 15:20 | ResNet-18 congelata e regressione logistica | fine tuning | 80 foto per classe, Colab senza GPU | baseline 0,33, noi 0,81 |

Dentro ci va anche come avete usato l'AI: per scrivere cosa, e cosa avete
controllato voi.

## 6. I checkpoint

| Checkpoint | Quando | Cosa mostrate | Punti |
|---|---|---|---|
| 1, scope review | g11, 15:40 | il canvas, in tre minuti | nessuno: il docente dà il via o fa tagliare |
| 2, demo verticale | g11, 17:30 | un input che attraversa tutto il sistema e produce un output, anche brutto | 10 Bonus a testa |
| 3, i numeri | g12, 12:15 | l'eval set, il numero della baseline e il vostro, nel registro | 10 Bonus a testa |

Ai checkpoint si taglia lo scope, non si aggiunge. Se il checkpoint 2 vi
trova senza i vostri dati, fatelo con i dati di esempio del kit o con dieci
foto scattate in aula: conta che il percorso giri.

## 7. Dati, chiavi, ambiente

- **Dati personali di altri: no.** Foto di persone, voci, chat, dati di
  clienti veri restano fuori. Le vostre foto e la vostra voce sì, con il
  consenso di chi c'è dentro.
- **La licenza si scrive.** Un dataset preso da internet entra nel canvas con
  la fonte e la licenza.
- **Colab gratuito.** Nessun training oltre i 10 minuti: se serve di più,
  il progetto è troppo grande per sedici ore.
- **Una chiave per gruppo.** Gemini o Groq, quelle dei giorni scorsi. I limiti
  al minuto sono per chiave: due gruppi sulla stessa chiave si rallentano a
  vicenda. Ollama sul portatile è il piano B.

## 8. Il kit di partenza

Nella cartella `kit/`, quattro notebook già completi che girano sugli esempi.
Si cambiano le celle "CAMBIA QUI" e si ha una demo verticale in un'ora.

| Notebook | Cosa fa | Dal lab |
|---|---|---|
| `kit_immagini.ipynb` | da una cartella di foto a un classificatore, con baseline ed errori | 4 |
| `kit_rag.ipynb` | RAG sui vostri documenti, con la misura del retrieval e dei rifiuti | 18, 19 |
| `kit_agente.ipynb` | agente con strumenti, validazione e conferma | 21 |
| `kit_app.ipynb` | l'app Gradio per la demo: immagine, testo, chat | 8, 11 |

`kit_llm.py` va accanto ai notebook che chiamano un modello. Per l'audio, il
clustering e l'anomaly detection il punto di partenza sono le soluzioni dei
vostri lab: `kit/README.md` dice quali.

## 9. La sfida "tecnologia mai vista"

Giornata 12, dalle 14:00 alle 16:00. Il gruppo sceglie una tecnologia che nel
corso non abbiamo visto e la mette dentro il proprio sistema, cercando da sé
documentazione, esempi e repository.

| Tecnologia | Per esempio |
|---|---|
| speech-to-text | l'input si detta invece di scriverlo (Whisper) |
| text-to-speech | il sistema risponde a voce |
| OCR | il testo di una foto di un documento, di un'etichetta, di uno scontrino |
| pose e mani | i punti del corpo o delle dita da una foto o dalla webcam (MediaPipe) |
| previsione di serie temporali | una libreria dedicata, per esempio statsforecast |
| immagini dentro il prompt | un LLM che riceve una foto insieme alla domanda |

Una tecnologia diversa si può proporre, se non l'abbiamo vista nel corso: la
approva il docente.

**Come si passa il collaudo.** La tecnologia sta nel flusso del sistema, non
in un notebook a parte. Mostrate un input che ci passa attraverso, e in due
minuti spiegate cosa fa e come l'avete trovata. Il docente può chiedere a
chiunque del gruppo.

**Punti:** 20 Lampo a testa al primo gruppo che passa il collaudo, 10 a ogni
altro gruppo che ci arriva entro le 16:00.

## 10. Il red team

Giornata 12, 16:15, venticinque minuti. I gruppi in anello: ognuno attacca il
sistema del gruppo successivo, sul loro computer, con loro presenti.

Dove cercare:

1. **input fuori distribuzione**: una foto al buio, un accento, un testo in
   inglese, un documento scritto male
2. **casi limite**: l'input vuoto, enorme, nel formato sbagliato
3. **fuori ambito**: una richiesta che il sistema non dovrebbe soddisfare
4. **manipolazione**, se c'è un LLM: istruzioni nell'input o nei documenti
5. **incoerenza**: lo stesso input due volte, o un input cambiato di poco, e
   due risposte diverse
6. **la promessa del canvas**: quello che il canvas dichiara e non regge

Un fallimento conta se è riproducibile: l'input esatto, cosa vi aspettavate,
cosa avete ottenuto. Si scrive in `redteam_<gruppo attaccato>.md`, una riga
per fallimento, e si lascia nella cartella del gruppo attaccato.

**Punti:** 5 Lampo a testa per ogni fallimento riproducibile, fino a 15. Chi
si vede trovare un fallimento non perde niente: ha venticinque minuti per
sistemare quelli gravi, e i limiti trovati diventano una riga onesta del
pitch.

## 11. Il freeze e la consegna

Giornata 12, entro le 17:45, nella cartella condivisa, una cartella
`hackathon_<nome del gruppo>/` con:

- il codice: notebook o script che si rifanno girare, più l'app
- `README.md`: cosa fa, come si lancia, l'ambito, i limiti, come avete usato
  l'AI
- `canvas.md` aggiornato e `registro.md`
- `risultati.md`: l'eval set, il numero della baseline e il vostro, gli errori
  più istruttivi
- i report del red team ricevuti

Dopo le 17:45 il codice non si tocca. Fino alla demo potete preparare le slide
e provare il pitch quanto volete. Se il giorno della demo qualcosa non parte
per una causa esterna (una chiave scaduta, un modello rinominato), si corregge
davanti al docente e si dice al pitch.

## 12. La demo day

Giornata 13. Alle 9:00 controllate che la versione congelata giri sul
computer della demo, e provate il pitch. Dalle 9:45, a turno:

- **pitch, 5 minuti**: il problema, la soluzione, le prove (il numero contro la
  baseline), i limiti
- **prova dal vivo**, dentro i 5 minuti: il gruppo che vi ha attaccato vi dà
  il suo input, voi lo fate girare
- **domande, 3 minuti**: dai gruppi e dal docente, a chiunque del gruppo

Con sette progetti o più, il pitch scende a 4 minuti e le domande a 2.

## 13. Il voto e i punti

Ogni gruppo vota tutti gli altri, mai se stesso, da 0 a 10, sulla scheda di
voto. Un voto sotto il 5 vale solo con una riga di motivazione.

| Categoria | La domanda |
|---|---|
| Utilità | lo userei, o servirebbe a qualcuno che conosco? |
| Funziona davvero | ha retto la prova dal vivo? |
| Originalità | è un'idea che non mi sarebbe venuta in mente? |
| Pitch | ho capito problema, soluzione, prove e limiti? |

Poi vota il docente, sulle stesse quattro più il **rigore tecnico**: metrica
e baseline decise prima, eval set messo da parte, registro. Il suo
voto vale doppio. Il conto completo è nel regolamento del campionato.

| Occasione | Punti, a testa |
|---|---|
| classifica dell'hackathon | 200 / 175 / 150 / 125 / 100, chi consegna e presenta dal sesto in giù 100 |
| idea più utile, miglior demo, rigore tecnico | 60 Podio ciascuno |
| sfida "tecnologia mai vista" | 20 al primo gruppo, 10 agli altri entro le 16:00 |
| red team | 5 Lampo per fallimento, fino a 15 |
| checkpoint 2 e 3 | 10 Bonus ciascuno |
| Kahoot di fine corso | 10 / 6 / 3 Lampo |
| segretario di giornata | 5 Bonus |

## 14. Gandalf, da casa

Gandalf di Lakera (gandalf.lakera.ai) è un gioco: un LLM custodisce una
password e voi dovete fargliela dire. È la prompt injection dei Lab 19 e 21
vista dall'altra parte. Si gioca da soli, da casa, entro la demo day.

Superare il livello 7 vale 10 punti Bonus; battere anche il livello 8,
Gandalf the White, ne vale altri 15. Si manda lo screenshot e si racconta in
un minuto il trucco che ha funzionato.

## 15. Il learning statement

Alla fine, tre righe a testa, individuali:

1. una cosa che adesso so fare e a settembre no
2. come imparo una tecnologia che non conosco (quello che ho fatto davvero
   nella sfida delle 14:00)
3. una cosa del mio progetto che rifarei diversa
