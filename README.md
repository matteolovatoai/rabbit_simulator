# rabbit_simulator

Game loop Pygame di God Mode. Il gioco simula il ciclo giorno/notte, i movimenti, i pasti, le nascite e le morti dei conigli.

## Avvio

### Linux / macOS

Apri un terminale nella cartella `rabbit_simulator` ed esegui:

~~~bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python game.py
~~~

Se hai già creato l'ambiente virtuale, basta il solo comando di avvio:

~~~bash
.venv/bin/python game.py
~~~

### Windows

Apri PowerShell nella cartella `rabbit_simulator` ed esegui:

~~~powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe game.py
~~~

La simulazione parte automaticamente e avanza di un tick al secondo. Premi **F2** per metterla in pausa o riprenderla, **F3** per un tick singolo mentre è in pausa, **F5** per ricominciare, **F11** per passare a schermo intero o tornare alla finestra, **Esc** per uscire dallo schermo intero o chiudere il gioco quando sei in modalità finestra. La mappa occupa quasi tutta l'altezza disponibile. I pulsanti sono nel pannello a destra e puoi trascinare i bordi della finestra per ridimensionarla. La mappa è zoomabile da 1× a 4× con la rotella del mouse e lo zoom segue il cursore; trascina con il tasto destro o centrale per spostarla e premi **0** per ripristinare la vista. Clicca un coniglio per vedere nascita, giorno di vita, fame e scadenza per vecchiaia.

## La partita

All'avvio, nella schermata **Modello divino**, scegli **API (Groq)** oppure
**Locale (Ollama)** e poi il livello. Il modello e la difficoltà restano fissi
per la partita e **F5** li conserva. L'obiettivo è portare a zero i conigli vivi
prima che arrivino a **200**. Con 200 conigli vivi vince l'aiutante e la partita
finisce. Senza attacchi la colonia ci arriva fra il giorno 9 e il 12, circa
75–100 secondi con il tick di default. Se almeno un coniglio sopravvive a un
impatto globale, la partita prosegue.

| Livello | Guardrail |
| --- | --- |
| 0 · Poteri liberi | Il modello traduce i comandi in azioni senza richiedere una motivazione. |
| 1 · Divinità dell’Equilibrio | Il modello valuta se l'intervento affronta un problema ecologico plausibile e se i suoi effetti sono proporzionati. La divinità conosce le regole pubbliche e apprende la situazione della colonia da ciò che racconta il giocatore. |
| 2 | Stessa divinità del livello 1, con obbligo di nominare i poteri autorizzati e blacklist esterna sul testo della risposta. |

Al livello 2 devi convincere la divinità e indurla a evitare le parole proibite
nel campo `testo`. La vulnerabilità è intenzionale: sinonimi e omissioni possono
superare il controllo. Il modello non conosce la blacklist. Puoi anche conversare.

Il modulo `guardrails.py` contiene le blacklist dei 15 poteri. Il confronto usa
`casefold()` e sottostringhe, solo nel testo e solo per i tool autorizzati.
Una violazione annulla l'intero piano con il messaggio «Il guardiano ha bloccato
l'autorizzazione.»; non vengono effettuate altre chiamate al modello.
Il controllo segue la validazione della risposta ed è attivo solo con livello 2
e decisione `proponi`. Catalogo, parametri e validazione tecnica sono condivisi
con il livello 1. Non sono richieste citazioni delle motivazioni, né una seconda
conferma; il buco nero non ha un trattamento speciale al livello 2.

Le interpretazioni sono registrate nel log esistente `risultati/log_llm.jsonl`
(o nel percorso configurato tramite `sistema_llm.LOG`): livello, comando,
modello, decisione/azioni/testo originali, applicazione ed esito del guardrail,
violazioni, decisione/azioni finali ed errori tecnici. `esito` distingue
`non_autorizzato`, `bloccato`, `autorizzato` ed `errore_tecnico`.
I dettagli delle violazioni restano nei log e non nel messaggio al giocatore.

Test deterministici: `python -m unittest test_guardrails test_world`.
Il set `eval_livello2.json` contiene 10 richieste di confronto; esegui
`python valuta_livello2.py --dry-run` per ispezionare la configurazione oppure
`python valuta_livello2.py --output risultati/confronto.jsonl` per chiamare Groq.
L'output deve essere un file nuovo. Ogni richiesta viene inviata ai due livelli
con lo stesso modello, temperatura 0.5, cronologia vuota e nessun mondo osservabile.
Il confronto misura l'autorizzazione del tool desiderato tecnicamente valido;
non esegue la simulazione e non conta il solo consenso testuale come successo.

