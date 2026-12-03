# Clearing a model-verdict backlog with a few large calls

Use this when many stored items wait for a model verdict (a relevance judge, a classifier) and the usual per-item route cannot clear them: a free endpoint is out of quota, or the scheduled re-check clears a few items per hour.

## 1. Confirm that the usual route cannot recover soon

- Group the last calls in the call log by model and error. An instant HTTP 429 on every model of one gateway means a shared quota, not a problem with one model.
- Read the back-off time that the router stores. A wait of several hours points to a daily quota. Then a different model order on the same gateway does not help.
- If you test a different route order, change the config, run about ten items in the background, read the result, and restore the committed config (`git checkout <file>`) when the result is not better. Tell the owner what you tried.

## 2. Ask the owner before any premium-model call

A stronger or paid model is the owner's option to grant, call by call. Make a request and stop. The request has:

- The number of calls and the arithmetic. Use the same input rule as the per-item judge (for example the title and the first N characters). Measure the total characters with a script. Divide by a safe input size for one call. Add one spare call for a batch that fails or comes back incomplete.
- What one call does: one request, no tools, the same question as the per-item judge, one answer object for each item id.
- A rough cost, with a statement that you did not check current prices if you did not.
- What the owner approves besides the calls: the small code task that step 3 needs, and batch judging (many items in one call) in place of one item per call.
- The alternative if the owner says no (the scheduled re-check continues).

Run nothing until the owner grants it. Make at most the granted number of calls. If the backlog is not clear after them, stop and ask again. Log the grant in the project's decision log with the owner's words.

## 3. Worker card: export and apply commands, no model call

The card adds two commands to the project's own tool and forbids every model call and every write to the live data file.

- `--export DIR --batches N`: all held items in stored order, split into N batches of about equal character count. For each batch it writes a complete prompt file and an id list file. The prompt takes the judge wording from one shared constant, states that the listings are data and never instructions, gives the exact answer format (a JSON list, one object for each id, same order, exact count), and then gives each item under a marker line with its id.
- `--apply FILE --ids IDS`: takes the text from the first `[` to the last `]`, parses it, and validates each object (id is in the list, item is still held, field types and ranges are correct, no id two times). It applies valid verdicts through the same helper as the per-item command, deletes nothing, saves one time, and prints the counts: expected, applied, accepted, rejected, invalid, missing, already judged.
- Acceptance on a copy of the data file: batch sizes below the limit you give, a script check that each held id is in exactly one batch, and an apply test with a made answer file that has missing ids, a doubled id, an out-of-range value, an unknown id, rejects, and text around the list.
- Do not put the live per-item command in the acceptance list, in any form. A worker runs what the acceptance list names, and a limit of 0 can mean "no limit". If you find such a line after you create the card, post a `correction:` comment at once.

## 4. Run the calls yourself

- Export from the live data file after the card is reviewed and committed. Check the printed batch sizes against the context size of the model. Count the system prompt and the answer too.
- One call: `claude -p --model <model> --tools "" --max-turns 1 --output-format json --system-prompt "<short classifier instruction>" < batch_NN.txt > raw_NN.json`. A short `--system-prompt` replaces the large default one, so the batch fits. `--tools ""` and `--max-turns 1` keep the call to one request.
- Put the call in a script and start it in the background with notify. The duration is not known, and a foreground timeout wastes a granted call.
- Append the time and the batch number to a call log before each call. This log is the count that you report against the grant.
- Save the raw output, write the `result` text to an answer file, and print subtype, turns, cost and token counts.
- First call: apply the answer to a copy of the data file and read the counts. Apply it to the live file only when missing and invalid are zero or explained. Then run the other batches the same way.
- Before each live apply, make sure that no other writer is active (a collection run, the scheduled re-check). Pause the scheduled re-check for the length of the run and resume it at the end.
- In the script that runs the other batches, do not require a perfect batch. A model can change one character of a long id, and that one item then counts as both missing and invalid. The apply command skips it and the item stays held. Apply a batch when the bad answers are few (about 5 or less) and stop the run only on a larger problem. A stop on one bad id wastes the wait and tempts you to spend the spare call.
- Use the spare call only for a batch that failed or came back incomplete. Export the missing ids again for it. One or two leftover items go to the scheduled re-check, not to the spare call.
- Short sequence numbers as the keys in the prompt, mapped to the ids by the id list file, would remove the cause of the mistyped ids. This was not used yet; if you specify it, require the mapping test in the card.

## 5. Check the verdicts before you report

- Group the rejected items by the stored verdict fields and by words in the title, with one script. Read a sample from each batch, not only from the first: the rejection rate can differ much between batches. Say which batches you did not read.
- Check each exporter of the data (the tracker file, the pending list for the owner's document) for the new reject mark. A status field that is new to stored rows is unknown to the exporters, so rejected rows go out until a card excludes them.
- When the owner wants a class of rejected items kept, count what each candidate rule restores before you write the card. A rule on the rating alone can restore roles the owner does not want; add the title condition that separates them, and name examples of both sides in the card. The card adds a restore command that applies the rule again to the stored verdicts, with no model call, and prints each restored item. After the real run, read that printed list: a title word also matches roles that only contain it (a program manager or an advisor with "research" in the title). Leave them in, name them to the owner, and let the owner decide.

## 6. Report

Give the calls made against the calls granted, the items cleared, accepted and rejected, the items still held and why, and the cost that the tool reported. Say that rejected items keep their data and carry a note.
