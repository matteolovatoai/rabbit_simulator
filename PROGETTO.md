# God Mode progetto del simulatore di conigli

**Gruppo:** Fibonacci (God Mode)  
**Componenti:** da indicare  
**Stato:** definizione del game loop iniziale  
**Aggiornamento:** 30 novembre 2026

God Mode nasce come simulatore nel quale il giocatore modifica il mondo attraverso comandi in linguaggio naturale. L'obiettivo attuale è costruire e verificare il gioco di base: una popolazione di conigli si muove, mangia, si riproduce e muore su una mappa a matrice, secondo regole esplicite e riproducibili.

La prima fase riguarda esclusivamente il game loop. Strumenti e modello linguistico saranno affrontati successivamente. Le regole seguenti raccolgono le decisioni concordate; le proposte di organizzazione del codice e le scelte tecniche residue sono indicate separatamente.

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
- [12. Costruzione e verifica della baseline](#12-costruzione-e-verifica-della-baseline)
- [13. Sviluppi futuri con strumenti e LLM](#13-sviluppi-futuri-con-strumenti-e-llm)
  - [13.1 Visione del canvas](#131-visione-del-canvas)
  - [13.2 Valutazione futura dei comandi](#132-valutazione-futura-dei-comandi)
- [14. Scelte tecniche residue](#14-scelte-tecniche-residue)

## 1. Obiettivo e ambito attuale

Il gioco è rivolto a chi apprezza simulazioni e sandbox. Il giocatore deve poter osservare come risorse, spazio e ciclo giorno/notte influenzano la popolazione.

Per ora la baseline è il mondo simulato senza LLM: mappa, conigli, erba, regole dell'acqua, tempo, alimentazione, movimento, nascite e morti. Questo motore deve funzionare autonomamente e permettere di capire perché ogni evento si verifica.

La futura baseline dell'interprete dei comandi, prevista dal canvas del corso, è un componente diverso: servirà a confrontare un interprete a parole chiave con un modello linguistico. Non fa parte del lavoro iniziale sul game loop.

## 2. Configurazione iniziale

| Elemento | Valore iniziale |
| --- | --- |
| Dimensione della mappa | 128 × 128 tile |
| Terreno | Tutte le 16.384 tile sono erba |
| Acqua | Assente |
| Popolazione | 5 conigli |
| Età dei conigli | 0 passi trascorsi dalla nascita, giorno di vita 1 |
| Fame | 100 su 100 |
| Pasti accumulati | 0 |
| Cooldown riproduttivo | Nessuno |
| Occupazione | Al massimo un coniglio per cella |

I conigli iniziali sono collocati ad almeno 10 tile di distanza tra loro. La distanza si misura sommando lo scarto orizzontale e quello verticale tra le celle. La condizione vale per qualsiasi coppia di posizioni iniziali e non introduce coppie riproduttive: ogni coniglio può generare un figlio autonomamente.

## 3. Mappa e risorse

La mappa è una matrice. Terreno e presenza di un coniglio sono informazioni distinte: un coniglio può occupare una cella d'erba o di terra.

- **Erba:** il coniglio sulla cella può mangiarla; dopo il pasto diventa terra.
- **Terra:** è attraversabile ma non offre cibo.
- **Acqua:** non è attraversabile. Se una cella occupata viene trasformata in acqua, il coniglio annega e muore.

All'inizio di ogni nuovo giorno del mondo, fino a 15 celle di terra scelte casualmente tornano erba. Le celle selezionate sono distinte; se ce ne sono meno di 15, ricrescono tutte quelle disponibili. L'acqua non viene trasformata dalla ricrescita. All'avvio tutta la mappa è già erba.

La prima versione non deve ancora definire il comando per creare acqua, ma il motore deve rispettarne il comportamento quando presente.

## 4. Tempo ed età individuale

### 4.1 Giorno e notte

Un giorno completo del mondo dura 8 passi logici, detti anche frame: 5 di luce seguiti da 3 di notte. Un passo logico è un aggiornamento delle regole, indipendente dalla frequenza di disegno dello schermo.

Di giorno i conigli possono mangiare o muoversi. Di notte dormono: non mangiano e non si muovono. La fame continua a diminuire, l'età e il cooldown avanzano e le nascite possono avvenire anche durante la notte.

Il ciclo del mondo è condiviso, mentre l'età è personale. Un coniglio nato al passo globale 12 ha vissuto 8 passi al passo 20: ha completato il primo giorno di vita ed entra nel secondo, indipendentemente dalla fase del mondo.

### 4.2 Giorni di vita e teschio

Il giorno di vita 1 comincia alla nascita. Ogni 8 passi trascorsi dalla nascita inizia il giorno di vita successivo. Finché il coniglio è vivo, il giorno di vita è la parte intera dei passi vissuti divisi per 8, più 1.

| Passi trascorsi dalla nascita | Giorno di vita | Può riprodursi | Movimento diurno | Teschio |
| --- | --- | --- | --- | --- |
| 0–7 | 1 | No | 1 tile | No |
| 8–15 | 2 | No | 1 tile | No |
| 16–23 | 3 | Sì | 1 o 2 tile | No |
| 24–31 | 4 | Sì | 1 o 2 tile | No |
| 32–39 | 5 | Sì | 1 o 2 tile | No |
| 40–47 | 6 | No | 1 tile | Rosso |
| 48–55 | 7 | No | 1 tile | Rosso |
| 56 | Fine del giorno 7 | Morte per vecchiaia | Nessuno | — |

La possibilità di riprodursi nella tabella richiede anche tutte le condizioni della sezione 8.

Un teschio rosso compare sopra il coniglio all'inizio del giorno di vita 6 e rimane fino alla morte. Segnala quindi gli ultimi due giorni di vita, non soltanto il giorno precedente alla morte. A 56 passi dalla nascita il coniglio muore prima di poter svolgere altre azioni.

## 5. Stato del coniglio

Le statistiche principali sono vita, età e fame. **Vita significa vivo o morto**: non esiste una barra di salute separata. La fame è una riserva di nutrimento da 0 a 100, dove un valore alto indica un coniglio più sazio.

Per applicare le regole, ogni coniglio conserva anche posizione, passo di nascita, pasti accumulati dall'ultima nascita di un figlio, ultimo passo in cui ha mangiato e ultimo passo in cui si è riprodotto. Un identificativo stabile permette di distinguerlo dagli altri durante le due scansioni del movimento.

Il teschio e il giorno di vita possono essere ricavati dall'età. Un coniglio morto non può mangiare, muoversi o generare figli e libera la propria cella.

## 6. Alimentazione e fame

Un coniglio può mangiare solo se è giorno, si trova su erba e non ha mangiato nel passo immediatamente precedente. Mangia l'erba sotto di sé, al massimo una volta per passo. Mangiare e muoversi sono azioni alternative.

Quando il pasto è possibile:

- Con fame inferiore a 100, sceglie sempre di mangiare.
- Con fame pari a 100, sceglie con probabilità del 50% di mangiare e del 50% di muoversi.

Se non può mangiare durante il giorno, prova a muoversi. Di notte resta fermo. Un passo notturno conta come passo senza pasto: dopo la notte può quindi mangiare anche se aveva mangiato nell'ultimo passo diurno.

Ogni pasto trasforma l'erba in terra, aggiunge 30 punti alla fame fino al massimo di 100 e incrementa il conteggio dei pasti. Anche un pasto scelto a fame 100 consuma l'erba e conta come pasto, pur senza aumentare la barra.

Dopo la fase delle azioni, ogni coniglio già attivo nel passo perde 10 punti di fame, anche di notte. Sono punti della scala, non percentuali del valore corrente. A zero o meno muore; il valore mostrato si arresta a zero.

Il consumo avviene dopo il pasto: un coniglio che comincia il passo con fame 10 può mangiare, salire a 40 e terminare questa fase a 30. Un coniglio a 100 decide invece la propria azione prima della sottrazione dei 10 punti.

## 7. Movimento e occupazione delle celle

### 7.1 Distanza e direzione

Si usano soltanto le quattro direzioni cardinali. I bordi della matrice bloccano il movimento: non si passa al lato opposto. Una cella d'acqua o occupata da un altro coniglio è bloccata.

Nei giorni di vita 1 e 2 il movimento copre 1 tile; nei giorni 3, 4 e 5 la distanza è scelta casualmente tra 1 e 2 tile; nei giorni 6 e 7 torna a 1 tile.

La prima direzione provata è casuale. Se la prima cella in quella direzione è bloccata, si prova la direzione successiva in senso orario, fino a esaurire le quattro possibilità. L'ordine circolare è nord, est, sud, ovest.

Il movimento di due tile è rettilineo e non può saltare ostacoli. Se la prima cella è libera ma la seconda è bloccata, il coniglio si ferma sulla prima: ha effettuato un movimento e non entra nella lista dei bloccati. Non compie un secondo movimento in un'altra direzione nello stesso passo.

### 7.2 Secondo controllo dei conigli bloccati

A ogni passo diurno i conigli attivi sono elaborati in ordine casuale. Le occupazioni delle celle vengono aggiornate subito: chi viene dopo vede il risultato degli spostamenti precedenti.

Se un coniglio che deve muoversi non trova nessuna direzione percorribile, viene aggiunto a una seconda lista. La scansione della prima lista continua normalmente. Al termine si scorre la seconda lista una sola volta, verificando se gli altri hanno liberato spazio.

Chi riesce a muoversi nella seconda scansione aggiorna subito la propria posizione. Chi resta bloccato aspetta il passo successivo: non esiste una terza scansione, neppure se un coniglio controllato successivamente libera una cella utile.

Questo controllo aggiuntivo riguarda soltanto il movimento. Non assegna un nuovo pasto, non consuma altri 10 punti di fame e non concede un'azione aggiuntiva a chi aveva già mangiato o si era mosso. Di notte non si eseguono scansioni di movimento.

## 8. Riproduzione

La riproduzione è individuale: non richiede un partner. Un coniglio vivo può generare un figlio quando:

- Si trova nel giorno di vita 3, 4 o 5.
- Ha accumulato almeno due pasti dall'ultima riproduzione, oppure dalla nascita se non si è mai riprodotto.
- Non ha un cooldown attivo: dall'ultima riproduzione sono trascorsi almeno 16 passi, equivalenti a 2 giorni.
- Esiste una cella adiacente libera e non acquatica per il figlio.

Non esiste la condizione «non ha fame» e non serve una soglia minima di fame. La riproduzione viene controllata dopo il consumo dei 10 punti e le eventuali morti per fame. Può avvenire anche di notte.

Alla nascita di un figlio, il conteggio dei pasti del genitore si azzera, parte il cooldown e si sottraggono 50 punti di fame. Il costo è fisso: non dimezza la fame corrente. Se il costo porta la barra a zero o meno, il genitore muore, ma il figlio è nato e rimane nel mondo.

Il figlio parte con età 0, giorno di vita 1, fame 100, zero pasti e nessun cooldown. Occupa una cella adiacente libera e non acquatica e diventa attivo dal passo successivo. Nel passo in cui nasce non mangia, non si muove e non subisce il consumo ordinario della fame.

Se non c'è spazio per il figlio, la nascita è rimandata: non vengono consumati fame o pasti e non parte il cooldown. Al passo successivo tutte le condizioni vengono verificate nuovamente, compresa l'età.

## 9. Morte e fine della partita

Le cause di morte sono:

- **Fame:** barra a zero dopo il consumo del passo o il costo di una nascita.
- **Vecchiaia:** completamento del giorno di vita 7, a 56 passi dalla nascita.
- **Annegamento:** trasformazione in acqua della cella occupata.

I morti vengono rimossi dall'occupazione della mappa. L'eventuale resa grafica della morte è distinta dallo stato logico: non deve lasciare la cella occupata da un coniglio morto.

Quando non rimane alcun coniglio vivo, la simulazione si ferma e mostra un messaggio di fine partita con la possibilità di ricominciare. Se un genitore muore per il costo della riproduzione ma lascia un figlio vivo, la partita continua.

## 10. Ordine del game loop

L'ordine concordato è aggiornamento del tempo, morte per vecchiaia e ricrescita, azioni, consumo della fame, riproduzione. Le due scansioni del movimento sono entrambe parte della fase delle azioni.

1. **Determinare tempo ed età.** Ricavare la fase giorno/notte, i giorni di vita e i cooldown dal contatore dei passi e dai tempi di nascita. Aggiornare il teschio dei conigli entrati nel giorno 6.
2. **Applicare vecchiaia e ricrescita.** Rimuovere chi ha raggiunto 56 passi di vita. Se inizia un nuovo giorno del mondo, ripristinare fino a 15 celle di terra casuali.
3. **Preparare i conigli attivi.** Considerare i conigli vivi presenti prima delle nuove nascite. Di giorno, ordinarli casualmente per la scansione delle azioni.
4. **Eseguire le azioni diurne.** Per ogni coniglio scegliere pasto o movimento secondo le regole. Aggiornare subito terreno e occupazione. Raccogliere i conigli senza movimento possibile nella seconda lista.
5. **Ricontrollare i bloccati.** Scorrere una sola volta la seconda lista. Di notte saltare entrambe le scansioni: i conigli dormono.
6. **Consumare la fame.** Sottrarre 10 punti una sola volta a ogni coniglio attivo e rimuovere chi raggiunge zero.
7. **Verificare le nascite.** Controllare i sopravvissuti, anche di notte. Per ogni nascita occupare subito la cella del figlio, aggiornare pasti e cooldown e sottrarre il costo al genitore; rimuovere il genitore se muore. I figli non entrano nell'insieme attivo di questo passo.
8. **Mostrare il risultato.** Aggiornare mappa, popolazione, risorse e indicatori. Se la popolazione è zero, terminare la partita; altrimenti passare al passo successivo.

Il secondo tentativo di movimento avviene prima delle morti per fame e delle nascite. Una cella liberata dalla morte per fame in quella fase non concede un ulteriore tentativo ai conigli bloccati, ma può ospitare una nascita successiva.

## 11. Architettura proposta

**Stato del mondo.** Conserva matrice dei terreni, occupazione delle celle, insieme dei conigli, contatore dei passi e stato della partita. Un elenco di oggetti coniglio può rappresentare la popolazione; una struttura distinta permette di verificare rapidamente l'occupazione di una cella.

**Motore della simulazione.** Esegue le fasi del game loop e gestisce separatamente la lista principale, la lista dei bloccati e i nuovi nati. Non dipende dall'interfaccia grafica né da un modello linguistico.

**Casualità riproducibile.** Un seed controlla posizioni iniziali, ordine di elaborazione, direzioni, distanze, scelte a fame piena e ricrescita. A parità di configurazione, seed e interventi esterni, la sequenza degli eventi deve essere ripetibile.

**Interfaccia.** Mostra terreno, conigli, teschi, giorno/notte e popolazione. La rappresentazione deve consentire di osservare fame ed età e di capire quando il gioco termina. I controlli grafici specifici saranno scelti durante l'implementazione.

**Registrazione degli eventi.** Per verificare il motore è utile registrare pasti, spostamenti, nascite e morti con passo e identificativo del coniglio. Queste informazioni consentono di spiegare l'evoluzione della popolazione senza coinvolgere l'LLM.

## 12. Costruzione e verifica della baseline

La costruzione proposta procede dal motore all'interfaccia:

1. Creare la matrice iniziale e i cinque conigli rispettando occupazione e distanze.
2. Implementare tempo globale, età individuale e alternanza giorno/notte.
3. Aggiungere alimentazione, movimento con rotazione oraria e seconda lista dei bloccati.
4. Integrare ricrescita, riproduzione, cooldown e cause di morte nell'ordine concordato.
5. Collegare visualizzazione, teschio e fine partita con riavvio.
6. Osservare esecuzioni ripetibili e verificare i casi limite prima di aggiungere strumenti o LLM.

Le verifiche del motore devono includere i seguenti comportamenti:

- Mai due conigli nella stessa cella e mai un movimento attraverso acqua o altri conigli.
- Nessun pasto in passi consecutivi e nessun movimento o pasto notturno.
- Fame consumata una sola volta per passo, anche per chi viene ricontrollato.
- Un coniglio inizialmente bloccato può usare uno spazio liberato nella prima scansione; dopo la seconda non ci sono altri tentativi.
- Passaggi di età corretti a 16, 40 e 56 passi vissuti: inizio della riproduzione, fine della riproduzione con comparsa del teschio, morte per vecchiaia.
- Nascite notturne, cooldown di 16 passi, azzeramento dei pasti e nascita rimandata senza costi quando manca spazio.
- Figlio vivo anche quando il genitore muore per il costo della nascita; nessuna azione o consumo ordinario del figlio nel passo di nascita.
- Ricrescita senza duplicati e senza sostituire l'acqua; annegamento se una cella occupata diventa acqua.
- Arresto all'estinzione e ripetibilità con lo stesso seed.

Un rischio di bilanciamento è l'estinzione rapida o la crescita eccessiva. Prima di cambiare i valori concordati, si osservano popolazione, risorse, nascite e cause di morte su più esecuzioni. Eventuali modifiche delle regole richiedono una decisione esplicita.

## 13. Sviluppi futuri con strumenti e LLM

### 13.1 Visione del canvas

Il canvas originale propone un agente con strumenti, secondo il Lab 21: il giocatore scrive un comando, il modello propone strumento e argomenti e il codice valida ed esegue. La simulazione resta a regole, veloce e indipendente dal modello.

I primi interventi previsti sono ripristinare tile d'erba e creare acqua. Il giocatore dovrà specificare **quantità e posizione in coordinate della matrice**. Questa decisione sostituisce, per questi interventi, il precedente vincolo delle sei regioni nord, sud, est, ovest, centro e tutto. Non occorre ancora definire schemi, prompt o comportamento dettagliato degli strumenti.

La visione più ampia comprende conigli, volpi ed erba e sette famiglie di azioni: animali, fiume, alberi, cibo, meteo, catastrofi e stato. Volpi e ulteriori azioni richiederanno nuove regole. Creare acqua non implica già simulare lo scorrimento di un fiume.

Quando si affronterà l'agente, il validatore dovrà impedire azioni non supportate e richieste di aggiramento delle regole. I comportamenti dei comandi ambigui o con più azioni saranno definiti allora.

La demo verticale futura resta: comando → scelta dello strumento → validazione → cambiamento del mondo → 10 passi → osservazione della popolazione e delle risorse. Dieci passi equivalgono a un ciclo completo più due passi.

### 13.2 Valutazione futura dei comandi

La metrica principale del canvas è l'accuratezza esatta per comando: l'insieme delle chiamate eseguibili, dopo default e validazione, deve coincidere con quello atteso per strumenti e argomenti. Le metriche secondarie sono rifiuti corretti, latenza p95 e chiamate scartate dal validatore.

È prevista una bozza di `eval_set.jsonl` con 32 casi: 8 diretti, 10 parafrasi, 2 in inglese, 2 con più comandi, 5 fuori ambito, 2 di manipolazione e 3 ambigui. Sono previsti altri 10 casi scritti da un compagno che non ha visto il prompt. Non sono risultati già ottenuti.

Questa bozza va rivista alla luce dell'ambito effettivo e del passaggio alle coordinate. Anche il riferimento originale «rifiuta sempre», pari a 7/32, circa 0,22, dovrà essere ricalcolato.

L'interprete a regole previsto dal canvas usa parole chiave, dizionari e numeri in cifre; va adattato al futuro contratto degli strumenti e fissato prima di vedere i risultati dell'LLM. Baseline e modello dovranno condividere validatore e casi di prova. Nessun dato personale è previsto.

I rischi futuri indicati dal gruppo riguardano errori negli argomenti e limiti o latenza dei servizi Groq/Gemini. Provider e modello saranno scelti e verificati quando inizierà l'integrazione; il game loop non deve dipenderne.

## 14. Scelte tecniche residue

Le regole principali del game loop sono definite. Prima o durante l'implementazione restano da fissare queste convenzioni tecniche, senza considerarle già concordate:

- Linguaggio, libreria grafica, velocità dei passi e controlli dell'interfaccia.
- Origine e orientamento delle coordinate della matrice.
- Probabilità esatta di scegliere 1 o 2 tile nei giorni 3–5; la scelta casuale è confermata, ma non è stata assegnata esplicitamente una distribuzione.
- Scelta della cella del neonato quando più celle adiacenti sono disponibili e uso di adiacenza soltanto ortogonale o anche diagonale.
- Ordine di verifica delle nascite quando più genitori competono per lo stesso spazio libero.
- Riutilizzo o nuova estrazione di direzione e distanza nel secondo controllo dei conigli bloccati.
- Al riavvio, riutilizzo del seed oppure generazione di una nuova disposizione iniziale.

Questi dettagli non riaprono le decisioni già concordate: ogni implementazione dovrà rispettare i tempi individuali, l'ordine delle fasi, il limite di un coniglio per cella e il singolo secondo controllo dei bloccati.
