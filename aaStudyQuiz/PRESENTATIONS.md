# Presentation references

Students see the source name and page under the explanation after answering. **View source** opens the matched PDF inside the quiz only for users you approve. A guide with no reliable page shows its title and text part. A page match checks that the stored passage occurs on that PDF page after whitespace normalization. It does not validate the answer key.

## Install

1. Apply `backend/migrations/012_presentation_access.sql` to the intended database before deploying the new API. The backend role needs table access. Keep the new tables private. The migration enables row-level security and grants no browser roles access.
2. From `frontend`, run `npm ci` and `npm run build`. The build and development scripts copy the version-matched PDF.js worker, fonts and supporting assets to the public folder. Course files must stay outside that folder.
3. From `backend`, activate the project environment and set DATABASE_URL for the intended database. Set ADMIN_USER_IDS to the existing administrator IDs. Use the normal Supabase authentication settings.

## Match source text before making files available

Run from backend. The local audit outputs in exports are ignored by Git. The optional aliases file maps a source UUID to a reviewed relative file path when the database has an incorrect title. Omit the flag if there are no overrides.

```sh
ROOT="$HOME/Documents/course-materials"
python -m scripts.match_presentations "$ROOT" --aliases exports/source-aliases.json
python -m scripts.register_presentations "$ROOT"
```

Review exports/presentations.csv. The second command previews the count. To register only matched titles, page counts, file hashes and locator evidence, run the following command. This does not upload PDFs, change the answer key or grant anyone access.

```sh
python -m scripts.register_presentations "$ROOT" --apply
```

Re-run matching and registration after new questions, corrected source locations or new document versions. The API checks the current source revision and passage hash. Changed files need a fresh audit. An unchanged previously published file stays published. No excluded question is restored. For a guide, first obtain a reliably paginated source and map the passage to that page before switching its citation. A text part number is not a page number.

## Use a local folder without hosting course files

Apply the migration and run the metadata registration command above without --publish. Approve the student's account in the admin page. Local mode requires no storage bucket or server copy of the PDFs. The web app still needs a connection for the quiz and the approval check.

On Home or below a matched answer, turn on **Use course files from my device**, then choose **Choose folder**. Select a folder with PDFs and DOCX guides. In browsers where the dialog opens a directory instead of selecting it, drag the whole folder from Finder onto the drop area or use **Choose files** to select several documents. Subfolders are included in folder mode. The browser requires a folder selection. Typing a filesystem path cannot grant access. The site reads the selection in the current tab. Only the on/off preference is saved per account in this browser. After a reload or sign-out, reselect the folder. Switching off releases the selection and restores the hosted viewer where available.

Use **View local PDF** after answering. The app checks the current account approval and registered source revision with the API before reading matching files. Candidate names are compared without case and with apostrophe/underscore variants. The browser verifies the exact file bytes against the registered SHA-256 digest. It never sends selected paths, filenames or files. A different export of the same lecture may have a different digest. Use the original PDF from the audited collection. If no exact version matches, local mode displays an error and does not fall back to a remote download.

For approved accounts, **View local Word guide** searches the selected DOCX files for the cited passage. The API rechecks access and supplies normalized search terms. The browser reads only the main Word text and highlights matching words. This is a text view without images or page layout. When multiple versions tie, choose one document explicitly. File names, file contents and paths from the selection stay local.

## Enable a hosted private PDF

Choose one destination. For development set PRESENTATION_DIR to a private folder readable by the backend outside the public web root. For hosted use, leave that variable empty and configure PRESENTATION_BUCKET, SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY on the backend and import machine only. Use a dedicated private bucket with no direct client read policies. Never put the service role key in frontend settings. The importer checks the bucket is private before uploading.

Use only decks cleared for student viewing. Each approved viewer can read the entire published PDF. Try one deck first. Substitute its source UUID from the report. Repeat --publish for additional approved sources.

```sh
python -m scripts.register_presentations "$ROOT" --publish "$SOURCE_UUID" --apply
```

On the admin page enter the registered user's Supabase UUID and choose **Approve**. Administrators also need their own viewer approval. Answer a mapped question again. Confirm the title and page, open the document, change pages, return to the citation, then close it. Test with an unapproved account. Revoke the grant and verify reopening fails. Existing bytes cannot be recalled. A new file request always checks current approval. For immediate withdrawal of one deck, set presentation_file.published to false for its source ID and version. This leaves quiz history intact.

The API authenticates and checks each file request, loads the full PDF, verifies its digest and returns a private, non-cacheable response. Large files require sufficient backend memory and bandwidth. Test representative sizes before rolling out the whole library.
