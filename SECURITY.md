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

The supported version is the one on `main`. Its number is in `VERSION`, and each change
is listed in [CHANGELOG.md](CHANGELOG.md) under that number. The plugin and `install.sh`
install from `main`. Canvas is a separate download on the Releases page.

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
  A hidden file such as `.env` is never served. Any other page in the run folder
  is served sandboxed, so it cannot edit the run. The board and its preview run only
  their own scripts, and no other site can show them or a picture from the run. A
  request is compared with the names in the run folder and is never made into a path.
- **Python files in a project.** `sk` does not look for Python modules in the folder you
  run it from, so a file such as `yaml.py` in a project is never run.
- **Which files belong to a run.** The tools use a picture, a clip, a prompt file,
  a lock picture or a brand lock only when it is a real file inside the run
  folder, with no hidden part in its path, and not reached through a link that
  leaves the folder. A plan names such a file by a plain relative path. Anything
  else is treated as missing. To keep a run on another disk, link the whole run
  folder, not a folder or a file inside it.
- **Where the tools write.** Inside the run folder, and nowhere else through a link
  in it: a folder that is a link out stops the tool, and a link under the name of a
  file it makes is replaced by the file. A page you send elsewhere with `--out`
  goes where you say.
- **Run folders from someone else.** The rule above is what keeps a stranger's
  folder from getting your files into a board, a preview, a deck or an upload.
  Two things it does not cover: `media.json` can name a photo or a clip anywhere
  on your computer, because that is how your own footage is used, and
  `sk media place` copies it in after checking that it really is one; and
  `sk generate` reads a `.env` from the run folder, so a key that came with the
  folder would be used. `sk generate` says where the key came from before it
  sends anything. Open a run folder from a stranger with the same care as any
  project you did not write.
- **Headless browser.** Stills and designed frames are drawn by Chrome, Edge, Brave
  or Chromium on your computer, inside the browser's own sandbox. The tools never turn
  it off. Some containers cannot run it. There, set `SHOTKIT_NO_SANDBOX=1` yourself.
- **ffmpeg.** It is handed a picture or a clip only when the first bytes of the file say
  it is one, by its full path, and held to picture and clip formats. A list of other
  files or addresses under a clip's name is not opened.
- **Python packages.** The validators need `pyyaml` and `jsonschema`. `sk setup` puts them
  in a private environment from `tools/requirements.txt`, at exact versions and checked
  against their fingerprints. The board, the exports and `sk generate` use Python alone.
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

Shotkit ships with no keys. The generation CLI reads your fal.ai key from the
`FAL_KEY` environment variable, or from a `.env` file in the run folder, the folder
above it, the folder you run it from or the tools folder, in that order. Keep that
file out of git. Canvas checks your Claude Console
key and stores it in macOS Keychain.

- Never commit a key. `tools/validate_no_secrets.py` runs in CI and fails the build if
  one is found.
- Revoke any exposed key with its provider and issue a replacement.
