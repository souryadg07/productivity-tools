# sync-profiles reference

How to make the changes on each surface. Read the section you need.

## GitHub

- **Repos and identity:** personal repos are in `%USERPROFILE%\Desktop\SouryaRepos\<repo>`. An `includeIf` in `~/.gitconfig` makes git there use the Gmail identity and the souryadg07 login, through Git Credential Manager. Before committing, check that `git config user.email` shows the Gmail address.
- **gh account:** `gh` uses its own active account, which is the work account by default.
  - Before running gh: `gh auth switch -h github.com -u souryadg07`
  - Afterwards, always switch back: `gh auth switch -h github.com -u <work account>` (`gh auth status` lists the account names)
- **Profile README:** repo `souryadg07/souryadg07`, branch `main`, file `README.md`. It's cloned locally in the `souryadg07` folder.
- **Description:**
  ```
  gh repo edit souryadg07/<repo> --description "..."
  ```
- **Topics** (this replaces the whole list):
  ```
  gh api -X PUT repos/souryadg07/<repo>/topics -f 'names[]=fpga' -f 'names[]=dma'
  ```
- **New repos:** GitHub may set the default branch to `master`. Fix it with:
  ```
  gh api -X PATCH repos/souryadg07/<repo> -f default_branch=main
  ```
- **No API exists for these,** so tell the user where to click:
  - Pins: Profile → Customize your pins
  - Social-preview image: Repo → Settings → General → Social preview

## jobhunt

- Call `get_profile` before any change.
- **`update_profile` replaces these sections whole:** experience, projects, achievements, skills, publications, education. Always send the complete section and keep the existing ids.
- **Merged field by field:** basics and target.
- Projects have a `link` field for the repo URL.

## Resume

- **Source:** `%USERPROFILE%\Documents\Resume\resume.html` (A4, two pages). Edit the HTML, then render it:
  ```
  "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe" --headless=new --disable-gpu --no-pdf-header-footer --print-to-pdf="%USERPROFILE%\Documents\Resume\Sourya_Dasgupta_Resume.pdf" "file:///%USERPROFILE%/Documents/Resume/resume.html"
  ```
- Read the PDF back and keep it to two pages.
- Tell the user to upload it again under LinkedIn → Settings → Data privacy → Job application settings. Don't put it in Featured.

## LinkedIn

- **Getting the tools:** you need the Claude in Chrome tools (`mcp__claude-in-chrome__*`). They load only in a terminal session started with `claude --chrome`. The VS Code panel doesn't load them.
  - If `claude` isn't on the PATH, run the `claude.exe` from the newest `%USERPROFILE%\.vscode\extensions\anthropic.claude-code-*\resources\native-binary\` folder with `--chrome`.
- **Before the first edit,** check that Settings → Visibility → "Share profile updates" (it may say "Share key profile updates") is Off.
- **Never click** Post, Start a post, Share, Premium or Reactivate.
- **File uploads,** such as thumbnails:
  1. Add the folder to the session: `/add-dir <folder>`
  2. If the upload still refuses, copy the file into the session's scratch folder and upload from there.
- **Without Chrome:** write `%USERPROFILE%\Documents\linkedin_update_<YYYY-MM-DD>.md` instead. Give the exact text for each section, in the order LinkedIn's edit screens appear.

## Featured thumbnails

- **Style:** 1280×640 HTML cards in `%USERPROFILE%\Documents\linkedin_assets\`. Copy the style of `foc_thumbnail.html` and `systolic_thumbnail.html`.
- **Content:** only numbers from the repo.
- **Render:**
  ```
  "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe" --headless=new --disable-gpu --hide-scrollbars --force-device-scale-factor=1 --window-size=1280,640 --screenshot=<out.png> "file:///<path to html>"
  ```
- Read the PNG back to check the layout.

## Pitfalls

- **Windows PowerShell 5.1 `Get-Content` and `Set-Content` garble UTF-8 characters** such as × · µ. Edit files with the Edit tool or Python, never PowerShell.
- **Text piped into `git credential approve` from PowerShell gets a BOM and is rejected.** Use bash `printf` instead.
