# VHS demo — type the command, then play, like:
# https://github.com/charmbracelet/vhs/blob/main/examples/neofetch/neofetch.tape
#
#   vhs demo.tape

Require cargo

Set Shell bash
Set FontFamily "DejaVu Sans Mono"
Set FontSize 22
Set LetterSpacing 0
Set LineHeight 1.0
Set Width 1000
Set Height 880
Set Padding 20
Set Margin 24
Set MarginFill "#11111b"
Set BorderRadius 8
Set WindowBar Colorful
Set WindowBarSize 30
Set Theme "Catppuccin Mocha"
Set Framerate 30
Set CursorBlink true
Set TypingSpeed 75ms
# Start the loop at the beginning so the typed command is visible.

Output demo.gif

Env TERM "xterm-256color"
Env COLORTERM "truecolor"
Env TETRIS_SEED "2026"
Env CARGO_TARGET_DIR "./target"
Env NO_COLOR ""

# Compile off-camera so the recording can type a short launch command.
Hide
Type "cargo build --release"
Enter
Wait+Screen@90s /Finished/
Type "clear"
Enter
Show

Sleep 800ms
Type "./target/release/tetris-tui"
Sleep 500ms
Enter
Wait+Screen@20s /TETRIS/
Sleep 2s

Left@200ms 2
Sleep 400ms
Space
Sleep 900ms

Up
Sleep 300ms
Right@200ms 2
Sleep 300ms
Space
Sleep 900ms

Type "c"
Sleep 1s

Type "z"
Sleep 300ms
Left
Sleep 300ms
Space
Sleep 900ms

Down@150ms 3
Sleep 350ms
Space
Sleep 900ms

Up@250ms 2
Sleep 300ms
Right
Sleep 300ms
Space
Sleep 1.2s

Screenshot showcase.png

Type "p"
Sleep 2s
Type "p"
Sleep 1s

Type "q"
Sleep 1.5s
