# Gap review of a system that is partly built

Use when the owner asks what the plan never specified, or asks for diagrams to find gaps. The aim is a short list of decisions, not a redesign.

## Procedure
1. **Draw first, cheaply.** Hand the diagrams to subagents with a fact brief you write (see the `archify` skill): one architecture diagram of the whole system with planned parts marked, and the life of the main record as small lifecycle diagrams split by the store that holds each state. Label a rule that does not exist as "not defined".
2. **Write the gap list yourself while they draw.** Walk the categories below against the plan and the board.
3. **Check a few in the code before you report** (one `grep` each: which model route a command calls, whether writes are atomic, whether a check exists). Say which items you verified and which come from the plan only.
4. **Each item has three parts:** what is not specified, why it costs something, and one recommendation.
5. **Put the list in a file in the repo** (no private data in it) and give the owner the top items in chat, most consequential first.
6. **Create no cards until the owner decides.** The exception is a gap that is already causing harm (private data leaving the machine, a live risk to data): place a hold on the cards that would repeat it, in the same turn, and tell the owner what you held.

## Scoping a next phase with several review skills

When the owner names skills for a phase scope (diagram, design, process, adversarial), chain them so each output feeds the next, and give each subagent a different lens (identical briefs give correlated findings):

1. **Draft** the scope yourself as slices, each useful alone, with the rule changes and risk per slice and the owner decisions it needs.
2. **Two opposed critics first** (`delegate_task`, `option: "opus"` on both): one argues risk (legal, site terms, bans, privacy, a wrong action under the owner's name), one argues speed (fastest safe path to the first real result, what to measure, a kill rule). Record a decision table in the draft.
3. **Three lens subagents in parallel**, each told which skill to load and which files it may read:
   - `archify` architecture of the slices with trust boundaries, returning a numbered gap list (missing component, data flow, owner of a state, failure path, boundary control);
   - `impeccable` UI spec for the new screens against the design specification, then `unslop` as an audit of that spec;
   - `sdlc-review` lens on process: card breakdown, parallel-safe sets by file, acceptance criteria a reviewer can run, gates between slices, and the board habits that failed before.
4. **Merge** the three outputs into the scope file, then one `adversarial-review` subagent on the merged file. Apply every FALSE and GAP fix in the file itself.
   - **Owner decisions keep arriving while you scope.** Record each one in the decision table with its date, and write its guards next to it (a new capability such as automated sign-up or unattended submit gets a cap, a stop switch, a stop on captcha, a record written before the action, and a named risk the owner accepts).
   - **After those additions, run one dissenter subagent on Opus** with two jobs: list each earlier fix and confirm it landed, then attack only the parts added since (false claims about existing code, conflicts with the project's hard rules such as stored cookies, unbuildable steps, rules that contradict each other), and name the single weakest assumption. Fix its findings in the file; the weakest assumption usually becomes a measured pilot step before scale-up.
   - **Count before you argue a cost to the owner.** One tally from the data (items per platform, how many need an account, how many distinct sites) often turns a feared manual step into a small one-time task.
5. **Cards** from the merged file (`document-to-action-items` keeps each card tied to its source line); open owner decisions go into one `grill-me` sitting, not a stream of questions.
6. **Final review by the strongest model with the same skills,** as a card on a reviewer profile for that model, released by the time gate or the owner's rule for that model.

Cards for slices that need no rule change and no owner decision can start before the review chain ends: the owner wants motion while the rest is scoped.

## Tracing a built system against its plan before closing
When the owner requires that the build is checked against the discovery documents and diagrams before the tracking cards close:
- **One review card, not you.** A reviewer-tier profile writes one note; a reviewer one tier up re-checks a sample (at least 10 rows, and every row for retries/escalation and gates). Link it as a parent of the core tracking card so that card cannot close first.
- **Name the exact inputs** in the body: plan sections by number, the trace file, and the candidate JSON of each diagram view (the machine-readable source, not the HTML).
- **One row per requirement and per diagram node and edge:** source id, the requirement in one line, `file:function` plus the test that proves it, status MET / PARTIAL / MISSING / OUT OF SCOPE (with the plan's reason). A row is MET only with a test or a command result; a requirement met only by a manual orchestrator step is PARTIAL.
- **The missing and partial list goes at the top,** one proposed fix each. The worker proposes; you create the fix cards.

## Categories that plans skip because they look simple
- **Who can see private data.** "Use the cheapest model" can mean a free gateway to unknown providers. Name the provider allowed for personal data and the one for public data.
- **One record, several status stores.** A pipeline file, an application state file and the owner's own spreadsheet columns can each hold a status. Decide which one holds the owner's decision, and whether the others become read-only exports.
- **What happened to the record outside the system.** An external item can close, expire or change after it was collected. Decide where the check runs before money is spent on it.
- **Which version went out.** When output is sent to someone, mark that version as sent (number, file hash, date) and make it unchangeable; later measurement depends on it.
- **Who runs the long job.** A "queue with stop and resume" needs an owner process, a state file, a stop signal, and steps that are safe to repeat.
- **Cost and limit of the long job.** Count the model calls per item, measure the first few, and make the job obey the same usage guard as the agents.
- **Two writers on one file.** An app, a queue and agents writing the same JSON need an atomic write and a lock.
- **Backup of data that is kept out of git on purpose.**
- **One thing described in two places** (a hand-written profile and a generated one). Generate one from the other.
- **Inputs the next phase will need** and that the current phase can collect now for almost nothing (standard answers, limits, a field for a future category).
- **Versions:** a schema number in each store, and the prompt or rule version in each telemetry row, or results cannot be compared after a change.
- **What a change invalidates.** When a source fact changes, say which outputs are marked stale, and that nothing regenerates without a request.
- **Health of the part the owner does not look at.** Show in the main interface that collection stopped.
- **Recording outcomes by hand** until the automated path exists.
- **Answers with legal weight** (work authorization, sponsorship, relocation, salary): stored owner answers only, never generated by a model.
- **Acting twice.** A duplicate action under the owner's name (a second application to the same company and role) needs a block written before the action, not a record after it.
