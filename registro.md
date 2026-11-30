# Registro delle decisioni

Una riga per ogni scelta che cambia il sistema.

| Quando | Decisione | Alternative scartate | Perché | Cosa abbiamo misurato |
|---|---|---|---|---|
| g11 | Idea: God Mode, un mondo simulato che si comanda in linguaggio naturale | dungeon master per text adventure; simulazione di una civiltà | il dungeon master esiste già (AI Dungeon, una chat qualsiasi); la civiltà è troppo grande per sedici ore | — |
| g11 | La parte che si misura è "comando → chiamate agli strumenti" | misurare la qualità di un racconto generato | è l'unica parte con un risultato atteso netto, quindi un'accuratezza vera | — |
| g11 | Simulazione a regole, l'LLM interpreta solo i comandi | un LLM che decide per ogni coniglio a ogni passo | lento, costoso, non riproducibile; con i limiti al minuto la demo si blocca | — |
| g11 | Baseline: interprete a regole con parole chiave, scritto prima di provare l'LLM | la classe più frequente | è la regola a mano più forte che abbia senso: se l'LLM non la batte, non serve. "Rifiuta sempre" resta come pavimento | da misurare |
| g11 | La stessa validazione per baseline e LLM | validare solo l'LLM | il confronto deve misurare l'interprete, non la validazione | — |
| g11 | Cancellato il primo codice scritto dall'AI; si costruisce un pezzo alla volta | tenere la prima versione completa | non vogliamo nel progetto codice che non abbiamo scritto e capito noi | — |
| g11 | Demo verticale da terminale con Groq (`qwen/qwen3.8-27b`), mondo come tabella di numeri per regione | — | il percorso più corto da comando a mondo per il checkpoint 2 | 3 comandi provati: 2 strumenti giusti, 1 rifiuto giusto ("aggiungi un drago") |
| g12 | La metrica segue il kit: accuratezza esatta, rifiuti giusti fuori ambito e rifiuti sbagliati in ambito, matrice di confusione sugli strumenti, errori uno per uno | latenza p95 come metrica secondaria | il corso valuta accuratezza, rifiuti ed errori; la latenza va nel README come informazione per la demo | — |
| g12 | Mondo a matrice di tile, con giorno e notte, fame, età e riproduzione per ogni coniglio (PROGETTO.md) | la tabella di numeri per regione della demo verticale | _da completare_ | — |
| g12 | Prima versione senza volpi: solo conigli, erba e acqua | conigli e volpi | il comportamento delle volpi e le loro interazioni con i conigli sono ancora da progettare | — |
| g12 | Tre strumenti: `ripristina_erba`, `cambia_meteo`, `catastrofe`, su 6 regioni | `ripristina_erba` + `crea_acqua` (prima bozza di PROGETTO.md); 2, 4 o 6 strumenti con aggiungi animali, fiume, alberi | _da completare_ | — |
| g12 | I conigli sono solo abitanti: nessuno strumento per aggiungerli | uno strumento `aggiungi_conigli` | _da completare_ | — |
| g12 | Meteo: pioggia × 2, siccità × 0,3, inverno × 0 sulla ricrescita dell'erba; d'inverno la fame scende di 15 per frame | effetti più leggeri (× 1,5, × 0,5, × 0,2); inverno solo sull'erba | effetti netti, visibili nei 10 passi della demo; con l'inverno anche sui conigli non è una copia della siccità | — |
| g12 | Il meteo resta finché il giocatore non lo cambia | 3 giorni, poi torna normale | più semplice da scrivere e da testare | — |
| g12 | Epidemia: ogni coniglio della regione muore con probabilità 50%. Incendio: l'erba della regione diventa terra | epidemia 70%; incendio che uccide anche il 20% dei conigli | ogni catastrofe colpisce una cosa sola, così nella demo si capisce cosa ha causato cosa | — |
| g12 | Il mondo gira in pygame, senza una demo separata | demo da terminale | _da completare_ | — |
| g12 | La bozza dell'eval set (32 casi) non vale più: va riscritta sui 3 strumenti | adattare i vecchi casi | usava 7 strumenti (volpi, fiume, alberi, numeri…) che la prima versione non ha | — |
| g12 | Regole dei comandi: senza regione vale "tutto"; più azioni si eseguono tutte; di un comando valido in parte si fa solo la parte valida; l'inglese è dentro l'ambito | senza regione rifiuto; solo la prima azione; rifiuto di tutto il comando; inglese rifiutato | il gioco non si blocca per un dettaglio mancante, e il red team proverà di sicuro l'inglese | — |
| g12 | Nuovo eval set: 27 casi in 8 categorie, 7 da rifiutare | — | copre ogni strumento, le quattro regole sopra, i comandi fuori ambito e la manipolazione | "rifiuta sempre": 7/27 = 0,26 |
| g12 | Unione con il PROGETTO.md del collega: tenute tutte le sue regole del game loop (mappa 128 × 128, 5 conigli, fame, movimento, riproduzione, ordine delle fasi) | — | sono più complete delle nostre e non toccano strumenti e valutazione | — |
| g12 | Gli strumenti usano le 6 regioni, non quantità e coordinate della matrice | quantità e coordinate (proposta del collega in PROGETTO.md) | più semplici da dire per il giocatore e da valutare; eval set e baseline erano già fatti sulle regioni | — |
| g12 | Game loop e interprete dei comandi in parallelo; "baseline" è l'interprete a parole chiave, il gioco senza LLM si chiama "motore" | prima solo il game loop, LLM in seguito | il checkpoint 3 delle 12:15 chiede il numero della baseline e quello del sistema | — |
| g12 | Baseline (`baseline.py`) scritta da Claude, che aveva scritto anche l'eval set. Le liste di parole sono quelle della baseline del g11, scritta prima di qualunque eval set; aggiunte solo le radici dei nomi degli strumenti ("ripristin", "normal"). Non si ritocca dopo aver visto i risultati | baseline scritta da un compagno che non ha letto l'eval set | tempo: il checkpoint è alle 12:15. Il rischio di tarare le regole sui casi di test è dichiarato qui | da misurare |

## Come abbiamo usato l'AI

- **Claude (Claude Code):**
  - ha proposto l'idea combinata (simulazione con un LLM per i comandi) e le metriche;
  - ha scritto una prima versione del codice (simulazione, baseline, valutazione) che abbiamo cancellato;
  - ha scritto la demo verticale da terminale, poi tolta;
  - ha aiutato con le bozze di canvas, registro ed eval set.

  Noi abbiamo controllato: _da completare_
- _Altri usi dell'AI nel gruppo: da completare_
