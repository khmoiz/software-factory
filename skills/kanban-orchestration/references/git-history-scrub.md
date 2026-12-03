# Scrubbing private names from git history (build and verify a clean copy)

Use when the owner wants real names (employers, schools, own name, city) out of a repo's history. Build, verify and publish below were all run end to end; build and verify also passed an Opus adversarial review.

## Order
1. **Clean HEAD first, on a normal card.** Replace names in tracked files, move file names that carry a name into an ignored setting, `git rm --cached` files that should leave git (and append them to `.gitignore`), widen the name-guard test to every tracked text file except data paths. Commit it after review.
2. **Freeze the shared folder.** Pause every cron that commits or writes data in that folder (`cronjob_manage` pause; the response has `paused_at`, quote that time). Confirm no card is running and nothing is staged.
3. **Backup.** `git clone --mirror <repo> <backup-dir>/git-mirror-<stamp>.git` and `git -C <repo> bundle create <backup-dir>/<name>-<stamp>.bundle --all`, then `git bundle verify`. Keep backups outside the repo.
4. **Rewrite a fresh clone, never the working folder.** `git clone --no-local <repo> <scratch>/rewrite`. A replace script reads the names at run time from the ignored private store (never writes them to a file), maps each to a fixed invented name as whole words, any case, keeps ALL-CAPS, and skips data paths. A name inside another word (a user name in URLs) must stay. Run `git filter-branch --tree-filter '<script>' --index-filter 'git rm -q --cached --ignore-unmatch <file>' -- --all` in one pass (built in, no install). Author and committer stay unless the owner says otherwise.
   - **Before adding a term, grep the code for it.** A term that code uses as a value (a city in a job-search location list, a search URL, a dedupe key) is configuration, not private data: replacing it breaks the program, and tests still pass because their fixtures change the same way. Leave such a term out, and tell the owner why (it is public in the data anyway).
   - **Derived folders count as code for the name scan.** A generated graph or cache built from the source (for example `tools/graphify-out/`) holds the same strings; include it in the replace and the scan even when it is treated as data elsewhere.
5. **Verify in the copy and paste each result (counts and file names only):**
   - 0 hits for every name in every blob of every commit outside data paths, and in commit messages.
   - The removed file is in no commit.
   - Commit count equal to the original.
   - `git diff <old HEAD> <new HEAD> --stat` lists only the expected files, and data blob hashes are equal.
   - Author and committer lists equal (`git log --format='%an|%ae|%cn|%ce' | sort -u`).
   - All suites pass in the copy (symlink the project venv and `node_modules`).
   - A map of old to new commit ids, matched by commit time and subject, one row per commit.
   - `git diff <old HEAD> <new HEAD> -- <each file that uses a kept term as a value>` is empty.
   - Make the publish artifact a heads-only bundle (`git -C <copy> bundle create <file> main`, then `git bundle verify`): the copy's `refs/original` and reflog still hold the old names.
6. **Commits made after the clone: replay them, do not re-run the rewrite.** In a fresh clone of the rewritten copy run `git -C <repo> format-patch -o <scratch>/patches <old base>..HEAD`, then `git -C <clone> am --3way <absolute path>/patches/*.patch` (a relative glob resolves against the shell's folder, not the `-C` folder). It applies cleanly when the new commits do not touch replaced lines. Run each new commit through the pre-commit private-data check first, then run the full name scan on the clone again, and check that `git diff --stat <old HEAD> <new HEAD>` still lists only the rewritten files.

## Publish (proven)
1. Backups first: a bundle of the local repo (`git -C <repo> bundle create <dir>/pre-switch-<stamp>.bundle --all`; `bundle verify` needs `-C <repo>`) and `git clone --mirror` of the GitHub repo.
2. Check the old repo has no issues, pull requests, webhooks or other collaborators to lose. Then `gh repo rename <name>-old -R <owner>/<name> --yes` and `gh repo create <owner>/<name> --private`. The remote URL stays the same, so local remotes and push scripts need no change.
3. Push `main` from the replayed clone (its `.git` has no `refs/original`). A first push of about 50 MB can end with `send-pack: unexpected disconnect`; retry with `git -c http.postBuffer=524288000 push <url> HEAD:refs/heads/main`.
4. Verify on GitHub, not locally: clone the new repo fresh and run the name scan on it (0 hits, no removed file in any commit).
5. **Switch the working folder without touching running workers' files.** `git fetch origin`, then `git diff --name-only HEAD origin/main` must list only the rewritten files, and `git diff --quiet -- <those files>` must show no local edits on them. Then `git reset --soft origin/main` and `git checkout origin/main -- <those files>`. Uncommitted work of a running card stays as it is; no stash, no freeze of the workers needed. Confirm `git status -sb` shows `main...origin/main` level and the index is clean before a data cron commits.
6. Resume the crons, append the old-to-new id pairs of the replayed commits to the map, tell the other session, and tell the owner that the old repo and the local `.git` objects still hold the names until the owner deletes `<name>-old`.
