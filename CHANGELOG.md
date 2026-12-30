# Changelog

## 1.8.3 – 2026-12-30

- Windows on ARM64: installing no longer reports an unsupported architecture; the ARM64 Firefox is installed and run

## 1.8.2 – 2026-12-04

- Updating the bookmarklets brings their code too, so that the tweaks can bring the bookmarklets on your bookmarks toolbar up to date

## 1.8.1 – 2026-12-01

- Updating offers to restart Firefox only when something needs it: not for MyFox alone, nor for tweaks that apply without a restart. A restart put off is remembered and offered again with the next update
- The tweaks' folders are replaced only once the new ones are complete: if that fails (on Windows, a file in use), the old ones stay whole
- Running `myfox` in a folder that has a `myfox` folder of its own no longer runs the code from there

## 1.8.0 – 2026-11-30

- `myfox help --online` shows the detailed help with examples in the terminal, from the wiki: in Russian on a Russian system, else in English. With a command (`myfox help --online profile`), the page about it
- `myfox help <command>` shows the command's flags

## 1.7.7 – 2026-11-27

- Reinstalling no longer needs Firefox closed by hand: tick «Close Firefox for the reinstall and start it again afterwards», or run `myfox reinstall --restart`. Firefox stays open while the new copy downloads and comes back with its windows and tabs

## 1.7.6 – 2026-11-26

- Reinstalling can switch a stable Firefox to Firefox Beta: a checkbox in the reinstall window, or `myfox reinstall --beta`. The profile, the default browser and the file associations stay
- Bookmarklet styling updated from about:myfox is no longer offered again by `myfox refresh`

## 1.7.5 – 2026-11-23

- Importing a profile without its Firefox account keeps the choice of which settings not to sync

## 1.7.4 – 2026-11-20

- Windows: installing with PowerShell (get.ps1) also tries the downloads again over a flaky network

## 1.7.3 – 2026-11-20

- The install form explains its fields: hover over a row in the window, or see the line under the form for the field you're on in the terminal
- Choosing a folder: in the terminal the chooser has a path field to type or paste a path into (Enter goes there); on Windows the folder window has an address bar and a folder field instead of a bare tree
- While the folder window is open the install form waits: it can no longer be started without the folder
- Downloads ride out a flaky network: a failed name lookup, a dropped connection or a server error is tried again a few times, and the Firefox download goes on from where it broke instead of failing. This covers the installer scripts and MyFox-Setup.exe too
- Uninstalling shows its progress while Firefox and the profile are deleted, which takes a while on Windows

## 1.7.2 – 2026-11-19

- Windows: cancelling MyFox-Setup.exe while it downloads stops the download and leaves nothing behind in %LOCALAPPDATA%\myfox

## 1.7.1 – 2026-11-19

- Windows: MyFox-Setup.exe is about 100 KB instead of 7.5 MB: it now uses what Windows itself has to download, check and unpack

## 1.7.0 – 2026-11-19

- Windows: MyFox-Setup.exe installs MyFox without PowerShell – download it from the release and run it. With MyFox installed, it offers to check for updates
- Windows: the install form can put a Firefox shortcut on the desktop and start Firefox once installed (both on by default; uninstalling removes the shortcut)
- Windows: MyFox in Settings > Apps (and Programs and Features) has Modify, which reinstalls Firefox and the tweaks
- `myfox reinstall` downloads the tweaks again too (the version installed), not only Firefox
- Windows: uninstalling started from Settings > Apps or the Start menu no longer leaves MyFox's files behind
- Smaller checkboxes in the dialog windows

## 1.6.0 – 2026-11-18

- Windows: MyFox installs and runs on Windows 10 and 11, for your user only and without administrator rights: `irm https://raw.githubusercontent.com/CustomFF/myfox/master/get.ps1 | iex` in PowerShell. Firefox goes into %LOCALAPPDATA%\myfox together with the Python MyFox runs on; the Start menu gets a MyFox folder with Firefox, Firefox Private Browsing and Update MyFox, and Settings > Apps lists MyFox, which is where it's uninstalled. The `myfox` command works in a new terminal. The dialogs open in a window on x64, in the console on ARM64
- On Windows `myfox command on` makes `firefox` start this Firefox in a terminal and from Win+R
- On Windows, uninstalling also takes away what Firefox registered for itself (its entries in the registry, its own shortcuts and taskbar pin), and it as the default app for the file types Windows lets programs change (links and PDF files are left to Windows)
- Downloads no longer fail on a system missing a root certificate the server needs: Windows is asked to fetch it
- Pinning the profile no longer leaves behind a stray profile Firefox made for its headless run
- Ticking or clearing a checkbox in a dialog window (for example "Also delete the profile" when uninstalling) no longer fails

