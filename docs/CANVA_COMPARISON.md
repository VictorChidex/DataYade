# Transitions and text animation: DataYade compared with Canva

Researched 2026-12-22 from Canva's Help Center ("Create and edit videos") and Canva's feature pages (text animations,
motion path animator), plus tutorials that list the options by name (Fallon Travels, Bring Your Own Laptop, Design
Bundles, MiniTool, The Branded Bucks).

Canva's own pages describe most animations only by name. Where a description comes from a tutorial, we follow the
tutorial's description. Names and Pro/free splits change often; this file records what the sources said on that date.

## Transitions between clips

How Canva works: in the timeline, hover between two clips on the main track and choose **Add transition**. Each
transition has a **duration** and, for most, a **direction**. Transitions are not available between clips on upper
tracks.

How DataYade works: every video clip has **Comes in** and **Goes out** styles with their own times, on any track.
**Crossfade with previous clip** overlaps two clips so one dissolves into the other. Timeline markers at each end of a
clip show its transition and open its settings.

| Canva transition | What it does | DataYade |
|---|---|---|
| Dissolve | one clip fades into the next | ✅ Fade, and Crossfade with previous clip |
| Slide | the next clip slides in | ✅ Slide left / right / up / down |
| Line wipe | a straight edge sweeps across, revealing the next clip | ✅ v1.204.0 (4 directions, soft edge) |
| Circle wipe | the next clip is revealed through a growing circle | ✅ v1.204.0 |
| Color wipe | a band of colour sweeps across, with the next clip behind it | ✅ v1.204.0 (any colour, 4 directions) |
| Match and move | matching elements glide between two pages | ❌ not planned: needs matched elements across pages, which a video timeline doesn't have |
| Flow, Stack, Chop | stylised moves (a stretch, a card stacking on, a diagonal cut) | ❌ not yet |
| — | Zoom: a pop in from 60%, growing out to 130% | ✅ DataYade has it; Canva doesn't list it as a transition |

## Text animations

Canva's Animate panel for text: an animation, **On enter / On exit / Both**, **Speed**, **Writing style**
(character, word, line) for some animations, and **direction** for some.

DataYade: **Comes in** and **Goes out** with their own times (the speed). Writing style is covered by separate styles:
Typewriter (letters), Word by word, Line by line.

| Canva animation | What it does (per the sources) | DataYade |
|---|---|---|
| Fade | appears gradually | ✅ Fade |
| Rise | the whole text moves up into place | ✅ Slide up (a quarter of the frame, fading in) |
| Baseline | a quicker rise | ✅ Slide up with a short time |
| Pan | slides in from the left with a light fade | ✅ Slide (from the left), fades as it goes |
| Drift | glides gently in from the left | ✅ Slide with a long time |
| Skate | glides in sideways from the right | ✅ Slide left |
| Pop | springs up, then wiggles a little | ✅ Pop (ease-out-back from 60%) |
| Typewriter (character / word) | types on | ✅ Typewriter, Word by word |
| Writing style: line | one line at a time | ✅ v1.204.0: Line by line |
| Wipe | revealed from one side | ✅ v1.204.0: Wipe (4 directions) |
| Stomp | drops from large onto the page | ✅ v1.204.0: Stomp |
| Bounce | drops in and bounces | ✅ v1.204.0: Bounce |
| Tumble / Roll | rolls in upside down and lands upright | ✅ v1.204.0: Tumble (uses rotation) |
| Neon | flickers on like a sign | ✅ v1.204.0: Flicker |
| Breathe | gently grows and shrinks while it shows | ✅ v1.204.0: "While showing: Breathe" (with Sway and Float) |
| Ascend | words rise one by one | ✅ v1.206.0 "Rise word by word" |
| (blur, as in other editors) | comes into focus / goes out of focus | ✅ v1.207.0 "Blur", in and out |
| Burst | words pop in one by one, growing past full size and settling | ✅ v1.238.0 |
| Block, Shift, Tectonic, Scrapbook | stylised entrances | ❌ not yet |
| Motion path ("Create an animation") | drag an element along a path | Partly: video clips have position, size and opacity keyframes; titles have angle keyframes (v1.204.0) |

## Text templates (CapCut / Canva style)
- ✅ v1.212.0: 35 templates in six groups (titles, lower thirds, subtitles, quotes and intros, social, glow), with 2 or 3 layers that come in one after another. They can restyle a whole subtitle track at once, as CapCut's caption templates do. Since v1.215.0, captions that light up the spoken word can also pop, slide, bounce or blur in and out, as CapCut's animated caption styles do.
- ✅ Letter spacing, left/centre/right alignment, and box colour, solidness and padding.
- ✅ Grouped layers that move as one: a template's layers (v1.223.0), titles grouped by hand (v1.224.0), and video, audio and pictures in a group too (v1.236.0, moving together on the preview since v1.237.0).
- ❌ Not yet: animated stickers or shapes inside templates.

## What DataYade has that Canva's panel doesn't list
- Separate in and out styles and times on one clip, with no need for a clip next to it.
- 3D extrusion, glow and gradients that move with the animation, in the export too.
- The preview and the export use the same curves, checked frame by frame in tests.

## Sources
- Canva Help Center, Create and edit videos: https://www.canva.com/help/creating-and-editing-videos/
- Canva, Text animations: https://www.canva.com/features/text-animations/
- Canva, Motion path animator: https://www.canva.com/features/motion-path-animator/
- Canva Help Center, Animate designs: https://www.canva.com/en_au/help/animate-designs/
- Fallon Travels, How to easily animate text in Canva: https://fallontravels.com/blog/how-to-animate-text-in-canva
- Bring Your Own Laptop, How to animate text in Canva: https://bringyourownlaptop.com/blog/how-to-animate-text-in-canva
- Design Bundles, How to animate text in Canva: https://designbundles.net/design-school/canva-tutorials/how-to-animate-text-in-canva
- MiniTool, How to add a transition between two clips in Canva: https://moviemaker.minitool.com/news/how-to-add-a-transition-in-canva.html
- The Branded Bucks, How to add video transitions in Canva: https://thebrandedbucks.com/how-to-add-video-transitions-in-canva/
