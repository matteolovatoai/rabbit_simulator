# God Mode progetto del simulatore di conigli

**Gruppo:** Fibonacci (God Mode)  
**Componenti:** da indicare  
**Stato:** game loop e interprete dei comandi, in parallelo  
**Aggiornamento:** 30 novembre 2026

God Mode nasce come simulatore nel quale il giocatore modifica il mondo attraverso comandi in linguaggio naturale. L'obiettivo attuale è costruire e verificare il gioco di base: una popolazione di conigli si muove, mangia, si riproduce e muore su una mappa a matrice, secondo regole esplicite e riproducibili.

Il lavoro procede su due binari in parallelo: il game loop in pygame (sezioni 2-12) e l'interprete dei comandi con strumenti e LLM, con la sua valutazione (sezione 13). L'interprete serve già per il checkpoint 3 del corso, che chiede il numero della baseline e quello del sistema. Le regole seguenti raccolgono le decisioni concordate; le proposte di organizzazione del codice e le scelte tecniche residue sono indicate separatamente.

## Indice

- [1. Obiettivo e ambito attuale](#1-obiettivo-e-ambito-attuale)
- [2. Configurazione iniziale](#2-configurazione-iniziale)
- [3. Mappa e risorse](#3-mappa-e-risorse)
- [4. Tempo ed età individuale](#4-tempo-ed-età-individuale)
  - [4.1 Giorno e notte](#41-giorno-e-notte)
  - [4.2 Giorni di vita e teschio](#42-giorni-di-vita-e-teschio)
- [5. Stato del coniglio](#5-stato-del-coniglio)
- [6. Alimentazione e fame](#6-alimentazione-e-fame)
- [7. Movimento e occupazione delle celle](#7-movimento-e-occupazione-delle-celle)
  - [7.1 Distanza e direzione](#71-distanza-e-direzione)
  - [7.2 Secondo controllo dei conigli bloccati](#72-secondo-controllo-dei-conigli-bloccati)
- [8. Riproduzione](#8-riproduzione)
- [9. Morte e fine della partita](#9-morte-e-fine-della-partita)
- [10. Ordine del game loop](#10-ordine-del-game-loop)
- [11. Architettura proposta](#11-architettura-proposta)
- [12. Costruzione e verifica del motore](#12-costruzione-e-verifica-del-motore)
- [13. Comandi, strumenti e LLM](#13-comandi-strumenti-e-llm)
  - [13.1 Gli strumenti](#131-gli-strumenti)
  - [13.2 Effetti del meteo](#132-effetti-del-meteo)
  - [13.3 Effetti delle catastrofi](#133-effetti-delle-catastrofi)
  - [13.4 Regole dei comandi](#134-regole-dei-comandi)
  - [13.5 Valutazione](#135-valutazione)
  - [13.6 Sviluppi futuri](#136-sviluppi-futuri)
- [14. Scelte tecniche residue](#14-scelte-tecniche-residue)

## 1. Obiettivo e ambito attuale

Il gioco è rivolto a chi apprezza simulazioni e sandbox. Il giocatore deve poter osservare come risorse, spazio e ciclo giorno/notte influenzano la popolazione.

Il **motore** è il mondo simulato senza LLM: mappa, conigli, erba, regole dell'acqua, tempo, alimentazione, movimento, nascite e morti. Deve funzionare autonomamente e permettere di capire perché ogni evento si verifica.

La **baseline**, nel senso del corso, è un'altra cosa: l'interprete dei comandi a parole chiave (`baseline.py`), che si confronta con l'LLM sullo stesso eval set (sezione 13). Il motore non si misura con una metrica: le sue regole sono il gioco.

## 2. Configurazione iniziale

| Elemento | Valore iniziale |
| --- | --- |
| Dimensione della mappa | 64 × 64 tile (128 × 128 con `GODMODE_MAPPA=128`) |
| Terreno | Tutte le 16.384 tile sono erba |
| Acqua | Assente |
| Popolazione | 5 conigli |
| Età dei conigli | 0 passi trascorsi dalla nascita, giorno di vita 1 |
| Cibo | 100 su 100 (conigli sazi) |
| Pasti consumati | 0 |
| Occupazione | Al massimo un coniglio per cella |

I conigli iniziali sono collocati ad almeno 10 tile di distanza tra loro. La distanza si misura sommando lo scarto orizzontale e quello verticale tra le celle. La condizione vale per qualsiasi coppia di posizioni iniziali e non introduce coppie riproduttive: ogni coniglio può generare un figlio autonomamente.

## 3. Mappa e risorse

La mappa è una matrice. Terreno e presenza di un coniglio sono informazioni distinte: un coniglio può occupare una cella d'erba o di terra.

- **Erba:** il coniglio sulla cella può mangiarla; dopo il pasto diventa terra.
- **Terra:** è attraversabile ma non offre cibo.
- **Acqua:** non è attraversabile. Se una cella occupata viene trasformata in acqua, il coniglio annega e muore.

All'inizio di ogni nuovo giorno del mondo, fino a 5 celle di terra scelte casualmente tornano erba. Le celle selezionate sono distinte. Se ce ne sono meno di 5, ricrescono tutte quelle disponibili. L'acqua non viene trasformata dalla ricrescita. All'avvio tutta la mappa è già erba.

La prima versione non deve ancora definire il comando per creare acqua, ma il motore deve rispettarne il comportamento quando presente.

## 4. Tempo ed età individuale

### 4.1 Giorno e notte

Un giorno completo del mondo dura 8 passi logici, detti anche frame: 5 di luce seguiti da 3 di notte. Un passo logico è un aggiornamento delle regole, indipendente dalla frequenza di disegno dello schermo.

Di giorno i conigli possono mangiare o muoversi. Di notte dormono. Il cibo si consuma una volta al giorno, alla fine. L'età avanza a ogni passo. Le nascite avvengono durante i passi diurni in cui il genitore mangia.

Il ciclo del mondo è condiviso, mentre l'età è personale. Un coniglio nato al passo globale 12 ha vissuto 8 passi al passo 20: ha completato il primo giorno di vita ed entra nel secondo, indipendentemente dalla fase del mondo.

### 4.2 Giorni di vita e teschio

Il giorno di vita 1 comincia alla nascita. Ogni 8 passi trascorsi dalla nascita inizia il giorno di vita successivo. Finché il coniglio è vivo, il giorno di vita è la parte intera dei passi vissuti divisi per 8, più 1.

| Giorni di vita | Può riprodursi | Movimento diurno |
| --- | --- | --- |
| 1–2 | No | 1 tile |
| 3–5 | Sì | 1 o 2 tile |
| 6–7 | Sì | 1 tile |
| 8 in poi | No | 1 tile |

La possibilità di riprodursi nella tabella richiede anche tutte le condizioni della sezione 8.

Ogni coniglio vivo ha un rischio fisso del 2% di morire per malattia al primo passo elaborato di ogni giorno del mondo. Il primo sorteggio avviene al passo globale 1. Dal secondo giorno il sorteggio avviene all'alba, al passo 0 del giorno.

Il rischio di morte per vecchiaia è del 10% all'inizio del giorno di vita 16 e aumenta di 10 punti percentuali all'inizio di ciascun giorno di vita successivo, fino al 99% dal giorno 25 in poi. Dal giorno 16 un teschio rosso indica i conigli anziani ancora vivi. Se i controlli coincidono, il motore sorteggia prima la malattia, poi la vecchiaia per i sopravvissuti.

## 5. Stato del coniglio

Le statistiche principali sono vita, età e cibo. **Vita** indica se il coniglio è vivo o morto. La barra del cibo mostra la riserva da 0 a 100, con 100 per un coniglio sazio e 0 quando la riserva è esaurita.

Ogni coniglio conserva posizione, passo di nascita, numero totale di pasti, ultimo passo in cui ha mangiato e il passo dal quale può tornare a muoversi dopo essersi riprodotto. Un identificativo stabile permette di distinguerlo dagli altri durante le due scansioni del movimento.

Il teschio e il giorno di vita possono essere ricavati dall'età. Un coniglio morto non può mangiare, muoversi o generare figli e libera la propria cella.

## 6. Alimentazione e fame

Un coniglio può mangiare solo se è giorno, si trova su erba e non ha mangiato nel passo immediatamente precedente. Mangia l'erba sotto di sé, al massimo una volta per passo. Mangiare e muoversi sono azioni alternative.

Quando il pasto è possibile:

- Con meno di 100 punti di cibo, sceglie sempre di mangiare.
- Con 100 punti di cibo, ha il 50% di probabilità di mangiare. Altrimenti prova a muoversi se può.

Se non può mangiare durante il giorno, prova a muoversi, salvo il blocco dovuto a una nascita. Di notte resta fermo. Dopo la notte può mangiare anche se aveva mangiato nell'ultimo passo diurno.

Ogni pasto trasforma l'erba in terra, aggiunge 30 punti alla riserva fino a un massimo di 100 e incrementa il conteggio dei pasti. Anche un pasto a riserva piena consuma l'erba e conta come pasto.

Alla fine di ogni giorno (l'ultimo passo, dopo le azioni e le nascite) ogni coniglio già attivo consuma 10 punti di cibo con meteo normale, 30 d'inverno, 20 col caldo, il 40% in letargo; niente in tana o nel giorno in cui mangia una carota. Chi arriva alla fine del giorno con 0 punti, cioè ci era arrivato la sera prima e non ha mangiato, muore di fame. Fino a g13 il consumo era di 5 punti a ogni passo (registro).

## 7. Movimento e occupazione delle celle

### 7.1 Distanza e direzione

Si usano soltanto le quattro direzioni cardinali. I bordi della matrice bloccano il movimento: non si passa al lato opposto. Una cella d'acqua o occupata da un altro coniglio è bloccata.

Nei giorni di vita 1 e 2 il movimento verso l'erba copre 1 tile. Da adulto (dal giorno 3) la distanza è scelta casualmente tra 1 e 3 tile. La distanza non supera mai quella che separa il coniglio dalla cella d'erba scelta.

Nella sfida, chi ha almeno 75 punti di cibo non cerca l'erba ma gira per la mappa: tiene una direzione, la cambia con probabilità 5% a passo (l'80% delle volte verso la regione meno affollata, altrimenti a caso) e salta da 1 a 3 tile. Mangia l'erba su cui passa solo se ha meno di 90 punti. Sotto i 75 punti torna a cercare l'erba alta più vicina.

Nella sfida contano anche i vicini, cioè gli altri conigli entro 5 tile in orizzontale e in verticale. Un adulto fertile (giorni 3-7) senza vicini cerca di partorire: non gira, mangia l'erba su cui si trova e va verso l'erba alta, perché la nascita richiede un pasto. Un coniglio con almeno 8 vicini e almeno 50 punti di cibo si allontana dal gruppo invece di mangiare: si muove nella direzione opposta al centro dei vicini, saltando da 1 a 3 tile da adulto. Le carote e, d'inverno, la tana hanno la precedenza.

Quando il coniglio non mangia, la direzione è quella del primo passo del percorso più breve verso la cella di erba alta più vicina raggiungibile. Il percorso usa le quattro direzioni e non attraversa acqua, bordi o celle occupate. Se non esiste erba raggiungibile, la prima direzione provata è casuale. In entrambi i casi, se la prima cella in quella direzione è bloccata, si prova la direzione successiva in senso orario, fino a esaurire le quattro possibilità. L'ordine circolare è nord, est, sud, ovest.

Il movimento di più tile è rettilineo e non può saltare ostacoli. Il coniglio si ferma sull'ultima cella libera prima dell'ostacolo: ha effettuato un movimento e non entra nella lista dei bloccati. Non compie un secondo movimento in un'altra direzione nello stesso passo.

### 7.2 Secondo controllo dei conigli bloccati

A ogni passo diurno i conigli attivi sono elaborati in ordine casuale. Le occupazioni delle celle vengono aggiornate subito: chi viene dopo vede il risultato degli spostamenti precedenti.

Se un coniglio che deve muoversi non trova nessuna direzione percorribile, viene aggiunto a una seconda lista. La scansione della prima lista continua normalmente. Al termine si scorre la seconda lista una sola volta, verificando se gli altri hanno liberato spazio.

Chi riesce a muoversi nella seconda scansione aggiorna subito la propria posizione. Chi resta bloccato aspetta il passo successivo: non esiste una terza scansione, neppure se un coniglio controllato successivamente libera una cella utile.

Questo controllo aggiuntivo riguarda soltanto il movimento. Il consumo di cibo si applica una volta sola, alla fine del giorno. Di notte i conigli restano fermi.

## 8. Riproduzione

Un coniglio si riproduce da solo se, dal giorno di vita 3 al 7 inclusi, mangia e ha una riserva di almeno 90 punti di cibo subito dopo il pasto.

Dopo le azioni, il motore cerca una cella adiacente in una delle quattro direzioni cardinali, libera e non acquatica. Se più genitori sono idonei, il motore li valuta in ordine di identificativo. Se ci sono più celle libere intorno a un genitore, sceglie a caso. Se manca spazio, il coniglio conserva il cibo del pasto e servirà un nuovo pasto qualificante per tentare un'altra nascita.

Ogni nascita costa 40 punti di cibo al genitore, che resta fermo fino all'alba successiva. Nella sfida un parto è una cucciolata di 1 o 2 cuccioli, nelle celle libere attorno al genitore: il secondo cucciolo costa altri 20 punti. Può comunque mangiare l'erba sulla propria cella secondo le regole del pasto. Il costo della nascita si applica subito. Con meteo normale, un coniglio con 60 punti sale a 90 dopo il pasto e scende a 50 con la nascita; alla fine del giorno ne perde altri 10.

Il figlio nasce con 100 punti di cibo, al giorno di vita 1 e con zero pasti. Occupa subito la sua cella e diventa attivo dal passo successivo.

## 9. Morte e fine della partita

Le cause di morte sono:

- **Fame** se il coniglio arriva alla fine del giorno con 0 punti di cibo.
- **Malattia** se il coniglio muore nel sorteggio del 2% all'inizio del giorno del mondo.
- **Vecchiaia** se il coniglio muore nel sorteggio all'inizio di un giorno di vita dal 16° in poi.
- **Annegamento:** trasformazione in acqua della cella occupata.
- **Epidemia** se il coniglio muore per una catastrofe di tipo epidemia (sezione 13.3).

I morti vengono rimossi dall'occupazione della mappa. L'eventuale resa grafica della morte è distinta dallo stato logico: non deve lasciare la cella occupata da un coniglio morto.

Quando non rimane alcun coniglio vivo, la simulazione si ferma e mostra un messaggio di fine partita con la possibilità di ricominciare.

## 10. Ordine del game loop

L'ordine concordato è aggiornamento del tempo, controllo della mortalità e ricrescita, azioni, riproduzione e consumo del cibo. Le due scansioni del movimento sono entrambe parte della fase delle azioni.

1. **Determinare tempo ed età.** Ricavare la fase giorno/notte e i giorni di vita dal contatore dei passi e dai tempi di nascita.
2. **Applicare mortalità e ricrescita.** Al primo passo elaborato di ogni giorno del mondo, verificare la malattia. Per i sopravvissuti che iniziano un giorno di vita dal 16° in poi, verificare la vecchiaia. A ogni nuova alba applicare la ricrescita dell'erba.
3. **Preparare i conigli attivi.** Considerare i conigli vivi presenti prima delle nuove nascite. Di giorno, ordinarli casualmente per la scansione delle azioni.
4. **Eseguire le azioni diurne.** Per ogni coniglio scegliere pasto o movimento secondo le regole. Aggiornare subito terreno e occupazione. Raccogliere i conigli senza movimento possibile nella seconda lista.
5. **Ricontrollare i bloccati.** Scorrere una sola volta la seconda lista. Di notte saltare entrambe le scansioni: i conigli dormono.
6. **Verificare le nascite.** Controllare i conigli in età riproduttiva che hanno almeno 90 punti di cibo dopo il pasto del passo corrente. Se la nascita è possibile, occupare la cella del cucciolo, togliere 40 punti al genitore e bloccarne il movimento fino all'alba.
7. **Consumare il cibo**, solo alla fine del giorno. Rimuovere chi ha 0 punti di cibo; agli altri scalare 10 punti con meteo normale. I cuccioli appena nati consumano dalla fine del giorno successivo al passo di nascita.
8. **Mostrare il risultato.** Aggiornare mappa, popolazione, risorse e indicatori. Se la popolazione è zero, terminare la partita; altrimenti passare al passo successivo.

Una cella liberata da una morte per fame torna disponibile per il movimento e le nascite dal passo successivo.

## 11. Architettura proposta

**Stato del mondo.** Conserva matrice dei terreni, occupazione delle celle, insieme dei conigli, contatore dei passi e stato della partita. Un elenco di oggetti coniglio può rappresentare la popolazione; una struttura distinta permette di verificare rapidamente l'occupazione di una cella.

**Motore della simulazione.** Esegue le fasi del game loop e gestisce separatamente la lista principale, la lista dei bloccati e i nuovi nati. Non dipende dall'interfaccia grafica né da un modello linguistico.

**Casualità riproducibile.** Un seed controlla posizioni iniziali, ordine di elaborazione, direzioni, distanze, scelte dei conigli sazi, celle dei cuccioli, mortalità giornaliera e ricrescita. A parità di configurazione, seed e interventi esterni, la sequenza degli eventi deve essere ripetibile.

**Interfaccia.** Mostra terreno, conigli, teschi, giorno/notte e popolazione. La barra del coniglio selezionato mostra i punti di cibo. Il pannello mostra anche l'età e segnala la fine della partita.

**Vista della mappa.** La mappa centrale si può ingrandire da 1× a 4× con la rotella del mouse; lo zoom resta ancorato al cursore. Il trascinamento con il tasto destro o centrale sposta la vista entro i bordi della mappa e il tasto `0` la ripristina. Pannello, comandi e layout restano fissi.

**Registrazione degli eventi.** Per verificare il motore è utile registrare pasti, spostamenti, nascite e morti con passo e identificativo del coniglio. Queste informazioni consentono di spiegare l'evoluzione della popolazione senza coinvolgere l'LLM.

## 12. Costruzione e verifica del motore

La costruzione proposta procede dal motore all'interfaccia:

1. Creare la matrice iniziale e i cinque conigli rispettando occupazione e distanze.
2. Implementare tempo globale, età individuale e alternanza giorno/notte.
3. Aggiungere alimentazione, movimento con rotazione oraria e seconda lista dei bloccati.
4. Integrare ricrescita, riproduzione e cause di morte nell'ordine concordato.
5. Collegare visualizzazione, teschio e fine partita con riavvio.
6. Osservare esecuzioni ripetibili e verificare i casi limite prima di collegare gli strumenti al motore. L'interprete dei comandi e la sua valutazione procedono intanto in parallelo (sezione 13).

Le verifiche del motore devono includere i seguenti comportamenti:

- Mai due conigli nella stessa cella e mai un movimento attraverso acqua o altri conigli.
- Nessun pasto in passi consecutivi e nessun movimento o pasto notturno.
- Cibo consumato una sola volta al giorno, alla fine, con un giorno di margine quando la riserva arriva a 0.
- Un coniglio inizialmente bloccato può usare uno spazio liberato nella prima scansione; dopo la seconda non ci sono altri tentativi.
- Riproduzione disponibile dal passo di vita 16 al 55. Sorteggio per malattia al primo passo elaborato di ogni giorno del mondo. Sorteggio per vecchiaia e indicatore di età dal giorno di vita 16.
- Nascita dopo un singolo pasto che lascia almeno 90 punti di cibo al genitore, con una cella libera. La nascita costa 40 punti e blocca il movimento del genitore fino all'alba successiva.
- Cucciolo sazio e attivo dal passo successivo alla nascita.
- Ricrescita di massimo 5 celle al giorno. L'acqua resta esclusa e il coniglio annega se la sua cella diventa acqua.
- Arresto all'estinzione e ripetibilità con lo stesso seed.

Un rischio di bilanciamento è l'estinzione rapida o la crescita eccessiva. Prima di cambiare i valori concordati, si osservano popolazione, risorse, nascite e cause di morte su più esecuzioni. Eventuali modifiche delle regole richiedono una decisione esplicita.

## 13. Comandi, strumenti e LLM

La tecnica del corso è l'agente con strumenti del Lab 21: il giocatore scrive un comando, il modello propone uno o più strumenti con i loro argomenti, il codice valida ed esegue. La simulazione resta a regole, veloce e indipendente dal modello: l'LLM non decide il comportamento dei conigli e non viene interrogato a ogni passo.

Il validatore impedisce azioni non supportate e richieste di aggiramento delle regole. Un'istruzione nel testo del giocatore non può cambiare le regole del validatore. Baseline e LLM usano lo stesso validatore, così il confronto misura solo l'interprete.

### 13.1 Gli strumenti

| Strumento | Argomenti | Cosa fa |
|---|---|---|
| `ripristina_erba` | regione | riporta a erba tutte le celle di terra della regione. |
| `cambia_meteo` | evento (pioggia, siccita, inverno, normale), regione | cambia il meteo della regione per 5 giorni, poi torna normale. |
| `catastrofe` | tipo (epidemia, incendio), regione | colpisce la regione una volta sola, nel momento del comando. |

La regione è una fra nord, sud, est, ovest, centro e tutto. I conigli sono gli abitanti del mondo: nessuno strumento li aggiunge. L'acqua esiste come terreno (sezione 3), ma il giocatore non può ancora crearla.

Il centro è il quadrato del terzo centrale, dalle righe e colonne 42 a 85. Le altre celle appartengono al bordo più vicino. A parità di distanza prevalgono, nell'ordine, nord, sud, ovest ed est.

### 13.2 Effetti del meteo

Ogni regione ha il suo meteo, che all'inizio è normale. Un meteo diverso da normale dura **5 giorni** (`WEATHER_DAYS`, 40 passi) dal comando, cioè 5 albe di ricrescita, poi la regione torna normale da sola (`World.expire_weather`, all'inizio di ogni passo). Un nuovo comando sulla stessa regione fa ripartire i 5 giorni; «torna il bel tempo» equivale a `normale` e toglie subito il meteo. La barra laterale mostra i giorni che restano. Se tutti i conigli muoiono il mondo smette di avanzare, e con lui il conto dei giorni.

Il limite giornaliero parte da 5 celle e viene moltiplicato per la media dei moltiplicatori, ponderata per l'area delle regioni. Il motore arrotonda il risultato all'intero più vicino e sceglie le celle di terra senza duplicati. Ogni cella è più o meno probabile in base al moltiplicatore della sua regione. Le celle in inverno sono escluse.

| Evento | Ricrescita dell'erba | Effetto sui conigli |
|---|---|---|
| normale | × 1 | nessuno |
| pioggia | × 2 | nessuno |
| siccita | × 0,3 | nessuno |
| inverno | × 0 (l'erba non ricresce) | si consumano 30 punti di cibo al giorno (10 con meteo normale, sezione 6) |

### 13.3 Effetti delle catastrofi

Ogni catastrofe colpisce una cosa sola, così si capisce cosa ha causato cosa.

- **Epidemia:** ogni coniglio della regione muore con probabilità 50%. La casualità passa dal seed (sezione 11), quindi lo stesso comando sullo stesso mondo dà lo stesso risultato. I morti liberano la cella (sezione 9).
- **Incendio:** tutte le celle d'erba della regione diventano terra. I conigli non muoiono subito: restano senza cibo, e la conseguenza arriva attraverso la fame.

### 13.4 Regole dei comandi

- **Regione obbligatoria:** ogni azione ha bisogno di una regione detta dal giocatore. Se il comando non dice dove, l'azione non si esegue: il validatore la rifiuta e l'LLM chiede in quale regione. "Ovunque", "dappertutto" o "su tutta la mappa" valgono `tutto`. In un comando con più azioni, una regione detta una volta vale anche per le azioni che seguono: "fai piovere a nord e ripristina l'erba" fa piovere e ripristina l'erba a nord. L'LLM lo fa già senza una regola esplicita nel prompt; la baseline fa comunque una sola azione. Prima la regola era "senza regione vale `tutto`": il cambio, deciso nella giornata 12 dopo le prime misure, è nel registro.
- **Più azioni:** il motore esegue tutte le chiamate valide prodotte dall'interprete. La baseline propone al massimo una chiamata per comando.
- **Valido in parte:** si esegue solo la parte valida, e il sistema dice cosa non ha fatto.
- **Inglese:** i comandi in inglese rientrano nell'ambito della valutazione. La baseline usa le parole chiave definite in `baseline.py`.

Nella finestra Pygame, clicca sul campo **Comando divino**, scrivi un comando e premi **Invio**. L'interprete elabora il testo in un thread separato. Il gioco valida e applica le chiamate alla partita corrente anche durante la pausa, poi mostra l'esito.

L'interprete predefinito è la baseline. L'opzione `--interprete llm` seleziona Groq. Se l'LLM non è disponibile all'avvio, il pannello segnala il passaggio alla baseline. Il log dei comandi interpretati dall'LLM durante il gioco è `risultati/log_gioco.jsonl`.

### 13.5 Valutazione

Come nel kit del corso:

- **Accuratezza esatta:** un comando è giusto se l'insieme delle chiamate eseguibili, dopo default e validazione, coincide con quello atteso per strumenti e argomenti.
- **Rifiuti**, contati a parte: rifiuti giusti sui casi fuori ambito e di manipolazione, rifiuti sbagliati sui casi dentro l'ambito.
- **Matrice di confusione** sugli strumenti, con "nessuno strumento" come classe in più.
- **Errori guardati uno per uno.**

La latenza e le chiamate scartate dal validatore si registrano, ma non sono metriche da battere.

L'eval set (`eval_set.jsonl`) ha 27 casi: diretti (6), parafrasi (7), senza regione (2, da rifiutare), più azioni (2), validi in parte (1), inglese (2), fuori ambito (5) e manipolazione (2). Si aggiungono 5 casi scritti da un compagno che non ha visto il prompt.

La **baseline** è l'interprete a parole chiave (`baseline.py`): una sola azione per comando, regione da un elenco di parole; senza regione la sua chiamata viene rifiutata dal validatore. È fissata prima di vedere i risultati dell'LLM e non si ritocca dopo, salvo per seguire un cambio di regola (vedi il registro). Il riferimento minimo «rifiuta sempre» fa 9/27 = 0,33.

I rischi indicati dal gruppo riguardano errori negli argomenti e limiti o latenza di Groq/Gemini. Il game loop non deve dipendere dal modello: se l'API non risponde, il mondo continua a girare.

### 13.6 Sviluppi futuri

Il canvas originale comprendeva anche volpi e altre famiglie di azioni: aggiungere animali, creare acqua, fiumi, alberi, leggere lo stato del mondo, e coordinate più precise delle regioni. Volpi e azioni nuove richiederanno nuove regole del motore, strumenti validati e casi di valutazione. Creare acqua non implicherà già simulare lo scorrimento di un fiume; l'annegamento (sezione 9) è già previsto dal motore.

## 14. Scelte tecniche residue

Le regole principali del game loop sono definite. Prima o durante l'implementazione restano da fissare queste convenzioni tecniche, senza considerarle già concordate:

- Probabilità esatta di scegliere 1 o 2 tile nei giorni 3–5; la scelta casuale è confermata, ma non è stata assegnata esplicitamente una distribuzione.
- Riutilizzo o nuova estrazione di direzione e distanza nel secondo controllo dei conigli bloccati.
- Al riavvio, riutilizzo del seed oppure generazione di una nuova disposizione iniziale.

Questi dettagli non riaprono le decisioni già concordate: ogni implementazione dovrà rispettare i tempi individuali, l'ordine delle fasi, il limite di un coniglio per cella e il singolo secondo controllo dei bloccati.