## 1.5.0 – 2026-11-13

- Choosing the tweaks version: if your Firefox is older than the one the newest tweaks are made for and they misbehave on it, `myfox tweaks use 159` installs the tweaks made for Firefox 159 and keeps them, `myfox refresh` leaves them alone; `myfox tweaks use latest` goes back to the newest. `myfox tweaks` shows what is installed, `myfox tweaks versions` the versions there are and which fit your Firefox
- Tweaks of an older version no longer leave behind the style folders of a newer one in the profile

## 1.4.0 – 2026-10-30

- A new profile can be made, imported and deleted with Firefox open, and a new one opened in a window of its own: `myfox profile new --name NAME --open`. Only switching the profile MyFox opens needs Firefox closed
- `myfox profile rename <ID> <NAME>` renames a profile MyFox created, with Firefox open
- Firefox lists only the profile MyFox opens in its profile manager (`firefox -p`): it rewrites that list while it runs and took back what MyFox had changed there. MyFox's other profiles live outside it, and `myfox refresh` with Firefox closed tidies what was left: duplicate entries, entries of deleted profiles
- An imported copy no longer joins the original's Firefox profile group, where Firefox listed it as the original

## 1.3.4 – 2026-10-30

- The empty «default» profile a Firefox's first start leaves for versions before 67 (never opened, nothing in it) is no longer listed as a profile, in `myfox profile list` or about:myfox. `--all` shows it marked as not a profile

## 1.3.3 – 2026-10-29

- Checking for updates and installing no longer use GitHub's API, which allows only 60 requests an hour per address: a few checks were enough for «rate limit exceeded». MyFox reads the release tags the way git does and downloads the files directly
- The bookmarklet styling is versioned by when it was last built with changes; installs updated to this version get it once more with the new version

## 1.3.2 – 2026-10-29

- about:myfox offers to give a Firefox account back on deleting a profile only when the import moved it there: `myfox profile list --json` tells it (`restore_sync`)

## 1.3.1 – 2026-10-29

- `myfox profile remove` no longer waits for MyFox's Firefox to close: only the profile being removed must not be open. So about:myfox can delete a profile right from the page

## 1.3.0 – 2026-10-29

- Tab completion for `myfox` in bash, zsh and fish: commands with their descriptions, flags and their values, profile IDs for `myfox profile …`
- MyFox sets it up itself: for bash and fish where they look by themselves, for zsh in a folder of your own in `$fpath` (such as `~/.zsh/completions`); without one, `myfox completion zsh` prints the script and `myfox completion --help` says how to add it. Uninstalling takes it away again
- An install updated to this version gets it with the update

## 1.2.4 – 2026-10-28

- `myfox refresh --check` tells what an update would bring, the tweaks, themes, bookmarklets and MyFox itself, without installing anything; `--json` answers in JSON
- about:myfox shows the last check again on every visit, without going online: MyFox keeps it next to Firefox and takes out of it what an update has installed

## 1.2.3 – 2026-10-28

