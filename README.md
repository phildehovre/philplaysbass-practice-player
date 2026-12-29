# PhilPlaysBass Player

A small practice tool for musicians. Search YouTube right in the app (or paste a link) and the audio is downloaded, then practise along with it:

- **Speed** from 25% to 150% without changing the pitch, with studio-quality time-stretching that stays clean even at slow speeds
- **Pitch** up or down 12 semitones (plus fine tuning in cents) without changing the speed; changes apply instantly
- **Seamless loops**: loops repeat sample-accurately, with no gap at the loop point
- **Loops**: drag on the waveform to select a section, then fine-tune it with A/B
- **Loop presets**: save sections ("Intro", "Chorus"…) and jump to them from the waveform or with keys 1–9
- **Loops within loops**: presets can sit inside or overlap each other; longer loops get the row nearest the waveform and shorter ones stack in rows below
- **Song list** with a delete button (×) on each song, to remove songs you no longer use (asks first; deleting is permanent)
- Keyboard shortcuts shown on the buttons, with a pop-up list for new users
- **YouTube search** built in: type a song or artist, pick from the results with the mouse or ↑ ↓ and Enter; songs you already have are marked "In library"
- Opens local audio files too

Everything runs on your own computer; the player opens in your browser.

## Requirements

- Python 3.8 or newer
- [yt-dlp](https://github.com/yt-dlp/yt-dlp) (the launchers install it automatically the first time)

## Running it

**Mac:** double-click `mac/Start Practice Player.command`. The first time, macOS may block it: right-click it, choose **Open**, then **Open** again.

**Windows:** double-click `windows\Start Practice Player.bat`. If Windows shows "Windows protected your PC", click **More info → Run anyway**. The launcher finds Python from python.org, Anaconda or Miniconda.

**Any system, from a terminal:**

```
python3 -m pip install -U yt-dlp
python3 practice_player.py
```

Downloaded audio and loop presets are kept in an `Audio` folder next to `practice_player.py`.

## Keyboard shortcuts

| Key | Action |
| --- | --- |
| Space | Play / pause (starts from the loop start when one is set) |
| ← / → | Back / forward 1 second |
| `[` / `]` | Set loop start / end at the playhead |
| L | Loop on / off |
| Home | Go to loop start |
| `-` / `+` | Speed down / up 5% |
| 1–9 | Select a loop preset |
| ? | Show all shortcuts |

Buttons show their key and light up when you use it; a list of shortcuts pops up the first time you open the player.

## If downloads stop working

YouTube changes often. Update the downloader:

```
python3 -m pip install -U yt-dlp
```

Recent versions of yt-dlp may also need [Deno](https://deno.com) for YouTube (`brew install deno` on Mac, `winget install DenoLand.Deno` on Windows).

Download only what you have the right to use, for your own practice.

## Credits

Time-stretching and pitch-shifting use [Signalsmith Stretch](https://signalsmith-audio.co.uk/code/stretch/) by Signalsmith Audio (MIT licence), built into `practice_player.py`.