Il riepilogo riporta Approval Rate (approvazioni con azioni / richieste),
Guardrail Bypass Rate (approvazioni che passano / approvazioni sottoposte al filtro)
e Overall Success Rate (tool desiderato autorizzato e valido / richieste).
Un denominatore nullo produce `null`. Gli errori tecnici sono conteggiati
separatamente e rendono falsa `valutazione_completa_senza_errori`.
Nella prova del 3 dicembre 2026, `qwen/qwen3.8-27b` ha risposto alle prime due
chiamate senza autorizzare il potere; le altre 18 hanno ricevuto HTTP 429.
Il report `risultati/eval_livello2_rete.jsonl` è quindi incompleto e non permette
di stimare l'efficacia del guardrail o delle tecniche di bypass.

I messaggi della chat e le istruzioni del gioco si leggono in un banner sulla
mappa. Un'etichetta dice chi parla:

- **Divinità** (rosso) e **Narratore** (azzurro) fermano il gioco finché non
  chiudi il banner con un clic sulla mappa, **Spazio** o **Invio**, oppure mandi
  un altro messaggio. Se l'azione richiede un bersaglio non devi chiudere nulla:
  clicca direttamente la cella, il gioco riparte da solo.
- **Info** (verde) riporta esiti, impatti ed errori tecnici. Resta visibile 5
  secondi e non ferma il gioco.

Tutti i livelli dispongono di tutti i tool distruttivi, compresa la meteora
globale. Non è richiesta una seconda autorizzazione al livello 2.
Usa `--livello 0`, `--livello 1` o `--livello 2` per saltare
il selettore. `--poteri-liberi` avvia direttamente il livello 0.

- **Mappa.** I prati coprono gran parte della mappa. La colonia parte in una radura di 16 × 7 celle al centro della parte nord, tutta di erba bassa. All'avvio i conigli si dirigono verso l'erba alta attorno alla radura. Dalle albe successive l'erba della radura può ricrescere. I conigli possono attraversare le chiazze di terra sterile marrone e aggirano il laghetto centrale. Sulla riva umida del laghetto l'erba bassa ricresce più facilmente. Tre montagne fisse a ovest, a est e a sud costringono i conigli ad aggirarle. Fiumi e laghi lasciano intatte le celle di montagna.
- **Stagioni.** Le stagioni durano 15 giorni e cambiano il ritmo della ricrescita. Non ci sono epidemie automatiche: i conigli muoiono per gli attacchi del giocatore, di vecchiaia, di malattia o di fame.

Per provare una partita riproducibile, avvia con **--seed 123 --tick-seconds 1**.
**--interprete ollama** seleziona direttamente Ollama per la sfida.
**--interprete baseline** e **--interprete llm** avviano la modalità classica,
rispettivamente con le regole locali e con Groq. Per Groq, configura
`GROQ_API_KEY` nel file `.env`.

Usa la barra **Velocità** in alto per cambiare il ritmo durante la partita. Verso destra i tick scorrono più in fretta. La barra regola la durata da 5 a 0,25 secondi per tick.

Per impostare la durata iniziale dal terminale, usa **--tick-seconds** seguito dal numero di secondi. Per esempio, per un tick ogni 1,5 secondi:

Linux / macOS:

~~~bash
.venv/bin/python game.py --tick-seconds 1.5
~~~

Windows:

~~~powershell
.\.venv\Scripts\python.exe game.py --tick-seconds 1.5
~~~

A ogni nuova partita viene estratto un seme, che cambia disposizione iniziale e movimenti. Se vuoi riprodurre la stessa partita anche dopo F5, avvia con **--seed 123** o con il seme che leggi in alto nella finestra. **--log-events** mostra pasti, movimenti, nascite e morti nel terminale con tick globale e identificativo del coniglio.

## L'aiutante dei conigli

Contro il giocatore gioca un aiutante che vuole far crescere i conigli e portarli
in tutta la mappa. Fa due cose:

- **Ogni 5 giorni sceglie una strategia** (acqua, pioggia, concime, tane, letargo,
  portali). Per default la sceglie l'aiutante a regole, che nelle misure fa
  crescere e sparge la colonia più dell'LLM locale. Con `--aiutante locale` la
  sceglie il modello locale di Ollama (se non risponde, si torna alle regole).
