# Novità

Una sezione per versione, la più recente in alto. Il titolo `## vX.Y.Z` deve coincidere col tag: il workflow di
release copia la sezione nella descrizione della release, che il Marketplace di Home Assistant mostra nella finestra
dell'aggiornamento. Scrivere cosa cambia per chi usa l'integrazione, in parole semplici.

## v0.2.2

### Corretto
- Dopo un'interruzione di corrente le telecamere tornano in Home Assistant da sole: prima, se Home Assistant ripartiva
  prima che internet fosse tornata, l'integrazione non si caricava fino al riavvio successivo.

## v0.2.1

### Migliorato
- Solo un cambiamento tecnico per i controlli automatici di GitHub. Nessuna differenza nell'uso.

## v0.2.0

### Novità
- Testi tradotti in 15 lingue.
- Modulo per segnalare un problema su GitHub.

## v0.1.0

### Novità
- Prima versione: gli eventi delle telecamere Netatmo (persone, veicoli, animali) arrivano subito in Home Assistant
  attraverso il canale push dell'app, senza webhook né indirizzo raggiungibile da internet.
