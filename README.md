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

La simulazione parte automaticamente e avanza di un tick ogni 3 secondi. Premi **F2** per metterla in pausa o riprenderla, **F3** per un tick singolo mentre è in pausa, **F5** per ricominciare, **F11** per passare a schermo intero o tornare alla finestra, **Esc** per uscire dallo schermo intero o chiudere il gioco quando sei in modalità finestra. La mappa occupa quasi tutta l'altezza disponibile. I pulsanti sono nel pannello a destra e puoi trascinare i bordi della finestra per ridimensionarla. Clicca un coniglio per vedere nascita, giorno di vita, fame e scadenza per vecchiaia.

Questa versione del gioco riguarda solo la simulazione. Alberi, acqua, strumenti e LLM appartengono a fasi successive.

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
- Ogni coniglio conserva il proprio tick globale di nascita. Per esempio, una nascita al giorno 2, tick 4, comporta la morte per vecchiaia al giorno 9, tick 4, all'inizio di quel tick. La fame può causare una morte precedente. Nei giorni di vita 6 e 7 appare un teschio rosso.
- La mappa è una matrice 128 × 128 di terreni. Le coordinate partono dall'angolo in alto a sinistra. I cinque conigli iniziali sono in una lista e partono a distanza di Manhattan di almeno 10 tile tra ogni coppia.
- Di giorno i conigli agiscono in ordine casuale con occupazione aggiornata a ogni movimento. Chi è bloccato riprova una volta dopo la prima scansione, con la stessa direzione iniziale e distanza estratte. Nei giorni di vita 3–5, una e due tile sono equiprobabili. Durante la notte i conigli dormono, perdono fame e possono riprodursi.
- Per le nascite si valutano i genitori in ordine di identificativo. La cella del cucciolo è scelta a caso tra le celle ortogonali adiacenti e libere. Se manca spazio, il genitore conserva i pasti e la fame residua. Una nascita costa 50 punti al genitore e il cucciolo agisce dal tick successivo.
- La simulazione si ferma all'estinzione. Le 16.384 celle partono con erba alta (erba-alta.png). Quando un coniglio mangia, la cella passa a erba bassa (erba.png). A ogni nuova alba fino a 15 celle di erba bassa tornano alte. Lo sprite dei conigli è coniglio-trasparente.png.

## Test del motore

Linux / macOS:

~~~bash
.venv/bin/python -m unittest -v
~~~

Windows:

~~~powershell
.\.venv\Scripts\python.exe -m unittest -v
~~~
