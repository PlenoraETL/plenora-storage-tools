# Qualifica e distribuzione

## Un solo comando di qualifica

`python scripts/qualifica.py --solo-verifica` esegue in locale il piano di
`scripts/piano_gate.py`: suite Rust del workspace, Clippy e formato, selezioni di
provider (`check_features.py`), rustdoc, controlli statici (commenti, dipendenze,
documenti, adozione dei contratti, versione Python, disposizione dei test, tetto
del codice, inventario dei pacchetti, politica comune delle dipendenze), test
Python di `scripts/tests`, archivi Cargo costruiti (`check_packages.py --build`),
wheel costruita, installata e provata (`build_python.py --debug`), bundle sorgente
con consumer esterno (`package_source.py`) e SBOM. Il verbale JSON sta in
`target/qualifica/<istante>/verbale.json`, con un log per gate. I gruppi `rust`,
`statici` e `windows` sono le partizioni che la CI esegue; i gate rinviati
(cargo-deny, replay fuzz, fixture Docker, campagne) dichiarano nel verbale il
workflow che li esegue. Nessun inventario viene derivato dal codice e versionato:
restano pin, rinvii, eccezioni, digest e tetti.

## Workflow

Le piattaforme supportate sono Linux e Windows; gli altri sistemi sono rifiutati
in compilazione, anche dalla libreria SMB autonoma. Quattro workflow:

- `ci.yml`, su push in `main` e su PR: qualifica completa su Ubuntu, gruppo
  `windows` su Windows (senza l'inventario esatto dei pacchetti, che su un checkout
  con `autocrlf` cambia i byte dei sorgenti) e wheel installata in un ambiente
  pulito su CPython 3.14 per entrambi i sistemi (`check_installed_sdk.py`).
- `notturno.yml`, ogni lunedì e a richiesta: coverage di produzione Rust, CLI e
  Python sulle fixture Docker (`coverage.sh`), replay fuzz dei parser con budget
  di lavoro, politica comune delle dipendenze con `cargo audit`, `cargo deny` e il
  nome upstream SMB, conformance Docker (suite completa, candidato Linux costruito
  con `build_release.py` e qualificato con `qualify_target.py`), candidato Windows
  qualificato su localhost (`qualify_windows_candidate.py`).
- `lunghe.yml`, a richiesta: trasferimenti grandi su tutti i provider
  (`qualify_transfers.py`), pressione disco isolata sul backend S3
  (`qualify_s3_disk_pressure.py`), esplorazione fuzz dei parser a tempo.
