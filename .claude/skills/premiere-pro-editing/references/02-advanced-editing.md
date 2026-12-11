# 02 · Advanced editing

## Trimming: choosing the right trim

| Trim | Tool / key | What changes | When to use |
|---|---|---|---|
| Regular trim | Selection (V), drag edge | One clip shorter, leaves a gap | Rough work |
| Ripple | B, or Q / W | Clip length and everything after moves | Tightening without gaps |
| Roll | N, or E / Shift+Q / Shift+W | Cut point moves, total length same | Fine-tuning where the cut lands |
| Slip | Y, Ctrl+Alt+arrows | Clip content, not position or length | Better moment in the same slot |
| Slide | U, Alt+, / Alt+. | Clip position; neighbours compensate | Move a shot without changing the total length |

**Trim mode:** double-click an edit point (or select it and press Shift+T, Cmd+T on Mac) to
open Trim mode in the Program Monitor. You see outgoing and incoming frames side by side.
Use the trim buttons (-1, -5, +1, +5) or Ctrl+Left/Right while looping playback. This is
how to perfect dialogue and action cuts.

**Dynamic trimming:** select an edit point, then play with J/K/L. The edit moves with the
playback and you press K to set it. This is fast for finding the moment by feel.

Select edit points: with the Selection tool, Ctrl-click (Cmd-click) an edit for a ripple
trim and Ctrl+Shift-click for a roll trim. The pointer shape shows which trim is active.

## J-cuts and L-cuts (split edits)

- **J-cut:** the next shot's audio starts **before** its picture (shape J on the timeline).
  It creates anticipation and is good for introducing a speaker or location.
- **L-cut:** the previous shot's audio **continues** over the next picture (shape L).
  It keeps continuity and is ideal for reactions and for dialogue flowing over B-roll.

How:
1. Turn off **Linked Selection** (the chain icon at the top-left of the Timeline), or hold
   Alt (Opt) while clicking so that you select only the video or only the audio.
2. Use the Rolling Edit tool (N) on the **video** edit only: drag left for a J-cut and
   right for an L-cut. The audio cut stays where it was.
3. Or Alt-drag the audio edge with the Ripple tool.
4. Add a short audio crossfade (Ctrl+Shift+D) so the sound change is smooth.

Rule of thumb: in interviews and dialogue, almost no cut should be a straight cut. Split
edits are what make an edit feel professional and "invisible".

## Multicam

1. Select all angles (and the external audio) in the Project panel >
   `Clip > Create Multi-Camera Source Sequence`.
2. Synchronize by **Audio** (most common), **Timecode** (jam-synced cameras; use
   Ignore Hours if needed), **In/Out points**, or **Clip Marker** (for example a clap).
3. Audio options: **Camera 1** (use the audio of one camera), **All Cameras**, or
   **Switch Audio** (audio follows the chosen angle). Check
   `Move source clips to Processed Clips bin` to see what failed to sync.
4. Right-click the multicam clip > `New Sequence From Clip`. Since v24.1, multicams are
   nested by default, so audio tracks come out normally.
5. In the Program Monitor, open the Button Editor (+) and add **Toggle Multi-Camera View**.
   Turn on overlays (wrench > Overlays) to see the camera numbers.
6. Play the sequence and press the number keys 1–9 to cut live between angles.
7. Refine afterwards: select a segment and click another angle to switch it. Use the
   Rolling Edit tool (N) or Shift+Q / Shift+W to move cut points.

Pro tips:
- If audio sync fails with scripted multiple takes (similar waveforms), sync each take
  manually with markers on a clear event (a clap, a door, a gesture).
- For multi-mic shoots, build a sequence preset with a **Multichannel** master and mono
  tracks routed and panned, so that all mic waveforms survive. Use Shift+G
  (Modify > Audio Channels) on clips **before** putting them in the sequence.
- Do not enable multicam on multiple audio tracks; the waveforms disappear.

## Nesting

A nested sequence is a sequence inside another sequence, appearing as one clip.
- Select clips > right-click > `Nest` (or drag a sequence into another).
- Uses: apply one effect to a group (for example a zoom or a stabilizer on a composite),
  build picture-in-picture, transitions on composites, clean up a busy timeline, and reuse
  a section (an intro, lower thirds) in many places. Changes to the source sequence update
  every instance.
