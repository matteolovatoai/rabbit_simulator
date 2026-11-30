# God Mode progetto del simulatore di conigli

**Gruppo:** Fibonacci (God Mode)  
**Componenti:** da indicare  
**Stato:** progettazione della prima versione  
**Aggiornamento:** 30 novembre 2026

God Mode è un gioco di simulazione nel quale il giocatore interviene sul mondo scrivendo comandi in linguaggio naturale. La prima versione comprende conigli, erba e acqua. Il modello linguistico interpreta le richieste, mentre il codice controlla le azioni ed esegue una simulazione a regole.

Le sezioni sulle regole riportano le decisioni concordate. L'architettura e le fasi di costruzione descrivono il percorso proposto per realizzarle; i dettagli ancora da decidere sono raccolti in fondo al documento.

## Indice

- [1. Idea e obiettivo](#1-idea-e-obiettivo)
- [2. Ambito della prima versione](#2-ambito-della-prima-versione)
- [3. Mappa e risorse](#3-mappa-e-risorse)
- [4. Tempo della simulazione](#4-tempo-della-simulazione)
- [5. Regole dei conigli](#5-regole-dei-conigli)
  - [5.1 Stato del coniglio](#51-stato-del-coniglio)
  - [5.2 Movimento e alimentazione](#52-movimento-e-alimentazione)
  - [5.3 Barra della fame e morte](#53-barra-della-fame-e-morte)
  - [5.4 Riproduzione](#54-riproduzione)
- [6. Comandi e strumenti](#6-comandi-e-strumenti)
  - [6.1 Effetti del meteo](#61-effetti-del-meteo)
  - [6.2 Effetti delle catastrofi](#62-effetti-delle-catastrofi)
- [7. Architettura proposta](#7-architettura-proposta)
- [8. Fasi di costruzione](#8-fasi-di-costruzione)
- [9. Demo verticale](#9-demo-verticale)
- [10. Valutazione](#10-valutazione)
- [11. Rischi e contromisure](#11-rischi-e-contromisure)
- [12. Sviluppi futuri](#12-sviluppi-futuri)
- [13. Decisioni aperte](#13-decisioni-aperte)

## 1. Idea e obiettivo

Nei giochi di simulazione il giocatore interviene spesso attraverso menu e pulsanti. L'idea di God Mode è permettergli di descrivere direttamente l'intervento desiderato, per esempio «ripristina l'erba a nord» oppure «fai piovere a ovest», e osservare le conseguenze sul mondo.

Il pubblico di riferimento è chi gioca a simulazioni e sandbox. L'esperienza centrale consiste nel modificare l'ambiente e osservare come cambiano le risorse e la popolazione di conigli.

La tecnica del corso è l'agente con strumenti del Lab 21: il modello sceglie uno strumento e i suoi argomenti; il programma valida la proposta e la esegue. Il modello non decide il comportamento di ogni coniglio e non viene interrogato a ogni passo della simulazione.

## 2. Ambito della prima versione

La prima versione comprende una mappa a matrice, conigli che si muovono e si nutrono, crescita dell'erba, alternanza fra giorno e notte, riproduzione e morte. Il giocatore dispone di tre strumenti: ripristinare l'erba, cambiare il meteo e scatenare una catastrofe. I conigli sono gli abitanti del mondo: il giocatore non li aggiunge. L'acqua esiste come tipo di terreno della mappa, ma il giocatore non può crearla.

Il canvas prevede sei regioni utilizzabili nei comandi: nord, sud, est, ovest, centro e tutto. La loro traduzione in celle della matrice va definita prima di implementare gli strumenti.

Volpi, alberi, la creazione di acqua, l'aggiunta di animali e gli altri interventi del canvas originale appartengono agli sviluppi futuri. Nella prima versione le richieste relative a queste funzioni devono risultare non supportate. Anche la rimozione di oggetti, specie diverse da quelle previste, coordinate più precise delle regioni e domande estranee al gioco sono fuori ambito.

## 3. Mappa e risorse

La mappa è una matrice di celle, chiamate tile. Ogni cella rappresenta una porzione del mondo. I tipi di terreno previsti sono:

- **Erba:** può essere mangiata dai conigli.
- **Terra:** non può essere mangiata.
- **Acqua:** blocca il movimento dei conigli.

Ogni giorno ricrescono 15 tile d'erba. Occorre ancora stabilire come scegliere le celle e cosa succede quando quelle disponibili sono meno di 15.

Come comportamento proposto, una tile d'erba mangiata diventa terra e la ricrescita seleziona celle di terra, senza sostituire l'acqua. Questa trasformazione va confermata insieme alle regole di selezione delle celle.

## 4. Tempo della simulazione

Un ciclo completo dura 8 frame: 5 di giorno e 3 di notte. Nel progetto, il termine frame indica un passo logico della simulazione; la velocità con cui questi passi vengono mostrati a schermo può essere impostata separatamente.

I conigli possono mangiare soltanto durante i 5 frame diurni. La barra della fame diminuisce a ogni frame, anche di notte. La ricrescita dell'erba avviene una volta per giorno.

La proposta tecnica è usare un contatore dei passi per ricavare fase del giorno, età e cooldown. Con questa convenzione, un giorno equivale a 8 passi e il cooldown riproduttivo di 2 giorni equivale a 16 passi. Il momento esatto dell'incremento dell'età e della ricrescita va fissato nelle regole di aggiornamento.

## 5. Regole dei conigli

### 5.1 Stato del coniglio

Le statistiche indicate sono vita, età e fame. Il significato di vita resta da precisare: potrebbe essere uno stato vivo o morto oppure una quantità di salute distinta dalla fame.

Per applicare le regole, il programma dovrà anche ricordare la posizione del coniglio, i pasti effettuati, il passo dell'ultimo pasto e il tempo trascorso dall'ultima riproduzione. Queste informazioni servono al motore e non devono necessariamente comparire tutte nell'interfaccia.

### 5.2 Movimento e alimentazione

In ogni frame il coniglio si muove oppure mangia: le due azioni sono alternative. Il movimento è casuale e copre 1 o 2 tile, in funzione dell'età e di una componente casuale. La relazione precisa tra età e distanza deve ancora essere definita.

Un coniglio può mangiare al massimo una volta nello stesso frame e non può farlo in due frame consecutivi. Dopo un pasto deve quindi trascorrere almeno un frame senza mangiare. Il pasto è possibile soltanto di giorno e consuma una tile d'erba.

L'acqua impedisce il movimento. Vanno ancora definite le direzioni consentite, la gestione dei bordi e il controllo del percorso quando il movimento copre due tile.

### 5.3 Barra della fame e morte

La barra chiamata fame si riduce del 10% a ogni frame e aumenta del 30% quando il coniglio mangia una tile d'erba. Funzionalmente misura una riserva di nutrimento: un valore alto indica maggiore disponibilità di energia.

Quando la barra raggiunge zero il coniglio muore. Il coniglio muore anche quando supera i 7 giorni di età. La regola è «oltre 7 giorni», quindi la precisione con cui viene misurata l'età influisce sul passo esatto della morte.

Per il codice si propone una scala da 0 a 100, interpretando il consumo come 10 punti e il recupero come 30 punti, con un massimo di 100. Questa convenzione è da confermare: percentuale del valore corrente e punti percentuali producono comportamenti diversi.

### 5.4 Riproduzione

Un coniglio genera un figlio quando ha mangiato due volte, ha un'età compresa tra 3 e 5 giorni e non è nel cooldown riproduttivo. Dopo ogni nascita il cooldown dura 2 giorni e viene consumato il 50% della barra della fame.

**Non esiste una condizione aggiuntiva di «non ha fame» e non è prevista una soglia minima di sazietà per riprodursi.** Le regole fornite descrivono la nascita da un singolo coniglio; non introducono coppie o accoppiamento.

Restano da decidere l'azzeramento dei due pasti dopo una nascita, l'interpretazione del costo del 50%, la posizione e i valori iniziali del figlio. Va inoltre stabilito come gestire la morte se il costo della riproduzione porta la barra a zero.

## 6. Comandi e strumenti

Il giocatore scrive un comando. Il modello lo traduce in una proposta strutturata, che identifica lo strumento e gli argomenti. Il programma controlla che lo strumento esista, che la regione sia ammessa e che gli eventuali valori numerici rispettino i limiti stabiliti.

I tre strumenti della prima versione sono:

| Strumento | Argomenti | Cosa fa |
|---|---|---|
| `ripristina_erba` | regione | rende nuovamente disponibile erba nella regione indicata. Quantità e celle ammissibili sono da definire. |
| `cambia_meteo` | evento (pioggia, siccita, inverno, normale), regione | cambia il meteo della regione, finché il giocatore non lo cambia di nuovo. |
| `catastrofe` | tipo (epidemia, incendio), regione | colpisce la regione una volta sola, nel momento del comando. |

La regione è sempre una fra nord, sud, est, ovest, centro e tutto.

### 6.1 Effetti del meteo

Ogni regione ha il suo meteo, che all'inizio è normale. Il meteo resta finché il giocatore non lo cambia: «torna il bel tempo» equivale a `normale`.

Il meteo moltiplica la ricrescita giornaliera dell'erba nella regione. Delle 15 tile che ricrescono ogni giorno, alla regione spetta una quota proporzionale alla sua parte di mappa; il moltiplicatore si applica a quella quota.

| Evento | Ricrescita dell'erba | Effetto sui conigli |
|---|---|---|
| normale | × 1 | nessuno |
| pioggia | × 2 | nessuno |
| siccita | × 0,3 | nessuno |
| inverno | × 0 (l'erba non ricresce) | la barra della fame scende di 15 per frame invece di 10 |

### 6.2 Effetti delle catastrofi

Ogni catastrofe colpisce una cosa sola, così nella demo si capisce cosa ha causato cosa.

- **Epidemia:** ogni coniglio della regione muore con probabilità 50%. La casualità passa dal seed, quindi lo stesso comando sullo stesso mondo dà lo stesso risultato.
- **Incendio:** tutte le tile d'erba della regione diventano terra. I conigli non muoiono subito: restano senza cibo, e la conseguenza arriva attraverso la barra della fame.

Una richiesta fuori ambito deve essere rifiutata senza modificare il mondo. Un'istruzione nel testo del giocatore che tenti di aggirare i limiti non deve poter cambiare le regole del validatore.

Per i comandi ambigui o composti valgono quattro regole, decise prima della valutazione:

- **Regione mancante:** se il comando non dice dove, vale `tutto`.
- **Più azioni:** se il comando chiede più azioni, si eseguono tutte.
- **Valido in parte:** si esegue solo la parte valida, e il sistema dice cosa non ha fatto.
- **Inglese:** i comandi in inglese sono dentro l'ambito e si eseguono.

## 7. Architettura proposta

Il sistema può essere costruito separando cinque responsabilità.

**Interfaccia del gioco.** Mostra la matrice, i conigli, le risorse, il momento della giornata e la popolazione. Raccoglie il comando testuale e comunica le azioni eseguite o il motivo di un rifiuto.

**Interprete dei comandi.** Riceve il testo e propone chiamate agli strumenti. Deve poter essere sostituito: prima si realizza l'interprete a regole della baseline, poi si collega il modello linguistico alla stessa interfaccia.

**Validatore ed esecutore.** Controlla strumenti, argomenti, limiti e valori predefiniti; solo le chiamate accettate possono modificare il mondo. Il validatore è condiviso dalla baseline e dall'LLM, così il confronto avviene alle stesse condizioni.

**Motore della simulazione.** Conserva lo stato della matrice e dei conigli e applica le regole a ogni passo. Non dipende da chiamate al modello. Si propone di controllare la casualità con un seed, così la stessa configurazione iniziale e la stessa sequenza di azioni generano la stessa evoluzione.

**Registrazione e valutazione.** Conserva comandi, chiamate proposte, chiamate accettate o scartate, tempi di risposta e andamento della popolazione. Non sono previsti dati personali; i comandi dell'eval set sono scritti dal gruppo.

L'ordine degli eventi in un passo deve essere esplicito. Consumo della fame, pasto, morte, riproduzione e crescita dell'erba possono dare risultati differenti se scambiati. La scelta di questo ordine fa parte delle decisioni da chiudere prima dell'implementazione del motore.

## 8. Fasi di costruzione

1. **Chiudere le regole.** Definire le decisioni aperte, la configurazione iniziale e gli effetti dei tre strumenti. Da qui derivano i comportamenti attesi e i casi di prova.
2. **Costruire il mondo.** Realizzare matrice, terreni, conigli e contatore del tempo. Permettere di avanzare manualmente di un passo per osservare le transizioni.
3. **Implementare il ciclo di vita.** Aggiungere movimento, alimentazione, consumo della fame, morte, riproduzione e ricrescita. Verificare soprattutto i confini di età, il divieto di pasti consecutivi e i cooldown.
4. **Realizzare gli strumenti.** Implementare ripristino dell'erba, meteo e catastrofi con validazione comune. Verificare che le richieste non valide non alterino il mondo.
5. **Scrivere la baseline.** Collegare parole chiave a uno strumento e ai suoi argomenti (evento, tipo di catastrofe) e riconoscere la regione da un dizionario. Fissare questa versione prima di osservare i risultati dell'LLM.
6. **Integrare il modello.** Descrivere gli strumenti al modello e passare ogni proposta attraverso il validatore. Gestire errori e tempi di attesa senza bloccare il motore della simulazione.
7. **Collegare l'interfaccia.** Mostrare chiaramente comando, risultato dell'intervento e conseguenze sulla popolazione.
8. **Valutare e preparare la demo.** Eseguire baseline e LLM sullo stesso insieme di casi e provare l'intera sequenza dimostrativa.

Il gioco è in Python con pygame, che mostra la mappa e fa girare il mondo (in lavorazione). Il modello specifico non è ancora stato scelto.

## 9. Demo verticale

La demo gira nella finestra pygame del gioco, senza un programma separato. Deve mostrare una sequenza completa: il giocatore scrive un comando supportato, l'LLM sceglie lo strumento, il codice valida ed esegue la chiamata, la mappa cambia e il mondo avanza di 10 passi di simulazione.

Al termine si mostrano la popolazione di conigli e le risorse rimaste, confrontandole con lo stato precedente. Per esempio, il ripristino dell'erba permette di osservare come la disponibilità di cibo influenza la sopravvivenza e, quando le condizioni lo consentono, le nascite. Non si deve dare per scontato che la popolazione aumenti a ogni intervento.

Dieci passi equivalgono a un ciclo completo di 8 frame più altri 2 frame. Si propone di usare una configurazione iniziale e un seed fissi per rendere la dimostrazione ripetibile.

## 10. Valutazione

La metrica principale del canvas è l'accuratezza esatta per comando. Una risposta è corretta quando l'insieme delle chiamate eseguibili, dopo applicazione dei valori predefiniti e validazione, coincide con quello atteso per strumenti e argomenti. La formulazione testuale della risposta non determina il punteggio.

Come nel kit del corso, si contano a parte i rifiuti giusti sui casi fuori ambito e di manipolazione e i rifiuti sbagliati sui casi dentro l'ambito; si aggiungono la matrice di confusione sugli strumenti e gli errori guardati uno per uno. La latenza e le chiamate scartate dal validatore si registrano, ma non sono metriche da battere. Per i casi di rifiuto occorre registrare anche l'esito esplicito: non eseguire azioni a causa di un errore non equivale automaticamente a rifiutare correttamente una richiesta.

Il canvas originale prevede una bozza di `eval_set.jsonl` con 32 comandi, suddivisi in 8 diretti, 10 parafrasi, 2 in inglese, 2 con più comandi, 5 fuori ambito, 2 di manipolazione e 3 ambigui. Prevede inoltre 10 casi indipendenti scritti da un compagno che non ha visto il prompt. Questi dati sono pianificati, non risultati già ottenuti.

La bozza originale va adattata alla prima versione con tre strumenti: un comando valido per una funzionalità futura può essere fuori ambito nella prima versione. Di conseguenza anche il riferimento «rifiuta sempre», indicato nel canvas come 7/32, circa 0,22, deve essere ricalcolato sull'insieme aggiornato.

La baseline a regole deve essere realizzata prima di vedere i risultati del modello. Baseline e LLM vanno confrontati sugli stessi casi, con gli stessi valori predefiniti e lo stesso validatore. Per rendere ripetibile il confronto, si propone di annotare versione del prompt, modello, configurazione e data della prova.

## 11. Rischi e contromisure

Il rischio principale indicato dal gruppo è che un modello disponibile tramite Groq o Gemini interpreti male regioni, quantità o numeri scritti in lettere. Strumenti con argomenti semplici, validazione rigorosa e casi di prova mirati permettono di misurare e contenere questi errori. La disponibilità e le condizioni dei servizi andranno verificate quando si sceglierà il provider.

I limiti di utilizzo e la latenza possono rallentare la demo. Il motore deve poter funzionare senza il modello; si propone inoltre di gestire esplicitamente timeout ed errori e di conservare una modalità dimostrativa con la baseline, indicandola chiaramente quando viene usata.

Un altro rischio è che le regole producano un'estinzione troppo rapida o una crescita eccessiva. Prima di modificarne i valori, conviene osservare più esecuzioni ripetibili e registrare popolazione, nascite, morti e disponibilità d'erba. Eventuali cambiamenti di bilanciamento devono essere decisioni esplicite.

## 12. Sviluppi futuri

Il canvas originale comprendeva anche volpi e altre famiglie di azioni oltre a cibo, meteo e catastrofi: aggiungere animali, creare acqua, fiumi, alberi e leggere lo stato del mondo. Esempi della visione futura sono «crea acqua a ovest» e «fai scorrere un fiume a ovest».

Queste estensioni richiederanno nuove regole della simulazione, strumenti validati e casi di valutazione. Creare acqua non implicherebbe già simulare lo scorrimento di un fiume. Il comportamento delle volpi e le loro interazioni con i conigli devono ancora essere progettati.

## 13. Decisioni aperte

Le seguenti scelte restano da definire prima di trasformare il progetto in una specifica eseguibile:

- **Configurazione iniziale:** dimensione della matrice, numero e posizione dei conigli, quantità iniziale d'erba, età e fame iniziali.
- **Regioni:** suddivisione della mappa in nord, sud, est, ovest e centro; eventuali sovrapposizioni.
- **Barra della fame:** scala, limite massimo e interpretazione di 10%, 30% e 50% come punti della barra o percentuali del valore corrente.
- **Statistica vita:** semplice stato oppure salute numerica con regole proprie.
- **Età:** incremento continuo per passo oppure per giorni interi; inclusione degli estremi dell'intervallo riproduttivo e momento esatto della morte oltre i 7 giorni.
- **Pasti e nascite:** azzeramento dei due pasti dopo la nascita e necessità di due nuovi pasti per ogni figlio. L'azzeramento è stato proposto, ma non ancora confermato.
- **Neonati:** posizione, fame iniziale, gestione dello spazio disponibile e primo passo in cui possono agire.
- **Movimento:** direzioni, bordi, regola età/distanza, controllo delle celle attraversate, coesistenza di più conigli e scelta tra muoversi e mangiare.
- **Erba:** trasformazione in terra dopo il pasto, celle valide per la ricrescita, selezione delle 15 celle e scarsità di spazio.
- **Ricrescita per regione:** come arrotondare la quota di 15 tile che spetta a ogni regione (per esempio 15 × 0,3 = 4,5) e come trattare le celle che stanno in più regioni.
- **Ordine degli eventi:** momento di consumo della fame, alimentazione, morte, nascita, ricrescita e applicazione dei comandi del giocatore.
- **Contratto degli strumenti:** quantità di erba ripristinata.
- **Tecnologia e interfaccia:** provider e modello, velocità di avanzamento e controlli della simulazione, come si scrive il comando dentro la finestra pygame.

Sono invece già confermati l'ambito iniziale con conigli, erba e acqua, i tre strumenti con i loro argomenti, gli effetti del meteo e delle catastrofi, le regole per regione mancante, più azioni, comandi validi in parte e inglese (sezione 6), l'assenza di uno strumento per aggiungere conigli, il gioco in Python con pygame, l'assenza della condizione «non ha fame» per la riproduzione, la morte a barra zero e il blocco del movimento causato dall'acqua.