- `release.yml`, dal tag `v<versione>`: la versione del workspace deve coincidere
  con il tag e l'albero deve essere pulito; CI e controlli settimanali girano sul
  commit del tag; i due target vengono costruiti e qualificati (Linux in Debian
  Bookworm sulle fixture, Windows su localhost) e attestati (provenienza e SBOM);
  la wheel di ogni candidato è provata su CPython 3.14; `scan_artifacts.py`
  inventaria i componenti nativi; infine `release_assets.py` verifica i due
  target con `verify_release.py`, compone gli asset (archivi condivisi una volta
  sola dai byte Linux, con contenuto confrontato a quello Windows; file di
  piattaforma per target; SBOM, manifesto di adozione e rapporti con il target
  nel nome; l'eseguibile nudo resta nel suo archivio; `SHA256SUMS`
  sull'insieme), esercita la CLI Linux estratta e pubblica la
  release GitHub con le note prese dal CHANGELOG (`release_notes.py`). Una
  release esistente non viene mai sostituita.

Un job escluso non è una prova superata: ogni gate dichiarato nel piano gira in
uno di questi workflow. Le campagne di prestazioni su macchina dedicata
(`check_performance.py`, `stress_python.py`, `calibrate_cycles.py`) restano
locali e documentate nelle [prove di affidabilità](reliability.md).

## Regole comuni per diagnostica e identità degli input

I digest degli input testuali passano da `scripts/canonical_digest.py`: CRLF e
CR diventano LF prima del calcolo. La regola comprende sorgenti, lockfile,
requirements, policy e configurazioni; i checksum di distribuzioni, log e report
conservati come artefatti continuano a identificare i byte esatti della singola
istanza. I semi fuzz sono byte (`fuzz/seeds/** binary`), senza conversione.

`scripts/private_git.py` applica una umask privata ai processi Git POSIX e
impedisce il refresh opzionale dell'indice anche nei controlli in sola lettura.
`scripts/campaign_model.py` conserva i profili di permesso delle fixture, i
budget di tempo e la scrittura atomica dei report usati dalle prove.

`scripts/proof_collection.py` esporta i rapporti esplicitamente indicati anche
quando il produttore fallisce e rimuove quelli precedenti prima della prova. Le
collection contengono nomi di casi e classi di errore, mai messaggi delle
eccezioni, e restano negli artefatti dei workflow, fuori dalla distribuzione.

I test a lavoro finito attendono il risultato e verificano conteggi, stati e
risposte. Le attese delle fixture dipendono dal lavoro osservato. Gli orologi
virtuali e le deadline fornite al prodotto continuano a verificare il contratto
temporale; non sono soglie di prestazione del runner.

## Gate

1. `cargo fmt --all -- --check` e Clippy con tutti i target e feature.
2. Test locali; i test di integrazione devono risultare esplicitamente ignored
   quando le fixture non sono disponibili.
3. `bash scripts/prepare-fixtures.sh`, quindi
   `bash scripts/prepare-extended-fixtures.sh`, poi
   `docker compose -f docker-compose.yml -f compose.extended.yml run --rm --no-deps storage-rust`: tutti i test, senza skip,
   contro MinIO HTTP/HTTPS, OpenSSH con fingerprint e Pure-FTPd.
4. `python scripts/audit_release_readiness.py`: regressioni pubbliche CLI con
   server locali. `PLENORA_CLI_BIN` seleziona il binario release da verificare.
5. `cargo audit --deny warnings` sul lockfile definitivo; usare cargo-audit
   0.22.2 e registrare la revisione del database insieme all'esito.
   Eseguire anche `cargo deny --locked check` con cargo-deny 0.20.2, che con
   `yanked = "deny"` rifiuta come cargo-audit le versioni ritirate dal registry, e
   `python scripts/audit_smb_upstream.py` per il nome originale della dipendenza SMB.
6. `cargo fetch --locked`, poi `python scripts/build_release.py`: compila offline la CLI release, verifica tutti i
   pacchetti Cargo, esegue un consumer Rust dagli archivi estratti fuori dal
   checkout e genera archive e SHA-256 in `dist/<version>/<target>`.
7. Ripetere le verifiche CLI sul binario finale, mantenendone il digest:
   `qualify_target.py` su Linux (`qualify_cli.py`, `qualify_extended.py`,
   `qualify_extended_faults.py`, `qualify_commit_faults.py`,
   `qualify_local_faults.py`, wheel installata e `qualify_python.py`),
   `qualify_windows_candidate.py` su Windows; entrambi chiudono con
   `verify_release.py`.
8. Riunire i due target sotto `dist/<version>/`: `release_assets.py` li verifica
   e compone gli asset pubblicati.

La qualifica Linux richiede anche `local-faults.json`, legato al digest del
binario finale. `scripts/qualify_local_faults.py` esercita ENOSPC su un tmpfs
isolato da 4 MiB ed EACCES con processi senza privilegi: upload e download
devono preservare i file esistenti, eliminare gli staging e restituire
categoria, fase, effetto e retry corretti senza esporre percorsi o contenuti.
Il mount è configurato nel servizio Compose `storage-rust`; il gate viene
eseguito sia da `verify.sh` nella suite Docker sia da `qualify_target.py` sui
candidati. Questa prova riguarda il filesystem locale Linux e non certifica
quote o permessi dei server remoti.

Il runner Docker deve eseguire i comandi relativi alla fiducia della CA come
root: la CA è effimera ed è installata solo nel container di test. Le chiavi in
`.fixtures` non sono artefatti di release. Python 3.14 o successivo è richiesto
dagli script. I test contrattuali che leggono fixture del workspace sono esclusi
dal pacchetto core; i contratti sono distribuiti in un archivio separato.

Il pacchetto CLI Windows è ZIP; Linux usa tar.gz. Entrambi includono licenze e
documentazione. `verify_release.py` controlla anche che l'eseguibile estratto
abbia gli stessi byte del binario qualificato: il solo checksum dell'archivio
non dimostra questa corrispondenza.

Il bundle `plenora-storage-<version>-source.tar.gz` contiene i sorgenti del workspace
necessari alla build, Cargo.lock, contratti, documentazione e licenze secondo
l'inventario esatto in `scripts/package_files.json`; esclude rig di sviluppo
e corpus fuzz. La [policy dei pacchetti](package-policy.md) descrive i controlli
bidirezionali e la scansione ricorsiva del materiale non distribuibile. `scripts/package_source.py` lo
estrae fuori dal checkout e compila/esegue un consumer con dipendenze path da
core ed engine, senza patch del registry. Il report `source-consumer.json`
lega esito, commit, archivio e log tramite digest. `--allow-dirty` produce solo
un candidato locale da modifiche non committate: non è un candidato di release.

La fase di packaging usa `--no-verify` perché Cargo 1.92 su Windows può
fallire nel registro temporaneo dei crate interni non pubblicati con
`no hash listed`. La verifica successiva estrae gli archivi Cargo in una
directory temporanea, compila ed esegue un consumer dei crate Rust,
poi compila la CLI estratta con patch locali per quei medesimi archivi.
La verifica non usa i sorgenti dei crate nel checkout.

`release-manifest.json` registra anche un digest dei sorgenti Rust, manifest
Cargo e contratti, per confrontare il contenuto qualificato tra piattaforme.
Non è una firma digitale né una promessa di build identiche bit per bit.

I gate rifiutano manifest la cui versione o piattaforma differiscono dalla
directory candidata: spostare gli asset alfa in `dist/1.0.0` non li promuove.
`verify_release.py` rifiuta inoltre Python con `-O` o `PYTHONOPTIMIZE`, perché la
modalità ottimizzata disabiliterebbe le asserzioni su cui si basano alcuni
controlli.

Gli archivi condivisi (sorgente, crate, contratti) si confrontano per membri:
nome e SHA-256 di ogni file regolare dell'archivio, cioè quello che un
consumatore estrae. Restano fuori i metadati del tar e del gzip, che ogni
piattaforma scrive a modo suo (date e proprietari dei membri; CPython 3.14 su
Windows usa zlib-ng, su Linux zlib). `release_assets.py` pubblica i byte Linux
qualificati dopo il confronto con la copia Windows; i due manifest conservano i
rispettivi digest. CLI, wheel e rapporti mantengono digest esatti per target;
non si pretende uguaglianza tra build indipendenti.

## Scelte TLS e crittografiche

AWS-LC è una scelta intenzionale, non una dipendenza da eliminare per
uniformare il grafo a ring. Il workspace abilita `russh/aws-lc-rs` per SSH/SFTP,
`suppaftp/tokio-rustls-aws-lc-rs` per FTPS e
`tokio-rustls/aws_lc_rs,tls12`. Anche `object_store` raggiunge AWS-LC nel grafo
completo HTTP/S3. Su Windows `plenora-storage-sftp` dichiara direttamente
`aws-lc-rs =1.18.1`, senza feature predefinite e con `prebuilt-nasm`, affinché
la build SFTP isolata non dipenda dall'unificazione delle feature di un
provider TLS. Il lock mantiene `aws-lc-sys 0.45.0`; `rustls 0.23.46` e
`ring 0.17.14` possono coesistere nel grafo. Questa scelta non attesta FIPS,
non cambia trust store, verifica dei certificati o pin delle host key e non
qualifica server diversi dalle fixture dichiarate.

Il controllo del candidato 3.0.5 conserva queste versioni. Per provenienza,
raggiungibilità di defmt/bitflags e contenuto dei pacchetti, vedere le
[note del candidato](release-notes-3.0.5.md).

## Ambito e limiti operativi

- Rust richiede Tokio; toolchain minima dichiarata: 1.98 (1.92 fino alla 2.1). Non è dichiarata
  compatibilità con versioni Rust più vecchie.
- Linux x86_64 viene qualificato nel container Debian Bookworm. Windows x86_64
  supera build/test nativi e la matrice CLI contro le fixture della VM (S3 HTTP
  con opt-in, SFTP con pin, FTP). HTTPS positivo/negativo è esercitato nel gate
  Linux; non si installa la CA temporanea nello store Windows dell'utente.
  Altri target richiedono qualifica.
- Il binario Windows MSVC dipende da Universal CRT e dal runtime x64 che
  fornisce `VCRUNTIME140.dll`, rilevati nella tabella degli import del binario.
  Questi componenti non sono inclusi nell'archivio: il controllo `--version`
  sulla macchina di destinazione è parte del gate di installazione.
- MinIO/OpenSSH/Pure-FTPd sono le implementazioni testate. OpenSSH/Pure-FTPd usano
  immagini bloccate per digest nel compose. La fixture MinIO viene costruita dal
  sorgente ufficiale `07c3a429bfed433e49018cb0f78a52145d4bedeb`
  (`RELEASE.2025-09-07T16-13-09Z`), con SHA-256 dell'archivio e immagini base
  fissati in `docker/minio/Dockerfile`: le vecchie immagini Quay non sono più
  recuperabili da un runner pulito. La sua licenza AGPL-3.0 resta nell'immagine
  di test; MinIO non è incluso negli asset Storage Tools. Non estendere il claim ad AWS o ad altri server senza
  eseguire la matrice del documento release-readiness.
- Le richieste HTTP (WebDAV, Azure, GCS), S3 e SMB attendono il server al più
  per il tempo che resta alla deadline dell'operazione; l'apertura della
  connessione resta limitata a 10 s per HTTP e a 5 s per S3 e SMB, o al tempo
  residuo se è minore. Senza deadline:
  - ogni richiesta HTTP o S3, lettura o scrittura, fallisce dopo 300 s di
    inattività (`HTTP_READ_TIMEOUT_WITHOUT_DEADLINE`,
    `READ_TIMEOUT_WITHOUT_DEADLINE`): nessun pezzo del corpo preso dal
    trasporto, nessuna risposta, nessun dato della risposta. Il tempo si
    riarma solo con dati veri: a ogni pezzo non vuoto inviato (al più 64 KiB)
    e a ogni dato non vuoto ricevuto; frame vuoti, trailer, fine del corpo ed
    errori non contano. Continua a correre dopo la fine del corpo,
    nell'attesa della risposta. Non
    c'è un limite alla durata complessiva: un upload o un download che
    continua ad avanzare non è mai interrotto. Lo stesso limite vale per le
    mutazioni senza corpo (DELETE, MKCOL, `UploadPartCopy`, completamento del
    multipart);
  - nessun corpo viene rimandato: i retry interni di `object_store` (S3 e
    Azure) sono configurati a zero e reqwest ha i retry disattivati, quindi
    una richiesta fallita viene riportata e mai ripetuta dall'adattatore o dal
    client;
  - limite intrinseco: un pezzo conta come progresso quando il trasporto lo
    ha preso, non quando il server lo ha ricevuto. Un server che smette di
    leggere viene rilevato solo dopo che i buffer dei socket si sono
    riempiti, quindi fino a 300 s dopo l'ultimo pezzo che vi è entrato;
  - una richiesta SMB fallisce dopo 30 s di silenzio del server
    (`SMB_RESPONSE_TIMEOUT_WITHOUT_DEADLINE`); ogni `STATUS_PENDING` riavvia
    l'attesa, e su una connessione che il keepalive dimostra viva una richiesta
    senza risposta attende sei volte tanto (180 s).
  Allo scadere l'errore è `timeout`: effetto `none` e retry `safe` senza
  mutazione, `unknown` e `requires_recovery` durante una scrittura. Per SMB
  questo vale anche quando la libreria dichiara il server non responsivo
  (`ServerUnresponsive`), quando una richiesta non riesce a partire in tempo,
  quando l'attesa di crediti scade e quando la connessione TCP esaurisce il
  tempo su ogni indirizzo (`timeout` in `connect`, `none`, `safe`). Un rifiuto
  o un altro errore su uno qualunque degli indirizzi rende la connessione `io`,
  indipendentemente dall'ordine degli indirizzi. Una richiesta che i crediti
  della connessione non possono coprire, senza risposte in arrivo che ne
  portino altri, fallisce subito come `resource_limit`
  (`SMB_CREDITS_EXHAUSTED`), non come `timeout`.
- Dopo un upload multipart S3 fallito, la pulizia (`abort_multipart`) ha un
  budget proprio di 10 s: può quindi durare fino a 10 s oltre la deadline
  dell'operazione.
- FTP è in chiaro e richiede autorizzazione esplicita. FTPS esplicito verifica
  il certificato TLS; SFTP usa pin SHA-256 con password oppure chiave privata
  OpenSSH, anche cifrata. Il resolver fornisce `username` e una sola modalità:
  `password` oppure `private_key` con `passphrase` opzionale. La chiave contiene
  il testo del file, non il suo percorso; il limite è 64 KiB. Password e chiave
  mescolate vengono rifiutate prima della connessione. Le fixture esercitano
  chiavi Ed25519; altre famiglie richiedono prove dedicate.
- Ogni richiesta SFTP attende la risposta del server al più per il tempo che
  resta alla deadline dell'operazione. Senza deadline il limite per una singola
  richiesta senza risposta è di 300 secondi (`REQUEST_TIMEOUT_WITHOUT_DEADLINE`),
  e non riguarda la durata complessiva dell'operazione. Allo scadere l'errore è
  `timeout`, con effetto `unknown` e retry `requires_recovery` dopo una
  scrittura.
- Il root remoto è un namespace applicativo, non una sandbox contro symlink o
  hardlink ostili. Il server deve applicare isolamento/chroot e permessi corretti.
- Le deadline sono cooperative. `unknown` richiede verifica dello stato remoto,
  non retry automatico. In particolare, perdita della risposta al commit e
  terminazione forzata del processo non consentono di provare il rollback.
- I client HTTP S3, Azure, GCS e WebDAV non ripetono automaticamente le richieste.
  Anche una risposta 500/503/429 a una mutazione lascia la riconciliazione al
  consumer; i test contano le richieste ricevute dal server. Questa policy vale
  anche per le letture: il consumer decide i retry ammessi dall'errore pubblico.
- Su S3 configurare una policy server per eliminare multipart incompleti:
  cancellazione durante `finish` o arresto del processo possono lasciare parti.
  Non cancellare un oggetto finale basandosi soltanto su un timeout del client.
- Le directory preparatorie possono rimanere dopo un fallimento; gli errori le
  segnalano in `details.preparation`. Non rimuoverle senza verificarne ownership
  e uso concorrente. Gli staging orfani richiedono la stessa cautela.
- Nessun SLO di throughput è dichiarato. I limiti di trasferimento e buffer sono
  per operazione; il consumer deve limitare anche la concorrenza complessiva.

## Installazione e rollback

Verificare `SHA256SUMS`, estrarre il binario in una directory versionata e
controllare `--format json --version` e `capabilities`. Puntare il launcher alla
nuova directory solo dopo il test di connessione con le credenziali operative
risolte dall'host. Conservare binario, manifest e configurazione precedenti.
Il rollback ripristina quel launcher e quella configurazione; non annulla le
mutazioni storage già eseguite, che vanno riconciliate separatamente.

Il manifest degli artefatti identifica file e digest; il manifest di adozione
v4 è un file distinto, validato e generato dalla stessa build. La
[matrice di adozione](contract-adoption.md) descrive le evidenze contrattuali.
Verificare prima `SHA256SUMS` degli asset pubblicati, poi quelli dei singoli
target: i manifest, incluso quello di adozione, sono nella catena dei checksum.
La pubblicazione è un passo separato dalla build e dalla qualifica.

## Manutenzione della serie 1.0

Il riferimento per supporto e manutenzione è il team PlenoraETL attraverso il
[repository del progetto](https://github.com/PlenoraETL/plenora-storage-tools).
Segnalare i difetti nelle issue indicando versione, piattaforma, provider,
codice dell'errore e una riproduzione con dati sintetici; escludere credenziali,
endpoint privati e contenuti dei file. Non è dichiarato un SLA di risposta.
Per una vulnerabilità usare la segnalazione privata GitHub, quando disponibile;
altrimenti chiedere ai maintainer un canale privato senza pubblicare i dettagli.

Perdita o corruzione di dati, esposizione di segreti, blocchi incontrollabili e
installazione non funzionante sui target dichiarati hanno priorità sui nuovi
sviluppi e impediscono la promozione di una release affetta. Una patch 1.0.x
preserva i contratti pubblici, aggiunge una regressione riproducibile e passa
dalla stessa build e qualifica dei propri artefatti. Gli aggiornamenti delle
dipendenze richiedono lockfile aggiornati, audit e controlli di compatibilità;
le versioni distribuite restano immutabili. La durata provvisoria del soak è
quella documentata nelle [prove di affidabilità](reliability.md).

## Gate aggiunti dal modello Database Tools

`scripts/check_features.py` verifica ogni selezione di provider, inclusa la build
senza provider. `scripts/check_docs.py` controlla versioni, collegamenti, ancore,
esempi Python e comandi citati nei documenti. I test di `scripts/tests` verificano
anche l'inventario SBOM. Il packaging richiede `maturin==1.16.0`, costruisce la
wheel con `build_python.py` e ne esegue i test dopo installazione in un ambiente
isolato. Wheel e log hanno digest nel manifest. La qualifica Python live è
eseguita da `qualify_python.py` sulla wheel finale per ciascun target. Non
riutilizzare report di una wheel diversa.

`storage-sbom.cdx.json` comprende il grafo Cargo.lock e i digest degli artefatti;
la sua presenza non sostituisce `cargo audit` o l'audit del nome upstream SMB.

## Costruzione riproducibile

Il candidato Linux si costruisce nell'immagine `rust:1.98.1-bookworm` fissata
per digest; nella prova a secco (`workflow_dispatch`), dopo la qualifica,
`costruzione_riproducibile.py` ricostruisce da una directory di build vuota
binario, archivio della CLI, crate, archivio dei contratti e wheel e pretende
gli stessi SHA-256 del `release-manifest.json`; sul tag si costruisce una volta
(regola del 05/12: la prova non si ripaga a ogni release). Gli archivi dipendono
solo dai membri (`archivio.py`: ordine dei nomi, date a zero anche nel gzip,
proprietario 0, modi 0o755/0o644), cosi' anche i due target concordano sugli
archivi condivisi. Il sorgente viene da `git archive` della revisione
committata; i rapporti descrivono una corsa e non si confrontano. Il candidato
Windows resta costruito una volta sul runner e attestato: non e' dichiarato
riproducibile. Regola di famiglia (04/12/2026), riferimento rest.

## Prova a secco del rilascio

`Rilascio dal tag` parte anche a mano (`workflow_dispatch`, dal ramo scelto):
stessi job di identita', CI, controlli e costruzione, con la versione del
workspace al posto del tag. Sul dispatch non si attesta e non si pubblica:
gli asset composti restano nell'artefatto `prova-a-secco-<versione>` del run.
E' il modo di provare il percorso di rilascio prima di spingere il tag; un
rosso qui e' un difetto del processo trovato senza bruciare un tag.
