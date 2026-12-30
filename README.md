# Blorp

A toothy soap bubble that floats on the desktop, notices what you are doing, and
says something about it: about 80% nonsense, 20% useful.

    ./run.sh

Click it to pop it (5-minute snooze). Drag to move it. Right-click it, or use 🫧
in the menu bar, to make it talk, float around, wake it, mute it, turn text
bubbles on or off, see what it sees, or quit.

It stays hidden until it has something to say, or until it feels like a float:
every 8 to 20 minutes it silently drifts around the screen for 45 seconds, then
fades away. To keep it on screen all the time, set `rest_on_screen: true` in
`config.yaml`.

Press ⌘B in any app to make it do something: usually a remark, sometimes a float.
While it is running, ⌘B no longer means bold; change `hotkey` in `config.yaml` if
you miss that.

Sometimes it hunts the mouse pointer instead. It only pretends to eat it: the real
pointer never moves or disappears, and clicks pass straight through the bubble. To
pop it mid-chase, use the menu bar.

Now and then it bursts into a crowd of little bubbles, then pulls itself together.
Click the little ones to pop them. Clicking the one with the speech balloon pops
them all and snoozes.

It also licks the screen. The smears are only a picture on top, so you can click
through them. Rub them with the pointer to wipe them off, choose Wipe the screen
clean in the menu, or wait for them to fade.

Now and then he slides in wearing a dreadful disguise and does an impression. Click
him to knock the disguise off. Click again to pop him.

## Playing with him

- **Feed him:** drag a file onto him. When you drag a file he often turns up with his
  mouth open. Only the file's name is read; the file is never opened or changed.
- **Pet or tickle him:** rub him with the pointer, slowly or fast.
- **Throw him:** drag and let go while moving.
- **Sit on a window, Hide and seek:** he does these by himself, or from the menu.
  In hide and seek, click him before he ducks.

## Talking to him

Hold ⌃⌘B, speak, and let go. A red ring shows while the microphone is on. A quick tap
opens a window for typing. "Remind me about the oven in 20 minutes" and "remind me at
5:15 to leave" set reminders, which get through snoozing, quiet hours and muting. They
are kept in `memory.json`, and arrive late if he wasn't running at the time.

Recordings go to Lumen to be turned into words and are not saved.

## What it notices

| Sense | Detail |
|---|---|
| App | Name of the app in front |
| Window title | Needs permission; skipped for the private apps and words in `config.yaml` |
| Time | Day, date, time |
| Weather | For your approximate location, or a city set in `location` |
| Battery | Percent, plugged in or not |
| Activity | Idle time, time in this app, how fast you switch apps |
| App visits | How often you open each app, kept for a week |
| Special days | Holidays and odd days such as Pi Day |
| Sky | Moon phase, sunrise, sunset |
| Pointer | Whether it is still, moving or frantic; not where it is or what you click |
| Song | What Music or Spotify is playing, from the next song change on |
| Computer | How many apps are open, days since restart |
| Notifications | Needs permission; which app sent one, never the text |
| Typing | How fast, from a count of key presses; never which keys |
| Mac events | Charger, screens, drives, dark mode, volume, kind of sound output, waking |
| Calendar | Needs permission; titles of events about to start |
| Files dragged | That a file is being dragged; its name only if you drop it on him |
| Microphone | Only whether it is in use, so it stays quiet on calls |

It takes no screenshots and never sees which keys you press, what is in your files, or
your clipboard.

App names, window titles and the other facts go to Lumen to write each line. The
finished line goes to ElevenLabs. Your position,
rounded to about 10 km (or the city you set), goes to open-meteo.com.

## Its memory

`memory.json` holds its recent lines, notes about its own life, its mood, hobby and
nemesis, and app visit counts. It stays on this Mac, but parts of it are sent to
Lumen when a line is written. 🫧 > What do you remember? shows it and can erase it.

Write a few lines about yourself in `about_me.md` and it will use them now and then.

## As an app

`.venv/bin/python make_app.py` builds `Blorp.app` here. Started that way, he gets his
own permissions rather than sharing Terminal's, and he can ask for your calendar,
which macOS allows only for proper apps. Messages go to `bubble.log`.

## Permission

Window titles and notifications need Accessibility access for the app that runs
`run.sh` (such as Terminal): System Settings > Privacy & Security > Accessibility.
Restart the bubble afterwards. Everything else works without it.

Weather needs Location Services for Python: allow it when macOS asks, or later in
Privacy & Security > Location Services. Or set a city instead.

## Changing it

- `config.yaml`: name, absurdity, city, voice, timing, quiet hours, senses, privacy
- `persona.md`: personality
- `examples.md`: sample lines that set its comic rhythm
- `my_lines.md`: your own lines, spoken word for word, now and then or on cue
- `impressions.yaml`: who he impersonates, their costumes and famous lines
- `FORMATS` in `brain.py`: the kinds of remark
- Keys: `LUMEN_API_KEY` and `ELEVENLABS_API_KEY`, or `lumen_key.txt` and
  `elevenlabs_key.txt` here or in `../docent`

Tests: `.venv/bin/python -m unittest discover tests`
