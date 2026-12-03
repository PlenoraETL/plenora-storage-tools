# Regole di sviluppo

Storage Tools segue gli stessi principi di qualità di Database Tools, applicati
al dominio storage:

1. Dichiarare capability e compatibilità soltanto quando esiste una prova
   riproducibile. Un test omesso o non eseguito non vale come test superato.
2. Conservare i contratti pubblici; le incompatibilità richiedono una nuova major.
3. Niente registri derivati dal codice: restano versionati solo pin, rinvii,
   eccezioni, digest e tetti. La prova è la suite corrente, non una ricevuta.
4. Non inserire byte dei file, credenziali, endpoint o eccezioni dei callback nei
   messaggi pubblici. Conservare categoria, fase, effetto e retry.
5. Quando emerge un difetto, controllare gli altri provider e le altre superfici
   che condividono lo stesso comportamento.
6. Ogni gate sta in `scripts/piano_gate.py` ed è eseguito da `scripts/qualifica.py`;
   i workflow custodiscono solo Docker, matrici e campagne. Separare prove offline,
   fixture locali e compatibilità effettivamente verificata sui sistemi reali.
7. **Prima si raccolgono i difetti, poi si corregge.** Per la logica critica
   il lavoro ha tre fasi. *Raccolta*: uno o più lettori indipendenti cercano
   su tutta la classe (ogni chiave, operazione, formato, percorso) senza
   correggere, fino a esaurirla. *Correzione unica*: chi corregge riceve
   l'elenco intero e lo chiude per costruzione (regola unica, tabella
   dichiarativa, test di enumerazione), non con toppe caso per caso.
   *Conferma*: un solo giro di lettura sull'elenco e sulle regressioni. Mai
   «trova, correggi, trova, correggi». Dopo sei giri di lettura che trovano
   ancora difetti ci si ferma, si cambia approccio e lo si dice al maintainer
   (regola del maintainer, 2026-11-03).

Leggere `docs/database-alignment.md` per il perimetro e `docs/release.md` per
qualifica, workflow e rilascio dal tag.
Non aggiornare i documenti storici per farli sembrare evidenze della release nuova.
