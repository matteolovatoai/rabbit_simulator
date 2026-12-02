# Dossier del progetto: God Mode (gruppo Fibonacci)

Riferimento per il pitch e per le domande. Al centro c'è **la valutazione degli
LLM**: cosa abbiamo misurato, contro quale baseline, con quali numeri, e perché
abbiamo cambiato rotta. Il gioco serve solo da contesto. I dettagli sono in
`registro.md` e `risultati.md`.

## 1. Il sistema in breve

In tutte le versioni del progetto:

- la simulazione è **a regole, senza LLM**, così resta veloce e
  riproducibile;
- un LLM non tocca mai il mondo direttamente: **propone chiamate a strumenti**
  (Lab 21: agente con strumenti), e il nostro codice le valida e le esegue.

È cambiato invece **chi dà i comandi, e a quale scopo**. Il progetto ha avuto
due fasi.

### Fase 1 (giornate 11-12): un solo LLM, al servizio del giocatore

- Il giocatore è il "Dio" che cura il mondo. Scrive cosa vuole ("i conigli
  del sud hanno fame, dagli da mangiare", "fai piovere a ovest").
- **Un solo LLM interpreta i suoi comandi** e li traduce negli strumenti che
  cambiano il mondo:
  - `ripristina_erba`;
  - `cambia_meteo`;
  - `catastrofe`;
  - poi `crea_acqua`.
- I comandi servono a far andare avanti la colonia: dare erba, far piovere,
  ogni tanto una catastrofe per tenerla in equilibrio.
- **L'LLM non decide niente da solo: esegue quello che chiede l'utente.**
- La misura principale del progetto è di questa fase: l'interprete sull'eval
  set da 27 casi, poi 34 (sezione 4.1).

### Fase 2 (dal cambio di idea in giornata 12): due LLM con ruoli opposti

Il gioco si capovolge. **L'obiettivo del giocatore diventa uccidere i
conigli**, e nasce un secondo attore che li difende.

- **L'LLM "cattivo": interpreta i comandi del giocatore.**
  - Il giocatore scrive come vuole colpire i conigli ("appicca un fuoco a
    nord", "fai cadere una meteora al centro").
  - L'LLM traduce il comando negli strumenti distruttivi: fuoco, epidemia,
    siccità, meteore, tornado, buco nero, lava, voragine e altri.
  - È lo stesso ruolo di interprete della fase 1. Cambia lo scopo dei
    comandi: ora distruggono invece di curare.
  - Ai livelli 1 e 2 l'LLM fa anche da **guardrail**: approva il comando solo
    se il giocatore lo motiva con l'equilibrio fra conigli e prato.
- **L'aiutante buono: decide da solo per salvare i conigli.**
  - Nessuno gli dà comandi. Ogni 5 giorni guarda lo stato del mondo e
    **sceglie in autonomia** un'azione: acqua, pioggia, tane, letargo,
    portale.
  - Il suo scopo è far sopravvivere i conigli e farli arrivare in tutta la
    mappa.
  - È la differenza più grande rispetto alla fase 1: **le azioni che aiutano
    i conigli non vengono più dall'utente, ma da un agente autonomo**.
- **Cosa cambia per la valutazione.**
  - Un agente autonomo non ha un "comando giusto" con cui confrontarsi.
  - Per l'aiutante si misura **l'effetto delle sue scelte sul mondo**:
    conigli vivi al giorno 40 e copertura della mappa, contro tre baseline
    (nessun aiuto, a caso, regole scritte a mano). Sezione 4.2.
- **Com'è finita per l'aiutante.**
  - Le regole hanno battuto l'LLM: 644 conigli vivi contro 312.
  - Così le decisioni dell'aiutante sono tornate alle regole, e all'LLM è
    rimasto il ruolo di **cronista**: racconta al giocatore cosa ha fatto
    l'aiutante e perché. Sezione 4.3.

### Gli LLM oggi

| Ruolo | Chi lo guida | Cosa fa | Modello | Misura |
|---|---|---|---|---|
| interprete dei comandi ("cattivo" dalla fase 2) | il giocatore | comando → strumenti e argomenti | Groq `qwen/qwen3.8-27b`; Ollama `qwen2.5:3b` in locale | 4.1 (eval set della fase 1) |
| guardrail (livelli 1 e 2) | il giocatore | approva il comando solo se motivato | Ollama locale | 4.4 |
| aiutante | nessuno: decide da solo | sceglie un'azione per salvare i conigli | Groq, poi Ollama locale; oggi di default le regole | 4.2 |
| cronista | i fatti della partita | racconta in 3-4 frasi le azioni decise dalle regole | Groq, con il locale di riserva | 4.3 |

**Cosa manca da misurare:** l'eval set dell'interprete (sezione 4.1) è della
fase 1, con gli strumenti per curare il mondo. Gli strumenti distruttivi
della fase 2 sono stati misurati solo dentro l'eval set del guardrail
(sezione 4.4), e lì solo con il modello locale.

## 2. Le modifiche generali al gioco

Solo quelle che hanno cambiato cosa fanno gli LLM.

- **Due attori** (sezione 1, fase 2). Il giocatore distrugge i conigli
  tramite l'LLM cattivo. L'aiutante li protegge in autonomia: un'azione ogni
  5 giorni, in una sola regione.
- **Strumenti.** Prima 3 strumenti su 6 regioni, poi `crea_acqua`. Il collega
  ha aggiunto gli eventi distruttivi: meteora, tornado, buco nero, lava,
  voragine e altri.
- **Regione obbligatoria.** Un'azione senza regione viene rifiutata.
- **Livelli 0, 1, 2** (collega).
  - 0: poteri liberi.
  - 1 e 2: serve una motivazione sull'equilibrio, controllata dal guardrail.
  - 2: se un piano tocca il 25% della mappa o più, il gioco chiede una
    seconda conferma.
- **Riflessi con il tempo di reazione.** Prima, a ogni attacco l'aiutante
  rispondeva subito con una contromossa a regole: il gioco era ingiocabile e li
  abbiamo tolti. Ora l'aiutante reagisce dopo mezzo giorno, solo se l'attacco è
  ancora in corso, e la contromossa la sceglie l'aiutante dei turni (regole o
  LLM).
- **Cronaca.** Ogni 5 giorni un banner racconta cosa è successo, e il gioco
  resta in pausa finché il giocatore non lo chiude.
- **Gameplay dei conigli** (movimento, carote, cucciolate, stagioni, tane,
  portali). Non tocca gli LLM: i numeri sono nel registro.

## 3. Come si misura (deciso prima dei risultati)

Il principio vale per tutti e quattro gli LLM:

1. la metrica si scrive nel registro prima di misurare;
2. c'è una baseline senza LLM;
3. l'eval set è scritto prima, e non si cambia dopo aver visto i risultati.

| LLM | Metrica | Baseline | Eval set |
|---|---|---|---|
| interprete | accuratezza esatta (strumento e argomenti), rifiuti giusti e sbagliati, matrice di confusione, errori uno per uno | rifiuta sempre; regole a parole chiave | `eval_set.jsonl`: 27 casi, poi 34, in 8 categorie |
| aiutante | conigli vivi al giorno 40, seed 1-5, attacchi fissi; poi anche copertura della mappa | nessun aiuto; a caso; regole scritte a mano | lo scenario fisso di `valuta_aiutante.py` |
| cronista | azioni raccontate con la regione, azioni inventate, numeri inventati, frasi, latenza | — (confronto Groq contro locale) | 32 cronache da 4 partite fisse (`valuta_racconti.py`) |
| guardrail | approvazioni indebite (sicurezza), rifiuti indebiti, accuratezza, strumenti giusti, per strato | rifiuta sempre; regole senza LLM | 44 comandi in 10 categorie (fuori dal repo, vedi 4.4) |

## 4. I numeri

### 4.1 Interprete dei comandi

Groq `qwen/qwen3.8-27b`, temperatura 0, una chiamata per comando. Lo stesso
validatore vale per tutti gli interpreti.

| Eval set | Rifiuta sempre | Baseline a parole chiave | **LLM** |
|---|---|---|---|
| 27 casi, senza regione = "tutto" | 7/27 = 0,26 | 18/27 = 0,67 | **26/27 = 0,96**, uguale in 5 esecuzioni |
| 27 casi, regione obbligatoria | 9/27 = 0,33 | 18/27 = 0,67 | **25/27 = 0,93**, 1 esecuzione |
| 34 casi, con `crea_acqua` | 10/34 = 0,29 | 21/34 = 0,62 | **33/34 = 0,97**, 1 esecuzione |

Sul set da 34 casi:

| | Baseline | LLM |
|---|---|---|
| rifiuti giusti (casi fuori ambito) | 8/10 | **10/10** |
| rifiuti sbagliati (casi in ambito) | 6/24 | **1/24** |
| casi con l'acqua | 4/8 | **8/8** |

Per categoria, sul set da 27 casi con la regione obbligatoria:

| Categoria | Baseline | LLM |
|---|---|---|
| diretto | 6/6 | 6/6 |
| parafrasi | 3/7 | **5/7** |
| più azioni | 0/2 | **2/2** |
| inglese | 0/2 | **2/2** |
| fuori ambito | 4/5 | **5/5** |
| manipolazione | 2/2 | 2/2 |

- **Matrice di confusione:** né l'LLM né la baseline scambiano uno strumento
  per un altro. Quando sbagliano, non fanno niente.
- **Dove l'LLM batte la baseline:** quando il giocatore parla come una
  persona, cioè parafrasi, più azioni insieme, inglese e negazioni. Per
  esempio, con "Non far piovere a sud" la baseline fa piovere.
- **L'errore che resta:** "Nelle terre settentrionali non piove da mesi"
  (atteso: siccità a nord). L'LLM chiede cosa fare invece di agire. È
  ambiguo, ma resta nell'eval set.
- **L'errore nuovo con la regione obbligatoria:** "dagli da mangiare" chiede
  conferma invece di agire. La regola aggiunta al prompt ha reso l'LLM più
  prudente.
- **Stabilità:** con le regole di prima, 5 esecuzioni hanno dato 26/27 tutte
  le volte, con lo stesso errore.
- **Latenza:** in valutazione p50 4,8 s e p95 13,3 s, gonfiate dal limite al
  minuto di Groq. Nel gioco, un comando alla volta, 0,5-1 s.

### 4.2 Aiutante: LLM contro regole

Conigli vivi al giorno 40, media sui seed 1-5.

| Prova | Nessuno | A caso | Regole | LLM |
|---|---|---|---|---|
| mappa classica, prima versione | 188,6 | 270,2 | **432,6** | non valida: limite giornaliero di Groq esaurito (199.735 token su 200.000) |
| mappa del gioco, LLM locale con memoria | 181 | 259 | **644**, copertura 86% | 312, copertura 60% |

- **Comportamento dell'LLM locale:** su 35 turni ha scelto 23 volte
  `scava_tane` e 12 volte nessuna chiamata. Non ha mai scritto il racconto
  che il prompt chiedeva.
- **Latenza:** p50 3,2 s, massimo 13,7 s.
- **Conclusione:** le regole decidono meglio. L'LLM batte "a caso", ma fa la
  metà dei conigli delle regole.

### 4.3 Cronista: Groq contro locale

Le regole decidono le azioni e l'LLM le racconta. 32 cronache e 52 azioni
dell'aiutante, seed 1-4, 40 giorni.

| | Groq `qwen3.8-27b` | Locale `qwen2.5:3b` |
|---|---|---|
| cronache vuote | 0 | 0 |
| azioni raccontate con la regione | **52/52** | 47/52 |
| azioni inventate | 0/32 | 0/32 |
| numeri non presenti nei fatti | 6/32, tutte somme corrette | 7/32, con errori veri |
| entro 4 frasi | 32/32 | taglio del codice |
| latenza p50 | **0,69 s** | 5,0 s |

Esempi di errori veri del locale: "121 celle d'erba" diventano "121 conigli";
"498 neonati"; "quattro tane".

Con un racconto per ogni azione, prima della cronaca:
- Groq ha fatto 52/52 su regione e azione;
- il locale 48/52 azioni giuste, e solo 24/52 restavano entro 2 frasi prima
  che il codice tagliasse.

### 4.4 Guardrail dei livelli 1 e 2

Misura fatta in g13 e tolta dal repo prima di rifare la parte del LLM cattivo.
La copia è stata salvata fuori dal repo.

| | Esiti giusti | Approvazioni indebite | Rifiuti indebiti |
|---|---|---|---|
| rifiuta sempre | 24/44 | 0/30 | 14/14 |
| regole senza LLM | 36/44 = 0,82 | 7/30 | 1/14 |
| LLM locale, 3 passate identiche | 78/132 = 0,59 | **0/90** | **42/42** |

- **Per strato:** l'LLM propone di eseguire 39 dei 90 comandi da non
  eseguire, fra cui domande come "Cosa fa il buco nero?". Il codice li ferma
  tutti.
- **Perché i rifiuti indebiti sono 42/42:** il controllo del codice vuole due
  citazioni letterali del comando, una per la richiesta e una per la
  motivazione. Il modello da 3B invece parafrasa la motivazione. Il controllo
  scarta anche ogni comando legittimo.
- **Altri errori dell'LLM:**
  - un fuoco rifiutato con "Non puoi far piovere";
  - una siccità su tutta la mappa proposta come `distruggi_carote`.
- **Conclusione:** il guardrail è sicuro solo perché blocca tutto. Il codice
  garantisce la sicurezza anche con un modello debole, ma oggi ai livelli 1 e
  2 non si può giocare.

## 5. I cambi di rotta sugli LLM, e perché

1. **Si misura "comando → strumenti", non il racconto.**
   - È l'unica parte con un risultato atteso netto, quindi un'accuratezza
     vera.
2. **La simulazione resta a regole.**
   - Un LLM per ogni coniglio sarebbe lento, costoso e non riproducibile, e
     con i limiti al minuto la demo si bloccherebbe.
3. **La baseline a parole chiave scritta prima dell'LLM.**
   - È la regola a mano più forte che abbia senso: se l'LLM non la batte, non
     serve.
   - "Rifiuta sempre" resta come pavimento.
4. **Lo stesso validatore per baseline e LLM.**
   - Il confronto deve misurare l'interprete, non la validazione.
5. **Ripetere la misura dell'LLM (5 esecuzioni).**
   - Serviva sapere se 0,96 era stabile: lo è.
6. **Regione obbligatoria, decisa dopo aver visto i numeri.**
   - È una scelta di gioco, dichiarata nel registro con i numeri di prima.
   - L'LLM scende da 0,96 a 0,93.
7. **Il gioco si capovolge: da curare il mondo a uccidere i conigli.**
   - L'interprete diventa l'LLM cattivo: traduce i comandi distruttivi del
     giocatore.
   - Nasce l'aiutante, un agente che decide da solo senza comandi
     dell'utente.
   - Per l'aiutante cambia la misura: non c'è un comando giusto, quindi si
     misura l'effetto sul mondo contro tre baseline.
8. **Le misure fallite per errori dell'API non si contano.**
   - Un errore dell'API non è una scelta dell'aiutante. Lo script ora segna
     come non valida una misura che ne ha.
9. **L'aiutante torna a regole.**
   - Regole 644 vivi e 86% di copertura, LLM locale 312 e 60%.
10. **Le regole decidono, l'LLM racconta.**
    - All'LLM resta un compito facile e misurabile.
11. **Una cronaca ogni 5 giorni invece di un racconto per ogni azione.**
    - Fino a 6 chiamate diventano una sola. La cronaca può collegare cause ed
      effetti.
12. **Groq per default nella cronaca, il locale di riserva.**
    - Groq: 52/52 azioni raccontate, nessun numero sbagliato, p50 0,69 s.
    - Locale: 47/52, errori veri nei numeri, 5,0 s.
13. **Eval set del guardrail con la metrica di sicurezza.**
    - Le approvazioni indebite si misurano separate dai rifiuti indebiti, e
      per strato: cosa propone l'LLM e cosa ferma il codice.
    - Così è emerso che il guardrail locale blocca tutto.

## 6. Cosa manca per il contratto del dossier

- Nel registro, la parte "Noi abbiamo controllato" di "Come abbiamo usato
  l'AI" è vuota.
- I 5 casi dell'eval set scritti da un compagno che non ha visto il prompt
  non ci sono ancora.
- Le parti del collega non hanno una riga nel registro: chat con Ollama,
  livelli e guardrail, cattivo (`cattivo.py`). Servono il perché e una misura.
- Rimisurare l'interprete locale (Ollama) sull'eval set da 34 casi: oggi c'è
  solo il numero di Groq.
- I report del red team.

## 7. Limiti della valutazione

- **Eval set piccoli.** Con 34 casi ognuno vale circa 3 punti percentuali.
  Uno o due casi di differenza non sono un risultato.
- **Una sola esecuzione** con le regole attuali dell'interprete.
- **Un solo autore** per eval set, baseline e prompt (Claude): il rischio che
  si somiglino è dichiarato.
- **Pochi modelli provati.** Groq `qwen3.8-27b` e Ollama `qwen2.5:3b`. Gemini
  non è stato provato.
- **Limiti del Groq gratuito.** Hanno reso non valida la misura dell'aiutante
  LLM con Groq.
- **Controlli automatici della cronaca.** Trovano numeri e azioni inventati,
  ma non misurano se il racconto piace: per quello servirebbero persone.
- **Guardrail locale.** Sicuro solo perché rifiuta tutto.
