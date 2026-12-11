# 01 · Basics and workflow

## The main panels

| Panel | Shortcut (Win/Mac) | What it is for |
|---|---|---|
| Project | Shift+1 | All imported media, sequences, bins |
| Source Monitor | Shift+2 | Watch raw clips, mark In/Out before editing |
| Timeline | Shift+3 | The edit itself (sequence) |
| Program Monitor | Shift+4 | Playback of the sequence |
| Effect Controls | Shift+5 | Motion, Opacity, effect parameters, keyframes |
| Audio Track Mixer | Shift+6 | Track-level volume, pan, automation |
| Effects | Shift+7 | Search and apply effects/transitions |
| Media Browser | Shift+8 | Browse drives and cards, import |
| Audio Clip Mixer | Shift+9 | Clip-level volume |

Maximize the panel under the cursor: the grave key (`` ` ``) / Shift+`` ` ``.
Workspaces: Alt+Shift+1…9 (Opt+Shift+1…9): All Panels, Assembly, Audio, Captions and
Graphics, Color, Editing, Effects, Essential, Learning. Reset a workspace: Alt+Shift+0.

## Project setup that saves pain later

1. `File > New > Project` (Ctrl+Alt+N / Opt+Cmd+N). Name it and choose a dedicated project
   folder on a fast drive.
2. Folder structure on disk: `01_Footage`, `02_Audio`, `03_Music`, `04_Graphics`,
   `05_Exports`, `Project`. Mirror it as bins in the Project panel (New Bin: Ctrl+B).
3. Import: Ctrl+I, the Media Browser (Shift+8) for camera cards (keeps metadata and spanned
   clips intact), or drag from the OS. On the Import screen you can turn on
   **Automatic transcription** for text-based editing (see 02).
4. Create the sequence from your main camera clip: drag the clip onto the New Item icon, or
   right-click > `New Sequence From Clip`. This matches frame size and frame rate exactly.
   For mixed footage, the sequence should match the delivery format (for example
   1920x1080, 25 fps or 23.976 fps).
5. Turn on auto save (`Preferences > Auto Save`) and save versions (`File > Save As`, for
   example `Project_v02`) at milestones.

## The basic edit: three-point editing

1. Double-click a clip to open it in the Source Monitor.
2. Mark In `I` and Out `O` (Mark Clip `X`, Mark Selection `/`).
3. Park the playhead in the Timeline (or mark In/Out there).
4. Insert `,` (pushes later clips right) or Overwrite `.` (replaces what is there).
5. Source patching: the blue V1/A1 buttons on the left of the Timeline decide which tracks
   receive the source. Track targeting decides which tracks shortcuts act on.

Lift `;` removes the marked range and leaves a gap. Extract `'` removes it and closes the gap.

## Playback and navigation

- J / K / L: play backward / stop / play forward. Press J or L repeatedly to go faster.
  Hold K and tap J or L to step one frame.
- Left / Right arrow: one frame. Shift+arrow: five frames.
- Up / Down arrow: jump to the previous / next edit point on targeted tracks.
- Home / End: start / end of the sequence.
- `=` / `-`: zoom the timeline in and out. `\`: zoom to fit the whole sequence.
- S toggles snapping. Markers: M to add, Shift+M next, Ctrl+Shift+M (Shift+Cmd+M) previous.
- Match Frame `F`: opens the source of the clip under the playhead in the Source Monitor at
  the same frame (great for finding alternatives).

## Tools (default single-key shortcuts)

| Tool | Key | Use |
|---|---|---|
| Selection | V | Default tool. Return to it after any special tool |
| Track Select Forward | A | Select everything to the right (Shift+A backward) |
| Ripple Edit | B | Trim and close or open the gap automatically |
| Rolling Edit | N | Move a cut point between two clips, total length unchanged |
| Rate Stretch | R | Change speed by dragging the clip edge |
| Razor | C | Cut a clip. Shift-click cuts all tracks |
| Slip | Y | Change the clip's content (In and Out together), position unchanged |
| Slide | U | Move a clip between neighbours, neighbours trim to compensate |
| Pen | P | Keyframes, rubber bands, masks |
| Hand / Zoom | H / Z | Navigate |
| Type | T | Text directly in the Program Monitor |

Recent versions also include a **Generative Extend** tool, which extends a clip's start or
end with AI-generated frames or audio.

## Speed-editing shortcuts every editor should know

| Action | Win | Mac |
|---|---|---|
| Add Edit (cut at playhead, targeted tracks) | Ctrl+K | Cmd+K |
| Add Edit to all tracks | Ctrl+Shift+K | Shift+Cmd+K |
| Ripple Trim previous edit to playhead (trim start) | Q | Q |
| Ripple Trim next edit to playhead (trim end) | W | W |
| Extend selected edit to playhead | E | E |
| Ripple Delete selected clip or gap | Shift+Delete / Alt+Backspace | Shift+Fwd Delete / Opt+Delete |
| Nudge clip 1 frame (5 with Shift) | Alt+Left/Right | Cmd+Left/Right |
| Slip clip 1 frame | Ctrl+Alt+Left/Right | Opt+Cmd+Left/Right |
| Slide clip 1 frame | Alt+, / Alt+. | Opt+, / Opt+. |
| Speed/Duration | Ctrl+R | Cmd+R |
| Link / Unlink | Ctrl+L | Cmd+L |
| Group | Ctrl+G | Cmd+G |
| Enable/disable clip | Shift+E | Shift+Cmd+E |
| Paste Attributes | Ctrl+Alt+V | Opt+Cmd+V |
| Apply default video transition | Ctrl+D | Cmd+D |
| Apply default audio transition | Ctrl+Shift+D | Shift+Cmd+D |
| Audio Gain | G | G |
| Render In to Out | Enter | Return |
| Export Media | Ctrl+M | Cmd+M |
| Keyboard Shortcuts editor | Ctrl+Alt+K | Cmd+Opt+K |

Tip: many pros remap Add Edit to a single key (for example `R` or `D`) in the Keyboard
Shortcuts editor.

## Organizing as you go

- Label colours (right-click > Label) per type: interviews, B-roll, music.
- Subclips (Ctrl+U) for long recordings: one subclip per good take or answer.
- Markers with names and colours for selects, problems and notes. Markers can be exported.
- Keep one "Selects" sequence per day or per subject, then build the edit from it.
- Nest or colour-code finished sections to keep the timeline readable.

## Common beginner mistakes

- Editing in a sequence whose frame rate does not match the footage (jittery motion).
- Leaving a special tool selected and "breaking" the edit. Press V.
- Overwrite vs Insert confusion: insert pushes everything and can knock audio out of sync.
  Watch for red sync-offset numbers on clips; right-click the number > `Move into Sync`.
- Not saving versions. Ctrl+Z history is not a backup.

Try it: import three clips, build a 30-second sequence using only I, O, `,` `.`, Q, W and
Ctrl+K, without touching the Razor tool.
