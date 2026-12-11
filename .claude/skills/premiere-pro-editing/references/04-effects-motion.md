# 04 · Effects, motion and graphics

## Applying and managing effects

- Effects panel (Shift+7): type in the search box, drag the effect onto a clip, or select
  clips and double-click the effect.
- Effect Controls (Shift+5): every clip has **Motion** (Position, Scale, Rotation, Anchor
  Point, Anti-flicker), **Opacity** (with masks and Blend Mode) and **Time Remapping**.
  Recent versions also show these in the **Properties** panel.
- Copy and paste effects: Ctrl+C on a clip, then Paste Attributes (Ctrl+Alt+V) on others
  and choose what to paste.
- Save effect stacks as presets: select effects in Effect Controls > right-click >
  Save Preset.
- Toggle an effect with its fx switch; Global FX Mute in the Program Monitor bypasses all.

## Keyframes

1. Select the clip > Effect Controls > click the **stopwatch** (Toggle Animation) next to a
   property. This creates the first keyframe at the playhead.
2. Move the playhead and change the value. A new keyframe is created automatically.
3. Navigate with the arrows next to the property; the diamond button adds or removes one.
4. Easing: right-click a keyframe > **Ease In / Ease Out** (or Bezier). Expand the property
   to see the Value and Velocity graphs and drag the handles for smooth acceleration.
   Linear motion looks mechanical; eased motion looks natural.
5. Timeline keyframes: make the track taller, click the fx badge and choose the property
   (or wrench > Show Video Keyframes). Ctrl-click (Cmd-click) the rubber band with the Pen
   tool to add points.
6. Copy keyframes between clips: select them in Effect Controls, Ctrl+C, move the playhead,
   select the other clip's property, and Ctrl+V.

Classic uses: a slow "Ken Burns" push-in (Scale 100 → 110 over the shot), a punch-in zoom
for emphasis in talking-head content (a cut with Scale 100 → 115), fades (Opacity), and
volume rides.

## Masks and tracking

- Every effect, including Opacity and Lumetri, has mask tools: ellipse, 4-point polygon,
  free-draw Bezier (Pen) and, in recent versions, **Object Mask** (AI selection of a
  person or object).
- Mask properties: Feather, Opacity, Expansion, Inverted.
- Tracking: select the mask > Track Forward (or Backward / bi-directional / one frame).
  Object Mask has two quality modes: Faster or **Better Quality** (hair and fur,
  occlusions, long clips).
- Vector masks track Position, Scale, Rotation, or **Perspective** (screens and signs at an
  angle). After tracking, correct the shape at specific frames; this adds keyframes.
- Typical recipes:
  - Blur a face or licence plate: Gaussian Blur or Mosaic > ellipse mask > track.
  - Brighten a face: Lumetri with an ellipse mask, feathered, tracked; raise exposure a
    little.
  - Text behind a subject: duplicate the clip above the title, mask the subject on the top
    copy (Object Mask), track.
  - Sky replacement: mask the sky in Lumetri, darken or saturate it.

## Text and graphics

- Type tool (T) in the Program Monitor, or `Graphics and Titles > New Layer > Text`
  (Ctrl+T). Edit font, size, fill, stroke, shadow and background in the **Essential
  Graphics** / **Properties** panel.
- Responsive Design: pin a background shape to the text so it resizes automatically;
  Responsive Design - Time keeps intro and outro animation fixed when the clip duration
  changes.
- **Motion Graphics templates (.mogrt)**: Essential Graphics > Browse to use templates
  (lower thirds, titles, callouts). Make your own reusable ones in Premiere or After
  Effects and save them to the Local Templates Folder.
- Styles: save a text style (Master Style) and apply it everywhere; change once, update all.
- Animation: keyframe Position, Scale, Opacity on the graphic, or use text animation
  presets. A clean title animation: Position Y moving in 20–40 px with Ease Out plus
  Opacity 0 → 100 over 10–15 frames. Mask reveals (a mask on the text with expansion
  keyframes) give a "wipe on" effect.
- Safe margins: Program Monitor wrench > Safe Margins. Keep text inside title-safe,
  especially for vertical video where platform UI covers the bottom and right.
- Captions: see 05.

## Transitions

- Defaults: Cross Dissolve (video, Ctrl+D) and Constant Power (audio, Ctrl+Shift+D).
  Right-click any transition > Set Selected as Default Transition.
- A transition needs **handles** (unused media beyond the cut). If none, Premiere repeats
  frames (diagonal stripes on the transition). Trim a few frames to create handles.
- Shift+D applies the default transitions to all selected edits.
- Taste: most professional edits are straight cuts plus J/L cuts. Use dissolves for passing
  time or mood, dips to black for chapter breaks, and stylized transitions sparingly and
  consistently.
- Morph Cut: hides jump cuts in a talking head between similar frames. Works best on a
  static background and short gaps.

## Auto Reframe and vertical versions

1. Project panel: select the sequence > `Sequence > Auto Reframe Sequence`.
2. Choose the Target Aspect Ratio (9:16, 1:1, 4:5 or custom) and Motion Tracking: Slower
   Motion (interviews), Default, or Faster Motion (sports).
3. Choose **Clip Nesting** if you have complex keyframes or speed changes to keep.
4. Premiere makes a duplicate sequence in the Auto Reframe Sequences bin. Check every shot
   and adjust the generated Position keyframes where the subject drifts out.
5. Rebuild titles and captions for the vertical frame instead of just scaling them.

## Stabilization and cleanup

- **Warp Stabilizer**: analyses in the background. Smoothness 5–15% for natural results.
  Method Subspace Warp if wobble appears; Position, Scale, Rotation for simpler shots.
  Crop Less <-> Smooth More controls the zoom. It needs a nest if the clip's speed changed.
- Lens distortion correction effect for GoPro and wide lenses.
- Noise reduction is limited in Premiere; heavy denoising is often done in DaVinci or with
  plugins.

Try it: make a 10-second title card with a tracked text-behind-subject effect, an eased
title animation, and a vertical version with Auto Reframe.
