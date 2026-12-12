# Daily Podcast

Genera un episodio MP3 dal briefing quotidiano pubblicato in Notion e aggiorna un feed RSS, ospitato gratuitamente su GitHub Pages.

## Come funziona

1. GitHub Actions si avvia dal lunedì al sabato.
2. Legge la pagina del giorno contenuta nell'archivio mensile Notion.
3. Converte il testo in MP3 con una voce italiana tramite `edge-tts`.
4. Pubblica l'MP3 e aggiorna `feed.xml` su GitHub Pages.

La domenica non viene generato alcun episodio. Il workflow fallisce in modo esplicito se non trova la pagina del giorno: non ripubblica per errore l'episodio precedente.

## Configurazione iniziale

### 1. Crea i due GitHub Actions secrets

Nel repository apri **Settings → Secrets and variables → Actions → New repository secret** e crea un solo secret:

- `NOTION_TOKEN`: il token API della connessione Notion chiamata **daily podcast**. Incollalo direttamente nel campo Secret di GitHub; non pubblicarlo nel repository e non inviarlo in chat.

L'ID della pagina principale Notion **Daily World & Economics Tutor** è già configurato nel workflow: `3ed0be32512f817dacc7fabaf54f72bc`. Lo script individua automaticamente l'archivio del mese corrente e la pagina del giorno.

Condividi la pagina principale **Daily World & Economics Tutor** con la connessione Notion `daily podcast`, così che possa leggere anche gli archivi mensili e le pagine giornaliere contenute al loro interno.

### 2. Attiva GitHub Pages

Nel repository apri **Settings → Pages** e imposta **Build and deployment → Source: GitHub Actions**.

### 3. Avvia un test

Apri **Actions → Build daily podcast → Run workflow**. Il test cerca la pagina Notion con la data odierna; quindi eseguilo dopo che il briefing del giorno è stato pubblicato.

## Feed podcast

Dopo la prima esecuzione riuscita:

- Sito: https://ciaccapietro-jpg.github.io/daily-podcast/
- Feed RSS: https://ciaccapietro-jpg.github.io/daily-podcast/feed.xml

Copia il link RSS nella funzione di aggiunta manuale di un podcast della tua app preferita.

## Orario

GitHub Actions usa UTC. Il workflow è impostato alle 07:30 UTC dal lunedì al sabato: corrisponde alle 08:30 in Italia in inverno e alle 09:30 in estate. La domenica è esclusa.

## Voce e costi

La voce predefinita è `it-IT-ElsaNeural`. La generazione usa `edge-tts` senza una chiave API a pagamento; il servizio vocale dipende comunque dalla disponibilità del servizio online Microsoft Edge TTS. GitHub Pages e GitHub Actions rientrano nei limiti gratuiti del piano GitHub, soggetti alle quote del servizio.
