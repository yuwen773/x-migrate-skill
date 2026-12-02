# x-migrate demo tape (vhs)
#
#   vhs examples/demo.tape
#
# Records the same real output the README GIF shows: the export hook reading
# a recorded payload, then the CLI picking the pending accounts out of a
# synthetic ledger. No account, no browser, no network.
#
# `bash examples/record-demo.sh` prints the whole demo in one go, so the
# tape only has to type that one command.
#
# The committed GIF was rendered on a machine without vhs, by
# `python examples/record-demo-gif.py`, which types out exactly the same
# `examples/demo-output.txt`. Both routes show the same bytes of text.

Output examples/demo.gif
Set Shell "bash"
Set FontFamily "Cascadia Mono"
Set FontSize 16
Set Width 1000
Set Height 560
Set TypingSpeed 0.05
Set PlaybackSpeed 1.0

Type "bash examples/record-demo.sh"
Enter
Sleep 8
