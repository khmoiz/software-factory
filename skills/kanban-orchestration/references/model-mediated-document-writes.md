# Bulk writes to the owner's external document through model one-shots

Use this when the owner asks for records to be written to a spreadsheet or document through a model one-shot (for example the Claude Code CLI with a connector), and no script has direct access. The model must emit every character, so it costs output tokens and it can change the text.

## 1. Size and permission

- Count the pending rows and their total characters with a script. Convert that to a number of one-shots and a rough cost. Give the owner the number before the first write.
- Run a bounded first tranche (about 5 batches). Report the cost for each batch and for each row. Continue with the full set only on the owner's word, and name the model-free paths again (a file import, a script with the service's API).
- The sync and the agent cards use the same account limit. Say so.

## 2. Read-only probe

One one-shot, no write: the first empty row, the exact id in the row before it, each non-empty row below it, and the header cell of any new column.

- Take the anchor id (the id in the last data row) from this probe. Do not take it from the local list of synced ids: the order of that list is not the order of the rows. A wrong anchor makes the first write one-shot stop, which is safe but uses one call.
- A tool can report the grid size as the last row. Ask for the first empty cell in the key column.

## 3. The batch script selects and addresses; the model only copies

- A script selects each batch: only records with a final verdict, no rejected record, no flagged or suspected duplicate (rows of the document cannot be deleted). Best records first.
- The script writes only those rows to a batch file. The one-shot reads that file with one allowed command. A command that prints the whole pending set is too large for it. Set `BASH_MAX_OUTPUT_LENGTH` high enough for one batch, and limit a batch by characters (about 70,000) and by rows (about 8).
- The prompt gives the exact target range. Step 1 of the prompt: read the anchor cell and the target cells; if the anchor is not the expected id or a target cell is not empty, write nothing and report it.
- Allow only the connector and that one read command. Ask for a fixed final line (range written, row count, errors).

## 4. Check each batch against the complete text

- A second one-shot reads the rows back. A script compares them with the local record.
- Compare the complete long-text cell, not only its first and last characters. The writing model can replace a word in the middle of a description, and a check of the ends passes that row.
- Tell the read-back one-shot to read at most 2 rows in one call. A response with many long cells does not fit; the tool then saves it to a file that the one-shot cannot open, and the answer is not parseable.
- The read-back is also a model transcription. Two transcriptions that agree with the local record are strong evidence, not proof. Say this to the owner.

## 5. Outcomes for each row

- All cells equal: mark the row as synced.
- Only the long-text cell differs: write the row number, the id and the position of the first difference to a `needs_fix` file. Do not mark the row. The selection step must leave out each id in that file, or the row is appended a second time. The run continues. Repair these rows later with a one-shot that rewrites that one cell at its exact address, then check again.
- A different key or short cell, a missing row, or an answer that does not parse: stop the run with no more writes. Check those rows by hand before a restart.
- Stop also when the count of long-text differences passes a limit (about 25): the route is then not reliable enough.

## 6. Restart after a stop

- Rows that were written and not checked: run the check alone for that range first (the script takes the id list of that batch), then continue from the next empty row with the last id of that batch as the anchor.
- Run the loop in the background with notify, and write its output to a log file. Read the last result lines of the log, not the whole log.

## 7. Report

Rows written and checked, rows in `needs_fix`, the next empty row, the cost for each batch, and which earlier rows were checked with a weaker method and are not yet checked again. Cells that changed locally after their row was written (a backfilled field) are a separate, costed step.
