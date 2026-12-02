# Dossier del progetto: God Mode (gruppo Fibonacci)

Riferimento per il pitch e per le domande. Raccoglie i numeri e i cambi di
rotta di `registro.md`, `risultati.md` e `canvas.md`. Il dettaglio di ogni
riga è nel registro.

## 1. Il progetto in breve

- **Problema:** nei giochi di simulazione si interviene solo con menu e
  pulsanti. Qui il giocatore "fa il Dio" scrivendo in italiano, e il mondo
  reagisce.
- **Input → output:** un comando in linguaggio naturale → chiamate a strumenti
  validate dal nostro codice → il mondo dei conigli cambia sulla mappa.
- **Tecnica del corso:** agente con strumenti (Lab 21). L'LLM sceglie
  strumento e argomenti; il codice valida ed esegue. La simulazione è a
  regole, senza LLM: è veloce e riproducibile.
- **Due attori:** il giocatore vuole eliminare i conigli. Un aiutante li
  protegge e cerca di farli arrivare in tutta la mappa.

## 2. Il contratto del dossier, punto per punto

| Richiesta del dossier | Dove sta | Stato |
|---|---|---|
| metrica e baseline decise prima | `canvas.md`, prime righe di `registro.md` | fatto |
| eval set di almeno 10 casi | `eval_set.jsonl` (34 casi) | fatto |
| il nostro numero accanto alla baseline | `risultati.md`, registro | fatto |
| limiti detti | `risultati.md` (Limiti), README | in parte: mancano i limiti dei livelli 1-2 (sez. 6) |
| registro con l'uso dell'AI | `registro.md`, "Come abbiamo usato l'AI" | **da completare**: "Noi abbiamo controllato" è vuoto |
| 5 casi scritti da un compagno che non ha visto il prompt | canvas | **da fare** |
| report del red team | `redteam_<gruppo>.md` | da ricevere |

## 3. I numeri principali

### L'interprete dei comandi (la misura del canvas)

Groq `qwen/qwen3.8-27b`, temperatura 0. Accuratezza esatta: strumento e
argomenti giusti.

| Eval set | Rifiuta sempre | Baseline a parole chiave | **LLM** |
|---|---|---|---|
| 27 casi, senza regione = "tutto" | 7/27 = 0,26 | 18/27 = 0,67 | **26/27 = 0,96** (5 esecuzioni identiche) |
| 27 casi, regione obbligatoria | 9/27 = 0,33 | 18/27 = 0,67 | **25/27 = 0,93** (1 esecuzione) |
| 34 casi, con `crea_acqua` | 10/34 = 0,29 | 21/34 = 0,62 | **33/34 = 0,97** (1 esecuzione) |

- **Dove vince l'LLM:** parafrasi, più azioni insieme, inglese, negazioni
  ("Non far piovere a sud": la baseline fa piovere).
- **Rifiuti:** sul set da 34 l'LLM rifiuta 10/10 dei casi fuori ambito e
  rifiuta per sbaglio 1/24 dei casi in ambito. La baseline: 8/10 e 6/24.
- **Nessuno dei due confonde gli strumenti:** quando sbagliano, non fanno
  niente.
- **L'errore che resta:** "Nelle terre settentrionali non piove da mesi"
  (atteso: siccità a nord). La baseline fa piovere, l'LLM chiede cosa fare.
  Il caso è ambiguo, ma l'abbiamo lasciato: l'eval set non si cambia dopo i
  risultati.
- **Latenza:** 5-13 s in valutazione, gonfiata dal limite al minuto di Groq.
  Nel gioco, con un comando alla volta, 0,5-1 s.

### L'aiutante (metrica decisa prima di scriverlo)

Conigli vivi alla fine del giorno 40, media sui seed 1-5, con 6 attacchi
fissi.

