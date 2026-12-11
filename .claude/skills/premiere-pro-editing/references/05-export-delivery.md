# 05 · Export and delivery

## Before exporting: checklist

1. Picture locked, sequence settings match the delivery (frame size and frame rate).
2. Full-resolution originals online (no offline media). If you edited with proxies,
   export uses the originals unless `Use Proxies` is checked. Leave it off.
3. No Gamut Warning or guides left on. Disabled clips (Shift+E) and muted tracks checked.
4. Audio mix measured (about −14 LUFS for YouTube and social; see 03). Nothing clips.
5. Spell-check titles and captions. Watch the whole thing once at full screen.
6. Set In/Out or a work area if you export only part.

## Export mode

`File > Export > Media` (Ctrl+M / Cmd+M) opens Export mode (Import, Edit, Export at the top
of the app).
- Left column: destinations (Media File, YouTube, Vimeo, TikTok, X and others). You can tick
  several and export them all at once.
- Name and location: a clear naming convention, for example
  `ProjectName_v03_1080p25_YT.mp4`. A new name for each revision, so an approved master is
  never overwritten.
- Format **H.264** (MP4) for almost all online delivery. Preset
  **Match Source – Adaptive High Bitrate** is a good quick start; then verify the settings.
- `Send to Media Encoder` (Alt+Shift+M) queues exports and lets you keep editing.

## Recommended H.264 settings (SDR web delivery)

| Setting | Value |
|---|---|
| Frame size | Same as the sequence (1920x1080, 3840x2160, 1080x1920 vertical) |
| Frame rate | **Same as the sequence**, exactly (23.976 stays 23.976) |
| Field order | Progressive |
| Profile | High |
| Bitrate encoding | VBR, 1 pass (2 pass for slightly better compression at the same size) |
| Target bitrate 1080p (24–30 fps) | 8–16 Mbps; at 50–60 fps 12–24 Mbps |
| Target bitrate 1440p | 16–24 Mbps |
| Target bitrate 4K (24–30 fps) | 35–45 Mbps; at 50–60 fps 53–68 Mbps |
| Audio | AAC, 48 kHz, stereo, 320–384 kbps |
| Render at Maximum Depth | On for gradients and heavy grading (slower) |
| Use Maximum Render Quality | On when scaling (for example a 4K sequence to 1080p); GPU systems apply it automatically |

These bitrates are YouTube's reference values. Fine grain, water, foliage and confetti
need more. Test-export the hardest 20 seconds, check it, then export everything.

Higher-quality alternatives:
- **Masters and archives**: ProRes 422 HQ (Mac/Win) or DNxHR HQ in QuickTime/MXF.
  Upload a ProRes master to YouTube for the best result if bandwidth allows.
- **HEVC (H.265)**: smaller files at the same quality; required for HDR delivery. HDR
  needs the correct Rec. 2100 PQ/HLG settings and metadata, not just "High 10".
- **Match Source (Rewrap)** for MXF or QuickTime: passes frames through without
  re-encoding when the codec matches; fast and lossless.

## Platform quick reference

| Platform | Frame | Notes |
|---|---|---|
| YouTube | 16:9, 1080p or 4K | 4K upload gets a better codec on YouTube, even from a 1080p edit (upscale on export) |
| YouTube Shorts | 9:16, 1080x1920 | Up to the current Shorts length limit |
| Instagram Reels / TikTok | 9:16, 1080x1920 | Keep text out of the bottom ~20% and the right edge (UI) |
| Instagram feed | 4:5, 1080x1350 | |
| LinkedIn / X | 16:9 or 1:1 | Burn-in captions: many people watch muted |

Make vertical versions with Auto Reframe (04), then rework titles and captions for the new
frame.

## Captions

1. Transcribe (Text panel), then `Create Captions` from the transcript. Choose the
   caption format, max characters per line (about 32–42) and lines (1–2).
2. Edit text and timing in the Text panel; style in Essential Graphics (font, background,
   position) and save a caption style.
3. Export:
   - **Sidecar file (.srt)**: Captions > Export Options > Create Sidecar File. Viewers can
     turn them on or off and you can upload translations.
   - **Burn captions into video**: always visible (social media).
4. Right-to-left languages (Hebrew, Arabic): enable South Asian and Middle Eastern text
   support (Preferences > Graphics, text engine), check punctuation at line ends, and use a
   font that contains the script.

## Final QC of the exported file

1. Play the exported file in a normal player (not Premiere). Check the first and last
   frame, duration, sync, captions and loud passages.
2. Compare a difficult section (motion, gradients) with the timeline; if it shows blocks,
   raise the bitrate.
3. Upload as Private or Unlisted first; YouTube processes HD and 4K versions after SD, so
   wait before judging quality.
4. Save the working export settings as a preset (Export mode > Preset > Save Preset), for
   example "YT 1080p25 VBR1 16Mbps".

## Troubleshooting exports

| Problem | Fix |
|---|---|
| Export fails or crashes | Change the renderer (Mercury GPU vs Software Only) in Project Settings; export via Media Encoder; find the problem clip by exporting halves |
| Blocky or soft image | Higher bitrate; full-res media online; Use Previews off; Maximum Render Quality when scaling |
| Colors look different after upload | Display gamma or color management mismatch (see 03); check the QuickTime gamma shift on Mac |
| Wrong or missing sound | Audio export switch, channel layout, muted tracks, sequence master type |
| Black bars | Sequence size does not match the export size: set Scaling to Scale to Fill or fix the sequence |

Try it: export the same 30 seconds at 8, 16 and 30 Mbps, compare the file sizes and
quality, and save your favourite as a preset.
