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

La simulazione parte automaticamente e avanza di un tick ogni 3 secondi. Premi **F2** per metterla in pausa o riprenderla, **F3** per un tick singolo mentre è in pausa, **F5** per ricominciare, **F11** per passare a schermo intero o tornare alla finestra, **Esc** per uscire dallo schermo intero o chiudere il gioco quando sei in modalità finestra. La mappa occupa quasi tutta l'altezza disponibile. I pulsanti sono nel pannello a destra e puoi trascinare i bordi della finestra per ridimensionarla. La mappa è zoomabile da 1× a 4× con la rotella del mouse e lo zoom segue il cursore; trascina con il tasto destro o centrale per spostarla e premi **0** per ripristinare la vista. Clicca un coniglio per vedere nascita, giorno di vita, fame e scadenza per vecchiaia.

## Sfida invernale

La partita parte due giorni prima dell'inverno. Per superare la sfida, porta la colonia viva alla primavera con almeno una nascita durante l'inverno. All'arrivo della primavera il gioco si mette in pausa e mostra l'esito. Se ci sono ancora conigli, puoi proseguire con **F2**.

- **Mappa.** I prati coprono gran parte della mappa. La colonia parte in una radura di 42 × 18 celle al centro della parte nord, tutta di erba bassa. All'avvio i conigli si dirigono verso l'erba alta attorno alla radura. Dalle albe successive l'erba della radura può ricrescere. I conigli possono attraversare le chiazze di terra sterile marrone e aggirano il laghetto centrale. Sulla riva umida del laghetto l'erba bassa ricresce più facilmente.
- **Stagioni ed epidemie.** Le stagioni durano 15 giorni e cambiano il ritmo della ricrescita. L'epidemia si verifica ogni 20 giorni del calendario stagionale. La prima cade al giorno 8 della sfida, perché l'autunno è già iniziato quando prendi il controllo. Un giorno prima viene evidenziata la regione a rischio. Il giorno dell'epidemia, ogni coniglio che si trova lì ha il 50% di probabilità di morire.
- **Comandi.** Scrivi, per esempio, **Ripristina l'erba a nord** oppure **Fai piovere al centro** e premi **Invio**. Puoi ripristinare l'erba in una sola regione al giorno, a partire da ogni alba. Un comando che non trova erba bassa lascia disponibile l'intervento. Puoi chiedere pioggia o il ritorno al meteo normale.

Per provare una partita riproducibile, avvia con **--seed 123 --tick-seconds 0.5**. L'interprete predefinito usa le regole locali. Con **--interprete llm** il gioco può usare Groq se hai configurato `GROQ_API_KEY` nel file `.env`.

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

## Tempo e simulazione

- Il mondo parte al giorno 1, tick 0. Il calendario ha otto tick numerati da 0 a 7. Da 0 a 4 è giorno, da 5 a 7 è notte. Ogni aggiornamento porta il mondo al tick successivo.
- Ogni coniglio conserva il proprio tick globale di nascita. Dal giorno di vita 16 aumenta il rischio di morte per vecchiaia e appare un teschio rosso.
- La mappa è una matrice 128 × 128 di terreni. Le coordinate partono dall'angolo in alto a sinistra. I cinque conigli iniziali sono in una lista e partono a distanza di Manhattan di almeno 10 tile tra ogni coppia.
- Di giorno i conigli cercano l'erba alta raggiungibile più vicina. Chi è bloccato riprova una volta. Durante la notte i conigli dormono e continuano a consumare le riserve di cibo.
- La cella del cucciolo è scelta a caso tra le celle ortogonali adiacenti e libere. Una nascita costa 40 punti di cibo al genitore e il cucciolo agisce dal tick successivo.
- Quando un coniglio mangia, la cella passa da erba alta a erba bassa e può ricrescere all'alba. La simulazione si ferma all'estinzione.

## Test del motore

Linux / macOS:

~~~bash
.venv/bin/python -m unittest -v
~~~

Windows:

~~~powershell
.\.venv\Scripts\python.exe -m unittest -v
~~~
