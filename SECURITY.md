# Security

## Reporting a problem

Report it in private. Either way works:

- On GitHub, open the repository's **Security** tab and choose **Report a vulnerability**.
- Or write to [hello@whystrohm.com](mailto:hello@whystrohm.com) with "Shotkit security" in
  the subject.

Please do not open a public issue for a security problem. Say what you found, how to
reproduce it and which version you ran (`sk doctor` prints it). You will get a reply
within three working days.

## Supported versions

The latest release is the supported version. A fix lands on `main` first and is listed in
[CHANGELOG.md](CHANGELOG.md) under its version.

## How the repository is kept

- Every change to `main` goes through a pull request, and the checks in
  `tools/check.sh` must pass before it merges.
- GitHub secret scanning and push protection are on. `tools/validate_no_secrets.py`
  runs the same kind of check in CI and on your own machine.
- The workflow has read-only access, uses no secrets and pins each action to a commit.
  Dependabot proposes updates to those pins.
- GitHub code scanning reads the Python tools and the workflow.

## What Shotkit touches

- **Plugin and CLI.** The installer writes to `~/.claude/` or `./.claude/`.
  Board and export tools use the run folder you pass to them. The board, the
  preview, the stills and designed frames can load Google Fonts. `--no-web-fonts`
  on `sk board`, `sk preview`, `sk export` and `sk design` turns that off, on the
  live board too.
- **Live board.** `sk board --serve` listens on `127.0.0.1`. It answers only a
  request addressed to `127.0.0.1` or `localhost` on its own port, so a tunnel or
  a forward under another name or port is refused. It takes an edit from its own
  page or from a program on your computer, and refuses one from another website.
  Hidden files such as `.env` are never served. Any other page in the run folder
  is served sandboxed, so it cannot edit the run.
- **Run folders from someone else.** A plan, a media list or a card file can name
  paths. A brand lock or a listed frame that is not a plain path inside the run
  folder is treated as missing. A file that is a link out of the folder is not
  embedded in a portable page and not uploaded to start a clip. Only photos and
  clips are copied from `media.json`, but that list can name a photo or a clip
  anywhere on your computer; that is how your own footage is used. The tools
  still read file sizes and hashes of files a run names. Open a run folder from a
  stranger with the same care as any project you did not write.
- **Headless browser.** Stills and designed frames are drawn by Chrome, Edge, Brave
  or Chromium on your computer. If the browser will not start with its sandbox, as in
  some containers, the tools try once more without it.
- **Canvas.** Canvas ships separately from this repository; only its launcher,
  `tools/workspace.py`, is here. The workspace listens on `127.0.0.1`. It reads
  source runs in place and stores edits and exports locally. Use `--isolated` to
  open the public examples in a separate profile with local rules.
- **Connected providers.** Claude Code receives material it reads when it
  plans or reviews. With Claude enabled in Canvas, Home chat sends the request
  and relevant project context. `sk generate --yes` sends an approved
  generation request to fal.ai, at most 20 a run unless you raise `--max-jobs`.
- **MCP.** A client you connect can read and change workspace state through
  the local API. Connect it only to a workspace whose contents it may use.

## Keys

Shotkit ships with no keys. The generation CLI reads your fal.ai key from
the environment or a git-ignored `.env` file. Canvas checks your Claude Console
key and stores it in macOS Keychain.

- Never commit a key. `tools/validate_no_secrets.py` runs in CI and fails the build if
  one is found.
- Revoke any exposed key with its provider and issue a replacement.
