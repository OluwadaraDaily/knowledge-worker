# Syncing Google Docs

How to choose what gets indexed, keep it up to date, and read the results. For what happens inside a sync, see [architecture.md](architecture.md#sync).

## Choosing folders and Docs

Open **Sources → Change folders**. The picker has two tabs: **Folders** lists the folders you own in My Drive, and **Docs** lists every Doc you own.

Selecting a folder includes everything under it, nested folders too. The first entry, **My Drive (top level)**, is different: it includes only the Docs sitting directly in My Drive, outside any folder, not the folders under it.

In the **Docs** tab, search by title or folder and tick single Docs. Docs a selected folder already includes are shown as **Included**. A picked Doc stays indexed even if its folder isn't selected; unpick it to remove it from the index on the next sync.

**Save and sync** stores the folders and Docs together and starts one full sync straight away.

These are indexed:

- native Google Docs that you own, inside a selected folder (or directly in My Drive, if **My Drive (top level)** is selected), or picked in the **Docs** tab, whether or not they're shared with anyone

These are skipped:

- Word files, PDFs, Sheets and other non-Doc files. Sources reports how many were skipped. To include a Word file, open it in Google Docs and choose **File → Save as Google Docs**, then sync.
- Docs owned by someone else, and Shared Drives

## Running a sync

Click **Sync now** on Sources (or on Setup when you come back). Nothing syncs on a timer.

| Sync type                           | When it runs                                                                       | What it does                                                                                             |
| ----------------------------------- | ---------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------- |
| Full                                | The first time; after you change folders; when the Drive change feed can't be read | Lists every Doc in scope. Removes Docs that are no longer in scope, but only when the listing completed. |
| Incremental ("checked for changes") | Every other time                                                                   | Reads only what changed in Drive since the last successful sync.                                         |

Unchanged Docs are recognised by a hash of their text and are never re-embedded. A rename or move only updates metadata.

These leave the index on the next sync:

- a Doc that was binned or deleted
- a Doc that is no longer yours
- a Doc moved out of the selected folders

Its chunks and embeddings are deleted with it.

Only one sync runs at a time. If the backend stops mid-sync, the run is marked failed at the next startup, and the next sync finishes the work.

## Reading the results

Sources shows the last run:

- **Indexed:** new or changed Docs that were chunked and embedded.
- **Unchanged:** Docs skipped because their text hadn't changed.
- **Failed:** Docs that couldn't be processed. Expand the list to see each one with a plain-language reason and a link to the Doc. The next sync retries them.

| Message                                            | Meaning                                             | What to do                                                                                                      |
| -------------------------------------------------- | --------------------------------------------------- | --------------------------------------------------------------------------------------------------------------- |
| "Sync paused because too many requests were sent…" | Google or OpenAI rate limit. The run stopped early. | Sync again in a few minutes. Finished Docs are kept. If it keeps happening, lower `SYNC_CONCURRENCY` in `.env`. |
| "The OpenAI account has no remaining credit…"      | OpenAI billing                                      | Add credit or raise the spending limit, then sync.                                                              |
| Asked to reconnect Google                          | The Google token was revoked or expired             | **Settings → Reconnect**                                                                                        |
| "Google is temporarily unavailable…"               | A temporary Google outage                           | Sync again in a few minutes. No reconnect needed.                                                               |

## Disconnecting and deleting

- **Settings → Disconnect** signs you out and keeps all indexed data. Reconnecting the same Google account brings it back.
- **Settings → Danger zone → Delete all data** revokes the app's Google access and deletes everything stored locally: Docs, chunks, embeddings, sync history and the connection. It's refused while a sync is running.