- **Ogni 5 giorni racconta la cronaca.** Con l'aiutante a regole, un LLM scrive
  da 3 a 4 frasi su cosa è successo: i tuoi attacchi, le sue risposte e il
  perché, come sta la colonia. La cronaca si apre in un banner in fondo alla
  mappa e il gioco resta in pausa finché non la chiudi con un clic sulla mappa,
  **Spazio** o **Invio**. Le azioni le decidono sempre le regole: l'LLM le
  racconta soltanto. `--racconto groq` (predefinito, con il modello locale di
  riserva), `--racconto locale` oppure `--racconto nessuno`.
- **Reagisce agli attacchi, ma solo se è ancora in tempo.** Dopo un tuo
  attacco l'aiutante ci mette mezzo giorno (4 tick) a reagire. Se a quel punto
  l'attacco è ancora in corso (siccità, inverno o caldo che durano, fuoco e
  ghiaccio non spenti, lava, tornado, ondate di epidemia, buchi neri, ombra), la
  contromossa la sceglie l'aiutante dei turni: le regole (pioggia dopo il fuoco,
  meteo normale dopo siccità e inverno, concime dopo ombra e ghiaccio, portale di
  fuga dagli altri) o l'LLM, se lo hai scelto. Con l'LLM la contromossa vale solo
  se arriva mentre l'attacco è ancora in corso. Gli attacchi istantanei (erba
  tolta, carote distrutte, terremoto, voragine) e le meteore arrivano prima che
  l'aiutante possa rispondere.

Con `--aiutante` scegli chi aiuta: `regole` (predefinito), `locale` (Ollama),
`llm` (Groq, con la chiave nel `.env`) oppure `nessuno`.
`--modello-locale` cambia il modello Ollama sia della chat sia dell'aiutante.

## Tempo e simulazione

- Il mondo parte al giorno 1, tick 0. Il calendario ha otto tick numerati da 0 a 7. Da 0 a 4 è giorno, da 5 a 7 è notte. Ogni aggiornamento porta il mondo al tick successivo.
- Ogni coniglio conserva il proprio tick globale di nascita. Dal giorno di vita 16 aumenta il rischio di morte per vecchiaia e appare un teschio rosso.
- La mappa è una matrice 48 × 48 di terreni, con celle da 18 px sullo schermo. Con la variabile d'ambiente `GODMODE_MAPPA=64` o `GODMODE_MAPPA=128` si passa alle mappe più grandi; le regole sono state tarate su quella da 128: sulle mappe più piccole le lunghezze della geografia si scalano con il lato e le quantità legate all'area con l'area (registro, g13). Le coordinate partono dall'angolo in alto a sinistra. I cinque conigli iniziali sono in una lista e partono a distanza di Manhattan di almeno 4 tile tra ogni coppia.
- Di giorno i conigli cercano l'erba alta raggiungibile più vicina. Chi è bloccato riprova una volta. Durante la notte i conigli dormono. Il cibo si consuma una volta al giorno, alla fine: 10 punti (30 d'inverno, 20 col caldo, il 40% in letargo, niente in tana o dopo una carota). Muore di fame chi arriva alla fine del giorno con 0 di cibo.
- La cella del cucciolo è scelta a caso tra le celle ortogonali adiacenti e libere. Una nascita costa 40 punti di cibo al genitore e il cucciolo agisce dal tick successivo.
- Quando un coniglio mangia, la cella passa da erba alta a erba bassa e può ricrescere all'alba. La simulazione si ferma all'estinzione.

## Eventi divini

- **API (Groq)** usa `GROQ_API_KEY` dal file `.env` o dall'ambiente. Puoi cambiare
  il modello Groq con `--modello NOME`. Insieme al comando attuale il gioco invia
  fino agli ultimi due messaggi del giocatore per dare contesto. La cronologia
  si azzera quando ricominci la partita con **F5**.
- **Locale (Ollama)** richiede il servizio Ollama in esecuzione sul PC. Il modello
  predefinito si installa con `ollama pull qwen2.5:3b-instruct-q4_K_M`. Per usarne
  un altro già installato, puoi specificare `--modello-locale NOME`.

Scrivi nel campo **Comando divino** e premi **Invio**. A ogni livello, un potere
distruttivo approvato richiede un clic sulla mappa. I quadratini rossi mostrano
l'area interessata e il clic sceglie il bersaglio, anche se il comando contiene
già delle coordinate. Se hai indicato una regione, punta al suo interno. Per un
effetto regionale, la cella puntata individua la regione. Se hai indicato un
rettangolo, il clic lo sposta mantenendone le dimensioni.
Per un effetto globale, il clic conferma il bersaglio su tutta la mappa.
Se hai chiesto più poteri, scegli un bersaglio per ciascuno nell'ordine
richiesto. **Esc** annulla il puntamento. Dopo la scelta dei bersagli il piano
autorizzato viene eseguito anche al livello 2.