- Cautions: trimming the nested clip affects only that instance. If the source becomes
  shorter, the nest shows black or silence at the end (trim it). Heavy nests render slower.
  Don't nest a sequence inside itself.
- The toggle `Insert and Overwrite Sequences as Nests or Individual Clips` (Timeline,
  top-left) decides whether dropping a sequence creates a nest or pastes its clips.

## Adjustment layers

`File > New > Adjustment Layer` (or the New Item button in the Project panel) > drag it to a
track **above** the clips. Every effect on it affects all tracks below, within its length.
- Ideal for: a creative grade over a scene, vignettes, film grain, a Video Limiter over the
  whole film, a transform "punch-in" over several clips, or a blur behind titles.
- Trim or cut the layer to limit where it applies. Use its Opacity to dial the strength.
- Keep shot-level correction on the clips (in Lumetri) and the "look" on the adjustment
  layer. This is the standard order.

## Proxies (smooth editing of 4K, 6K, RAW and Log)

1. On import: Ingest settings > `Create Proxies`, choose a preset (ProRes Proxy or a
   low-resolution H.264 preset). Or right-click clips > `Proxy > Create Proxies`.
2. Adobe Media Encoder creates the files in the background.
3. Add the **Toggle Proxies** button to the Program Monitor (Button Editor) and switch it
   on while editing, then off to check quality.
4. Exports automatically use the full-resolution media unless `Use Proxies` is checked in
   the export settings. Leave it off.
5. Proxies from a camera or other software: `Proxy > Attach Proxies`. Match the audio
   channels and aspect ratio.
6. Limitations: Dynamic Link to After Effects and editing in Audition do not work through
   proxies.

Other performance options: lower the Playback Resolution (1/2, 1/4) in the Program Monitor,
render previews (Enter), and keep media and media cache on fast SSDs.

## Speed and time remapping

- Constant speed: Ctrl+R (Cmd+R) > Speed %. Check **Ripple Edit, Shifting Trailing Clips**
  to avoid gaps or overlaps. **Time Interpolation**: Frame Sampling (crisp), Frame Blending
  (smoother), **Optical Flow** (smoothest slow motion, but can show artifacts).
- Rate Stretch tool (R): drag the clip edge to fit a gap exactly.
- Real slow motion: footage shot at 50 or 60 fps or more: right-click >
  `Modify > Interpret Footage` > assume the sequence frame rate (for example 25) for
  clean slow motion without interpolation.
- Speed ramps (time remapping): right-click the clip's fx badge >
  `Show Clip Keyframes > Time Remapping > Speed`. Ctrl-click (Cmd-click) the rubber band
  to add speed keyframes. Drag a section up (faster) or down (slower). Drag apart the
  keyframe halves to ease the ramp. Make the track taller to see it.
- Freeze frame: right-click > `Add Frame Hold`, or `Insert Frame Hold Segment`.
- Reverse: Ctrl+R > Reverse Speed.

## Text-based editing (transcript editing)

1. Enable **Automatic transcription** on import, or transcribe later from the Text panel.
   Set language and speaker labels.
2. Open the Text panel (or the Text-Based Editing workspace). Search words, select
   sentences in the transcript, and Insert or Overwrite them into the sequence, like a
   script-based rough cut.
3. Delete text in the sequence transcript to delete the matching media. You can also find
   and remove pauses and filler words ("um", "uh") in one pass.
4. Generate captions from the same transcript (see 05).

Best for interviews, podcasts and talking-head content: build the paper edit in minutes,
then refine with real cuts and J/L cuts.

## Useful advanced habits

- Selects workflow: stringout > selects > rough cut > fine cut > lock picture > color, sound
  and graphics > export. Work on a duplicate sequence for each version.
- `Sequence > Close Gap` (closes all gaps in the sequence, or between In/Out) and
  Ripple Delete keep the timeline clean.
- Paste Attributes (Ctrl+Alt+V) copies motion, effects and speed between clips selectively.
- Source patching plus track targeting plus Insert gives precise B-roll placement on V2.
- Replace footage while keeping effects: Alt-drag (Opt-drag) a source clip onto a timeline
  clip, or `Replace With Clip > From Source Monitor`.

Try it: take an interview answer and B-roll. Cut out the ums with text-based editing,
then put B-roll on V2 over the cuts, with two J-cuts and two L-cuts.
