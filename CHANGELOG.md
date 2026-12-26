# Registro delle modifiche

Tutte le versioni, la più recente in alto. Ogni versione elenca le modifiche in tre gruppi: **Novità** (cose nuove),
**Migliorato** (cose che c'erano e funzionano meglio) e **Corretto** (problemi risolti).

Il titolo di ogni versione (`## vX.Y.Z (GG/MM/AAAA)`) deve iniziare col nome del tag: alla pubblicazione la sua
sezione diventa la descrizione della release su GitHub, che il Marketplace di Home Assistant mostra nella finestra
dell'aggiornamento. Si scrive per chi usa l'integrazione, in parole semplici.

## v0.2.4 (26/12/2026)

### Novità
- Pulsante **Riavvia** per ogni telecamera, come nell'app Home + Security. La telecamera resta fuori rete per circa
  mezzo minuto. Utile quando si collega a un punto Wi-Fi lontano e il video dal vivo si blocca.

## v0.2.3 (24/12/2026)

### Migliorato
- L'integrazione si installa da sola, senza passaggi manuali: usa la versione pubblicata della libreria pybticino.
  Se usi anche il citofono (bticino_intercom di al3cor), aggiornalo alla 2.0.5.8 prima di riavviare Home Assistant:
  le due integrazioni devono usare la stessa versione della libreria.

## v0.2.2 (11/12/2026)

### Corretto
- Dopo un'interruzione di corrente le telecamere tornano in Home Assistant da sole: prima, se Home Assistant ripartiva
  prima che internet fosse tornata, l'integrazione non si caricava fino al riavvio successivo.

## v0.2.1 (10/12/2026)

### Migliorato
- Le release vengono costruite e verificate in automatico su GitHub. Nessuna differenza nell'uso dell'integrazione.

## v0.2.0 (10/12/2026)

### Novità
- Testi tradotti in 15 lingue.
- Modulo per segnalare un problema su GitHub.

## v0.1.0 (09/12/2026)

### Novità
- Prima versione: gli eventi delle telecamere Netatmo (persone, veicoli, animali) arrivano subito in Home Assistant
  attraverso il canale push dell'app, senza webhook né un indirizzo raggiungibile da internet.