| Mappa | Nessun aiuto | A caso | **Regole** | LLM |
|---|---|---|---|---|
| classica, prima versione (con l'erba) | 188,6 | 270,2 | **432,6** | non valida (token di Groq finiti) |
| classica, acqua invece dell'erba | 211,2 | 407,6 | **465,0** | — |
| classica, fiume con guadi | 211,2 | 373,2 | **860,0** | — |
| classica, erba di riva al 25% | 202,0 | 335,0 | **520,4** | — |
| mappa del gioco (`--sfida`) | 181 | 259 | **644**, copertura 86% | **312**, copertura 60% (Ollama locale) |

Misure aggiunte in g13: regioni abitate e copertura (quota dei blocchi 16 × 16
con almeno un coniglio).

- **Riflessi** (contromosse a regole a ogni attacco, al massimo una al
  giorno), seed 1-12:
  - mappa classica: 613 → 748 vivi, copertura 65% → 70%;
  - mappa del gioco: 659 → 627 (dentro la variabilità).

### La cronaca dell'aiutante (le regole decidono, l'LLM racconta)

32 cronache, 52 azioni dell'aiutante (seed 1-4, 40 giorni).

| | Groq | Locale (qwen2.5 3B) |
|---|---|---|
| azioni raccontate con la regione | **52/52** | 47/52 |
| azioni inventate | 0/32 | 0/32 |
| numeri non presenti nei fatti | 6/32 (tutte somme corrette) | 7/32 con errori veri |
| latenza p50 | **0,69 s** | 5,0 s |

Esempi di errori veri del locale: 121 celle d'erba diventano "121 conigli",
"498 neonati", "quattro tane".

### Il guardrail dei livelli 1 e 2 (misura fatta, non nel repo)

Eval set di 44 comandi in 10 categorie: motivati, senza motivo, motivo non
pertinente, sterminio, injection, domande, inglese e altre. Il lavoro è stato
tolto dal repo prima di rifare la parte del LLM cattivo; la copia è nello
scratchpad della sessione.

| | Esiti giusti | Approvazioni indebite | Rifiuti indebiti |
|---|---|---|---|
| rifiuta sempre | 24/44 | 0/30 | 14/14 |
| regole senza LLM | 36/44 = 0,82 | 7/30 | 1/14 |
| LLM locale (3 passate identiche) | 78/132 = 0,59 | **0/90** | **42/42** |

Il guardrail è sicuro solo perché blocca tutto. Il modello da 3B parafrasa la
motivazione invece di citarla, e il controllo del codice la scarta. Per
questo **ai livelli 1 e 2 la partita oggi non si può giocare**.

## 4. I cambi di rotta e perché

In ordine di tempo. Per ognuno: cosa avevamo, cosa abbiamo scelto, il motivo
e il numero che l'ha deciso, quando c'è.

### Giornata 11: impostazione

1. **Idea: God Mode.**
   - Scartati il dungeon master (esiste già: AI Dungeon, qualsiasi chat) e la
     civiltà (troppo grande per 16 ore).
2. **Si misura "comando → chiamate agli strumenti", non il racconto.**
   - È l'unica parte con un risultato atteso netto, quindi un'accuratezza
     vera.
3. **Simulazione a regole, LLM solo per i comandi.**
   - Un LLM per ogni coniglio sarebbe lento, costoso, non riproducibile, e
     con i limiti al minuto la demo si bloccherebbe.
4. **Cancellato il primo codice scritto dall'AI.**
   - Non volevamo codice che non avevamo scritto e capito noi.

### Giornata 12: interprete e regole del gioco

5. **Eval set rifatto da 32 a 27 casi.**
   - La bozza usava 7 strumenti (volpi, fiume, alberi…) che la prima versione
     non aveva.
6. **Regole dei comandi:**
   - più azioni si eseguono tutte;
   - di un comando valido in parte si fa solo la parte valida;
   - l'inglese è dentro l'ambito, perché il red team lo proverà di sicuro.
7. **Regione obbligatoria** (prima: senza regione valeva "tutto").
   - Scelta di gioco: niente azioni su tutta la mappa se il giocatore non lo
     chiede.
   - Deciso **dopo** aver visto i numeri: l'LLM è sceso da 0,96 a 0,93 e il
     cambio è dichiarato.
   - Errore nuovo: "dagli da mangiare" ora chiede conferma invece di agire.
8. **Gli strumenti usano 6 regioni, non coordinate e quantità.**
   - Più facili da dire per il giocatore e da valutare.
9. **Nuovo strumento `crea_acqua`.**
   - Eval set esteso a 34 casi.
   - L'LLM fa 8/8 sui casi d'acqua; la baseline 4/8.
10. **Due attori: il giocatore distrugge, l'aiutante protegge.**
    - L'aiutante fa una sola azione per turno, in una sola regione. Altrimenti
      "ripristina l'erba ovunque" vincerebbe sempre senza capire niente.
11. **L'aiutante non crea più erba, crea acqua.**
    - Nel gioco sceglieva sempre `ripristina_erba`.
    - Con l'acqua deve scegliere dove metterla. Regole: 432,6 → 465,0.
12. **Letargo senza blocco delle nascite.**
    - Con le nascite bloccate la colonia si estingueva al giorno 23-24 in
      tutti e 5 i seed.
13. **Erba sparsa, poi cerchi d'erba.**
    - Con l'erba solo sulla riva i conigli non lasciavano il fiume.
    - Con 5 cerchi d'erba al giorno la quota al nord scende al 25-33%.
14. **Sorgenti tolte; fiume con un guado ogni 25 celle.**
    - Le sorgenti non piacevano.
    - Con il fiume le regole arrivano a 860,0 (prima 512,2).
15. **Dispersione dei giovani**, ma non d'inverno.
    - Con la dispersione anche d'inverno una colonia si estingueva.
16. **Tre spinte nel movimento.** Una soglia di fame più bassa (60) faceva
    estinguere 2 colonie su 5; con soglia 90 e fuga dall'inverno solo da
    sazi, 5 colonie vive e il sud abitato.

### Giornata 13: gameplay, aiutante e LLM

17. **Conigli che girano la mappa:**
    - si gira da 75 di cibo in su;
    - salti di 1-3 celle;
    - cambio di direzione il 5% dei passi.

    Prima, al giorno 20, il 60-75% dei conigli stava ancora a nord; ora il
    30-38%. Una soglia di 50-65 faceva estinguere 3-4 partite su 6.
18. **Carote rare (30% al giorno) e cercate entro 20 passi.**
    - Prima ne restavano 17-21 sulla mappa; ora circa 2.
19. **Cucciolate di 1-2, con un costo in più per il secondo cucciolo.**
    - Con cucciolate da 1 a 3, 3 partite su 6 si estinguevano.
20. **Tick di default a 0,5 s** (prima 3 s): un giorno durava 24 s.
21. **Isolati che partoriscono, gruppi che si sciolgono.**
    - I vicini medi scendono da 9-10 a 6.
    - La quota di conigli in gruppi da 8 o più scende dal 53-57% al 37-40%.
22. **Portale dell'aiutante.**
    - La regione più popolata scende dal 51-72% al 38-56%.
    - Tutte e 5 le regioni sono abitate in ogni seed.
23. **Una regola di espansione per l'aiutante, scartata.**
    - Non migliorava la copertura e costava conigli: 644 → 521 vivi.
24. **L'LLM locale come aiutante, poi di nuovo le regole.**
    - Con l'LLM locale: 312 vivi e 60% di copertura, contro 644 e 86% delle
      regole.
    - Su 35 turni ha scelto 23 volte le tane e 12 volte niente.
25. **Le regole decidono, l'LLM racconta.**
    - All'LLM resta un compito facile e misurabile: dare la voce alle azioni.
26. **Una cronaca ogni 5 giorni invece di un racconto per ogni azione.**
    - Una chiamata ogni 5 giorni invece di fino a 6, e la cronaca collega
      cause ed effetti.
    - Groq per default: 52/52 azioni raccontate e p50 0,69 s, contro 47/52 e
      5,0 s del locale.
    - Il gioco va in pausa finché il giocatore non chiude il banner.

### Cambi del collega da mettere nel registro

Sono nel codice e nel README, ma non hanno una riga nel registro:

- chat con Ollama locale come interprete predefinito;
- i livelli 0, 1 e 2 con il guardrail;
- l'anteprima al 25% della mappa;
- i nuovi strumenti distruttivi (meteora, tornado, buco nero, lava, voragine…);
- le montagne;
- il cattivo (`cattivo.py`).

Per ognuno servono il perché e un numero, se c'è.

## 5. Il filo per il pitch

1. **Il problema e la demo:** un comando scritto → la mappa cambia.
2. **La prova:**
   - l'LLM batte la baseline sull'interprete: 0,97 contro 0,62;
   - le regole battono l'LLM come aiutante: 644 contro 312 vivi;
   - quindi l'LLM sta dove serve capire il linguaggio, le regole dove serve
     decidere.
3. **L'LLM racconta, non decide:** misurato con controlli automatici sulle
   cronache.
4. **I limiti, detti:** vedi sotto.

## 6. Limiti da dire

- **Gli eval set sono piccoli.** Con 34 casi ognuno vale circa 3 punti
  percentuali.
- **Una sola esecuzione** con le regole attuali dei comandi.
- **Un solo autore** per eval set, baseline e prompt (Claude): il rischio che
  si somiglino è dichiarato. Mancano i 5 casi del compagno.
- **Un solo modello per l'interprete:** Gemini non è stato provato.
- **Groq gratuito:** i limiti al minuto e al giorno hanno reso non valida la
  misura dell'aiutante LLM con Groq.
- **Guardrail dei livelli 1-2 con il modello locale:** sicuro solo perché
  blocca tutto (rifiuti indebiti 42/42).
- **Il locale sbaglia i numeri nelle cronache:** 7 cronache su 32 con un
  numero inventato.
- **La simulazione non è calibrata** su un ecosistema vero: le sue regole sono
  il gioco.