- Another Firefox's profile can be imported from about:myfox, and a MyFox profile made the default there: MyFox closes its Firefox, does the work in a progress window and starts it again with the tabs it had
- `myfox profile import` can move a profile (`--move`: the account goes along, the original leaves its old place and that Firefox's profile list), name the new one (`--name`) and open it once imported (`--open`)
- An imported profile gets the MyFox theme that looks like its own, light or dark, switched on at its first start; the theme the original had would hide most of the tweaks
- The sync choices on import say plainly what they do: «Leave in the original profile», «Move to the copy», «Copy (signed in in both)»

## 1.2.2 – 2026-10-27

- Updates can be installed from about:myfox: `myfox refresh --json` updates without questions and answers in JSON what it updated and whether Firefox has to restart
- The update dialog's «What's new» takes at most twelve lines, in the terminal too; the rest is behind «…and N more», which opens the full list in about:myfox

## 1.2.1 – 2026-10-27

- The MyFox profiles can be seen and handled from about:myfox: `myfox profile list --json` tells when a profile was last opened and whether MyFox created it, `myfox profile apply --json` answers in JSON
- The applications menu entry is described as Mozilla's own: «Fast and private browser», found by «browser», «internet» and «myfox»; a beta install is «Firefox Beta»
- The entry's texts come from MyFox's translations, every language at once, and a Russian translation shows in every Russian locale

## 1.2.0 – 2026-10-26

- Import a profile from another Firefox (the system one, snap, flatpak, or any folder): the install form's «Profile» field or `--import`; a copy becomes the MyFox profile, the original stays. The Firefox account can stay behind, be copied or move into the copy (`--sync`); a profile from a newer Firefox needs a confirmation (`--allow-downgrade`)
- `myfox profile list|new|import|apply|use|remove`: several MyFox profiles, the tweaks applied to a profile made with `firefox -p`, switching which profile MyFox's Firefox opens; without an ID the command asks which one
- `myfox refresh` and `myfox reinstall` update the tweaks in every MyFox profile; `myfox uninstall` handles all of them and moves a Firefox account an import took back into its original profile (`--no-restore-sync` to leave it)
- The install form offers the profiles made with `firefox -p` in MyFox's Firefox and never-opened ones to use as they are
- Reinstall and uninstall notice at once when Firefox is closed while their dialog waits
- Fixed: removing a MyFox profile from Firefox's profile list (for example on uninstall) could hide the profiles listed after it, also another Firefox's

## 1.1.25 – 2026-10-23

- The install form has a «DNS over HTTPS» checkbox (on by default, with the tweaks); unticked, or with `--no-doh`, the tweaks leave DNS over HTTPS off in the new profile

## 1.1.24 – 2026-10-23

- The install no longer leaves the cache of Firefox's throwaway first-run profile and an empty downloads folder behind

## 1.1.23 – 2026-10-23

- The install can be cancelled while it runs: Cancel, Esc, Ctrl+C, closing the window or the terminal; what it has created is removed
- A failed install removes what it has created, so it can be started again right away
- `myfox reinstall` can be cancelled until the new Firefox is swapped in
- While the network doesn't answer, the progress line counts the seconds; after 20 seconds the download stops with an error
- In the install form the shell command's checkbox is «Shell command»

## 1.1.22 – 2026-10-20

- The `firefox` command is called the firefox shell command; in the install form its checkbox is «Shell integration»

## 1.1.21 – 2026-10-20

- «Preferences» in the shortcut's menu opens in the running Firefox instead of a new window
- Links open in the running Firefox even from a terminal whose folder has been deleted

## 1.1.20 – 2026-10-19

- After `myfox refresh` installs a new MyFox, its new parts (such as what about:myfox needs) are in place at once, not only after the next refresh
- Turning the `firefox` command off can leave the `firefox` it replaced aside instead of putting it back
- `myfox` without arguments says what it is and how to restart the browser

## 1.1.19 – 2026-10-19

- Fixes for the `firefox` command switch on the about:myfox page: it always gets an answer it understands, and its notes read cleanly

## 1.1.18 – 2026-10-19

- Groundwork for MyFox settings in the browser: the about:myfox page of the tweaks can find MyFox and turn the `firefox` command on or off

## 1.1.17 – 2026-10-19

- `firefox` on the command line can run this Firefox: a checkbox in the install form, `--firefox-command` for `curl … | sh -s -- -y --firefox-command`, or later `myfox command on` / `off`. A `firefox` already in `~/.local/bin` is kept and put back when it's turned off; MyFox warns when another `firefox` would still be found first

## 1.1.16 – 2026-10-19

- The applications menu shows plain «Firefox», described as «Firefox with the MyFox tweaks»

## 1.1.15 – 2026-10-19

- Tweaks updated while a Firefox update waits for a restart are no longer rolled back by that update

## 1.1.14 – 2026-10-16

- The update window closes itself after the update when «Restart Firefox» is ticked

## 1.1.13 – 2026-10-16

- In the update window, «…and N more» under «What's new» opens the full changelog in Firefox (needs tweaks 159.3 or newer)
- The tweaks and themes come from the renamed repository, CustomFF/myfox-tweaks

## 1.1.12 – 2026-10-16

- `myfox refresh` updates the bookmarklet styling too, when it changes in ddblm, and offers to restart Firefox afterwards
- «Profile Manager» is gone from the shortcut's context menu

## 1.1.11 – 2026-10-14

- Ready for new style folders in the tweaks (such as author style sheets for web pages): they reach the profile with the tweaks update

## 1.1.10 – 2026-10-09

- `myfox refresh` updates the themes too, when a new themes release comes out, and offers to restart Firefox afterwards
- Themes that haven't changed are no longer downloaded again with every tweaks update or reinstall

## 1.1.9 – 2026-10-08

- `myfox refresh` keeps the shortcut up to date: new context-menu items, such as «Restart», arrive with the update, no reinstall needed

## 1.1.8 – 2026-10-08

- The shortcut's context menu has «Restart»: Firefox restarts with its windows and tabs back (needs tweaks 158.1 or newer; an existing install gets it after `myfox reinstall`)

## 1.1.7 – 2026-10-08

- After the tweaks are updated, `myfox refresh` offers to restart a running Firefox so they apply right away, with all windows and tabs restored (needs tweaks 158.1 or newer already running)

## 1.1.6 – 2026-10-08

- No more pause after downloading Firefox: it is unpacked in a single pass, and the progress bar moves right away
- On KDE Plasma a new or removed shortcut is picked up at once

## 1.1.5 – 2026-10-08

- In the terminal interface the focused field, checkbox or list row is highlighted like a focused button, so it's clear where the keyboard is
- Downloading Firefox no longer shows megabytes: the progress bar is enough
- Running the install command from a folder that has a `myfox` folder in it no longer runs that code instead of the downloaded MyFox

## 1.1.4 – 2026-10-08

- After a successful install the window closes by itself, and the terminal shows a summary: what was installed, where, and how to launch it

## 1.1.3 – 2026-10-07

- The reinstall window shows a beta Firefox version whole (158.0b4, not 4)

## 1.1.2 – 2026-10-07

- Installing on aarch64 works: it asked Mozilla for a download that doesn't exist
- Uninstalling no longer leaves an empty state file behind

## 1.1.1 – 2026-10-07

- Uninstalling with "also delete the profile" now also deletes a profile installed without the tweaks
- The `-v` option is gone: it did nothing

## 1.1.0 – 2026-10-07

- `myfox reinstall` and `myfox uninstall` open the same window as the update, in the terminal or with `--gui`: what will happen, then progress
- Uninstalling can delete the profile too (bookmarks, history, passwords): a checkbox, off by default, or `--remove-profile`; otherwise the profile stays on disk
- Reinstalling replaces Firefox only once the new copy is fully downloaded; a failed download leaves the current one working
- Both refuse to run while Firefox from this install is open
- Without a terminal nothing is asked any more: MyFox shows what it would do and the command to run with `-y`
- In the terminal interface, keys pressed quickly (a held arrow key) are no longer lost

## 1.0.2 – 2026-10-07

- The graphical window no longer hangs where OpenGL can't use the graphics card: it falls back to software rendering, or the install carries on in the terminal
- The interface language follows LANGUAGE / LC_ALL / LC_MESSAGES / LANG even when the system lacks that locale
- Tying the MyFox profile to Firefox no longer depends on the graphical session
- Versions in the update progress no longer show the "core-" tag prefix

## 1.0.1 – 2026-10-07

- After the install, a note in the terminal when the MyFox profile couldn't be tied to Firefox (Firefox didn't start); `myfox reinstall` now ties it
- No more Python warning about unpacking archives on Python 3.13

## 1.0.0 – 2026-10-07

- The installer and updater are rewritten in Python and need nothing beyond python3 and curl
- One install window, in the terminal or graphical (--gui), with a language search, theme and profile choice
- Firefox goes into ~/.local/share/myfox/firefox, next to MyFox itself
- The tweaks are downloaded from their own releases and updated on their own
- `myfox refresh` checks for updates first and shows what's new before updating
- "Update MyFox" in the Firefox shortcut's context menu
- In a KDE Plasma session the Plasma Integration add-on is installed, with a hint when the system package is missing