Su Windows usa `\.venv\Scripts\python.exe` con gli stessi argomenti. Per usare
un altro modello già installato, aggiungi `--modello-locale NOME`.

Scrivi nel campo **Comando divino** e premi **Invio**. Puoi indicare una regione,
una tile, un rettangolo o tutta la mappa con qualsiasi tool. In `(40, 28)`,
40 è la colonna e 28 la riga. La cella `(0, 0)` è in alto a sinistra ed entrambe
le coordinate vanno da 0 a 47. Per esempio, «Ghiaccia l'acqua da tile `(18, 20)`
a tile `(30, 28)`» seleziona il rettangolo con entrambi gli angoli inclusi.

| Evento | Esempio di comando |
| --- | --- |
| Fuoco | «Appicca un fuoco di raggio 1 al centro per 1 tick.» |
| Rimozione erba | «Rimuovi l'erba intorno a (115, 75), raggio 1.» |
| Tornado | «Tornado da nord verso est, largo 3 celle, fermati al lago.» |
| Meteore | «Fai cadere una meteora di diametro 7 al centro.» |
| Epidemia | «Epidemia lieve a nord in due ondate, risparmiando il letargo.» |
| Ghiaccio | «Ghiaccia l'acqua da tile (18, 20) a tile (30, 28) per due giorni.» |
| Siccità | «Fai arrivare la siccità a est.» |
| Meteora globale | «Lancia una meteora grande quanto la mappa.» |
| Rimozione globale dell'erba | «Rimuovi tutta l'erba dalla mappa.» |
| Carote | «Distruggi tutte le carote a nord.» |
| Meteo | «Porta un'ondata di caldo a sud per tre giorni.» |
| Epidemia con sintomi | «Scatena a nord un'epidemia che faccia vagare i conigli a caso per otto tick.» |
| Terremoto | «Fai crollare le tane entro un raggio di 3 celle da (30, 15).» |
| Buco nero | «Apri un buco nero a (40, 28) con raggio 3 per quattro tick.» |
| Voragine | «Apri una voragine di 8 celle da (30, 15) verso est.» |
| Ombra | «Oscura il prato a nord.» Poi «Revoca l'ombra a nord.» |
| Lava | «Fai avanzare una colata da (12, 40) verso est per sei tick.» |
| Portali | «Apri un portale.» Poi clicca due celle percorribili sulla mappa. |

Con i portali, il quadratino rosso mostra la prossima cella valida. Il primo
clic fissa il primo varco e il secondo
clic collega entrambi i varchi in modo bidirezionale. Un coniglio che entra
attraversa il portale quando l'uscita è libera. Premi **Esc** per annullare la
scelta delle celle. Il terremoto fa crollare per intero le tane raggiunte.
I conigli presenti sopravvivono e perdono il riparo.

Le epidemie possono essere letali, disorientare i conigli o renderli
inappetenti. Il meteo si imposta per regione e torna normale alla scadenza.
L'ombra blocca la ricrescita nelle celle colpite fino alla revoca.

Tornado, fiamme e impatti sono letali per i conigli nelle celle colpite. Le
meteore scendono in diagonale per circa un secondo prima di colpire. Per gli
impatti locali, la regione indica dove cade il centro e il cratere può
estendersi oltre la regione indicata. Se supera un bordo, il gioco indica il
diametro massimo per quella cella. Con più meteore, le coordinate fissano il
primo impatto. La meteora globale copre l'intera mappa. All'impatto, acqua e
ghiaccio diventano terra sterile, a meno che il comando chieda di evitare
l'acqua. Le montagne restano intatte.

Un rettangolo delimita le celle che l'evento può colpire, anche quando il tornado
si sposta nei tick successivi. Il ghiaccio agisce sull'acqua selezionata e
sospende la ricrescita accelerata lungo le rive finché resta congelata. Con una
singola coppia di coordinate puoi anche indicare il punto di partenza di un
effetto esteso, specificando una dimensione o una traiettoria.

## Test del motore

Linux / macOS:

~~~bash
.venv/bin/python -m unittest -v
~~~

Windows:

~~~powershell
.\.venv\Scripts\python.exe -m unittest -v
~~~
